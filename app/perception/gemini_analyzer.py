"""Reusable visual perception analyzer powered by Google's Gemini Vision API."""

from __future__ import annotations

import logging
import os
import time
from pathlib import Path

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

from app.perception.prompts import PROMPT_VERSION, get_perception_prompt
from app.perception.schemas import (
    Detection,
    FrameAnalysis,
    RawFrameAnalysis,
)

logger = logging.getLogger(__name__)

SUPPORTED_MIME_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}

DEFAULT_MODEL = "gemini-3.5-flash-lite"


class GeminiVisionAnalyzer:
    """Analyzer for processing drone video frames using Gemini Vision.

    Key design principles:
    - Lazy initialization: does not connect to the API on module import.
    - Caching: avoids duplicate billable calls for the same image path.
    - Structured output: uses Gemini's response_schema enforced by Pydantic.
    - Scoped identity: detections receive image-scoped IDs (det_1, det_2);
      cross-frame tracking belongs to downstream pipeline components.
    """

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
    ) -> None:
        self._api_key = api_key or os.environ.get("GEMINI_API_KEY", "").strip()
        self._model = (
            model
            or os.environ.get("GEMINI_MODEL", "").strip()
            or DEFAULT_MODEL
        )
        self._client = None
        self._cache: dict[str, FrameAnalysis] = {}

    @property
    def model_name(self) -> str:
        """Configured Gemini model identifier."""
        return self._model

    def _get_client(self):
        """Lazily initialize the official Google GenAI client."""
        if self._client is None:
            if not self._api_key or self._api_key == "your_gemini_api_key_here":
                raise ValueError(
                    "GEMINI_API_KEY is not configured.\n"
                    "Please set GEMINI_API_KEY in your .env file or pass api_key to the analyzer."
                )
            try:
                from google import genai

                self._client = genai.Client(api_key=self._api_key)
            except ImportError as err:
                raise ImportError(
                    "google-genai SDK is not installed. Please install with: pip install google-genai"
                ) from err
        return self._client

    def analyze_image(
        self,
        image_path: str | Path,
        frame_id: str | None = None,
        force_refresh: bool = False,
    ) -> FrameAnalysis:
        """Analyze a single drone frame image and return structured observations.

        Parameters:
            image_path: Path to the local image file (.png, .jpg, .jpeg, .webp).
            frame_id: Optional identifier for the frame (e.g. 'FRAME-001').
            force_refresh: When True, bypasses cache and makes a fresh API call.

        Returns:
            FrameAnalysis: Strongly-typed visual summary and detections.
        """
        path = Path(image_path).resolve()

        # 1. Image file validation
        if not path.is_file():
            raise FileNotFoundError(f"Frame image not found: {path}")

        ext = path.suffix.lower()
        if ext not in SUPPORTED_MIME_TYPES:
            raise ValueError(
                f"Unsupported image format '{ext}'. Supported formats: {', '.join(SUPPORTED_MIME_TYPES.keys())}"
            )
        mime_type = SUPPORTED_MIME_TYPES[ext]

        # 2. Check cache
        cache_key = str(path)
        if not force_refresh and cache_key in self._cache:
            cached = self._cache[cache_key].model_copy(deep=True)
            if frame_id is not None:
                cached.frame_id = frame_id
            logger.debug("Returned cached perception analysis for %s", path.name)
            return cached

        # 3. Read image bytes
        image_bytes = path.read_bytes()

        # 4. Prepare API request
        client = self._get_client()
        system_instruction, user_prompt = get_perception_prompt()

        try:
            from google.genai import errors, types

            image_part = types.Part.from_bytes(data=image_bytes, mime_type=mime_type)
            config = types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=RawFrameAnalysis,
                system_instruction=system_instruction,
            )

            # 5. Measure latency and execute API call
            start_time = time.perf_counter()
            response = client.models.generate_content(
                model=self._model,
                contents=[image_part, user_prompt],
                config=config,
            )
            elapsed_ms = (time.perf_counter() - start_time) * 1000.0

            if not response.text:
                raise RuntimeError("Gemini Vision returned an empty response.")

            # 6. Parse and validate structured output
            raw_analysis = RawFrameAnalysis.model_validate_json(response.text)

        except Exception as err:
            logger.error("Gemini Vision analysis failed for %s: %s", path.name, err)
            raise

        # 7. Assign image-scoped detection IDs
        detections: list[Detection] = []
        for index, det in enumerate(raw_analysis.detections, start=1):
            detection_copy = det.model_copy()
            detection_copy.detection_id = f"det_{index}"
            detections.append(detection_copy)

        # 8. Construct final FrameAnalysis object
        analysis = FrameAnalysis(
            frame_id=frame_id,
            caption=raw_analysis.caption.strip(),
            detections=detections,
            model_name=self._model,
            prompt_version=PROMPT_VERSION,
            latency_ms=round(elapsed_ms, 2),
        )

        # 9. Cache and return
        self._cache[cache_key] = analysis
        logger.info(
            "Analyzed %s with %s in %.1fms (%d detections)",
            path.name,
            self._model,
            elapsed_ms,
            len(detections),
        )
        return analysis

    def clear_cache(self) -> None:
        """Clear the in-memory cache of previously analyzed frames."""
        self._cache.clear()

