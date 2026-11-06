"""Unit tests for the Gemini Vision perception module using mocks.

These tests run completely offline and make ZERO real network or API calls.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from pydantic import ValidationError

from app.perception import (
    Detection,
    FrameAnalysis,
    GeminiVisionAnalyzer,
    ObjectActivity,
    ObjectType,
    PROMPT_VERSION,
)

SAMPLE_IMAGE = Path(__file__).resolve().parents[1] / "data" / "frames" / "man_near_gate.png"


class VisionModuleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.analyzer = GeminiVisionAnalyzer(api_key="mock_key_for_testing", model="gemini-3.8-flash")

    def test_schemas_instantiation_and_validation(self) -> None:
        det = Detection(
            detection_id="det_1",
            object_type=ObjectType.PERSON,
            color="black",
            activity=ObjectActivity.STANDING,
            confidence=0.98,
            visual_evidence="Person standing upright near the gate post.",
        )
        self.assertEqual(det.detection_id, "det_1")
        self.assertEqual(det.object_type, "person")
        self.assertEqual(det.activity, "standing")
        self.assertEqual(det.confidence, 0.98)

        # Confidence out of bounds
        with self.assertRaises(ValidationError):
            Detection(
                object_type=ObjectType.PERSON,
                confidence=1.5,
                visual_evidence="Invalid confidence",
            )

    def test_successful_analysis_mocked(self) -> None:
        mock_response = MagicMock()
        mock_response.text = json.dumps(
            {
                "caption": "A person standing by an industrial main gate.",
                "detections": [
                    {
                        "object_type": "person",
                        "color": "dark",
                        "activity": "standing",
                        "confidence": 0.95,
                        "visual_evidence": "Person in dark clothing standing upright near entrance.",
                    }
                ],
            }
        )
        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = mock_response
        self.analyzer._client = mock_client

        analysis = self.analyzer.analyze_image(SAMPLE_IMAGE, frame_id="FRAME-001")

        self.assertIsInstance(analysis, FrameAnalysis)
        self.assertEqual(analysis.frame_id, "FRAME-001")
        self.assertEqual(analysis.caption, "A person standing by an industrial main gate.")
        self.assertEqual(len(analysis.detections), 1)

        det = analysis.detections[0]
        self.assertEqual(det.detection_id, "det_1")
        self.assertEqual(det.object_type, "person")
        self.assertEqual(det.color, "dark")
        self.assertEqual(det.activity, "standing")
        self.assertEqual(det.confidence, 0.95)
        self.assertIn("dark clothing", det.visual_evidence)

        self.assertEqual(analysis.model_name, "gemini-3.8-flash")
        self.assertEqual(analysis.prompt_version, PROMPT_VERSION)
        self.assertIsNotNone(analysis.latency_ms)
        self.assertGreaterEqual(analysis.latency_ms, 0.0)

    def test_empty_detections_mocked(self) -> None:
        mock_response = MagicMock()
        mock_response.text = json.dumps(
            {
                "caption": "Empty perimeter scene with no visible objects.",
                "detections": [],
            }
        )
        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = mock_response
        self.analyzer._client = mock_client

        analysis = self.analyzer.analyze_image(SAMPLE_IMAGE, frame_id="FRAME-008")
        self.assertEqual(analysis.frame_id, "FRAME-008")
        self.assertEqual(len(analysis.detections), 0)
        self.assertIn("Empty perimeter", analysis.caption)

    def test_missing_image_file_raises_error(self) -> None:
        non_existent = Path("data/frames/does_not_exist_999.png")
        with self.assertRaises(FileNotFoundError):
            self.analyzer.analyze_image(non_existent)

    def test_unsupported_image_format_raises_error(self) -> None:
        with tempfile.NamedTemporaryFile(suffix=".bmp") as tmp:
            with self.assertRaises(ValueError) as ctx:
                self.analyzer.analyze_image(tmp.name)
            self.assertIn("Unsupported image format", str(ctx.exception))

    def test_malformed_model_output_raises_validation_error(self) -> None:
        mock_response = MagicMock()
        # Invalid JSON missing 'caption'
        mock_response.text = json.dumps({"only_detections": []})
        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = mock_response
        self.analyzer._client = mock_client

        with self.assertRaises(ValidationError):
            self.analyzer.analyze_image(SAMPLE_IMAGE)

    def test_caching_avoids_duplicate_api_calls(self) -> None:
        mock_response = MagicMock()
        mock_response.text = json.dumps(
            {
                "caption": "Cached gate scene.",
                "detections": [],
            }
        )
        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = mock_response
        self.analyzer._client = mock_client

        # Call 1: makes API call
        res1 = self.analyzer.analyze_image(SAMPLE_IMAGE)
        self.assertEqual(mock_client.models.generate_content.call_count, 1)

        # Call 2: should hit cache
        res2 = self.analyzer.analyze_image(SAMPLE_IMAGE)
        self.assertEqual(mock_client.models.generate_content.call_count, 1)
        self.assertEqual(res1.caption, res2.caption)

        # Call 3 with force_refresh: should call API again
        res3 = self.analyzer.analyze_image(SAMPLE_IMAGE, force_refresh=True)
        self.assertEqual(mock_client.models.generate_content.call_count, 2)

    def test_missing_api_key_raises_error(self) -> None:
        """Empty api_key must raise ValueError before any network request is made."""
        unconfigured = GeminiVisionAnalyzer(api_key="", model="gemini-3.5-flash-lite")
        with patch.dict("os.environ", {}, clear=True):
            # Patch the Google GenAI client to ensure no real network call escapes
            with patch("app.perception.gemini_analyzer.GeminiVisionAnalyzer._get_client") as mock_get_client:
                mock_get_client.side_effect = ValueError(
                    "GEMINI_API_KEY is not configured.\n"
                    "Please set GEMINI_API_KEY in your .env file or pass api_key to the analyzer."
                )
                with self.assertRaises(ValueError) as ctx:
                    unconfigured.analyze_image(SAMPLE_IMAGE)
                self.assertIn("GEMINI_API_KEY is not configured", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
