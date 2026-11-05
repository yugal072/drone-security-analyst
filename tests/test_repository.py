"""Repository checks against a temporary database. The scenario file is read only."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from app.database import initialize_database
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

ROOT = Path(__file__).resolve().parents[1]
SCENARIO = ROOT / "data" / "scenarios" / "demo_mission.json"


class RepositoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test.db"
        initialize_database(self.db_path)
        self.scenario = json.loads(SCENARIO.read_text(encoding="utf-8"))

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_demo_mission_loads_once_and_is_idempotent(self) -> None:
        self._load_scenario()
        self._load_scenario()
        summary = get_database_summary(self.db_path)
        self.assertTrue(summary["foreign_keys"])
        self.assertEqual(summary["missions"], 1)
        self.assertEqual(summary["frames"], 12)
        self.assertEqual(summary["observations"], 10)
        self.assertEqual(summary["empty_frames"], 2)
        self.assertEqual(summary["alerts"], 0)

        frames = search_frames(mission_id="MISSION-001", db_path=self.db_path)
        self.assertEqual(len(frames), 12)
        self.assertTrue(all(frame["timestamp"].endswith("+05:30") for frame in frames))
        self.assertTrue(all(frame["image_path"] is None for frame in frames))
        empty = [frame["frame_id"] for frame in frames if frame["frame_id"] in {"FRAME-008", "FRAME-012"}]
        self.assertEqual(empty, ["FRAME-008", "FRAME-012"])

    def test_search_and_history_use_supplied_ids(self) -> None:
        self._load_scenario()
        people = search_frames(object_type="person", db_path=self.db_path)
        self.assertEqual([frame["frame_id"] for frame in people], [
            "FRAME-001",
            "FRAME-002",
            "FRAME-003",
            "FRAME-004",
            "FRAME-010",
            "FRAME-011",
        ])
        gate = search_frames(
            zone="main_gate",
            start_time="2026-11-06T00:00:00+05:30",
            end_time="2026-11-06T00:01:30+05:30",
            db_path=self.db_path,
        )
        self.assertEqual([frame["frame_id"] for frame in gate], [
            "FRAME-001",
            "FRAME-002",
            "FRAME-003",
            "FRAME-004",
        ])
        history = get_object_history("person_01", self.db_path)
        self.assertEqual([row["activity"] for row in history], [
            "standing",
            "standing",
            "standing",
            "walking",
        ])
        self.assertTrue(all(row["track_id"] == "person_01" for row in history))

    def test_validation_and_alert_idempotency(self) -> None:
        self._load_scenario()
        with self.assertRaises(ValueError):
            insert_observation(
                "FRAME-001",
                {
                    "object_type": "person",
                    "track_id": "person_99",
                    "color": None,
                    "activity": "standing",
                    "confidence": 1.5,
                },
                self.db_path,
            )
        with self.assertRaises(ValueError):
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
                self.db_path,
            )
        alert = {
            "mission_id": "MISSION-001",
            "event_type": "loitering",
            "severity": "medium",
            "track_id": "person_01",
            "zone": "main_gate",
            "start_time": "2026-11-06T00:00:00+05:30",
            "end_time": "2026-11-06T00:01:00+05:30",
            "triggered_at": "2026-11-06T00:01:00+05:30",
            "duration_seconds": 60,
            "evidence_frame_ids": ["FRAME-001", "FRAME-002", "FRAME-003"],
            "status": "open",
        }
        first_id = insert_alert(alert, self.db_path)
        second_id = insert_alert(dict(alert), self.db_path)
        self.assertEqual(first_id, second_id)
        stored = get_alerts("MISSION-001", self.db_path)
        self.assertEqual(len(stored), 1)
        self.assertEqual(stored[0]["track_id"], "person_01")
        self.assertEqual(stored[0]["end_time"], "2026-11-06T00:01:00+05:30")
        self.assertEqual(stored[0]["evidence_frame_ids"], ["FRAME-001", "FRAME-002", "FRAME-003"])
        self.assertEqual(stored[0]["start_time"], "2026-11-06T00:00:00+05:30")

    def test_two_different_people_generate_separate_alerts(self) -> None:
        self._load_scenario()
        alert1 = {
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
        alert2 = {
            "mission_id": "MISSION-001",
            "event_type": "loitering",
            "severity": "medium",
            "track_id": "person_02",
            "zone": "main_gate",
            "start_time": "2026-11-06T00:00:00+05:30",
            "end_time": "2026-11-06T00:01:00+05:30",
            "duration_seconds": 60,
            "evidence_frame_ids": ["FRAME-001", "FRAME-002", "FRAME-003"],
            "status": "open",
        }
        id1 = insert_alert(alert1, self.db_path)
        id2 = insert_alert(alert2, self.db_path)
        self.assertNotEqual(id1, id2)
        stored = get_alerts("MISSION-001", self.db_path)
        self.assertEqual(len(stored), 2)
        track_ids = {a["track_id"] for a in stored}
        self.assertEqual(track_ids, {"person_01", "person_02"})

    def _load_scenario(self) -> None:
        mission = self.scenario
        insert_mission(
            {
                "mission_id": mission["mission_id"],
                "drone_id": mission["drone_id"],
                "mission_date": mission["mission_date"],
                "timezone": mission["timezone"],
                "source": mission["source"],
                "note": mission["note"],
            },
            self.db_path,
        )
        for frame in mission["frames"]:
            insert_frame(frame, self.db_path)
            for observation in frame["observations"]:
                insert_observation(frame["frame_id"], observation, self.db_path)


if __name__ == "__main__":
    unittest.main()
