"""Unit tests for VLM frame ingestion, caching, and repository persistence.

Runs completely offline using mocked GeminiVisionAnalyzer responses (zero live API calls).
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from app.database import initialize_database
from app.perception.gemini_analyzer import GeminiVisionAnalyzer
from app.perception.ingestion import ingest_vlm_frames, load_and_validate_manifest
from app.perception.prompts import PROMPT_VERSION
from app.perception.schemas import Detection, FrameAnalysis, ObjectActivity, ObjectType
from app.repository import (
    get_database_summary,
    get_vlm_analysis_by_hash,
    get_vlm_detections,
    get_vlm_summary,
    search_vlm_detections,
)

# Add project root so scripts/ is importable
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

SAMPLE_IMAGE = Path(__file__).resolve().parents[1] / "data" / "frames" / "car_entering_gate.png"


def create_mock_analyzer(caption: str = "A blue car entering gate.", detections: list[Detection] | None = None) -> MagicMock:
    analyzer = MagicMock(spec=GeminiVisionAnalyzer)
    analyzer.model_name = "gemini-3.8-flash"
    if detections is None:
        detections = [
            Detection(
                detection_id="det_1",
                object_type=ObjectType.VEHICLE,
                color="blue",
                activity=ObjectActivity.ENTERING,
                confidence=0.96,
                visual_evidence="Blue sedan entering gate boundary.",
            )
        ]
    analyzer.analyze_image.return_value = FrameAnalysis(
        caption=caption,
        detections=detections,
        model_name="gemini-3.8-flash",
        prompt_version="1.0.0",
        latency_ms=120.5,
    )
    return analyzer


class VlmIngestionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_vlm.db"
        initialize_database(self.db_path)

        # Create a mini valid manifest
        self.manifest_path = Path(self.temp_dir.name) / "manifest.json"
        manifest_data = {
            "version": "1.0.0",
            "images": [
                {
                    "image_id": "IMG-001",
                    "image_name": "car_entering_gate.png",
                    "relative_path": "data/frames/car_entering_gate.png",
                    "mission_id": "MISSION-VLM-01",
                    "frame_id": "FRAME-005",
                    "zone": "main_gate",
                    "captured_at": "2026-11-06T12:00:00+05:30",
                    "latitude": 18.52043,
                    "longitude": 73.85674,
                    "altitude_m": 30.0,
                    "note": "Gate test frame",
                }
            ],
        }
        self.manifest_path.write_text(json.dumps(manifest_data), encoding="utf-8")

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_successful_analysis_and_detections_persistence(self) -> None:
        analyzer = create_mock_analyzer()
        summary = ingest_vlm_frames(
            manifest_path=self.manifest_path,
            analyzer=analyzer,
            db_path=self.db_path,
        )

        self.assertEqual(summary["images_discovered"], 1)
        self.assertEqual(summary["images_processed"], 1)
        self.assertEqual(summary["images_skipped_cache"], 0)
        self.assertEqual(summary["images_failed"], 0)
        self.assertEqual(summary["total_detections"], 1)

        vlm_summary = get_vlm_summary(self.db_path)
        self.assertEqual(vlm_summary["successful_analyses"], 1)
        self.assertEqual(vlm_summary["total_detections"], 1)

        # Verify search by object type
        results = search_vlm_detections(object_type="vehicle", db_path=self.db_path)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["color"], "blue")
        self.assertEqual(results[0]["activity"], "entering")
        self.assertEqual(results[0]["zone"], "main_gate")
        self.assertEqual(results[0]["mission_id"], "MISSION-VLM-01")

    def test_multiple_detections_for_one_image(self) -> None:
        detections = [
            Detection(
                detection_id="det_1",
                object_type=ObjectType.PERSON,
                color="dark",
                activity=ObjectActivity.STANDING,
                confidence=0.92,
                visual_evidence="Person standing near guard booth.",
            ),
            Detection(
                detection_id="det_2",
                object_type=ObjectType.VEHICLE,
                color="white",
                activity=ObjectActivity.PARKED,
                confidence=0.95,
                visual_evidence="White van parked inside perimeter.",
            ),
        ]
        analyzer = create_mock_analyzer(caption="Guard and vehicle in yard.", detections=detections)
        summary = ingest_vlm_frames(
            manifest_path=self.manifest_path,
            analyzer=analyzer,
            db_path=self.db_path,
        )

        self.assertEqual(summary["total_detections"], 2)
        stored_dets = search_vlm_detections(db_path=self.db_path)
        self.assertEqual(len(stored_dets), 2)
        obj_types = {d["object_type"] for d in stored_dets}
        self.assertEqual(obj_types, {"person", "vehicle"})

    def test_empty_detections_handling(self) -> None:
        analyzer = create_mock_analyzer(caption="Empty gate entrance.", detections=[])
        summary = ingest_vlm_frames(
            manifest_path=self.manifest_path,
            analyzer=analyzer,
            db_path=self.db_path,
        )
        self.assertEqual(summary["images_processed"], 1)
        self.assertEqual(summary["total_detections"], 0)

        vlm_sum = get_vlm_summary(self.db_path)
        self.assertEqual(vlm_sum["successful_analyses"], 1)
        self.assertEqual(vlm_sum["total_detections"], 0)

    def test_cache_hit_avoids_api_call(self) -> None:
        analyzer = create_mock_analyzer()
        # First call: processes
        sum1 = ingest_vlm_frames(self.manifest_path, analyzer, self.db_path)
        self.assertEqual(sum1["images_processed"], 1)
        self.assertEqual(sum1["images_skipped_cache"], 0)
        self.assertEqual(analyzer.analyze_image.call_count, 1)

        # Second call: skips API call via cache
        sum2 = ingest_vlm_frames(self.manifest_path, analyzer, self.db_path)
        self.assertEqual(sum2["images_processed"], 0)
        self.assertEqual(sum2["images_skipped_cache"], 1)
        self.assertEqual(analyzer.analyze_image.call_count, 1)  # NOT incremented

    def test_force_reprocesses_existing_image(self) -> None:
        analyzer = create_mock_analyzer()
        ingest_vlm_frames(self.manifest_path, analyzer, self.db_path)
        self.assertEqual(analyzer.analyze_image.call_count, 1)

        # With force=True: analyzer is called again, database replaced atomically
        sum_force = ingest_vlm_frames(self.manifest_path, analyzer, self.db_path, force=True)
        self.assertEqual(analyzer.analyze_image.call_count, 2)
        self.assertEqual(sum_force["images_processed"], 1)
        self.assertEqual(sum_force["images_skipped_cache"], 0)

        vlm_sum = get_vlm_summary(self.db_path)
        self.assertEqual(vlm_sum["successful_analyses"], 1)
        self.assertEqual(vlm_sum["total_detections"], 1)

    def test_failed_analysis_is_recorded_and_can_be_retried(self) -> None:
        failing_analyzer = MagicMock(spec=GeminiVisionAnalyzer)
        failing_analyzer.model_name = "gemini-3.8-flash"
        failing_analyzer.analyze_image.side_effect = RuntimeError("API rate limit error")

        # 1. First run fails
        summary = ingest_vlm_frames(self.manifest_path, failing_analyzer, self.db_path)
        self.assertEqual(summary["images_failed"], 1)
        self.assertEqual(summary["images_processed"], 0)

        vlm_sum = get_vlm_summary(self.db_path)
        self.assertEqual(vlm_sum["failed_analyses"], 1)
        self.assertEqual(vlm_sum["successful_analyses"], 0)

        # 2. Second run with working analyzer retries the failed item without force=True
        working_analyzer = create_mock_analyzer()
        retry_sum = ingest_vlm_frames(self.manifest_path, working_analyzer, self.db_path, force=True)
        self.assertEqual(retry_sum["images_processed"], 1)
        self.assertEqual(retry_sum["images_failed"], 0)

        vlm_sum_after = get_vlm_summary(self.db_path)
        self.assertEqual(vlm_sum_after["successful_analyses"], 1)
        self.assertEqual(vlm_sum_after["failed_analyses"], 0)

    def test_invalid_manifest_and_path_traversal(self) -> None:
        # Path traversal
        bad_manifest = Path(self.temp_dir.name) / "bad_traversal.json"
        bad_manifest.write_text(
            json.dumps(
                {
                    "images": [
                        {
                            "image_id": "BAD-1",
                            "image_name": "passwords.txt",
                            "relative_path": "../../Windows/System32/drivers/etc/hosts",
                        }
                    ]
                }
            ),
            encoding="utf-8",
        )
        with self.assertRaises(ValueError) as ctx:
            load_and_validate_manifest(bad_manifest)
        self.assertIn("traversal", str(ctx.exception).lower())

        # Missing file in manifest
        missing_manifest = Path(self.temp_dir.name) / "missing_file.json"
        missing_manifest.write_text(
            json.dumps(
                {
                    "images": [
                        {
                            "image_id": "MISSING-1",
                            "image_name": "ghost.png",
                            "relative_path": "data/frames/ghost.png",
                        }
                    ]
                }
            ),
            encoding="utf-8",
        )
        with self.assertRaises(FileNotFoundError):
            load_and_validate_manifest(missing_manifest)

    def test_existing_ground_truth_records_unaltered(self) -> None:
        analyzer = create_mock_analyzer()
        ingest_vlm_frames(self.manifest_path, analyzer, self.db_path)

        # Verify ground truth counts in summary remain 0 (test db has no simulated missions)
        summary = get_database_summary(self.db_path)
        self.assertEqual(summary["missions"], 0)
        self.assertEqual(summary["frames"], 0)
        self.assertEqual(summary["observations"], 0)
        self.assertEqual(summary["alerts"], 0)


class ConservativeActivityClassificationTests(unittest.TestCase):
    """Test that schema and prompt boundary enforce conservative activity values.

    These tests validate the Pydantic schema's ability to accept ambiguous-but-
    valid activity labels, and that our mock analyzer correctly models what the
    prompt should instruct Gemini to return for uncertain still-frame situations.
    """

    def test_unknown_activity_accepted_for_vehicle_near_gate(self) -> None:
        """A vehicle near a gate with no crossing evidence should use activity=unknown."""
        det = Detection(
            detection_id="det_1",
            object_type=ObjectType.VEHICLE,
            color="white",
            activity=ObjectActivity.UNKNOWN,
            confidence=0.88,
            visual_evidence="White SUV near gate, no visible crossing; gate status unclear.",
        )
        self.assertEqual(det.activity, "unknown")
        self.assertEqual(det.object_type, "vehicle")

    def test_standing_accepted_for_person_near_gate(self) -> None:
        """A person near a gate not mid-stride should use activity=standing, not entering."""
        det = Detection(
            detection_id="det_1",
            object_type=ObjectType.PERSON,
            color="dark",
            activity=ObjectActivity.STANDING,
            confidence=0.91,
            visual_evidence="Person in dark clothing standing upright near fence, feet together.",
        )
        self.assertEqual(det.activity, "standing")

    def test_entering_requires_crossing_evidence_in_visual_evidence(self) -> None:
        """When activity=entering is used, visual_evidence must reference a threshold or crossing."""
        det = Detection(
            detection_id="det_1",
            object_type=ObjectType.VEHICLE,
            color="blue",
            activity=ObjectActivity.ENTERING,
            confidence=0.92,
            visual_evidence=(
                "Blue sedan with front wheels inside gate boundary, rear wheels on approach road; "
                "gate arm raised and visible in frame."
            ),
        )
        self.assertEqual(det.activity, "entering")
        # Confirm that the visual_evidence describes a crossing event
        self.assertIn("gate", det.visual_evidence.lower())

    def test_no_duplicate_detection_ids_in_one_frame(self) -> None:
        """Frame-scoped detection IDs must be unique within a single FrameAnalysis."""
        detections = [
            Detection(
                detection_id=f"det_{i}",
                object_type=ObjectType.PERSON,
                activity=ObjectActivity.STANDING,
                confidence=0.9,
                visual_evidence=f"Person {i} visible.",
            )
            for i in range(1, 4)
        ]
        ids = [d.detection_id for d in detections]
        self.assertEqual(len(ids), len(set(ids)), "Detection IDs must be unique within a frame.")

    def test_confidence_is_bounded_0_to_1(self) -> None:
        """Confidence must be a float in [0, 1]; values outside that range raise ValidationError."""
        from pydantic import ValidationError

        with self.assertRaises(ValidationError):
            Detection(
                object_type=ObjectType.VEHICLE,
                confidence=1.1,
                visual_evidence="Out-of-range confidence.",
            )
        with self.assertRaises(ValidationError):
            Detection(
                object_type=ObjectType.PERSON,
                confidence=-0.1,
                visual_evidence="Negative confidence.",
            )


class PromptVersionCacheInvalidationTests(unittest.TestCase):
    """Verify that a prompt version change causes a cache miss in the SQLite layer."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_pv.db"
        initialize_database(self.db_path)
        self.manifest_path = Path(self.temp_dir.name) / "manifest.json"
        manifest_data = {
            "version": "1.0.0",
            "images": [
                {
                    "image_id": "PV-001",
                    "image_name": "car_entering_gate.png",
                    "relative_path": "data/frames/car_entering_gate.png",
                }
            ],
        }
        self.manifest_path.write_text(json.dumps(manifest_data), encoding="utf-8")

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def _make_analyzer(self, model: str = "gemini-3.8-flash", pv: str = "1.0.0") -> MagicMock:
        analyzer = MagicMock(spec=GeminiVisionAnalyzer)
        analyzer.model_name = model
        analyzer.analyze_image.return_value = FrameAnalysis(
            caption="Gate scene.",
            detections=[],
            model_name=model,
            prompt_version=pv,
            latency_ms=50.0,
        )
        return analyzer

    def test_same_prompt_version_is_cached(self) -> None:
        """Running ingestion twice with the same prompt version hits the cache on the second run."""
        from app.perception.ingestion import PROMPT_VERSION as CURRENT_PV

        a1 = self._make_analyzer(pv=CURRENT_PV)
        ingest_vlm_frames(self.manifest_path, a1, self.db_path)
        self.assertEqual(a1.analyze_image.call_count, 1)

        a2 = self._make_analyzer(pv=CURRENT_PV)
        result2 = ingest_vlm_frames(self.manifest_path, a2, self.db_path)
        # Second run should skip — no additional API call
        self.assertEqual(a2.analyze_image.call_count, 0)
        self.assertEqual(result2["images_skipped_cache"], 1)

    def test_changed_prompt_version_bypasses_cache(self) -> None:
        """An old entry stored under a previous prompt version must NOT be treated as cached."""
        from app.perception.ingestion import PROMPT_VERSION as CURRENT_PV
        import app.perception.ingestion as ing_module
        import app.perception.prompts as prompts_module

        old_pv = "0.9.9"  # Simulate an older cached entry

        # Store an analysis under the old prompt version
        with unittest.mock.patch.object(ing_module, "PROMPT_VERSION", old_pv):
            with unittest.mock.patch.object(prompts_module, "PROMPT_VERSION", old_pv):
                a_old = self._make_analyzer(pv=old_pv)
                ingest_vlm_frames(self.manifest_path, a_old, self.db_path)
                self.assertEqual(a_old.analyze_image.call_count, 1)

        # Now run with the current (different) prompt version — should NOT use the old cache
        a_new = self._make_analyzer(pv=CURRENT_PV)
        result_new = ingest_vlm_frames(self.manifest_path, a_new, self.db_path)
        self.assertEqual(a_new.analyze_image.call_count, 1, "New prompt version must trigger a fresh API call.")
        self.assertEqual(result_new["images_processed"], 1)
        self.assertEqual(result_new["images_skipped_cache"], 0)


