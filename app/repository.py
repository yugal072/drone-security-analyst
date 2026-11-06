"""Store and read missions, frames, observations, and alerts.

Rows are saved as they are supplied. This module does not read description
text to decide track identity, activity, or vehicle type. The same functions
accept simulated ground truth today and a vision model's structured
observations later.

Call initialize_database() before inserting rows.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.database import DEFAULT_DB_PATH, connection_scope

logger = logging.getLogger(__name__)


def insert_mission(mission: dict[str, Any], db_path: str | Path | None = None) -> str:
    """Insert mission metadata. The same mission_id inserted again is a no-op."""
    payload = {
        "mission_id": _required_text(mission, "mission_id"),
        "drone_id": _required_text(mission, "drone_id"),
        "mission_date": _required_text(mission, "mission_date"),
        "timezone": _required_text(mission, "timezone"),
        "source": _required_text(mission, "source"),
        "note": _optional_text(mission.get("note")),
        "created_at": _created_at(mission.get("created_at")),
    }
    with connection_scope(_path(db_path)) as connection:
        existing = connection.execute(
            """
            SELECT mission_id, drone_id, mission_date, timezone, source, note
            FROM missions
            WHERE mission_id = ?
            """,
            (payload["mission_id"],),
        ).fetchone()
        if existing is not None:
            _require_same(existing, payload, "mission", payload["mission_id"])
            return payload["mission_id"]
        connection.execute(
            """
            INSERT INTO missions (
                mission_id, drone_id, mission_date, timezone, source, note, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload["mission_id"],
                payload["drone_id"],
                payload["mission_date"],
                payload["timezone"],
                payload["source"],
                payload["note"],
                payload["created_at"],
            ),
        )
    return payload["mission_id"]


def insert_frame(frame: dict[str, Any], db_path: str | Path | None = None) -> str:
    """Insert one frame, including a frame whose observations list is empty."""
    payload = {
        "frame_id": _required_text(frame, "frame_id"),
        "mission_id": _required_text(frame, "mission_id"),
        "drone_id": _required_text(frame, "drone_id"),
        "timestamp": _aware_timestamp(frame.get("timestamp"), "timestamp"),
        "latitude": _required_number(frame, "latitude"),
        "longitude": _required_number(frame, "longitude"),
        "altitude_m": _required_number(frame, "altitude_m"),
        "zone": _required_text(frame, "zone"),
        "description": _required_text(frame, "description"),
        "image_path": _optional_text(frame.get("image_path")),
        "created_at": _created_at(frame.get("created_at")),
    }
    with connection_scope(_path(db_path)) as connection:
        existing = connection.execute(
            """
            SELECT frame_id, mission_id, drone_id, timestamp, latitude, longitude,
                   altitude_m, zone, description, image_path
            FROM frames
            WHERE frame_id = ?
            """,
            (payload["frame_id"],),
        ).fetchone()
        if existing is not None:
            _require_same(existing, payload, "frame", payload["frame_id"])
            return payload["frame_id"]
        try:
            connection.execute(
                """
                INSERT INTO frames (
                    frame_id, mission_id, drone_id, timestamp, latitude, longitude,
                    altitude_m, zone, description, image_path, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    payload["frame_id"],
                    payload["mission_id"],
                    payload["drone_id"],
                    payload["timestamp"],
                    payload["latitude"],
                    payload["longitude"],
                    payload["altitude_m"],
                    payload["zone"],
                    payload["description"],
                    payload["image_path"],
                    payload["created_at"],
                ),
            )
        except sqlite3.IntegrityError as exc:
            raise ValueError(
                f"could not store frame {payload['frame_id']}: {exc}"
            ) from exc
    return payload["frame_id"]


def insert_observation(
    frame_id: str,
    observation: dict[str, Any],
    db_path: str | Path | None = None,
) -> str:
    """Insert one observation for a frame.

    observation_id is the supplied value, or frame_id plus track_id when the
    caller does not provide one. Repeating the same frame and track is a no-op.
    """
    stored_frame_id = _required_text({"frame_id": frame_id}, "frame_id")
    track_id = _required_text(observation, "track_id")
    payload = {
        "observation_id": _optional_text(observation.get("observation_id"))
        or f"{stored_frame_id}:{track_id}",
        "frame_id": stored_frame_id,
        "object_type": _required_text(observation, "object_type"),
        "track_id": track_id,
        "color": _optional_text(observation.get("color")),
        "activity": _required_text(observation, "activity"),
        "confidence": _confidence(observation.get("confidence")),
    }
    with connection_scope(_path(db_path)) as connection:
        existing = connection.execute(
            """
            SELECT observation_id, frame_id, object_type, track_id, color, activity, confidence
            FROM observations
            WHERE frame_id = ? AND track_id = ?
            """,
            (payload["frame_id"], payload["track_id"]),
        ).fetchone()
        if existing is not None:
            _require_same(existing, payload, "observation", payload["observation_id"])
            return str(existing["observation_id"])
        try:
            connection.execute(
                """
                INSERT INTO observations (
                    observation_id, frame_id, object_type, track_id, color, activity, confidence
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    payload["observation_id"],
                    payload["frame_id"],
                    payload["object_type"],
                    payload["track_id"],
                    payload["color"],
                    payload["activity"],
                    payload["confidence"],
                ),
            )
        except sqlite3.IntegrityError as exc:
            raise ValueError(
                f"could not store observation {payload['observation_id']}: {exc}"
            ) from exc
    return payload["observation_id"]


