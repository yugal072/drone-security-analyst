"""Pipeline checks for ingestion, loitering, and vehicle entry counting."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app.ingestion import ingest_mission, validate_scenario
from app.main import run_pipeline
from app.repository import get_alerts, get_database_summary, search_frames
from app.rules import LOITERING_MIN_SECONDS

ROOT = Path(__file__).resolve().parents[1]
SCENARIO = ROOT / "data" / "scenarios" / "demo_mission.json"


class PipelineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "pipeline.db"

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_demo_scenario_is_idempotent_and_searchable(self) -> None:
        first = run_pipeline(SCENARIO, self.db_path, entry_track_id="vehicle_01")
        second = run_pipeline(SCENARIO, self.db_path, entry_track_id="vehicle_01")

        self.assertEqual(first["frames_ingested"], 12)
        self.assertEqual(first["observations_stored"], 10)
        self.assertEqual(first["alerts"], 1)
        self.assertEqual(second["frames_ingested"], 12)
        self.assertEqual(second["observations_stored"], 10)
        self.assertEqual(second["alerts"], 1)
        self.assertEqual(get_database_summary(self.db_path)["empty_frames"], 2)
        self.assertEqual(len(search_frames(mission_id="MISSION-001", db_path=self.db_path)), 12)

        alert = first["loitering_alerts"][0]
        self.assertEqual(alert["track_id"], "person_01")
        self.assertEqual(alert["zone"], "main_gate")
        self.assertEqual(alert["start_time"], "2026-11-06T00:00:00+05:30")
        self.assertEqual(alert["end_time"], "2026-11-06T00:01:00+05:30")
        self.assertEqual(alert["duration_seconds"], LOITERING_MIN_SECONDS)
        self.assertEqual(alert["evidence_frame_ids"], ["FRAME-001", "FRAME-002", "FRAME-003"])
        self.assertEqual(len(get_alerts("MISSION-001", self.db_path)), 1)

        entries = first["vehicle_entries"]
        self.assertEqual(entries["entry_count"], 2)
        self.assertEqual(entries["frame_ids"], ["FRAME-005", "FRAME-009"])

    def test_short_stand_and_walking_do_not_alert(self) -> None:
        scenario = _scenario(
            [
                _frame("FRAME-A", "2026-11-06T14:00:00+05:30", "warehouse", "person_02", "person", "walking"),
                _frame("FRAME-B", "2026-11-06T14:00:10+05:30", "warehouse", "person_02", "person", "walking"),
                _frame("FRAME-C", "2026-11-06T15:00:00+05:30", "main_gate", "person_03", "person", "standing"),
                _frame("FRAME-D", "2026-11-06T15:00:30+05:30", "main_gate", "person_03", "person", "standing"),
            ]
        )
        ingest_mission(scenario, self.db_path)
        from app.rules import detect_loitering

        self.assertEqual(detect_loitering("MISSION-001", self.db_path), [])

    def test_broken_loitering_episodes_do_not_alert(self) -> None:
        from app.rules import detect_loitering

        # Case 1: Gap between standing observations exceeds 45s (e.g. 60s gap)
        scenario_gap = _scenario(
            [
                _frame("FRAME-G1", "2026-11-06T10:00:00+05:30", "main_gate", "person_gap", "person", "standing"),
                _frame("FRAME-G2", "2026-11-06T10:01:00+05:30", "main_gate", "person_gap", "person", "standing"),
            ]
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            db = Path(temp_dir) / "gap.db"
            ingest_mission(scenario_gap, db)
            self.assertEqual(detect_loitering("MISSION-001", db), [])

        # Case 2: Episode interrupted by walking
        scenario_walk = _scenario(
            [
                _frame("FRAME-W1", "2026-11-06T10:00:00+05:30", "main_gate", "person_walk", "person", "standing"),
                _frame("FRAME-W2", "2026-11-06T10:00:30+05:30", "main_gate", "person_walk", "person", "walking"),
                _frame("FRAME-W3", "2026-11-06T10:01:00+05:30", "main_gate", "person_walk", "person", "standing"),
            ]
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            db = Path(temp_dir) / "walk.db"
            ingest_mission(scenario_walk, db)
            self.assertEqual(detect_loitering("MISSION-001", db), [])

        # Case 3: Episode interrupted by zone change
        scenario_zone = _scenario(
            [
                _frame("FRAME-Z1", "2026-11-06T10:00:00+05:30", "main_gate", "person_zone", "person", "standing"),
                _frame("FRAME-Z2", "2026-11-06T10:00:30+05:30", "warehouse", "person_zone", "person", "standing"),
                _frame("FRAME-Z3", "2026-11-06T10:01:00+05:30", "main_gate", "person_zone", "person", "standing"),
            ]
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            db = Path(temp_dir) / "zone.db"
            ingest_mission(scenario_zone, db)
            self.assertEqual(detect_loitering("MISSION-001", db), [])

    def test_two_different_people_generate_separate_pipeline_alerts(self) -> None:
        from app.rules import detect_loitering

        scenario = _scenario(
            [
                {
                    "frame_id": "FRAME-M1",
                    "mission_id": "MISSION-001",
                    "drone_id": "DRONE-01",
                    "timestamp": "2026-11-06T00:00:00+05:30",
                    "latitude": 18.52,
                    "longitude": 73.85,
                    "altitude_m": 30.0,
                    "zone": "main_gate",
                    "description": "Two people standing.",
                    "observations": [
                        {"object_type": "person", "track_id": "person_01", "color": None, "activity": "standing", "confidence": 1.0},
                        {"object_type": "person", "track_id": "person_02", "color": None, "activity": "standing", "confidence": 1.0},
                    ],
                },
                {
                    "frame_id": "FRAME-M2",
                    "mission_id": "MISSION-001",
                    "drone_id": "DRONE-01",
                    "timestamp": "2026-11-06T00:00:30+05:30",
                    "latitude": 18.52,
                    "longitude": 73.85,
                    "altitude_m": 30.0,
                    "zone": "main_gate",
                    "description": "Two people still standing.",
                    "observations": [
                        {"object_type": "person", "track_id": "person_01", "color": None, "activity": "standing", "confidence": 1.0},
                        {"object_type": "person", "track_id": "person_02", "color": None, "activity": "standing", "confidence": 1.0},
                    ],
                },
                {
                    "frame_id": "FRAME-M3",
                    "mission_id": "MISSION-001",
                    "drone_id": "DRONE-01",
                    "timestamp": "2026-11-06T00:01:00+05:30",
                    "latitude": 18.52,
                    "longitude": 73.85,
                    "altitude_m": 30.0,
                    "zone": "main_gate",
                    "description": "Two people reached 60 seconds.",
                    "observations": [
                        {"object_type": "person", "track_id": "person_01", "color": None, "activity": "standing", "confidence": 1.0},
                        {"object_type": "person", "track_id": "person_02", "color": None, "activity": "standing", "confidence": 1.0},
                    ],
                },
            ]
        )
        ingest_mission(scenario, self.db_path)
        alerts = detect_loitering("MISSION-001", self.db_path)
        self.assertEqual(len(alerts), 2)
        stored = get_alerts("MISSION-001", self.db_path)
        self.assertEqual(len(stored), 2)
        stored_tracks = {a["track_id"] for a in stored}
        self.assertEqual(stored_tracks, {"person_01", "person_02"})

    def test_malformed_scenario_is_rejected_before_writing(self) -> None:
        scenario = _scenario(
            [_frame("FRAME-A", "2026-11-06T00:00:00+05:30", "main_gate", "person_01", "person", "standing")]
        )
        del scenario["frames"][0]["observations"][0]["track_id"]
        with self.assertRaises(ValueError) as caught:
            ingest_mission(scenario, self.db_path)
        self.assertIn("track_id", str(caught.exception))
        self.assertFalse(self.db_path.exists())

        scenario = _scenario(
            [_frame("FRAME-A", "2026-11-06T00:00:00", "main_gate", "person_01", "person", "standing")]
        )
        with self.assertRaises(ValueError) as caught:
            validate_scenario(scenario)
        self.assertIn("timezone", str(caught.exception))


def _scenario(frames: list[dict]) -> dict:
    return {
        "mission_id": "MISSION-001",
        "drone_id": "DRONE-01",
        "mission_date": "2026-11-06",
        "timezone": "Asia/Kolkata",
        "source": "simulated_ground_truth",
        "note": "test scenario",
        "frames": frames,
    }


def _frame(frame_id: str, timestamp: str, zone: str, track_id: str, object_type: str, activity: str) -> dict:
    return {
        "frame_id": frame_id,
        "mission_id": "MISSION-001",
        "drone_id": "DRONE-01",
        "timestamp": timestamp,
        "latitude": 18.52,
        "longitude": 73.85,
        "altitude_m": 30.0,
        "zone": zone,
        "description": "Structured test frame.",
        "observations": [
            {
                "object_type": object_type,
                "track_id": track_id,
                "color": None,
                "activity": activity,
                "confidence": 1.0,
            }
        ],
    }


if __name__ == "__main__":
    unittest.main()
