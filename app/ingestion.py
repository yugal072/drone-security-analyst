"""Load a simulated scenario and store it through the repository.

Validation runs on the whole file before any row is written. A bad frame or
observation raises an error. The description string is stored with the frame
and is not used to fill in track, activity, or object type.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from app.database import initialize_database
from app.repository import insert_frame, insert_mission, insert_observation

FRAME_FIELDS = (
    "frame_id",
    "mission_id",
    "drone_id",
    "timestamp",
    "latitude",
    "longitude",
    "altitude_m",
    "zone",
    "description",
    "observations",
)
MISSION_FIELDS = ("mission_id", "drone_id", "mission_date", "timezone", "source")
NUMBER_FIELDS = ("latitude", "longitude", "altitude_m")


def load_scenario(path: str | Path) -> dict[str, Any]:
    """Read one scenario JSON file."""
    scenario_path = Path(path)
    if not scenario_path.is_file():
        raise FileNotFoundError(f"scenario file not found: {scenario_path}")
    try:
        data = json.loads(scenario_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"scenario file is not valid JSON: {scenario_path}") from exc
    if not isinstance(data, dict):
        raise ValueError("scenario file must contain a JSON object")
    return data


def validate_scenario(data: dict[str, Any]) -> dict[str, Any]:
    """Check the scenario and return it unchanged when it is valid."""
    if not isinstance(data, dict):
        raise ValueError("scenario must be a JSON object")
    for field_name in MISSION_FIELDS:
        _required_text(data.get(field_name), field_name)
    if "note" in data and data["note"] is not None and not isinstance(data["note"], str):
        raise ValueError("note must be a string or null")
    frames = data.get("frames")
    if not isinstance(frames, list) or not frames:
        raise ValueError("frames must be a non-empty list")

    seen_frame_ids: set[str] = set()
    previous_timestamp: datetime | None = None
    for index, frame in enumerate(frames, start=1):
        label = f"frame {index}"
        if not isinstance(frame, dict):
            raise ValueError(f"{label} must be an object")
        frame_id = _required_text(frame.get("frame_id"), f"{label} frame_id")
        label = f"frame {frame_id}"
        if frame_id in seen_frame_ids:
            raise ValueError(f"{label} repeats frame_id {frame_id}")
        seen_frame_ids.add(frame_id)
        for field_name in FRAME_FIELDS:
            if field_name not in frame:
                raise ValueError(f"{label} is missing {field_name}")
        if frame["mission_id"] != data["mission_id"]:
            raise ValueError(f"{label} mission_id does not match the scenario mission_id")
        if frame["drone_id"] != data["drone_id"]:
            raise ValueError(f"{label} drone_id does not match the scenario drone_id")
        _required_text(frame.get("mission_id"), f"{label} mission_id")
        _required_text(frame.get("drone_id"), f"{label} drone_id")
        _required_text(frame.get("zone"), f"{label} zone")
        _required_text(frame.get("description"), f"{label} description")
        timestamp = _aware_timestamp(frame.get("timestamp"), f"{label} timestamp")
        if previous_timestamp is not None and timestamp <= previous_timestamp:
            raise ValueError(f"{label} timestamp is not later than the previous frame")
        previous_timestamp = timestamp
        for field_name in NUMBER_FIELDS:
            _required_number(frame.get(field_name), f"{label} {field_name}")
        if frame.get("image_path") is not None and not isinstance(frame.get("image_path"), str):
            raise ValueError(f"{label} image_path must be a string or null")
        _validate_observations(frame_id, frame.get("observations"))
    return data


def ingest_mission(data: dict[str, Any], db_path: str | Path) -> dict[str, Any]:
    """Validate a scenario, then store the mission, every frame, and every observation."""
    scenario = validate_scenario(data)
    initialize_database(db_path)
    insert_mission(
        {
            "mission_id": scenario["mission_id"],
            "drone_id": scenario["drone_id"],
            "mission_date": scenario["mission_date"],
            "timezone": scenario["timezone"],
            "source": scenario["source"],
            "note": scenario.get("note"),
        },
        db_path,
    )
    observation_count = 0
    for frame in scenario["frames"]:
        insert_frame(frame, db_path)
        for observation in frame["observations"]:
            insert_observation(frame["frame_id"], observation, db_path)
            observation_count += 1
    return {
        "mission_id": scenario["mission_id"],
        "source": scenario["source"],
        "frames_ingested": len(scenario["frames"]),
        "observations_stored": observation_count,
    }


def _validate_observations(frame_id: str, observations: Any) -> None:
    if not isinstance(observations, list):
        raise ValueError(f"frame {frame_id} observations must be a list")
    seen_tracks: set[str] = set()
    for index, observation in enumerate(observations, start=1):
        label = f"frame {frame_id} observation {index}"
        if not isinstance(observation, dict):
            raise ValueError(f"{label} must be an object")
        _required_text(observation.get("object_type"), f"{label} object_type")
        track_id = _required_text(observation.get("track_id"), f"{label} track_id")
        if track_id in seen_tracks:
            raise ValueError(f"frame {frame_id} repeats track_id {track_id}")
        seen_tracks.add(track_id)
        _required_text(observation.get("activity"), f"{label} activity")
        color = observation.get("color")
        if color is not None and not isinstance(color, str):
            raise ValueError(f"{label} color must be a string or null")
        if isinstance(color, str) and not color.strip():
            raise ValueError(f"{label} color must be a string or null")
        _confidence(observation.get("confidence"), f"{label} confidence")


def _required_text(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a non-empty string")
    return value


def _required_number(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be a number")
    return float(value)


def _confidence(value: Any, label: str) -> float:
    number = _required_number(value, label)
    if number < 0 or number > 1:
        raise ValueError(f"{label} must be from 0 to 1")
    return number


def _aware_timestamp(value: Any, label: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be an ISO 8601 timestamp string")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{label} must be a valid ISO 8601 timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{label} must include a timezone offset")
    return parsed