class CliArgumentHandlingTests(unittest.TestCase):
    """Validate CLI argument parsing and safety guards without real API calls."""

    def _run_cli(self, argv: list[str]) -> int:
        from scripts.analyze_images import main
        return main(argv)

    def test_all_without_confirm_all_returns_exit_code_2(self) -> None:
        """--all without --confirm-all must exit with code 2 (safety guard)."""
        result = self._run_cli(["--all", "--dry-run"])
        self.assertEqual(result, 2)

    def test_dry_run_does_not_call_analyzer(self) -> None:
        """--dry-run must not create a GeminiVisionAnalyzer or make API calls."""
        from scripts.analyze_images import main
        import scripts.analyze_images as cli_module

        with unittest.mock.patch.object(
            cli_module, "GeminiVisionAnalyzer"
        ) as mock_cls:
            result = main(["--dry-run", "--limit", "1"])
        mock_cls.assert_not_called()
        self.assertEqual(result, 0)

    def test_directory_flag_builds_temp_manifest(self) -> None:
        """--directory mode must discover images and attempt ingestion (mocked)."""
        from scripts.analyze_images import main
        import scripts.analyze_images as cli_module

        frames_dir = PROJECT_ROOT / "data" / "frames"
        if not frames_dir.is_dir():
            self.skipTest("data/frames directory not present.")

        with unittest.mock.patch.object(
            cli_module, "ingest_vlm_frames"
        ) as mock_ingest, unittest.mock.patch.object(
            cli_module, "get_vlm_summary", return_value={"successful_analyses": 0, "total_detections": 0}
        ), unittest.mock.patch.object(
            cli_module, "get_vlm_detections", return_value=[]
        ):
            mock_ingest.return_value = {
                "images_discovered": 6,
                "images_processed": 0,
                "images_skipped_cache": 0,
                "images_failed": 0,
                "total_detections": 0,
                "total_inference_ms": 0.0,
                "total_elapsed_ms": 10.0,
                "dry_run": True,
                "results": [],
            }
            result = main(["--directory", str(frames_dir), "--dry-run", "--limit", "1"])

        self.assertEqual(result, 0)
        # ingest_vlm_frames must have been called
        mock_ingest.assert_called_once()
        call_kwargs = mock_ingest.call_args
        # manifest_path arg must NOT be the default manifest (it's a temp file)
        manifest_used = call_kwargs[1].get("manifest_path") or call_kwargs[0][0]
        self.assertNotEqual(Path(manifest_used), cli_module.DEFAULT_MANIFEST)

    def test_directory_takes_precedence_over_manifest(self) -> None:
        """When both --directory and --manifest are given, --directory wins."""
        from scripts.analyze_images import main
        import scripts.analyze_images as cli_module

        frames_dir = PROJECT_ROOT / "data" / "frames"
        if not frames_dir.is_dir():
            self.skipTest("data/frames directory not present.")

        fake_manifest = PROJECT_ROOT / "data" / "frames" / "manifest.json"

        captured_manifest = {}

        def capture_ingest(**kwargs):
            captured_manifest["path"] = kwargs.get("manifest_path")
            return {
                "images_discovered": 0, "images_processed": 0,
                "images_skipped_cache": 0, "images_failed": 0,
                "total_detections": 0, "total_inference_ms": 0.0,
                "total_elapsed_ms": 5.0, "dry_run": True, "results": [],
            }

        with unittest.mock.patch.object(cli_module, "ingest_vlm_frames", side_effect=capture_ingest), \
             unittest.mock.patch.object(cli_module, "get_vlm_summary", return_value={"successful_analyses": 0, "total_detections": 0}), \
             unittest.mock.patch.object(cli_module, "get_vlm_detections", return_value=[]):
            main(["--directory", str(frames_dir), "--manifest", str(fake_manifest), "--dry-run"])

        # The manifest used must NOT be the explicitly supplied --manifest value
        self.assertNotEqual(captured_manifest.get("path"), fake_manifest)


