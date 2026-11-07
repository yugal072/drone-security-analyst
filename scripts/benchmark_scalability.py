"""Reproducible SQLite frame indexing and scalability benchmark.

Benchmark dataset sizes: 100, 1_000, 5_000 frames.
Uses a dedicated isolated database — never touches data/drone_security.db.

Usage:
    .venv\\Scripts\\python.exe scripts/benchmark_scalability.py
"""

from __future__ import annotations

import csv
import json
import random
import sqlite3
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import mean, median
from typing import Any

# Ensure the project root is on sys.path so 'app' is importable when the
# script is run directly (e.g., python scripts/benchmark_scalability.py).
_PROJECT_ROOT_BOOTSTRAP = Path(__file__).resolve().parents[1]
if str(_PROJECT_ROOT_BOOTSTRAP) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT_BOOTSTRAP))

# ---------------------------------------------------------------------------
# Paths — all benchmark data lives under data/benchmark/
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parents[1]
BENCH_DB_PATH = PROJECT_ROOT / "data" / "benchmark" / "scalability_benchmark.db"
RESULTS_DIR = PROJECT_ROOT / "data" / "benchmark" / "results"
RESULTS_JSON = RESULTS_DIR / "scalability_results.json"
RESULTS_CSV = RESULTS_DIR / "scalability_results.csv"

# ---------------------------------------------------------------------------
# Production DB path — used only for pre/post count verification.
# ---------------------------------------------------------------------------
PROD_DB_PATH = PROJECT_ROOT / "data" / "drone_security.db"

# ---------------------------------------------------------------------------
# Benchmark configuration
# ---------------------------------------------------------------------------
DATASET_SIZES = [100, 1_000, 5_000]
RANDOM_SEED = 42
REPETITIONS = 5  # timed query repetitions (after one warm-up)
WARMUP = 1

MISSIONS = ["BENCH-001", "BENCH-002", "BENCH-003"]
ZONES = ["main_gate", "parking", "entrance", "perimeter"]
OBJECT_TYPES = ["person", "car", "truck", "motorcycle"]
ACTIVITIES = ["standing", "walking", "entering", "exiting", "inside", "parked"]
DRONE_ID = "DRONE-BENCH-01"

# Reference timestamp: 2026-01-01 06:00:00 IST (+05:30)
IST = timezone(timedelta(hours=5, minutes=30))
BASE_TS = datetime(2026, 1, 1, 6, 0, 0, tzinfo=IST)


# ---------------------------------------------------------------------------
# Data generation
# ---------------------------------------------------------------------------

def generate_benchmark_data(n_frames: int, seed: int = RANDOM_SEED) -> dict[str, Any]:
    """Generate synthetic frames and observations.

    Returns a dict with:
        missions  — list of mission dicts (3 missions)
        frames    — list of n_frames frame dicts
        observations — list of observation dicts (1–3 per frame)
    """
    rng = random.Random(seed)
    created_at = BASE_TS.isoformat()

    # Three missions distributed evenly across frames
    missions = [
        {
            "mission_id": mid,
            "drone_id": DRONE_ID,
            "mission_date": "2026-01-01",
            "timezone": "Asia/Kolkata",
            "source": "benchmark",
            "note": f"Scalability benchmark mission {mid}",
            "created_at": created_at,
        }
        for mid in MISSIONS
    ]

    frames = []
    observations = []

    for i in range(n_frames):
        frame_num = i + 1
        frame_id = f"BENCH-{frame_num:06d}"
        mission_id = MISSIONS[i % len(MISSIONS)]
        zone = rng.choice(ZONES)
        ts = (BASE_TS + timedelta(seconds=30 * i)).isoformat()
        lat = round(rng.uniform(28.60, 28.65), 6)
        lon = round(rng.uniform(77.20, 77.25), 6)
        alt = round(rng.uniform(10.0, 50.0), 1)

        frame = {
            "frame_id": frame_id,
            "mission_id": mission_id,
            "drone_id": DRONE_ID,
            "timestamp": ts,
            "latitude": lat,
            "longitude": lon,
            "altitude_m": alt,
            "zone": zone,
            "description": f"Benchmark frame {frame_num} at {zone}",
            "image_path": None,
            "created_at": created_at,
        }
        frames.append(frame)

        n_obs = rng.randint(1, 3)
        for obs_num in range(1, n_obs + 1):
            obj_type = rng.choice(OBJECT_TYPES)
            track_id = f"track_bench_{obj_type}_{frame_num:04d}_{obs_num}"
            obs = {
                "observation_id": f"OBS-BENCH-{frame_num:06d}-{obs_num}",
                "frame_id": frame_id,
                "object_type": obj_type,
                "track_id": track_id,
                "color": rng.choice(["red", "blue", "black", "white", None]),
                "activity": rng.choice(ACTIVITIES),
                "confidence": round(rng.uniform(0.7, 1.0), 2),
            }
            observations.append(obs)

    return {"missions": missions, "frames": frames, "observations": observations}