def insert_alert(alert: dict[str, Any], db_path: str | Path | None = None) -> str:
    """Insert one alert. The same mission, event, track_id, zone, and start time is a no-op."""
    mission_id = _required_text(alert, "mission_id")
    event_type = _required_text(alert, "event_type")
    track_id = _optional_text(alert.get("track_id"))
    zone = _required_text(alert, "zone")
    start_time = _aware_timestamp(alert.get("start_time"), "start_time")
    end_time_raw = alert.get("end_time") or alert.get("resolved_at")
    end_time = _optional_timestamp(end_time_raw, "end_time") if end_time_raw else None
    triggered_at_raw = alert.get("triggered_at") or end_time_raw or start_time
    triggered_at = _optional_timestamp(triggered_at_raw, "triggered_at")
    resolved_at = end_time

    id_parts = [mission_id, event_type]
    if track_id:
        id_parts.append(track_id)
    id_parts.extend([zone, start_time])
    alert_id = _optional_text(alert.get("alert_id")) or "|".join(id_parts)

    payload = {
        "alert_id": alert_id,
        "mission_id": mission_id,
        "event_type": event_type,
        "severity": _required_text(alert, "severity"),
        "track_id": track_id,
        "zone": zone,
        "start_time": start_time,
        "end_time": end_time,
        "triggered_at": triggered_at,
        "resolved_at": resolved_at,
        "duration_seconds": _optional_number(alert.get("duration_seconds"), "duration_seconds"),
        "evidence_frame_ids": _evidence_json(alert.get("evidence_frame_ids")),
        "status": _required_text(alert, "status"),
        "created_at": _created_at(alert.get("created_at")),
    }
    with connection_scope(_path(db_path)) as connection:
        existing = connection.execute(
            """
            SELECT alert_id, mission_id, event_type, severity, track_id, zone, start_time,
                   end_time, triggered_at, resolved_at, duration_seconds, evidence_frame_ids, status
            FROM alerts
            WHERE alert_id = ?
               OR (mission_id = ? AND event_type = ? AND track_id IS ? AND zone = ? AND start_time = ?)
            """,
            (alert_id, mission_id, event_type, track_id, zone, start_time),
        ).fetchone()
        if existing is not None:
            comparable = dict(payload)
            comparable["alert_id"] = existing["alert_id"]
            comparable["evidence_frame_ids"] = json.loads(payload["evidence_frame_ids"])
            stored = dict(existing)
            stored["evidence_frame_ids"] = json.loads(existing["evidence_frame_ids"])
            _require_same(stored, comparable, "alert", str(existing["alert_id"]))
            return str(existing["alert_id"])
        try:
            connection.execute(
                """
                INSERT INTO alerts (
                    alert_id, mission_id, event_type, severity, track_id, zone, start_time,
                    end_time, triggered_at, resolved_at, duration_seconds, evidence_frame_ids,
                    status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    payload["alert_id"],
                    payload["mission_id"],
                    payload["event_type"],
                    payload["severity"],
                    payload["track_id"],
                    payload["zone"],
                    payload["start_time"],
                    payload["end_time"],
                    payload["triggered_at"],
                    payload["resolved_at"],
                    payload["duration_seconds"],
                    payload["evidence_frame_ids"],
                    payload["status"],
                    payload["created_at"],
                ),
            )
        except sqlite3.IntegrityError as exc:
            raise ValueError(f"could not store alert {alert_id}: {exc}") from exc
    return alert_id


def search_frames(
    mission_id: str | None = None,
    start_time: str | None = None,
    end_time: str | None = None,
    zone: str | None = None,
    object_type: str | None = None,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Return frames matching the supplied filters, oldest timestamp first.

    object_type keeps a frame when one of its stored observations has that
    type. Empty frames stay in the result when object_type is omitted.
    """
    clauses: list[str] = []
    params: list[Any] = []
    if mission_id is not None:
        clauses.append("f.mission_id = ?")
        params.append(mission_id)
    if start_time is not None:
        clauses.append("f.timestamp >= ?")
        params.append(_aware_timestamp(start_time, "start_time"))
    if end_time is not None:
        clauses.append("f.timestamp <= ?")
        params.append(_aware_timestamp(end_time, "end_time"))
    if zone is not None:
        clauses.append("f.zone = ?")
        params.append(zone)

    if object_type is None:
        sql = "SELECT f.* FROM frames AS f"
    else:
        sql = """
            SELECT DISTINCT f.*
            FROM frames AS f
            INNER JOIN observations AS o ON o.frame_id = f.frame_id
        """
        clauses.append("o.object_type = ?")
        params.append(object_type)

    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY f.timestamp, f.frame_id"
    with connection_scope(_path(db_path)) as connection:
        rows = connection.execute(sql, params).fetchall()
    return [_row_dict(row) for row in rows]


def list_observations(
    mission_id: str | None = None,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Return stored observations joined to their frames, oldest frame first."""
    clauses: list[str] = []
    params: list[Any] = []
    if mission_id is not None:
        clauses.append("f.mission_id = ?")
        params.append(mission_id)
    sql = """
        SELECT
            o.observation_id,
            o.object_type,
            o.track_id,
            o.color,
            o.activity,
            o.confidence,
            f.frame_id,
            f.mission_id,
            f.drone_id,
            f.timestamp,
            f.latitude,
            f.longitude,
            f.altitude_m,
            f.zone,
            f.description,
            f.image_path
        FROM observations AS o
        INNER JOIN frames AS f ON f.frame_id = o.frame_id
    """
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY f.timestamp, f.frame_id, o.track_id"
    with connection_scope(_path(db_path)) as connection:
        rows = connection.execute(sql, params).fetchall()
    return [_row_dict(row) for row in rows]


def get_object_history(track_id: str, db_path: str | Path | None = None) -> list[dict[str, Any]]:
    """Return every stored observation for this track_id, oldest frame first."""
    stored_track_id = _required_text({"track_id": track_id}, "track_id")
    with connection_scope(_path(db_path)) as connection:
        rows = connection.execute(
            """
            SELECT
                o.observation_id,
                o.object_type,
                o.track_id,
                o.color,
                o.activity,
                o.confidence,
                f.frame_id,
                f.mission_id,
                f.drone_id,
                f.timestamp,
                f.latitude,
                f.longitude,
                f.altitude_m,
                f.zone,
                f.description,
                f.image_path
            FROM observations AS o
            INNER JOIN frames AS f ON f.frame_id = o.frame_id
            WHERE o.track_id = ?
            ORDER BY f.timestamp, f.frame_id
            """,
            (stored_track_id,),
        ).fetchall()
    return [_row_dict(row) for row in rows]


def get_alerts(
    mission_id: str | None = None,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Return stored alerts. evidence_frame_ids is decoded from JSON text."""
    clauses: list[str] = []
    params: list[Any] = []
    if mission_id is not None:
        clauses.append("mission_id = ?")
        params.append(mission_id)
    sql = "SELECT * FROM alerts"
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY start_time, alert_id"
    with connection_scope(_path(db_path)) as connection:
        rows = connection.execute(sql, params).fetchall()
    alerts = [_row_dict(row) for row in rows]
    for alert in alerts:
        alert["evidence_frame_ids"] = json.loads(alert["evidence_frame_ids"])
    return alerts


def get_database_summary(db_path: str | Path | None = None) -> dict[str, Any]:
    """Return row counts, including frames that have no observations."""
    path = _path(db_path)
    with connection_scope(path) as connection:
        foreign_keys = connection.execute("PRAGMA foreign_keys").fetchone()[0]
        counts = {
            table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in ("missions", "frames", "observations", "alerts")
        }
        empty_frames = connection.execute(
            """
            SELECT COUNT(*)
            FROM frames AS f
            WHERE NOT EXISTS (
                SELECT 1 FROM observations AS o WHERE o.frame_id = f.frame_id
            )
            """
        ).fetchone()[0]
    return {
        "db_path": str(path),
        "foreign_keys": bool(foreign_keys),
        "missions": counts["missions"],
        "frames": counts["frames"],
        "observations": counts["observations"],
        "alerts": counts["alerts"],
        "empty_frames": empty_frames,
    }


def insert_vlm_analysis(
    analysis: dict[str, Any],
    detections: list[dict[str, Any]] | None = None,
    db_path: str | Path | None = None,
    replace: bool = False,
) -> str:
    """Store a VLM frame analysis and its detections atomically.

    If replace=True and an analysis with the same (image_hash, model_name, prompt_version)
    exists, the previous analysis and its detections are replaced atomically.
    """
    image_name = _required_text(analysis, "image_name")
    image_path = _required_text(analysis, "image_path")
    image_hash = _required_text(analysis, "image_hash")
    status = _required_text(analysis, "status")
    caption = analysis.get("caption") or ""
    if status == "success" and not caption.strip():
        raise ValueError("caption must be a non-empty string for successful analyses")
    model_name = _required_text(analysis, "model_name")
    prompt_version = _required_text(analysis, "prompt_version")
    analysis_id = (
        _optional_text(analysis.get("analysis_id"))
        or f"VLM-{image_hash[:12]}-{model_name}-{prompt_version}"
    )

    payload = {
        "analysis_id": analysis_id,
        "image_name": image_name,
        "image_path": image_path,
        "image_hash": image_hash,
        "caption": caption,
        "model_name": model_name,
        "prompt_version": prompt_version,
        "latency_ms": _optional_number(analysis.get("latency_ms"), "latency_ms"),
        "mission_id": _optional_text(analysis.get("mission_id")),
        "frame_id": _optional_text(analysis.get("frame_id")),
        "captured_at": _optional_timestamp(analysis.get("captured_at"), "captured_at"),
        "zone": _optional_text(analysis.get("zone")),
        "latitude": _optional_number(analysis.get("latitude"), "latitude"),
        "longitude": _optional_number(analysis.get("longitude"), "longitude"),
        "altitude_m": _optional_number(analysis.get("altitude_m"), "altitude_m"),
        "processed_at": _created_at(analysis.get("processed_at")),
        "status": status,
        "error_message": _optional_text(analysis.get("error_message")),
    }

    with connection_scope(_path(db_path)) as connection:
        existing = connection.execute(
            """
            SELECT analysis_id, status FROM vlm_frame_analyses
            WHERE image_hash = ? AND model_name = ? AND prompt_version = ?
            """,
            (image_hash, model_name, prompt_version),
        ).fetchone()

        if existing is not None:
            if replace or existing["status"] != "success":
                connection.execute(
                    "DELETE FROM vlm_detections WHERE analysis_id = ?",
                    (existing["analysis_id"],),
                )
                connection.execute(
                    "DELETE FROM vlm_frame_analyses WHERE analysis_id = ?",
                    (existing["analysis_id"],),
                )
            else:
                return str(existing["analysis_id"])

        connection.execute(
            """
            INSERT INTO vlm_frame_analyses (
                analysis_id, image_name, image_path, image_hash, caption,
                model_name, prompt_version, latency_ms, mission_id, frame_id,
                captured_at, zone, latitude, longitude, altitude_m,
                processed_at, status, error_message
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload["analysis_id"],
                payload["image_name"],
                payload["image_path"],
                payload["image_hash"],
                payload["caption"],
                payload["model_name"],
                payload["prompt_version"],
                payload["latency_ms"],
                payload["mission_id"],
                payload["frame_id"],
                payload["captured_at"],
                payload["zone"],
                payload["latitude"],
                payload["longitude"],
                payload["altitude_m"],
                payload["processed_at"],
                payload["status"],
                payload["error_message"],
            ),
        )

        if detections and status == "success":
            for index, det in enumerate(detections, start=1):
                # Always use a globally-unique DB row ID: analysis_id + frame-scoped index.
                # The detection_id field on the Detection schema is a frame-scoped label
                # (det_1, det_2, ...) intentionally not unique across analyses. Storing it
                # directly as the PRIMARY KEY would cause UNIQUE constraint violations on
                # --force reprocessing or when two analyses share the same scoped IDs.
                det_id = f"{analysis_id}:det_{index}"
                connection.execute(
                    """
                    INSERT INTO vlm_detections (
                        detection_id, analysis_id, object_type, color, activity,
                        confidence, visual_evidence, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        det_id,
                        analysis_id,
                        _required_text(det, "object_type"),
                        _optional_text(det.get("color")),
                        _required_text(det, "activity"),
                        _confidence(det.get("confidence", 1.0)),
                        _required_text(det, "visual_evidence"),
                        _created_at(det.get("created_at")),
                    ),
                )

    return analysis_id


def get_vlm_analysis_by_hash(
    image_hash: str,
    model_name: str,
    prompt_version: str,
    db_path: str | Path | None = None,
) -> dict[str, Any] | None:
    """Retrieve a stored VLM analysis by its unique cache key."""
    with connection_scope(_path(db_path)) as connection:
        row = connection.execute(
            """
            SELECT * FROM vlm_frame_analyses
            WHERE image_hash = ? AND model_name = ? AND prompt_version = ?
            """,
            (image_hash, model_name, prompt_version),
        ).fetchone()
    if row is None:
        return None
    return _row_dict(row)


def get_vlm_detections(
    analysis_id: str,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Return all detections associated with an analysis, sorted by detection_id."""
    with connection_scope(_path(db_path)) as connection:
        rows = connection.execute(
            """
            SELECT * FROM vlm_detections
            WHERE analysis_id = ?
            ORDER BY detection_id
            """,
            (analysis_id,),
        ).fetchall()
    return [_row_dict(r) for r in rows]


def search_vlm_detections(
    object_type: str | None = None,
    color: str | None = None,
    activity: str | None = None,
    zone: str | None = None,
    mission_id: str | None = None,
    min_confidence: float | None = None,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Search VLM detections joined with frame analysis metadata."""
    clauses: list[str] = ["a.status = 'success'"]
    params: list[Any] = []

    if object_type is not None:
        clauses.append("d.object_type = ?")
        params.append(object_type)
    if color is not None:
        clauses.append("d.color = ?")
        params.append(color)
    if activity is not None:
        clauses.append("d.activity = ?")
        params.append(activity)
    if zone is not None:
        clauses.append("a.zone = ?")
        params.append(zone)
    if mission_id is not None:
        clauses.append("a.mission_id = ?")
        params.append(mission_id)
    if min_confidence is not None:
        clauses.append("d.confidence >= ?")
        params.append(float(min_confidence))

    sql = """
        SELECT
            d.detection_id,
            d.analysis_id,
            d.object_type,
            d.color,
            d.activity,
            d.confidence,
            d.visual_evidence,
            a.image_name,
            a.image_path,
            a.caption,
            a.model_name,
            a.prompt_version,
            a.frame_id,
            a.zone,
            a.mission_id,
            a.captured_at,
            a.processed_at
        FROM vlm_detections AS d
        INNER JOIN vlm_frame_analyses AS a ON d.analysis_id = a.analysis_id
    """
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY a.processed_at, d.detection_id"

    with connection_scope(_path(db_path)) as connection:
        rows = connection.execute(sql, params).fetchall()
    return [_row_dict(r) for r in rows]


def get_vlm_summary(db_path: str | Path | None = None) -> dict[str, Any]:
    """Return summary statistics for VLM analyses and detections."""
    path = _path(db_path)
    with connection_scope(path) as connection:
        total_analyses = connection.execute("SELECT COUNT(*) FROM vlm_frame_analyses").fetchone()[0]
        successful_analyses = connection.execute(
            "SELECT COUNT(*) FROM vlm_frame_analyses WHERE status = 'success'"
        ).fetchone()[0]
        failed_analyses = connection.execute(
            "SELECT COUNT(*) FROM vlm_frame_analyses WHERE status != 'success'"
        ).fetchone()[0]
        total_detections = connection.execute("SELECT COUNT(*) FROM vlm_detections").fetchone()[0]
        unique_images = connection.execute(
            "SELECT COUNT(DISTINCT image_hash) FROM vlm_frame_analyses"
        ).fetchone()[0]

    return {
        "total_analyses": total_analyses,
        "successful_analyses": successful_analyses,
        "failed_analyses": failed_analyses,
        "total_detections": total_detections,
        "unique_images": unique_images,
    }


def _path(db_path: str | Path | None) -> Path:
    if db_path is None:
        return DEFAULT_DB_PATH
    return Path(db_path)


def _row_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {key: row[key] for key in row.keys()}


def _require_same(existing: sqlite3.Row | dict[str, Any], payload: dict[str, Any], kind: str, label: str) -> None:
    for key, value in payload.items():
        if key == "created_at" or key not in existing.keys():
            continue
        stored = existing[key]
        if stored != value:
            raise ValueError(
                f"{kind} {label} is already stored with a different {key}"
            )
    logger.debug("Skipped existing %s %s", kind, label)


def _required_text(record: dict[str, Any], field_name: str) -> str:
    value = record.get(field_name)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string")
    return value


def _optional_text(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("optional text fields must be strings or null")
    stripped = value.strip()
    return stripped or None


def _required_number(record: dict[str, Any], field_name: str) -> float:
    value = record.get(field_name)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field_name} must be a number")
    return float(value)


def _optional_number(value: Any, field_name: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field_name} must be a number or null")
    return float(value)


def _confidence(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("confidence must be a number from 0 to 1")
    number = float(value)
    if number < 0 or number > 1:
        raise ValueError("confidence must be a number from 0 to 1")
    return number


def _aware_timestamp(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be an ISO 8601 timestamp string")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{field_name} must be a valid ISO 8601 timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field_name} must include a timezone offset")
    return value


def _optional_timestamp(value: Any, field_name: str) -> str | None:
    if value is None:
        return None
    return _aware_timestamp(value, field_name)


def _created_at(value: Any) -> str:
    if value is None:
        return datetime.now(timezone.utc).isoformat()
    return _aware_timestamp(value, "created_at")


def _evidence_json(value: Any) -> str:
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError as exc:
            raise ValueError("evidence_frame_ids must be a JSON list of frame ids") from exc
    else:
        parsed = value
    if not isinstance(parsed, list) or not all(isinstance(item, str) and item.strip() for item in parsed):
        raise ValueError("evidence_frame_ids must be a list of frame id strings")
    return json.dumps(parsed)