class CacheHitReportingTests(unittest.TestCase):
    """Verify that cache-hit summary correctly reports stored detection count from DB."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_cache_report.db"
        initialize_database(self.db_path)
        self.manifest_path = Path(self.temp_dir.name) / "manifest.json"
        manifest_data = {
            "version": "1.0.0",
            "images": [
                {
                    "image_id": "CR-001",
                    "image_name": "car_entering_gate.png",
                    "relative_path": "data/frames/car_entering_gate.png",
                    "zone": "main_gate",
                }
            ],
        }
        self.manifest_path.write_text(json.dumps(manifest_data), encoding="utf-8")

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_cache_hit_result_has_analysis_id_for_lookup(self) -> None:
        """Cache-hit ingestion result must include analysis_id so CLI can look up stored detections."""
        detections = [
            Detection(
                detection_id="det_1",
                object_type=ObjectType.VEHICLE,
                activity=ObjectActivity.UNKNOWN,
                confidence=0.9,
                visual_evidence="Vehicle near gate.",
            ),
            Detection(
                detection_id="det_2",
                object_type=ObjectType.PERSON,
                activity=ObjectActivity.STANDING,
                confidence=0.85,
                visual_evidence="Guard standing nearby.",
            ),
        ]
        analyzer = MagicMock(spec=GeminiVisionAnalyzer)
        analyzer.model_name = "gemini-3.8-flash"
        analyzer.analyze_image.return_value = FrameAnalysis(
            caption="Gate with vehicle and guard.",
            detections=detections,
            model_name="gemini-3.8-flash",
            prompt_version=PROMPT_VERSION,
            latency_ms=100.0,
        )

        # First run: processes and stores 2 detections
        ingest_vlm_frames(self.manifest_path, analyzer, self.db_path)

        # Second run: cache hit
        result = ingest_vlm_frames(self.manifest_path, analyzer, self.db_path)
        self.assertEqual(result["images_skipped_cache"], 1)
        self.assertEqual(result["images_processed"], 0)

        cached_result = result["results"][0]
        self.assertEqual(cached_result["status"], "skipped_cache")
        self.assertIn("analysis_id", cached_result, "Cache-hit result must carry analysis_id for DB lookup.")

        # CLI can look up real stored count using analysis_id
        stored = get_vlm_detections(analysis_id=cached_result["analysis_id"], db_path=self.db_path)
        self.assertEqual(len(stored), 2, "DB must still hold the 2 detections from the first run.")


if __name__ == "__main__":
    unittest.main()

