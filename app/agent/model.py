"""Model initialization and tool binding for the LangGraph Analyst Agent."""

from __future__ import annotations

import os
from typing import Any

from langchain_google_genai import ChatGoogleGenerativeAI

DEFAULT_AGENT_MODEL: str = "gemini-3.5-flash-lite"


def get_agent_model(
    model_name: str | None = None,
    api_key: str | None = None,
    temperature: float | None = None,
) -> ChatGoogleGenerativeAI:
    """Initialize and return a ChatGoogleGenerativeAI instance for the analyst agent.

    Guarantees:
    - Dedicated model resolution via GEMINI_AGENT_MODEL (defaults to 'gemini-3.5-flash-lite').
    - Strict isolation: will NOT silently fall back to the vision model (GEMINI_MODEL).
    - Validates API key presence without exposing credentials in exceptions.
    - Leaves temperature=None by default to prevent UserWarnings on models with fixed sampling.
    """
    resolved_key = (api_key or os.environ.get("GEMINI_API_KEY", "")).strip()
    if not resolved_key or resolved_key == "your_gemini_api_key_here":
        raise ValueError(
            "GEMINI_API_KEY is not configured.\n"
            "Please configure GEMINI_API_KEY in your .env file or pass api_key explicitly."
        )

    resolved_model = (
        model_name
        or os.environ.get("GEMINI_AGENT_MODEL", "").strip()
        or DEFAULT_AGENT_MODEL
    )

    kwargs: dict[str, Any] = {
        "model": resolved_model,
        "google_api_key": resolved_key,
    }
    if temperature is not None:
        kwargs["temperature"] = temperature

    return ChatGoogleGenerativeAI(**kwargs)
