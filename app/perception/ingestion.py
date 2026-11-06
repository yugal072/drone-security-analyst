"""VLM Frame Ingestion Pipeline.

Processes drone frame images through the Gemini Vision Analyzer, stores
captions and detections into dedicated SQLite tables (vlm_frame_analyses
and vlm_detections), enforces idempotency via SHA-256 image hashes,
and keeps VLM inferences strictly separated from simulated ground truth.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from pathlib import Path
from typing import Any

from app.database import DEFAULT_DB_PATH, initialize_database
from app.perception.gemini_analyzer import GeminiVisionAnalyzer
from app.perception.prompts import PROMPT_VERSION
from app.repository import (
    get_vlm_analysis_by_hash,
    insert_vlm_analysis,
)

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MANIFEST = PROJECT_ROOT / "data" / "frames" / "manifest.json"


def compute_image_hash(image_path: Path) -> str:
    """Calculate the SHA-256 hexadecimal hash of an image file."""
    hasher = hashlib.sha256()
    with open(image_path, "rb") as f:
        while chunk := f.read(65536):
            hasher.update(chunk)
    return hasher.hexdigest()


def load_and_validate_manifest(
    manifest_path: str | Path,
    base_dir: Path | None = None,
) -> list[dict[str, Any]]:
    """Load the manifest JSON and strictly validate image paths and metadata."""
    path = Path(manifest_path).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Manifest file not found: {path}")

    root_dir = (base_dir or PROJECT_ROOT).resolve()

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Manifest is not valid JSON: {path}") from exc

    if not isinstance(data, dict) or "images" not in data or not isinstance(data["images"], list):
        raise ValueError("Manifest must contain a top-level 'images' list.")

    validated_images: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for idx, item in enumerate(data["images"], start=1):
        if not isinstance(item, dict):
            raise ValueError(f"Manifest entry #{idx} is not an object.")

        image_id = str(item.get("image_id", f"IMG-{idx:03d}")).strip()
        if image_id in seen_ids:
            raise ValueError(f"Duplicate image_id in manifest: {image_id}")
        seen_ids.add(image_id)

        image_name = str(item.get("image_name", "")).strip()
        if not image_name:
            raise ValueError(f"Entry {image_id} is missing 'image_name'.")

        rel_path_str = str(item.get("relative_path", "")).strip()
        if not rel_path_str:
            raise ValueError(f"Entry {image_id} is missing 'relative_path'.")

        # Path traversal guard: verify target is within root directory
        target_path = (root_dir / rel_path_str).resolve()
        try:
            target_path.relative_to(root_dir)
        except ValueError as exc:
            raise ValueError(
                f"Path traversal detected in manifest for {image_id}: {rel_path_str}"
            ) from exc

        if not target_path.is_file():
            raise FileNotFoundError(
                f"Image file referenced in manifest does not exist: {target_path}"
            )

        validated_images.append(
            {
                "image_id": image_id,
                "image_name": image_name,
                "relative_path": rel_path_str,
                "absolute_path": target_path,
                "mission_id": item.get("mission_id"),
                "frame_id": item.get("frame_id"),
                "captured_at": item.get("captured_at"),
                "zone": item.get("zone"),
                "latitude": item.get("latitude"),
                "longitude": item.get("longitude"),
                "altitude_m": item.get("altitude_m"),
                "note": item.get("note"),
            }
        )

    return validated_images


def ingest_vlm_frames(
    manifest_path: str | Path = DEFAULT_MANIFEST,
    analyzer: GeminiVisionAnalyzer | None = None,
    db_path: str | Path = DEFAULT_DB_PATH,
    limit: int | None = None,
    force: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Ingest images described in manifest, analyze via Gemini, and store in SQLite.

    Idempotency:
        Uses (image_hash, model_name, prompt_version) as the cache key.
        If a successful analysis exists, API inference is skipped unless force=True.
    """
    start_wall_time = time.perf_counter()
    manifest_images = load_and_validate_manifest(manifest_path)
    initialize_database(db_path)

    vlm_analyzer = analyzer or GeminiVisionAnalyzer()
    model_name = vlm_analyzer.model_name
    prompt_version = PROMPT_VERSION

    images_to_process = manifest_images[:limit] if limit is not None else manifest_images

    images_discovered = len(manifest_images)
    images_processed = 0
    images_skipped_cache = 0
    images_failed = 0
    total_detections = 0
    total_inference_ms = 0.0
    results: list[dict[str, Any]] = []

    for item in images_to_process:
        img_path = item["absolute_path"]
        img_hash = compute_image_hash(img_path)

        # Check existing cache in SQLite
        cached = get_vlm_analysis_by_hash(img_hash, model_name, prompt_version, db_path)

        if cached is not None and cached.get("status") == "success" and not force:
            images_skipped_cache += 1
            results.append(
                {
                    "image_id": item["image_id"],
                    "image_name": item["image_name"],
                    "status": "skipped_cache",
                    "analysis_id": cached["analysis_id"],
                    "caption": cached["caption"],
                    # detections_count intentionally omitted for cache hits;
                    # CLI fetches the actual stored count from the database.
                    "inference_ms": cached.get("latency_ms") or 0.0,
                }
            )
            continue

        if dry_run:
            images_processed += 1
            results.append(
                {
                    "image_id": item["image_id"],
                    "image_name": item["image_name"],
                    "status": "dry_run_ready",
                    "analysis_id": f"DRYRUN-{img_hash[:12]}",
                    "caption": "[DRY RUN] Would call Gemini Vision API",
                    "detections_count": 0,
                    "inference_ms": 0.0,
                }
            )
            continue

        # Real inference with bounded single retry for transient failures
        attempt = 0
        analysis_result = None
        last_error: Exception | None = None

        while attempt < 2 and analysis_result is None:
            attempt += 1
            try:
                analysis_result = vlm_analyzer.analyze_image(
                    image_path=img_path,
                    frame_id=item.get("frame_id"),
                    force_refresh=force,
                )
            except Exception as err:
                last_error = err
                logger.warning(
                    "Gemini Vision attempt %d failed for %s: %s",
                    attempt,
                    item["image_name"],
                    err,
                )
                time.sleep(0.5)

        if analysis_result is not None:
            # Successful analysis
            inference_ms = analysis_result.latency_ms or 0.0
            total_inference_ms += inference_ms
            detection_dicts = [d.model_dump() for d in analysis_result.detections]
            total_detections += len(detection_dicts)

            analysis_payload = {
                "image_name": item["image_name"],
                "image_path": item["relative_path"],
                "image_hash": img_hash,
                "caption": analysis_result.caption,
                "model_name": model_name,
                "prompt_version": prompt_version,
                "latency_ms": inference_ms,
                "mission_id": item.get("mission_id"),
                "frame_id": item.get("frame_id"),
                "captured_at": item.get("captured_at"),
                "zone": item.get("zone"),
                "latitude": item.get("latitude"),
                "longitude": item.get("longitude"),
                "altitude_m": item.get("altitude_m"),
                "status": "success",
                "error_message": None,
            }

            analysis_id = insert_vlm_analysis(
                analysis=analysis_payload,
                detections=detection_dicts,
                db_path=db_path,
                replace=force,
            )
            images_processed += 1
            results.append(
                {
                    "image_id": item["image_id"],
                    "image_name": item["image_name"],
                    "status": "success",
                    "analysis_id": analysis_id,
                    "caption": analysis_result.caption,
                    "detections_count": len(detection_dicts),
                    "inference_ms": inference_ms,
                }
            )
        else:
            # Failed analysis: record failure in DB so problem is visible
            images_failed += 1
            error_msg = str(last_error) if last_error else "Unknown error"
            failed_payload = {
                "image_name": item["image_name"],
                "image_path": item["relative_path"],
                "image_hash": img_hash,
                "caption": "",
                "model_name": model_name,
                "prompt_version": prompt_version,
                "latency_ms": None,
                "mission_id": item.get("mission_id"),
                "frame_id": item.get("frame_id"),
                "captured_at": item.get("captured_at"),
                "zone": item.get("zone"),
                "latitude": item.get("latitude"),
                "longitude": item.get("longitude"),
                "altitude_m": item.get("altitude_m"),
                "status": "failed",
                "error_message": error_msg,
            }
            analysis_id = insert_vlm_analysis(
                analysis=failed_payload,
                detections=None,
                db_path=db_path,
                replace=force,
            )
            results.append(
                {
                    "image_id": item["image_id"],
                    "image_name": item["image_name"],
                    "status": "failed",
                    "analysis_id": analysis_id,
                    "error": error_msg,
                    "detections_count": 0,
                    "inference_ms": 0.0,
                }
            )

    elapsed_wall_ms = (time.perf_counter() - start_wall_time) * 1000.0

    return {
        "images_discovered": images_discovered,
        "images_processed": images_processed,
        "images_skipped_cache": images_skipped_cache,
        "images_failed": images_failed,
        "total_detections": total_detections,
        "total_elapsed_ms": round(elapsed_wall_ms, 2),
        "total_inference_ms": round(total_inference_ms, 2),
        "dry_run": dry_run,
        "results": results,
    }

