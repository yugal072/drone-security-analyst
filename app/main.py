"""Command-line entry point for the simulated drone security pipeline."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from app.database import DEFAULT_DB_PATH
from app.ingestion import ingest_mission, load_scenario
from app.repository import get_database_summary
from app.rules import count_vehicle_entries, detect_loitering, stored_alert_count

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SCENARIO = PROJECT_ROOT / "data" / "scenarios" / "demo_mission.json"
DEFAULT_ENTRY_TRACK = "vehicle_01"


def reset_database(db_path: str | Path) -> None:
    """Delete the SQLite file so the next run starts empty."""
    path = Path(db_path)
    for candidate in (path, Path(str(path) + "-wal"), Path(str(path) + "-shm")):
        if candidate.exists():
            candidate.unlink()


def run_pipeline(
    scenario_path: str | Path = DEFAULT_SCENARIO,
    db_path: str | Path = DEFAULT_DB_PATH,
    reset: bool = False,
    entry_track_id: str = DEFAULT_ENTRY_TRACK,
) -> dict[str, Any]:
    """Ingest one simulated scenario, run the loitering rule, and count vehicle entries."""
    if reset:
        reset_database(db_path)
    scenario = load_scenario(scenario_path)
    ingested = ingest_mission(scenario, db_path)
    mission_id = ingested["mission_id"]
    loitering_alerts = detect_loitering(mission_id, db_path)
    summary = get_database_summary(db_path)
    return {
        "mission_id": mission_id,
        "source": ingested["source"],
        "frames_ingested": summary["frames"],
        "observations_stored": summary["observations"],
        "alerts": stored_alert_count(mission_id, db_path),
        "loitering_alerts": loitering_alerts,
        "vehicle_entries": count_vehicle_entries(entry_track_id, db_path, mission_id),
    }


def format_summary(result: dict[str, Any]) -> str:
    """Build the stable text report printed by the command."""
    lines = [
        "Simulated scenario ingested. No vision model and no live drone were used.",
        f"mission_id: {result['mission_id']}",
        f"source: {result['source']}",
        f"frames_ingested: {result['frames_ingested']}",
        f"observations_stored: {result['observations_stored']}",
        f"alerts: {result['alerts']}",
    ]
    for alert in result["loitering_alerts"]:
        duration = float(alert["duration_seconds"])
        duration_text = str(int(duration)) if duration.is_integer() else str(duration)
        frames = ",".join(alert["evidence_frame_ids"])
        lines.append(
            "loitering: "
            f"track_id={alert['track_id']} "
            f"zone={alert['zone']} "
            f"start={alert['start_time']} "
            f"end={alert['end_time']} "
            f"duration_seconds={duration_text} "
            f"frames={frames}"
        )
    entries = result["vehicle_entries"]
    lines.append(
        "vehicle_entries: "
        f"track_id={entries['track_id']} "
        f"count={entries['entry_count']} "
        f"frames={','.join(entries['frame_ids'])}"
    )
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Ingest a simulated drone scenario, store it in SQLite, and run the security rules."
    )
    parser.add_argument(
        "--scenario",
        type=Path,
        default=DEFAULT_SCENARIO,
        help="Path to the scenario JSON file. Default: data/scenarios/demo_mission.json",
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=DEFAULT_DB_PATH,
        help="Path to the SQLite database. Default: data/drone_security.db",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Delete the database file before loading so this run starts empty.",
    )
    parser.add_argument(
        "--track-id",
        default=DEFAULT_ENTRY_TRACK,
        help="Simulated vehicle track_id used for the entry count. Default: vehicle_01",
    )
    return parser


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    result = run_pipeline(args.scenario, args.db, reset=args.reset, entry_track_id=args.track_id)
    print(format_summary(result))


if __name__ == "__main__":
    main()
