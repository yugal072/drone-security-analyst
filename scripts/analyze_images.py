"""Command-line interface for VLM drone frame image perception.

Analyzes drone surveillance frames using Gemini Vision, saves captions and
object detections into dedicated SQLite tables (vlm_frame_analyses and
vlm_detections), and respects caching to avoid repeated API charges.

Image Source Precedence:
    --directory is checked first; if supplied, a temporary in-memory manifest
    is built from all supported images in that directory.  If --manifest is
    also supplied alongside --directory, --directory takes precedence and a
    warning is printed.  --manifest is used when --directory is omitted.
"""

from __future__ import annotations

import argparse
import sys
import tempfile
import json
from pathlib import Path

# Add project root to sys.path
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

try:
    from dotenv import load_dotenv

    load_dotenv(dotenv_path=PROJECT_ROOT / ".env")
except ImportError:
    pass

from app.database import DEFAULT_DB_PATH
from app.perception.gemini_analyzer import GeminiVisionAnalyzer, SUPPORTED_MIME_TYPES
from app.perception.ingestion import DEFAULT_MANIFEST, ingest_vlm_frames
from app.repository import get_vlm_summary, get_vlm_detections


# ---------------------------------------------------------------------------
# Argument parser
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run Gemini Vision perception on drone surveillance images.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Image source precedence: --directory > --manifest (default: data/frames/manifest.json)\n"
            "When --directory is supplied, all supported images in that directory are discovered\n"
            "and a temporary manifest is generated automatically.\n\n"
            "Examples:\n"
            "  Dry-run on first image in manifest:\n"
            "    python scripts/analyze_images.py --dry-run\n"
            "  Process first image from a directory:\n"
            "    python scripts/analyze_images.py --directory data/frames --limit 1\n"
            "  Force-reprocess one image:\n"
            "    python scripts/analyze_images.py --limit 1 --force\n"
            "  Bulk-process all images with explicit confirmation:\n"
            "    python scripts/analyze_images.py --all --confirm-all\n"
        ),
    )
    source_group = parser.add_argument_group("image source (mutually exclusive; --directory takes precedence)")
    source_group.add_argument(
        "--manifest",
        type=Path,
        default=DEFAULT_MANIFEST,
        help="Path to manifest JSON file. Default: data/frames/manifest.json",
    )
    source_group.add_argument(
        "--directory",
        type=Path,
        default=None,
        metavar="DIR",
        help=(
            "Directory containing drone frame images. All supported image files\n"
            "(.png, .jpg, .jpeg, .webp) are discovered automatically. Takes precedence\n"
            "over --manifest when both are supplied."
        ),
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=DEFAULT_DB_PATH,
        help="Path to SQLite database. Default: data/drone_security.db",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=1,
        help="Number of images to process (default: 1 for safety).",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Request processing all images in source. Requires --confirm-all.",
    )
    parser.add_argument(
        "--confirm-all",
        action="store_true",
        help="Explicit safety confirmation required when using --all.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Simulate execution: inspect manifest/directory and cache without making API calls or writing DB.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Bypass database cache and force re-analysis with Gemini.",
    )
    return parser


# ---------------------------------------------------------------------------
# Directory → temporary manifest helper
# ---------------------------------------------------------------------------

def _build_temp_manifest_from_directory(directory: Path) -> Path:
    """Scan *directory* for supported images and write a temporary manifest JSON.

    Returns the path to the temporary manifest file.  The caller is responsible
    for cleanup (via tempfile.NamedTemporaryFile context or similar).
    """
    supported_exts = set(SUPPORTED_MIME_TYPES.keys())
    image_entries = []
    for idx, img_path in enumerate(sorted(directory.iterdir()), start=1):
        if img_path.suffix.lower() in supported_exts and img_path.is_file():
            try:
                rel = img_path.relative_to(PROJECT_ROOT).as_posix()
            except ValueError:
                rel = str(img_path)
            image_entries.append({
                "image_id": f"DIR-{idx:03d}",
                "image_name": img_path.name,
                "relative_path": rel,
                # Optional metadata not available from directory scan
                "mission_id": None,
                "frame_id": None,
                "captured_at": None,
                "zone": None,
                "latitude": None,
                "longitude": None,
                "altitude_m": None,
                "note": f"Auto-discovered from {directory}",
            })

    manifest_data = {"version": "auto", "images": image_entries}
    # Write to a named temp file that persists until we pass it to ingest_vlm_frames
    tmp = tempfile.NamedTemporaryFile(
        mode="w", suffix=".json", delete=False, encoding="utf-8"
    )
    json.dump(manifest_data, tmp)
    tmp.close()
    return Path(tmp.name)


