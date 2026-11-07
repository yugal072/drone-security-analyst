"""Tests for scripts/benchmark_scalability.py.

Validates data generation correctness, DB isolation, and results persistence
without exercising the full timed benchmark loop (which is slow).
"""

from __future__ import annotations

import json
import sqlite3
import sys
import unittest
from pathlib import Path

# Ensure project root is on the path so 'scripts' and 'app' are importable.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from scripts.benchmark_scalability import (
    BENCH_DB_PATH,
    MISSIONS,
    PROD_DB_PATH,
    RANDOM_SEED,
    RESULTS_CSV,
    RESULTS_JSON,
    generate_benchmark_data,
    run_benchmark,
)


class TestDataGeneration(unittest.TestCase):
    """Unit tests for generate_benchmark_data()."""

    def test_data_generation_is_deterministic(self):
        """Same seed must produce identical frame IDs on two calls."""
        d1 = generate_benchmark_data(50, seed=RANDOM_SEED)
        d2 = generate_benchmark_data(50, seed=RANDOM_SEED)
        ids1 = [f["frame_id"] for f in d1["frames"]]
        ids2 = [f["frame_id"] for f in d2["frames"]]
        self.assertEqual(ids1, ids2, "Frame IDs must be identical for the same seed")

    def test_different_seeds_produce_different_data(self):
        """Different seeds should yield different observation patterns."""
        d1 = generate_benchmark_data(50, seed=1)
        d2 = generate_benchmark_data(50, seed=2)
        zones1 = [f["zone"] for f in d1["frames"]]
        zones2 = [f["zone"] for f in d2["frames"]]
        self.assertNotEqual(zones1, zones2, "Different seeds should produce different zone sequences")

    def test_generated_frame_ids_are_unique(self):
        """No duplicate frame IDs for a dataset of 100."""
        data = generate_benchmark_data(100, seed=RANDOM_SEED)
        frame_ids = [f["frame_id"] for f in data["frames"]]
        self.assertEqual(
            len(frame_ids),
            len(set(frame_ids)),
            "All generated frame IDs must be unique",
        )

    def test_generated_observation_ids_are_unique(self):
        """No duplicate observation IDs for a dataset of 100."""
        data = generate_benchmark_data(100, seed=RANDOM_SEED)
        obs_ids = [o["observation_id"] for o in data["observations"]]
        self.assertEqual(
            len(obs_ids),
            len(set(obs_ids)),
            "All generated observation IDs must be unique",
        )

    def test_frame_observation_relationships_valid(self):
        """Every observation's frame_id must reference an existing frame."""
        data = generate_benchmark_data(100, seed=RANDOM_SEED)
        frame_ids = {f["frame_id"] for f in data["frames"]}
        for obs in data["observations"]:
            self.assertIn(
                obs["frame_id"],
                frame_ids,
                f"Observation {obs['observation_id']} references unknown frame_id {obs['frame_id']}",
            )

    def test_observations_per_frame_range(self):
        """Each frame should have between 1 and 3 observations."""
        data = generate_benchmark_data(200, seed=RANDOM_SEED)
        from collections import Counter
        counts = Counter(o["frame_id"] for o in data["observations"])
        for frame_id, cnt in counts.items():
            self.assertGreaterEqual(cnt, 1, f"{frame_id} has 0 observations")
            self.assertLessEqual(cnt, 3, f"{frame_id} has >3 observations")

    def test_all_frames_assigned_to_bench_missions(self):
        """All generated frames must belong to BENCH-001/002/003 only."""
        data = generate_benchmark_data(100, seed=RANDOM_SEED)
        for frame in data["frames"]:
            self.assertIn(
                frame["mission_id"],
                MISSIONS,
                f"Frame {frame['frame_id']} has unexpected mission_id {frame['mission_id']}",
            )

    def test_confidence_within_valid_range(self):
        """All confidence values must be in [0, 1]."""
        data = generate_benchmark_data(100, seed=RANDOM_SEED)
        for obs in data["observations"]:
            self.assertGreaterEqual(obs["confidence"], 0.0)
            self.assertLessEqual(obs["confidence"], 1.0)

    def test_correct_frame_count(self):
        """generate_benchmark_data must produce exactly n_frames frames."""
        for n in (10, 50, 100):
            with self.subTest(n=n):
                data = generate_benchmark_data(n, seed=RANDOM_SEED)
                self.assertEqual(len(data["frames"]), n)

    def test_three_missions_always_generated(self):
        """Exactly 3 mission records must always be produced."""
        data = generate_benchmark_data(100, seed=RANDOM_SEED)
        mission_ids = {m["mission_id"] for m in data["missions"]}
        self.assertEqual(mission_ids, set(MISSIONS))


