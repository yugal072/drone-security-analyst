"""Deterministic checks over stored observations.

These rules read object_type, track_id, activity, zone, and timestamp.
They do not read the frame description, and they do not ask a model
whether an alert should exist.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from app.repository import get_alerts, get_object_history, insert_alert, list_observations

LOITERING_EVENT = "loitering"
LOITERING_OBJECT_TYPE = "person"
LOITERING_ACTIVITY = "standing"
LOITERING_ZONE = "main_gate"
LOITERING_MIN_SECONDS = 60
VEHICLE_OBJECT_TYPE = "vehicle"
ENTRY_ACTIVITY = "entering"


def detect_loitering(mission_id: str, db_path: str | Path) -> list[dict[str, Any]]:
    """Store one loitering alert for each person standing at the main gate for at least 60 seconds.

    Qualifying rows are activity=standing, object_type=person, and zone=main_gate.
    Walking, other zones, and other object types are ignored. The duration is the
    time from the first qualifying observation to the last for that track.
    """
    grouped: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for row in list_observations(mission_id, db_path):
        if not _is_qualifying_stand(row):
            continue
        key = (row["track_id"], row["object_type"], row["zone"])
        grouped.setdefault(key, []).append(row)

    alerts: list[dict[str, Any]] = []
    for (track_id, _object_type, zone), rows in grouped.items():
        ordered = sorted(rows, key=lambda row: (_parse_timestamp(row["timestamp"]), row["frame_id"]))
        start = _parse_timestamp(ordered[0]["timestamp"])
        end = _parse_timestamp(ordered[-1]["timestamp"])
        duration_seconds = (end - start).total_seconds()
        if duration_seconds < LOITERING_MIN_SECONDS:
            continue
        alert = {
            "mission_id": mission_id,
            "event_type": LOITERING_EVENT,
            "severity": "medium",
            "zone": zone,
            "start_time": ordered[0]["timestamp"],
            "end_time": ordered[-1]["timestamp"],
            "triggered_at": ordered[-1]["timestamp"],
            "duration_seconds": duration_seconds,
            "evidence_frame_ids": [row["frame_id"] for row in ordered],
            "status": "open",
            "track_id": track_id,
        }
        insert_alert(alert, db_path)
        alerts.append(alert)
    return alerts


def count_vehicle_entries(
    track_id: str,
    db_path: str | Path,
    mission_id: str | None = None,
) -> dict[str, Any]:
    """Count stored observations where this track has activity=entering.

    Frames that only show the vehicle inside or exiting are not entries.
    """
    history = get_object_history(track_id, db_path)
    entries = [
        row
        for row in history
        if row["object_type"] == VEHICLE_OBJECT_TYPE
        and row["activity"] == ENTRY_ACTIVITY
        and (mission_id is None or row["mission_id"] == mission_id)
    ]
    return {
        "track_id": track_id,
        "entry_count": len(entries),
        "frame_ids": [row["frame_id"] for row in entries],
        "timestamps": [row["timestamp"] for row in entries],
    }


def stored_alert_count(mission_id: str, db_path: str | Path) -> int:
    """Return how many alerts are stored for the mission."""
    return len(get_alerts(mission_id, db_path))


def _is_qualifying_stand(row: dict[str, Any]) -> bool:
    return (
        row["object_type"] == LOITERING_OBJECT_TYPE
        and row["activity"] == LOITERING_ACTIVITY
        and row["zone"] == LOITERING_ZONE
    )


def _parse_timestamp(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"stored timestamp is missing a timezone offset: {value}")
    return parsed