# ---------------------------------------------------------------------------
# Summary formatting
# ---------------------------------------------------------------------------

def format_summary(result: dict) -> str:
    """Format per-run summary distinguishing new, cached, and failed results."""
    lines = [
        "=" * 65,
        "VLM Frame Perception Summary",
        "=" * 65,
        f"Mode:               {'DRY RUN' if result['dry_run'] else 'LIVE'}",
        f"Images Discovered:  {result['images_discovered']}",
        f"Newly Processed:    {result['images_processed']}",
        f"Skipped (Cached):   {result['images_skipped_cache']}",
        f"Images Failed:      {result['images_failed']}",
        f"New Detections:     {result['total_detections']} (from newly processed images only)",
        f"Inference Time:     {result['total_inference_ms']:.1f} ms",
        f"Total Elapsed:      {result['total_elapsed_ms']:.1f} ms",
        "-" * 65,
        "Per-Image Results:",
    ]
    for res in result["results"]:
        status_tag = res["status"].upper()
        name = res["image_name"]
        if res["status"] == "skipped_cache":
            # Fetch stored detection count from DB summary to avoid misleading 0
            cached_dets = res.get("cached_detections_count")
            if cached_dets is not None:
                lines.append(
                    f"  [{status_tag}] {name}: \"{res['caption']}\" "
                    f"({cached_dets} detections in DB, skipped re-analysis)"
                )
            else:
                lines.append(
                    f"  [{status_tag}] {name}: \"{res['caption']}\" (cached; see DB for detection count)"
                )
        elif res["status"] in ("success", "dry_run_ready"):
            caption = res.get("caption", "")
            det_count = res.get("detections_count", 0)
            lines.append(f"  [{status_tag}] {name}: \"{caption}\" ({det_count} new detections)")
        elif "error" in res:
            lines.append(f"  [{status_tag}] {name}: ERROR: {res['error']}")
        else:
            lines.append(f"  [{status_tag}] {name}")
    lines.append("=" * 65)
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.all and not args.confirm_all:
        print(
            "ERROR: Processing all images requires both --all and --confirm-all to prevent accidental API quota usage.\n"
            "Example: python scripts/analyze_images.py --all --confirm-all",
            file=sys.stderr,
        )
        return 2

    # Resolve image source: --directory takes precedence
    temp_manifest_path: Path | None = None
    if args.directory is not None:
        if not args.directory.is_dir():
            print(f"ERROR: --directory path is not a directory: {args.directory}", file=sys.stderr)
            return 1
        if args.manifest != DEFAULT_MANIFEST:
            print(
                f"WARNING: --directory supplied; ignoring --manifest ({args.manifest}).",
                file=sys.stderr,
            )
        temp_manifest_path = _build_temp_manifest_from_directory(args.directory)
        manifest_path = temp_manifest_path
        print(f"[directory mode] Discovered images in: {args.directory}")
    else:
        manifest_path = args.manifest

    limit = None if args.all else args.limit
    analyzer = None if args.dry_run else GeminiVisionAnalyzer()

    try:
        result = ingest_vlm_frames(
            manifest_path=manifest_path,
            analyzer=analyzer,
            db_path=args.db,
            limit=limit,
            force=args.force,
            dry_run=args.dry_run,
        )
    except Exception as err:
        print(f"FATAL ERROR during VLM ingestion: {err}", file=sys.stderr)
        return 1
    finally:
        # Clean up auto-generated temp manifest
        if temp_manifest_path is not None and temp_manifest_path.exists():
            temp_manifest_path.unlink(missing_ok=True)

    # Enrich cache-hit entries with their stored detection counts
    if not args.dry_run:
        for res in result["results"]:
            if res["status"] == "skipped_cache":
                analysis_id = res.get("analysis_id")
                if analysis_id is not None:
                    stored = get_vlm_detections(analysis_id=analysis_id, db_path=args.db)
                    res["cached_detections_count"] = len(stored)

    print(format_summary(result))

    if not args.dry_run:
        db_summary = get_vlm_summary(args.db)
        print(
            f"\nDatabase Totals (all-time): "
            f"{db_summary['successful_analyses']} successful analyses, "
            f"{db_summary['total_detections']} detections stored."
        )

    return 0


if __name__ == "__main__":
    sys.exit(main())
