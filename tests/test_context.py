"""Unit tests for ContextManager, TrackContext, ObservationEpisode, and MissionContext."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app.context.manager import ContextManager, parse_iso_timestamp
from app.context.models import MissionContext, ObservationEpisode, TrackContext
from app.database import initialize_database
from app.ingestion import ingest_mission
from app.repository import insert_frame, insert_mission, insert_observation, insert_vlm_analysis
from app.rules import detect_loitering


class ContextManagerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_context.db"
        initialize_database(self.db_path)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_person_01_history_across_four_observations(self) -> None:
        """Verify person_01 tracks across 4 frames with standing and walking activities."""
        ctx_mgr = ContextManager(db_path=self.db_path)
        obs_data = [
            {
                "mission_id": "M1",
                "track_id": "person_01",
                "object_type": "person",
                "timestamp": "2026-11-06T00:00:00+05:30",
                "zone": "main_gate",
                "activity": "standing",
                "frame_id": "FRAME-001",
            },
            {
                "mission_id": "M1",
                "track_id": "person_01",
                "object_type": "person",
                "timestamp": "2026-11-06T00:00:30+05:30",
                "zone": "main_gate",
                "activity": "standing",
                "frame_id": "FRAME-002",
            },
            {
                "mission_id": "M1",
                "track_id": "person_01",
                "object_type": "person",
                "timestamp": "2026-11-06T00:01:00+05:30",
                "zone": "main_gate",
                "activity": "standing",
                "frame_id": "FRAME-003",
            },
            {
                "mission_id": "M1",
                "track_id": "person_01",
                "object_type": "person",
                "timestamp": "2026-11-06T00:01:30+05:30",
                "zone": "main_gate",
                "activity": "walking",
                "frame_id": "FRAME-004",
            },
        ]
        for obs in obs_data:
            ctx_mgr.add_observation(obs)

        track = ctx_mgr.get_track_context("M1", "person_01")
        self.assertIsNotNone(track)
        self.assertEqual(track.observation_count, 4)
        self.assertEqual(track.first_seen, "2026-11-06T00:00:00+05:30")
        self.assertEqual(track.last_seen, "2026-11-06T00:01:30+05:30")
        self.assertEqual(track.observed_activities, ["standing", "walking"])
        self.assertEqual(track.current_activity, "walking")
        self.assertEqual(track.observed_zones, ["main_gate"])
        self.assertEqual(track.frame_ids, ["FRAME-001", "FRAME-002", "FRAME-003", "FRAME-004"])

        # Episode checks: 3 standing (duration 60s), 1 walking (duration 0s)
        self.assertEqual(len(track.episodes), 2)
        ep1 = track.episodes[0]
        self.assertEqual(ep1.activity, "standing")
        self.assertEqual(ep1.observation_count, 3)
        self.assertEqual(ep1.duration_seconds, 60.0)
        self.assertEqual(ep1.frame_ids, ["FRAME-001", "FRAME-002", "FRAME-003"])

        ep2 = track.episodes[1]
        self.assertEqual(ep2.activity, "walking")
        self.assertEqual(ep2.observation_count, 1)
        self.assertEqual(ep2.duration_seconds, 0.0)
        self.assertEqual(ep2.frame_ids, ["FRAME-004"])

    def test_vehicle_01_history_lifecycle(self) -> None:
        """Verify vehicle_01 across entering, inside, exiting, and re-entry."""
        ctx_mgr = ContextManager(db_path=self.db_path)
        obs_data = [
            {"mission_id": "M1", "track_id": "vehicle_01", "object_type": "vehicle", "timestamp": "2026-11-06T12:00:00+05:30", "zone": "main_gate", "activity": "entering", "frame_id": "FRAME-005"},
            {"mission_id": "M1", "track_id": "vehicle_01", "object_type": "vehicle", "timestamp": "2026-11-06T12:00:30+05:30", "zone": "main_gate", "activity": "inside", "frame_id": "FRAME-006"},
            {"mission_id": "M1", "track_id": "vehicle_01", "object_type": "vehicle", "timestamp": "2026-11-06T12:02:00+05:30", "zone": "main_gate", "activity": "exiting", "frame_id": "FRAME-007"},
            {"mission_id": "M1", "track_id": "vehicle_01", "object_type": "vehicle", "timestamp": "2026-11-06T12:15:00+05:30", "zone": "main_gate", "activity": "entering", "frame_id": "FRAME-009"},
        ]
        for o in obs_data:
            ctx_mgr.add_observation(o)

        track = ctx_mgr.get_track_context("M1", "vehicle_01")
        self.assertIsNotNone(track)
        self.assertEqual(track.observation_count, 4)
        self.assertEqual(track.observed_activities, ["entering", "inside", "exiting"])
        self.assertEqual(track.current_activity, "entering")
        self.assertEqual(len(track.episodes), 4)

    def test_person_02_warehouse_activity(self) -> None:
        """Verify person_02 in warehouse with a 10s contiguous walking episode."""
        ctx_mgr = ContextManager(db_path=self.db_path)
        obs_data = [
            {"mission_id": "M1", "track_id": "person_02", "object_type": "person", "timestamp": "2026-11-06T14:00:00+05:30", "zone": "warehouse", "activity": "walking", "frame_id": "FRAME-010"},
            {"mission_id": "M1", "track_id": "person_02", "object_type": "person", "timestamp": "2026-11-06T14:00:10+05:30", "zone": "warehouse", "activity": "walking", "frame_id": "FRAME-011"},
        ]
        for o in obs_data:
            ctx_mgr.add_observation(o)

        track = ctx_mgr.get_track_context("M1", "person_02")
        self.assertIsNotNone(track)
        self.assertEqual(track.observation_count, 2)
        self.assertEqual(track.last_zone, "warehouse")
        self.assertEqual(len(track.episodes), 1)
        self.assertEqual(track.episodes[0].duration_seconds, 10.0)

    def test_two_missions_with_same_track_id(self) -> None:
        """Verify that track_id collisions across two different missions remain completely isolated."""
        ctx_mgr = ContextManager(db_path=self.db_path)
        ctx_mgr.add_observation({
            "mission_id": "MISSION-A",
            "track_id": "target_01",
            "object_type": "person",
            "timestamp": "2026-11-06T01:00:00+05:30",
            "zone": "gate",
            "activity": "standing",
            "frame_id": "F-A1",
        })
        ctx_mgr.add_observation({
            "mission_id": "MISSION-B",
            "track_id": "target_01",
            "object_type": "vehicle",
            "timestamp": "2026-11-06T02:00:00+05:30",
            "zone": "yard",
            "activity": "parked",
            "frame_id": "F-B1",
        })

        track_a = ctx_mgr.get_track_context("MISSION-A", "target_01")
        track_b = ctx_mgr.get_track_context("MISSION-B", "target_01")

        self.assertIsNotNone(track_a)
        self.assertIsNotNone(track_b)
        self.assertEqual(track_a.object_type, "person")
        self.assertEqual(track_b.object_type, "vehicle")
        self.assertEqual(track_a.last_zone, "gate")
        self.assertEqual(track_b.last_zone, "yard")

        m_a = ctx_mgr.get_mission_context("MISSION-A")
        m_b = ctx_mgr.get_mission_context("MISSION-B")
        self.assertEqual(m_a.track_count, 1)
        self.assertEqual(m_b.track_count, 1)

    def test_zone_change_breaks_episode(self) -> None:
        """Verify moving between zones splits observation episodes even if activity is unchanged."""
        ctx_mgr = ContextManager(db_path=self.db_path)
        ctx_mgr.add_observation({"mission_id": "M1", "track_id": "p1", "object_type": "person", "timestamp": "2026-11-06T00:00:00+05:30", "zone": "main_gate", "activity": "walking", "frame_id": "F1"})
        ctx_mgr.add_observation({"mission_id": "M1", "track_id": "p1", "object_type": "person", "timestamp": "2026-11-06T00:00:20+05:30", "zone": "perimeter_north", "activity": "walking", "frame_id": "F2"})

        track = ctx_mgr.get_track_context("M1", "p1")
        self.assertEqual(len(track.episodes), 2)
        self.assertEqual(track.episodes[0].zone, "main_gate")
        self.assertEqual(track.episodes[1].zone, "perimeter_north")

    def test_observation_gap_exceeding_45_seconds_breaks_episode(self) -> None:
        """Verify gaps > 45s break episode continuity even if zone and activity match."""
        ctx_mgr = ContextManager(db_path=self.db_path)
        ctx_mgr.add_observation({"mission_id": "M1", "track_id": "p1", "object_type": "person", "timestamp": "2026-11-06T00:00:00+05:30", "zone": "gate", "activity": "standing", "frame_id": "F1"})
        # 50 second gap (exceeds 45s threshold)
        ctx_mgr.add_observation({"mission_id": "M1", "track_id": "p1", "object_type": "person", "timestamp": "2026-11-06T00:00:50+05:30", "zone": "gate", "activity": "standing", "frame_id": "F2"})

        track = ctx_mgr.get_track_context("M1", "p1")
        self.assertEqual(len(track.episodes), 2)
        self.assertEqual(track.episodes[0].observation_count, 1)
        self.assertEqual(track.episodes[1].observation_count, 1)

    def test_empty_frames_do_not_create_false_tracks(self) -> None:
        """Verify empty frames in SQLite scenario ingestion produce zero false tracks."""
        # Setup demo scenario in temp db
        demo_path = Path(__file__).resolve().parents[1] / "data" / "scenarios" / "demo_mission.json"
        import json
        demo_data = json.loads(demo_path.read_text(encoding="utf-8"))
        ingest_mission(demo_data, self.db_path)

        ctx_mgr = ContextManager(db_path=self.db_path)
        ctx_mgr.load_from_database("MISSION-001")
        mission_ctx = ctx_mgr.get_mission_context("MISSION-001")

        # In demo mission, frames 8 and 12 are empty
        self.assertEqual(mission_ctx.track_count, 3)
        self.assertEqual(set(mission_ctx.tracks.keys()), {"person_01", "vehicle_01", "person_02"})

    def test_invalid_timestamps_raise_error(self) -> None:
        """Verify malformed or timezone-less timestamps are rejected explicitly."""
        ctx_mgr = ContextManager(db_path=self.db_path)
        # Missing timezone
        with self.assertRaises(ValueError):
            ctx_mgr.add_observation({
                "mission_id": "M1",
                "track_id": "t1",
                "object_type": "person",
                "timestamp": "2026-11-06T00:00:00",
                "zone": "gate",
                "activity": "standing",
            })
        # Invalid format
        with self.assertRaises(ValueError):
            ctx_mgr.add_observation({
                "mission_id": "M1",
                "track_id": "t1",
                "object_type": "person",
                "timestamp": "invalid-datetime-string",
                "zone": "gate",
                "activity": "standing",
            })

    def test_out_of_order_observations_rejected(self) -> None:
        """Verify timestamps earlier than the latest seen timestamp for a track raise an error."""
        ctx_mgr = ContextManager(db_path=self.db_path)
        ctx_mgr.add_observation({
            "mission_id": "M1",
            "track_id": "t1",
            "object_type": "person",
            "timestamp": "2026-11-06T01:00:00+05:30",
            "zone": "gate",
            "activity": "standing",
        })
        with self.assertRaises(ValueError):
            ctx_mgr.add_observation({
                "mission_id": "M1",
                "track_id": "t1",
                "object_type": "person",
                "timestamp": "2026-11-06T00:59:00+05:30",  # 1 min earlier
                "zone": "gate",
                "activity": "standing",
            })

    def test_context_reconstruction_from_sqlite_after_restart(self) -> None:
        """Verify in-memory context reconstruction from persistent SQLite data."""
        demo_path = Path(__file__).resolve().parents[1] / "data" / "scenarios" / "demo_mission.json"
        import json
        demo_data = json.loads(demo_path.read_text(encoding="utf-8"))
        ingest_mission(demo_data, self.db_path)
        detect_loitering("MISSION-001", self.db_path)

        # Simulate fresh process startup
        fresh_ctx_mgr = ContextManager(db_path=self.db_path)
        fresh_ctx_mgr.load_from_database("MISSION-001")
        m_ctx = fresh_ctx_mgr.get_mission_context("MISSION-001")

        self.assertEqual(m_ctx.mission_id, "MISSION-001")
        self.assertEqual(m_ctx.track_count, 3)
        self.assertEqual(len(m_ctx.alert_summaries), 1)
        self.assertEqual(m_ctx.alert_summaries[0]["event_type"], "loitering")
        self.assertEqual(m_ctx.alert_summaries[0]["track_id"], "person_01")

    def test_vlm_detections_not_converted_to_persistent_tracks(self) -> None:
        """Verify VLM detections cannot be passed into ContextManager as persistent tracks."""
        ctx_mgr = ContextManager(db_path=self.db_path)
        vlm_sample = {
            "detection_id": "det_1",
            "mission_id": "MISSION-001",
            "track_id": "det_1",  # Scoped label
            "object_type": "vehicle",
            "activity": "entering",
            "visual_evidence": "White truck near gate",
            "timestamp": "2026-11-06T12:00:00+05:30",
        }
        with self.assertRaises(ValueError) as ctx:
            ctx_mgr.add_observation(vlm_sample)
        self.assertIn("VLM detections cannot be treated as persistent tracks", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()

