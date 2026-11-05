"""Load the demo scenario into data/drone_security.db and print row counts.

This is a check for the database layer. It is not the ingestion pipeline,
alert detector, or vision model.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.database import DEFAULT_DB_PATH, initialize_database
from app.repository import (
    get_alerts,
    get_database_summary,
    get_object_history,
    insert_alert,
    insert_frame,
    insert_mission,
    insert_observation,
    search_frames,
)
from app.rules import detect_loitering

SCENARIO_PATH = ROOT / "data" / "scenarios" / "demo_mission.json"


def load_scenario(db_path: Path) -> None:
    scenario = json.loads(SCENARIO_PATH.read_text(encoding="utf-8"))
    insert_mission(
        {
            "mission_id": scenario["mission_id"],
            "drone_id": scenario["drone_id"],
            "mission_date": scenario["mission_date"],
            "timezone": scenario["timezone"],
            "source": scenario["source"],
            "note": scenario["note"],
        },
        db_path,
    )
    for frame in scenario["frames"]:
        insert_frame(frame, db_path)
        for observation in frame["observations"]:
            insert_observation(frame["frame_id"], observation, db_path)


def check_constraints() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        db_path = Path(temp_dir) / "constraints.db"
        initialize_database(db_path)
        load_scenario(db_path)
        try:
            insert_observation(
                "FRAME-001",
                {
                    "object_type": "person",
                    "track_id": "person_99",
                    "color": None,
                    "activity": "standing",
                    "confidence": 2,
                },
                db_path,
            )
        except ValueError:
            pass
        else:
            raise SystemExit("confidence above 1 was accepted")
        try:
            insert_frame(
                {
                    "frame_id": "FRAME-999",
                    "mission_id": "MISSING",
                    "drone_id": "DRONE-01",
                    "timestamp": "2026-11-06T19:00:00+05:30",
                    "latitude": 18.52,
                    "longitude": 73.85,
                    "altitude_m": 30.0,
                    "zone": "main_gate",
                    "description": "Frame whose mission was never stored.",
                },
                db_path,
            )
        except ValueError:
            pass
        else:
            raise SystemExit("frame without a mission was accepted")
        alert = {
            "mission_id": "MISSION-001",
            "event_type": "loitering",
            "severity": "medium",
            "track_id": "person_01",
            "zone": "main_gate",
            "start_time": "2026-11-06T00:00:00+05:30",
            "end_time": "2026-11-06T00:01:00+05:30",
            "duration_seconds": 60,
            "evidence_frame_ids": ["FRAME-001", "FRAME-002", "FRAME-003"],
            "status": "open",
        }
        insert_alert(alert, db_path)
        insert_alert(dict(alert), db_path)
        stored = get_alerts(db_path=db_path)
        if len(stored) != 1:
            raise SystemExit("repeated alert insert created a duplicate")
        if stored[0].get("track_id") != "person_01":
            raise SystemExit("track_id was not preserved in alert")

        # Verify a different track_id in the same zone and start_time creates a separate alert
        alert2 = dict(alert)
        alert2["track_id"] = "person_02"
        alert2["alert_id"] = "MISSION-001|loitering|person_02|main_gate|2026-11-06T00:00:00+05:30"
        insert_alert(alert2, db_path)
        stored_both = get_alerts(db_path=db_path)
        if len(stored_both) != 2:
            raise SystemExit("different track_id alert was not stored as a separate row")


def main() -> None:
    initialize_database(DEFAULT_DB_PATH)
    load_scenario(DEFAULT_DB_PATH)
    load_scenario(DEFAULT_DB_PATH)
    detect_loitering("MISSION-001", DEFAULT_DB_PATH)
    detect_loitering("MISSION-001", DEFAULT_DB_PATH)
    summary = get_database_summary(DEFAULT_DB_PATH)
    sample = search_frames(mission_id="MISSION-001", db_path=DEFAULT_DB_PATH)[0]
    history = get_object_history("person_01", DEFAULT_DB_PATH)
    stored_alerts = get_alerts(mission_id="MISSION-001", db_path=DEFAULT_DB_PATH)
    print(f"database: {summary['db_path']}")
    print(f"foreign_keys: {summary['foreign_keys']}")
    print(f"missions: {summary['missions']}")
    print(f"frames: {summary['frames']}")
    print(f"observations: {summary['observations']}")
    print(f"alerts: {summary['alerts']}")
    print(f"empty_frames: {summary['empty_frames']}")
    print(f"timestamp_sample: {sample['timestamp']}")
    print(f"image_path_sample: {sample['image_path']}")
    print(f"person_01_history: {len(history)}")
    if stored_alerts:
        print(f"alert_track_id: {stored_alerts[0].get('track_id')}")
    check_constraints()
    print("checks: ok")


if __name__ == "__main__":
    main()
