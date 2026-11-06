"""Pydantic data models for structured visual perception."""

from __future__ import annotations

from enum import Enum
from pydantic import BaseModel, ConfigDict, Field


class ObjectType(str, Enum):
    """Supported visual object categories."""

    PERSON = "person"
    VEHICLE = "vehicle"
    ANIMAL = "animal"
    OTHER = "other"
    UNKNOWN = "unknown"


class ObjectActivity(str, Enum):
    """Observable object activity in a single frame.

    Single still frames cannot prove ongoing temporal patterns;
    activity should be set to UNKNOWN if not directly verifiable.
    """

    STANDING = "standing"
    WALKING = "walking"
    ENTERING = "entering"
    EXITING = "exiting"
    INSIDE = "inside"
    PARKED = "parked"
    UNKNOWN = "unknown"


class Detection(BaseModel):
    """An individual object detected within a single frame."""

    model_config = ConfigDict(use_enum_values=True)

    detection_id: str | None = Field(
        default=None,
        description="Image-scoped identifier (e.g. det_1). Not a persistent cross-frame track ID.",
    )
    object_type: ObjectType = Field(
        description="Category of the detected object.",
    )
    color: str | None = Field(
        default=None,
        description="Prominent visible color (e.g. blue, red, white, dark). Null if unclear.",
    )
    activity: ObjectActivity = Field(
        default=ObjectActivity.UNKNOWN,
        description=(
            "Observable activity visible in this frame. Use unknown when motion or "
            "temporal context cannot be established from a single still frame."
        ),
    )
    confidence: float = Field(
        default=1.0,
        ge=0.0,
        le=1.0,
        description="Model confidence score between 0.0 and 1.0 reflecting detection clarity.",
    )
    visual_evidence: str = Field(
        description="Concise description of visible features justifying this detection.",
    )


class RawFrameAnalysis(BaseModel):
    """Structured response contract expected from Gemini Vision."""

    caption: str = Field(
        description="Concise, factual summary of the visible scene without temporal speculation.",
    )
    detections: list[Detection] = Field(
        default_factory=list,
        description="List of clearly visible objects detected in this frame.",
    )


class FrameAnalysis(BaseModel):
    """Complete perception result for a frame, including execution metadata."""

    model_config = ConfigDict(use_enum_values=True)

    caption: str = Field(
        description="Concise, factual summary of the visible scene.",
    )
    detections: list[Detection] = Field(
        default_factory=list,
        description="List of detected objects in this frame.",
    )
    frame_id: str | None = Field(
        default=None,
        description="Frame identifier provided by the caller or pipeline.",
    )
    model_name: str | None = Field(
        default=None,
        description="Gemini model identifier used for analysis.",
    )
    prompt_version: str | None = Field(
        default=None,
        description="Version of perception prompt used.",
    )
    latency_ms: float | None = Field(
        default=None,
        description="Perception processing latency in milliseconds.",
    )

