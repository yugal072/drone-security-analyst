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
LOITERING_MIN_SECONDS = 60.0
MAX_OBSERVATION_GAP_SECONDS = 45.0
VEHICLE_OBJECT_TYPE = "vehicle"
ENTRY_ACTIVITY = "entering"


def detect_loitering(mission_id: str, db_path: str | Path) -> list[dict[str, Any]]:
    """Store one loitering alert for each qualifying standing episode reaching at least 60s.

    Qualifying observations must be object_type=person, activity=standing, and zone=main_gate.
    An episode breaks when:
      1. Activity changes (e.g. from standing to walking),
      2. Zone changes, or
      3. Time gap between consecutive qualifying observations exceeds 45 seconds.

    An alert is generated only when the observed duration (last timestamp minus first)
    in a continuous episode is at least 60 seconds.

    Physical note: Discrete simulated or drone video frames (e.g. captured every 30s)
    prove the person was observed standing at those sample times. They cannot prove
    uninterrupted real-world stillness during the unobserved gaps between frames.
    """
    by_track: dict[str, list[dict[str, Any]]] = {}
    for row in list_observations(mission_id, db_path):
        by_track.setdefault(row["track_id"], []).append(row)

    alerts: list[dict[str, Any]] = []

    for track_id, track_rows in by_track.items():
        ordered = sorted(
            track_rows,
            key=lambda r: (_parse_timestamp(r["timestamp"]), r["frame_id"]),
        )
        current_episode: list[dict[str, Any]] = []

        for row in ordered:
            is_qualifying = (
                row["object_type"] == LOITERING_OBJECT_TYPE
                and row["activity"] == LOITERING_ACTIVITY
                and row["zone"] == LOITERING_ZONE
            )

            if is_qualifying:
                if not current_episode:
                    current_episode.append(row)
                else:
                    prev_row = current_episode[-1]
                    gap = (
                        _parse_timestamp(row["timestamp"])
                        - _parse_timestamp(prev_row["timestamp"])
                    ).total_seconds()
                    if gap <= MAX_OBSERVATION_GAP_SECONDS and row["zone"] == current_episode[0]["zone"]:
                        current_episode.append(row)
                    else:
                        _maybe_record_alert(current_episode, alerts, mission_id, track_id, db_path)
                        current_episode = [row]
            else:
                if current_episode:
                    _maybe_record_alert(current_episode, alerts, mission_id, track_id, db_path)
                    current_episode = []

        if current_episode:
            _maybe_record_alert(current_episode, alerts, mission_id, track_id, db_path)

    return alerts


def _maybe_record_alert(
    episode: list[dict[str, Any]],
    alerts: list[dict[str, Any]],
    mission_id: str,
    track_id: str,
    db_path: str | Path,
) -> None:
    if len(episode) < 2:
        return
    start_dt = _parse_timestamp(episode[0]["timestamp"])
    end_dt = _parse_timestamp(episode[-1]["timestamp"])
    duration_seconds = (end_dt - start_dt).total_seconds()
    if duration_seconds < LOITERING_MIN_SECONDS:
        return

    zone = episode[0]["zone"]
    alert = {
        "mission_id": mission_id,
        "event_type": LOITERING_EVENT,
        "severity": "medium",
        "track_id": track_id,
        "zone": zone,
        "start_time": episode[0]["timestamp"],
        "end_time": episode[-1]["timestamp"],
        "triggered_at": episode[-1]["timestamp"],
        "resolved_at": episode[-1]["timestamp"],
        "duration_seconds": duration_seconds,
        "evidence_frame_ids": [row["frame_id"] for row in episode],
        "status": "open",
    }
    insert_alert(alert, db_path)
    alerts.append(alert)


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
