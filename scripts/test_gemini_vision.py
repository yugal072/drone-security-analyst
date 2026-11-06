"""Single-image smoke test for Gemini Vision API.

This script tests visual analysis on a single drone frame using Google's
official Gen AI SDK (google-genai). It loads API credentials from the
project's root .env file and does NOT write to the SQLite database.
"""

from __future__ import annotations

import argparse
import mimetypes
import os
import sys
from pathlib import Path

# Add project root to sys.path
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Load environment variables from .env
try:
    from dotenv import load_dotenv

    load_dotenv(dotenv_path=PROJECT_ROOT / ".env")
except ImportError:
    pass

try:
    from google import genai
    from google.genai import errors, types
except ImportError:
    print(
        "ERROR: 'google-genai' SDK is not installed.\n"
        "Please install it using: pip install google-genai",
        file=sys.stderr,
    )
    sys.exit(1)

SUPPORTED_MIME_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".heic": "image/heic",
    ".heif": "image/heif",
}

DEFAULT_MODEL = "gemini-3.5-flash-lite"
DEFAULT_IMAGE = PROJECT_ROOT / "data" / "frames" / "man_near_gate.png"


def analyze_single_frame(
    image_path: Path,
    model_name: str | None = None,
    prompt: str | None = None,
) -> tuple[str, str]:
    """Send one image to Gemini Vision and return (model_name, description)."""
    # 1. Validate API Key
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key or api_key == "your_gemini_api_key_here":
        raise ValueError(
            "GEMINI_API_KEY is missing or unconfigured in .env.\n"
            "Please add your API key to .env: GEMINI_API_KEY=AIzaSy..."
        )

    # 2. Validate Image Path
    if not image_path.is_file():
        raise FileNotFoundError(f"Image file not found: {image_path}")

    ext = image_path.suffix.lower()
    if ext not in SUPPORTED_MIME_TYPES:
        raise ValueError(
            f"Unsupported image format '{ext}'. Supported formats: {', '.join(SUPPORTED_MIME_TYPES.keys())}"
        )
    mime_type = SUPPORTED_MIME_TYPES[ext]

    # 3. Read image bytes
    try:
        image_bytes = image_path.read_bytes()
    except OSError as err:
        raise OSError(f"Could not read image file {image_path}: {err}") from err

    # 4. Resolve Model
    resolved_model = (
        model_name
        or os.environ.get("GEMINI_MODEL", "").strip()
        or DEFAULT_MODEL
    )

    resolved_prompt = prompt or (
        "Analyze this drone surveillance frame. "
        "Describe what you observe: identify any persons or vehicles, "
        "their appearance (clothing or color), activity (standing, walking, entering, etc.), "
        "and their location in the scene."
    )

    # 5. Initialize GenAI Client (never log or print api_key)
    client = genai.Client(api_key=api_key)

    # 6. Build Multimodal Content
    image_part = types.Part.from_bytes(data=image_bytes, mime_type=mime_type)

    # 7. Call API (single request)
    response = client.models.generate_content(
        model=resolved_model,
        contents=[image_part, resolved_prompt],
    )

    if not response.text:
        raise RuntimeError("Gemini returned an empty response.")

    return resolved_model, response.text.strip()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Single-image smoke test for Gemini Vision API."
    )
    parser.add_argument(
        "image",
        nargs="?",
        type=Path,
        default=DEFAULT_IMAGE,
        help=f"Path to the image to analyze. Default: {DEFAULT_IMAGE.name}",
    )
    parser.add_argument(
        "--model",
        type=str,
        default=None,
        help=f"Gemini model identifier (default: GEMINI_MODEL from .env or '{DEFAULT_MODEL}')",
    )
    parser.add_argument(
        "--prompt",
        type=str,
        default=None,
        help="Custom prompt to send alongside the image.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    image_path = args.image.resolve()

    print("=" * 65)
    print("Gemini Vision Smoke Test")
    print("=" * 65)
    print(f"Target Image: {image_path.name}")
    print(f"Full Path:    {image_path}")

    try:
        model_used, description = analyze_single_frame(
            image_path=image_path,
            model_name=args.model,
            prompt=args.prompt,
        )
    except FileNotFoundError as err:
        print(f"\n[IMAGE ERROR]: {err}", file=sys.stderr)
        return 1
    except ValueError as err:
        print(f"\n[CONFIGURATION ERROR]: {err}", file=sys.stderr)
        return 1
    except errors.APIError as err:
        code = getattr(err, "code", None)
        message = getattr(err, "message", str(err))
        if code in (401, 403):
            print(
                f"\n[AUTHENTICATION ERROR ({code})]: Invalid or unauthorized API key.\n"
                "Please verify the GEMINI_API_KEY in your .env file.",
                file=sys.stderr,
            )
        elif code == 404:
            print(
                f"\n[MODEL ERROR (404)]: Model not found or unsupported: {message}\n"
                "Check GEMINI_MODEL in .env or pass --model.",
                file=sys.stderr,
            )
        elif code == 429:
            print(
                f"\n[QUOTA/RATE LIMIT ERROR (429)]: Request limit exceeded: {message}\n"
                "Please wait before making another request or check your project quota.",
                file=sys.stderr,
            )
        else:
            print(f"\n[GEMINI API ERROR ({code})]: {message}", file=sys.stderr)
        return 1
    except Exception as err:
        print(f"\n[UNEXPECTED ERROR]: {type(err).__name__}: {err}", file=sys.stderr)
        return 1

    print(f"Model Used:   {model_used}")
    print("-" * 65)
    print("Visual Description:")
    print(description)
    print("=" * 65)
    print("SUCCESS: Smoke test completed. No database changes were made.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

