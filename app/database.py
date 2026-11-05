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
    zone TEXT NOT NULL,
    start_time TEXT NOT NULL,
    triggered_at TEXT,
    resolved_at TEXT NULL,
    duration_seconds REAL,
    evidence_frame_ids TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (mission_id, event_type, zone, start_time)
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


def initialize_database(db_path: str | Path = DEFAULT_DB_PATH) -> Path:
    """Create the database file, tables, and indexes if they are missing."""
    path = Path(db_path)
    with connection_scope(path) as connection:
        connection.executescript(SCHEMA)
    logger.info("Initialized database at %s", path)
    return path