# ---------------------------------------------------------------------------
# DB helpers — direct SQL to avoid per-row idempotency overhead
# ---------------------------------------------------------------------------

def _init_bench_db() -> sqlite3.Connection:
    """Remove any stale benchmark DB and create a fresh one."""
    if BENCH_DB_PATH.exists():
        BENCH_DB_PATH.unlink()
    BENCH_DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    # Reuse the project schema by importing initialize_database
    from app.database import initialize_database
    initialize_database(BENCH_DB_PATH)

    conn = sqlite3.connect(BENCH_DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    conn.row_factory = sqlite3.Row
    return conn


def _bulk_insert(conn: sqlite3.Connection, data: dict[str, Any]) -> tuple[int, int]:
    """Insert all benchmark rows in a single transaction. Returns (n_frames, n_obs)."""
    missions = data["missions"]
    frames = data["frames"]
    observations = data["observations"]

    with conn:
        # Missions
        conn.executemany(
            """
            INSERT OR IGNORE INTO missions
                (mission_id, drone_id, mission_date, timezone, source, note, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    m["mission_id"],
                    m["drone_id"],
                    m["mission_date"],
                    m["timezone"],
                    m["source"],
                    m["note"],
                    m["created_at"],
                )
                for m in missions
            ],
        )

        # Frames
        conn.executemany(
            """
            INSERT INTO frames
                (frame_id, mission_id, drone_id, timestamp, latitude, longitude,
                 altitude_m, zone, description, image_path, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    f["frame_id"],
                    f["mission_id"],
                    f["drone_id"],
                    f["timestamp"],
                    f["latitude"],
                    f["longitude"],
                    f["altitude_m"],
                    f["zone"],
                    f["description"],
                    f["image_path"],
                    f["created_at"],
                )
                for f in frames
            ],
        )

        # Observations
        conn.executemany(
            """
            INSERT INTO observations
                (observation_id, frame_id, object_type, track_id, color, activity, confidence)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    o["observation_id"],
                    o["frame_id"],
                    o["object_type"],
                    o["track_id"],
                    o["color"],
                    o["activity"],
                    o["confidence"],
                )
                for o in observations
            ],
        )

    return len(frames), len(observations)


# ---------------------------------------------------------------------------
# Query timing helpers
# ---------------------------------------------------------------------------

def _time_query(conn: sqlite3.Connection, sql: str, params: tuple, repetitions: int = REPETITIONS) -> dict[str, Any]:
    """Run a query WARMUP+repetitions times, return timing stats and row count."""
    # Warm-up
    for _ in range(WARMUP):
        rows = conn.execute(sql, params).fetchall()

    timings_ms: list[float] = []
    row_count = 0
    for _ in range(repetitions):
        t0 = time.perf_counter()
        rows = conn.execute(sql, params).fetchall()
        t1 = time.perf_counter()
        timings_ms.append((t1 - t0) * 1000)
        row_count = len(rows)

    return {
        "avg_ms": round(mean(timings_ms), 4),
        "median_ms": round(median(timings_ms), 4),
        "min_ms": round(min(timings_ms), 4),
        "max_ms": round(max(timings_ms), 4),
        "n_returned": row_count,
    }


def _explain_query_plan(conn: sqlite3.Connection, sql: str, params: tuple) -> list[str]:
    """Return the EXPLAIN QUERY PLAN output lines."""
    rows = conn.execute(f"EXPLAIN QUERY PLAN {sql}", params).fetchall()
    return [str(dict(r)) for r in rows]


# ---------------------------------------------------------------------------
# Correctness checks
# ---------------------------------------------------------------------------

def _correctness_checks(
    conn: sqlite3.Connection,
    n_frames_expected: int,
    n_obs_expected: int,
) -> dict[str, bool]:
    checks: dict[str, bool] = {}

    # 1. Frame count
    actual_frames = conn.execute(
        "SELECT COUNT(*) FROM frames WHERE mission_id LIKE 'BENCH-%'"
    ).fetchone()[0]
    checks["frame_count_correct"] = actual_frames == n_frames_expected

    # 2. Observation count
    actual_obs = conn.execute(
        """
        SELECT COUNT(*) FROM observations o
        JOIN frames f ON o.frame_id = f.frame_id
        WHERE f.mission_id LIKE 'BENCH-%'
        """
    ).fetchone()[0]
    checks["observation_count_correct"] = actual_obs == n_obs_expected

    # 3. All frame IDs unique
    distinct_frames = conn.execute(
        "SELECT COUNT(DISTINCT frame_id) FROM frames WHERE mission_id LIKE 'BENCH-%'"
    ).fetchone()[0]
    checks["frame_ids_unique"] = distinct_frames == n_frames_expected

    # 4. Every zone must return at least one frame. Checks every zone in ZONES
    #    individually — the random distribution over 4 zones guarantees coverage
    #    for all tested dataset sizes (>= 100 frames).
    zone_counts = {
        zone: conn.execute(
            "SELECT COUNT(*) FROM frames WHERE zone = ?",
            (zone,),
        ).fetchone()[0]
        for zone in ZONES
    }
    checks["all_zone_queries_return_rows"] = all(
        count > 0 for count in zone_counts.values()
    )

    # 5. Mission query returns nonzero for first mission
    cnt_m = conn.execute(
        "SELECT COUNT(*) FROM frames WHERE mission_id = ?", (MISSIONS[0],)
    ).fetchone()[0]
    checks["mission_query_nonzero"] = cnt_m > 0

    # 6. Observation–frame foreign key integrity (no orphan observations)
    orphans = conn.execute(
        """
        SELECT COUNT(*) FROM observations o
        LEFT JOIN frames f ON o.frame_id = f.frame_id
        WHERE f.frame_id IS NULL
        """
    ).fetchone()[0]
    checks["no_orphan_observations"] = orphans == 0

    return checks


def _prod_db_counts() -> dict[str, int]:
    """Read row counts from the production database (read-only)."""
    if not PROD_DB_PATH.exists():
        return {}
    conn = sqlite3.connect(f"file:{PROD_DB_PATH}?mode=ro", uri=True)
    counts = {}
    for table in ("missions", "frames", "observations", "alerts"):
        counts[table] = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    conn.close()
    return counts


# ---------------------------------------------------------------------------
# Main benchmark runner
# ---------------------------------------------------------------------------

def run_benchmark() -> dict[str, Any]:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    print("=" * 72)
    print("Drone Security Analyst — SQLite Scalability Benchmark")
    print(f"Python     : {sys.version.split()[0]}")
    print(f"SQLite     : {sqlite3.sqlite_version}")
    print(f"Seed       : {RANDOM_SEED}")
    print(f"Repetitions: {REPETITIONS} timed + {WARMUP} warm-up")
    print("=" * 72)

    # Capture production DB baseline
    prod_before = _prod_db_counts()
    print(f"\nProduction DB baseline: {prod_before}")

    all_results: list[dict[str, Any]] = []

    for n_frames in DATASET_SIZES:
        print(f"\n{'─' * 72}")
        print(f"Dataset: {n_frames:,} frames")
        print(f"{'─' * 72}")

        # 1. Generate data
        t_gen_start = time.perf_counter()
        data = generate_benchmark_data(n_frames, seed=RANDOM_SEED)
        t_gen_end = time.perf_counter()
        n_obs_expected = len(data["observations"])
        print(f"  Generated : {n_frames:,} frames, {n_obs_expected:,} observations  "
              f"({(t_gen_end - t_gen_start)*1000:.1f} ms)")

        # 2. Initialize fresh benchmark DB and insert
        conn = _init_bench_db()

        t_insert_start = time.perf_counter()
        n_frames_inserted, n_obs_inserted = _bulk_insert(conn, data)
        t_insert_end = time.perf_counter()
        insert_time_s = round(t_insert_end - t_insert_start, 4)
        print(f"  Inserted  : {n_frames_inserted:,} frames, {n_obs_inserted:,} observations  "
              f"in {insert_time_s:.4f}s")

        # 3. Retrieval queries
        # Pick representative parameters
        mid = MISSIONS[0]
        zone = ZONES[0]
        ts_start = BASE_TS.isoformat()
        ts_end = (BASE_TS + timedelta(hours=48)).isoformat()
        obj_type = OBJECT_TYPES[0]

        # Q1: frames by mission + timestamp range
        sql_q1 = (
            "SELECT * FROM frames WHERE mission_id = ? "
            "AND timestamp BETWEEN ? AND ? LIMIT 10000"
        )
        q1_result = _time_query(conn, sql_q1, (mid, ts_start, ts_end))
        q1_plan = _explain_query_plan(conn, sql_q1, (mid, ts_start, ts_end))

        # Q2: frames by zone + timestamp range
        sql_q2 = (
            "SELECT * FROM frames WHERE zone = ? "
            "AND timestamp BETWEEN ? AND ? LIMIT 10000"
        )
        q2_result = _time_query(conn, sql_q2, (zone, ts_start, ts_end))
        q2_plan = _explain_query_plan(conn, sql_q2, (zone, ts_start, ts_end))

        # Q3: observations by object_type + mission
        sql_q3 = (
            "SELECT o.* FROM observations o "
            "JOIN frames f ON o.frame_id = f.frame_id "
            "WHERE o.object_type = ? AND f.mission_id = ? LIMIT 10000"
        )
        q3_result = _time_query(conn, sql_q3, (obj_type, mid))
        q3_plan = _explain_query_plan(conn, sql_q3, (obj_type, mid))

        print(f"\n  Retrieval timings (avg ms / median ms / rows returned):")
        print(f"    Q1 mission+timestamp : {q1_result['avg_ms']:7.3f} ms / {q1_result['median_ms']:7.3f} ms / {q1_result['n_returned']:5d} rows")
        print(f"    Q2 zone+timestamp    : {q2_result['avg_ms']:7.3f} ms / {q2_result['median_ms']:7.3f} ms / {q2_result['n_returned']:5d} rows")
        print(f"    Q3 object_type+mission: {q3_result['avg_ms']:7.3f} ms / {q3_result['median_ms']:7.3f} ms / {q3_result['n_returned']:5d} rows")

        # 4. EXPLAIN QUERY PLAN — summarise index usage
        def _index_used(plan_lines: list[str], expected_idx: str) -> bool:
            return any(expected_idx in line for line in plan_lines)

        idx_q1 = _index_used(q1_plan, "idx_frames_mission_timestamp")
        idx_q2 = _index_used(q2_plan, "idx_frames_zone_timestamp")
        idx_q3_obs = _index_used(q3_plan, "idx_observations_object_track") or _index_used(q3_plan, "idx_observations_frame")

        print(f"\n  Index usage (EXPLAIN QUERY PLAN):")
        print(f"    Q1 uses idx_frames_mission_timestamp : {idx_q1}")
        print(f"    Q2 uses idx_frames_zone_timestamp    : {idx_q2}")
        print(f"    Q3 uses observations index           : {idx_q3_obs}")

        # 5. Correctness validation — data integrity checks first …
        checks = _correctness_checks(conn, n_frames_inserted, n_obs_inserted)
        # … then add index-usage checks so they appear in the same dict and
        # are included in all_ok.
        checks["q1_expected_index_used"] = idx_q1
        checks["q2_expected_index_used"] = idx_q2
        checks["q3_observation_index_used"] = idx_q3_obs
        # Evaluate all_ok AFTER every check has been added.
        all_ok = all(checks.values())
        print(f"\n  Correctness checks: {'ALL PASS' if all_ok else 'FAILURES DETECTED'}")
        for k, v in checks.items():
            status = "✓" if v else "✗"
            print(f"    {status}  {k}")

        conn.close()

        # Accumulate result record
        result = {
            "n_frames": n_frames,
            "n_observations": n_obs_expected,
            "generation_time_ms": round((t_gen_end - t_gen_start) * 1000, 2),
            "insertion_time_s": insert_time_s,
            "insertion_rate_frames_per_s": round(n_frames / insert_time_s, 1) if insert_time_s > 0 else None,
            "q1_mission_timestamp": {**q1_result, "index_used": idx_q1, "plan": q1_plan},
            "q2_zone_timestamp": {**q2_result, "index_used": idx_q2, "plan": q2_plan},
            "q3_object_type_mission": {**q3_result, "index_used": idx_q3_obs, "plan": q3_plan},
            "correctness": checks,
            "all_correctness_pass": all_ok,
        }
        all_results.append(result)

    # Verify production DB is untouched
    prod_after = _prod_db_counts()
    prod_unchanged = prod_before == prod_after
    print(f"\n{'=' * 72}")
    print(f"Production DB post-benchmark: {prod_after}")
    print(f"Production DB unchanged      : {prod_unchanged}")
    print("=" * 72)

    if not prod_unchanged:
        print("WARNING: Production DB row counts changed! This should not happen.")

    # Assemble final output
    output = {
        "benchmark_config": {
            "python_version": sys.version,
            "sqlite_version": sqlite3.sqlite_version,
            "random_seed": RANDOM_SEED,
            "dataset_sizes": DATASET_SIZES,
            "repetitions": REPETITIONS,
            "warmup_runs": WARMUP,
            "missions": MISSIONS,
            "zones": ZONES,
            "object_types": OBJECT_TYPES,
        },
        "production_db_baseline": prod_before,
        "production_db_post_run": prod_after,
        "production_db_unchanged": prod_unchanged,
        "results": all_results,
    }

    # Save JSON
    RESULTS_JSON.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(f"\nResults JSON : {RESULTS_JSON}")

    # Save CSV (one row per dataset size)
    csv_rows = []
    for r in all_results:
        csv_rows.append({
            "n_frames": r["n_frames"],
            "n_observations": r["n_observations"],
            "generation_time_ms": r["generation_time_ms"],
            "insertion_time_s": r["insertion_time_s"],
            "insertion_rate_frames_per_s": r["insertion_rate_frames_per_s"],
            "q1_avg_ms": r["q1_mission_timestamp"]["avg_ms"],
            "q1_median_ms": r["q1_mission_timestamp"]["median_ms"],
            "q1_n_returned": r["q1_mission_timestamp"]["n_returned"],
            "q1_index_used": r["q1_mission_timestamp"]["index_used"],
            "q2_avg_ms": r["q2_zone_timestamp"]["avg_ms"],
            "q2_median_ms": r["q2_zone_timestamp"]["median_ms"],
            "q2_n_returned": r["q2_zone_timestamp"]["n_returned"],
            "q2_index_used": r["q2_zone_timestamp"]["index_used"],
            "q3_avg_ms": r["q3_object_type_mission"]["avg_ms"],
            "q3_median_ms": r["q3_object_type_mission"]["median_ms"],
            "q3_n_returned": r["q3_object_type_mission"]["n_returned"],
            "q3_index_used": r["q3_object_type_mission"]["index_used"],
            "all_correctness_pass": r["all_correctness_pass"],
        })

    with RESULTS_CSV.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(csv_rows[0].keys()))
        writer.writeheader()
        writer.writerows(csv_rows)
    print(f"Results CSV  : {RESULTS_CSV}")

    # Print summary table
    print(f"\n{'─' * 72}")
    print(f"{'Frames':>8}  {'Obs':>8}  {'Insert(s)':>10}  {'Q1 avg':>8}  {'Q2 avg':>8}  {'Q3 avg':>8}  {'Pass':>5}")
    print(f"{'─' * 8}  {'─' * 8}  {'─' * 10}  {'─' * 8}  {'─' * 8}  {'─' * 8}  {'─' * 5}")
    for r in all_results:
        print(
            f"{r['n_frames']:>8,}  {r['n_observations']:>8,}  "
            f"{r['insertion_time_s']:>10.4f}  "
            f"{r['q1_mission_timestamp']['avg_ms']:>7.3f}ms  "
            f"{r['q2_zone_timestamp']['avg_ms']:>7.3f}ms  "
            f"{r['q3_object_type_mission']['avg_ms']:>7.3f}ms  "
            f"{'✓' if r['all_correctness_pass'] else '✗':>5}"
        )
    print(f"{'─' * 72}\n")

    return output


if __name__ == "__main__":
    run_benchmark()