class TestBenchmarkIntegration(unittest.TestCase):
    """Integration tests: run full benchmark and verify outputs."""

    @classmethod
    def setUpClass(cls):
        """Run the benchmark once for all integration tests."""
        cls.output = run_benchmark()

    def test_benchmark_results_saved_json(self):
        """JSON results file must exist after benchmark run."""
        self.assertTrue(RESULTS_JSON.exists(), f"Expected {RESULTS_JSON} to exist")

    def test_benchmark_results_saved_csv(self):
        """CSV results file must exist after benchmark run."""
        self.assertTrue(RESULTS_CSV.exists(), f"Expected {RESULTS_CSV} to exist")

    def test_json_results_have_correct_dataset_sizes(self):
        """JSON must contain one result entry per requested dataset size."""
        with open(RESULTS_JSON, encoding="utf-8") as f:
            data = json.load(f)
        result_sizes = [r["n_frames"] for r in data["results"]]
        self.assertEqual(result_sizes, [100, 1_000, 5_000])

    def test_all_correctness_checks_pass(self):
        """Every dataset must pass all correctness checks (data integrity + index usage)."""
        for r in self.output["results"]:
            with self.subTest(n_frames=r["n_frames"]):
                self.assertTrue(
                    r["all_correctness_pass"],
                    f"Correctness failed for n_frames={r['n_frames']}: {r['correctness']}",
                )

    def test_zone_correctness_key_is_present_and_true(self):
        """correctness dict must contain 'all_zone_queries_return_rows' (not the old
        trivially-true 'zone_queries_nonzero') and it must be True for every dataset."""
        for r in self.output["results"]:
            with self.subTest(n_frames=r["n_frames"]):
                self.assertIn(
                    "all_zone_queries_return_rows",
                    r["correctness"],
                    "correctness dict must contain 'all_zone_queries_return_rows'",
                )
                self.assertNotIn(
                    "zone_queries_nonzero",
                    r["correctness"],
                    "Old trivially-true key 'zone_queries_nonzero' must not appear",
                )
                self.assertTrue(
                    r["correctness"]["all_zone_queries_return_rows"],
                    f"Zone count check failed for n_frames={r['n_frames']}",
                )

    def test_index_checks_in_correctness_dict(self):
        """correctness dict must contain all three index-usage checks and they must be True."""
        index_keys = [
            "q1_expected_index_used",
            "q2_expected_index_used",
            "q3_observation_index_used",
        ]
        for r in self.output["results"]:
            with self.subTest(n_frames=r["n_frames"]):
                for key in index_keys:
                    self.assertIn(key, r["correctness"], f"Missing key '{key}' in correctness")
                    self.assertTrue(
                        r["correctness"][key],
                        f"Index check '{key}' failed for n_frames={r['n_frames']}",
                    )

    def test_production_db_unchanged(self):
        """Production DB row counts must be identical before and after benchmark."""
        self.assertTrue(
            self.output["production_db_unchanged"],
            f"Production DB changed! Before: {self.output['production_db_baseline']}, "
            f"After: {self.output['production_db_post_run']}",
        )

    def test_benchmark_db_isolation(self):
        """After the benchmark, the benchmark DB exists and is separate from production."""
        # Benchmark DB was created during run
        self.assertTrue(BENCH_DB_PATH.exists(), "Benchmark DB should exist after run")
        # Must be different files
        self.assertNotEqual(
            BENCH_DB_PATH.resolve(),
            PROD_DB_PATH.resolve(),
            "Benchmark DB and production DB must be different files",
        )

    def test_retrieval_queries_return_nonzero_rows(self):
        """Every retrieval query for every dataset must return at least 1 row."""
        for r in self.output["results"]:
            with self.subTest(n_frames=r["n_frames"]):
                self.assertGreater(
                    r["q1_mission_timestamp"]["n_returned"],
                    0,
                    f"Q1 (mission+timestamp) returned 0 rows for n={r['n_frames']}",
                )
                self.assertGreater(
                    r["q2_zone_timestamp"]["n_returned"],
                    0,
                    f"Q2 (zone+timestamp) returned 0 rows for n={r['n_frames']}",
                )
                self.assertGreater(
                    r["q3_object_type_mission"]["n_returned"],
                    0,
                    f"Q3 (object_type+mission) returned 0 rows for n={r['n_frames']}",
                )

    def test_index_usage_reported_in_results(self):
        """Results JSON must contain index_used fields for every query."""
        for r in self.output["results"]:
            with self.subTest(n_frames=r["n_frames"]):
                self.assertIn("index_used", r["q1_mission_timestamp"])
                self.assertIn("index_used", r["q2_zone_timestamp"])
                self.assertIn("index_used", r["q3_object_type_mission"])

    def test_insertion_time_is_positive(self):
        """Insertion time must be a positive float."""
        for r in self.output["results"]:
            with self.subTest(n_frames=r["n_frames"]):
                self.assertGreater(r["insertion_time_s"], 0)

    def test_csv_has_correct_row_count(self):
        """CSV must have exactly 3 data rows (one per dataset size)."""
        import csv
        with open(RESULTS_CSV, newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 3, f"Expected 3 CSV rows, got {len(rows)}")


if __name__ == "__main__":
    unittest.main()

