"""SQLite schema and connections for the drone security prototype.

This module only creates the database file and tables. It does not read the
scenario file, detect alerts, or call a vision model.
"""

from __future__ import annotations

import logging
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

logger = logging.getLogger(__name__)

# Project root is the parent of the app package.
DEFAULT_DB_PATH = Path(__file__).resolve().parents[1] / "data" / "drone_security.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS missions (
    mission_id TEXT PRIMARY KEY,
    drone_id TEXT NOT NULL,
    mission_date TEXT NOT NULL,
    timezone TEXT NOT NULL,
    source TEXT NOT NULL,
    note TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS frames (
    frame_id TEXT PRIMARY KEY,
    mission_id TEXT NOT NULL REFERENCES missions(mission_id),
    drone_id TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    latitude REAL NOT NULL,
    longitude REAL NOT NULL,
    altitude_m REAL NOT NULL,
    zone TEXT NOT NULL,
    description TEXT NOT NULL,
    image_path TEXT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS observations (
    observation_id TEXT PRIMARY KEY,
    frame_id TEXT NOT NULL REFERENCES frames(frame_id),
    object_type TEXT NOT NULL,
    track_id TEXT NOT NULL,
    color TEXT NULL,
    activity TEXT NOT NULL,
    confidence REAL NOT NULL CHECK (confidence >= 0 AND confidence <= 1),
    UNIQUE (frame_id, track_id)
);

CREATE TABLE IF NOT EXISTS alerts (
    alert_id TEXT PRIMARY KEY,
    mission_id TEXT NOT NULL REFERENCES missions(mission_id),
    event_type TEXT NOT NULL,
    severity TEXT NOT NULL,
    track_id TEXT NULL,
    zone TEXT NOT NULL,
    start_time TEXT NOT NULL,
    end_time TEXT NULL,
    triggered_at TEXT NULL,
    resolved_at TEXT NULL,
    duration_seconds REAL,
    evidence_frame_ids TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (mission_id, event_type, track_id, zone, start_time)
);

CREATE INDEX IF NOT EXISTS idx_frames_mission_timestamp
    ON frames (mission_id, timestamp);
CREATE INDEX IF NOT EXISTS idx_frames_zone_timestamp
    ON frames (zone, timestamp);
CREATE INDEX IF NOT EXISTS idx_observations_object_track
    ON observations (object_type, track_id);
CREATE INDEX IF NOT EXISTS idx_observations_frame
    ON observations (frame_id);
CREATE INDEX IF NOT EXISTS idx_alerts_mission_event
    ON alerts (mission_id, event_type);
CREATE INDEX IF NOT EXISTS idx_alerts_track
    ON alerts (track_id);

CREATE TABLE IF NOT EXISTS vlm_frame_analyses (
    analysis_id TEXT PRIMARY KEY,
    image_name TEXT NOT NULL,
    image_path TEXT NOT NULL,
    image_hash TEXT NOT NULL,
    caption TEXT NOT NULL,
    model_name TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    latency_ms REAL,
    mission_id TEXT NULL,
    frame_id TEXT NULL,
    captured_at TEXT NULL,
    zone TEXT NULL,
    latitude REAL NULL,
    longitude REAL NULL,
    altitude_m REAL NULL,
    processed_at TEXT NOT NULL,
    status TEXT NOT NULL,
    error_message TEXT NULL,
    UNIQUE (image_hash, model_name, prompt_version)
);

CREATE TABLE IF NOT EXISTS vlm_detections (
    detection_id TEXT PRIMARY KEY,
    analysis_id TEXT NOT NULL REFERENCES vlm_frame_analyses(analysis_id),
    object_type TEXT NOT NULL,
    color TEXT NULL,
    activity TEXT NOT NULL,
    confidence REAL NOT NULL CHECK (confidence >= 0 AND confidence <= 1),
    visual_evidence TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_vlm_analyses_hash
    ON vlm_frame_analyses (image_hash, model_name);
CREATE INDEX IF NOT EXISTS idx_vlm_analyses_captured
    ON vlm_frame_analyses (captured_at);
CREATE INDEX IF NOT EXISTS idx_vlm_analyses_zone
    ON vlm_frame_analyses (zone);
CREATE INDEX IF NOT EXISTS idx_vlm_detections_object
    ON vlm_detections (object_type);
CREATE INDEX IF NOT EXISTS idx_vlm_detections_analysis
    ON vlm_detections (analysis_id);
"""


def connect(db_path: str | Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    """Open a connection with foreign keys enforced.

    SQLite turns foreign keys off unless every connection asks for them.
    """
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    enabled = connection.execute("PRAGMA foreign_keys").fetchone()[0]
    if enabled != 1:
        connection.close()
        raise sqlite3.DatabaseError("SQLite did not enable foreign key enforcement")
    return connection


@contextmanager
def connection_scope(db_path: str | Path = DEFAULT_DB_PATH) -> Iterator[sqlite3.Connection]:
    """Commit on success, roll back on error, and always close the connection."""
    connection = connect(db_path)
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def migrate_database_if_needed(connection: sqlite3.Connection) -> None:
    """Safely migrate the alerts schema if track_id or end_time is missing.

    SQLite's CREATE TABLE IF NOT EXISTS does not add missing columns to an
    existing table. This migration copies existing rows into a new table
    with track_id, end_time, and the updated unique constraint.
    """
    table_info = connection.execute("PRAGMA table_info(alerts)").fetchall()
    if not table_info:
        return  # alerts table does not exist yet; SCHEMA creation will handle it.

    column_names = {row[1] for row in table_info}
    if "track_id" not in column_names or "end_time" not in column_names:
        logger.info("Migrating alerts table to add track_id and end_time...")
        connection.execute("PRAGMA foreign_keys = OFF")
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS alerts_migrated (
                alert_id TEXT PRIMARY KEY,
                mission_id TEXT NOT NULL REFERENCES missions(mission_id),
                event_type TEXT NOT NULL,
                severity TEXT NOT NULL,
                track_id TEXT NULL,
                zone TEXT NOT NULL,
                start_time TEXT NOT NULL,
                end_time TEXT NULL,
                triggered_at TEXT NULL,
                resolved_at TEXT NULL,
                duration_seconds REAL,
                evidence_frame_ids TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE (mission_id, event_type, track_id, zone, start_time)
            )
            """
        )
        has_resolved = "resolved_at" in column_names
        has_triggered = "triggered_at" in column_names
        resolved_col = "resolved_at" if has_resolved else "NULL"
        triggered_col = "triggered_at" if has_triggered else "NULL"

        connection.execute(
            f"""
            INSERT OR IGNORE INTO alerts_migrated (
                alert_id, mission_id, event_type, severity, track_id, zone,
                start_time, end_time, triggered_at, resolved_at, duration_seconds,
                evidence_frame_ids, status, created_at
            )
            SELECT
                alert_id, mission_id, event_type, severity, NULL, zone,
                start_time, {resolved_col}, {triggered_col}, {resolved_col},
                duration_seconds, evidence_frame_ids, status, created_at
            FROM alerts
            """
        )
        connection.execute("DROP TABLE alerts")
        connection.execute("ALTER TABLE alerts_migrated RENAME TO alerts")
        connection.execute("PRAGMA foreign_keys = ON")


def initialize_database(db_path: str | Path = DEFAULT_DB_PATH) -> Path:
    """Create the database file, tables, and indexes if they are missing."""
    path = Path(db_path)
    with connection_scope(path) as connection:
        migrate_database_if_needed(connection)
        connection.executescript(SCHEMA)
    logger.info("Initialized database at %s", path)
    return path
