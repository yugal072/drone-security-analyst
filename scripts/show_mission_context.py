"""Display reconstructed mission and track context from SQLite."""

from __future__ import annotations

import sys
from pathlib import Path

# Add project root to sys.path
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.context.manager import ContextManager
from app.database import DEFAULT_DB_PATH


def main() -> None:
    db_path = DEFAULT_DB_PATH
    if not db_path.exists():
        print(f"Error: Database not found at {db_path}", file=sys.stderr)
        sys.exit(1)

    mission_id = "MISSION-001"
    ctx_mgr = ContextManager(db_path=db_path)
    ctx_mgr.load_from_database(mission_id=mission_id)
    mission_ctx = ctx_mgr.get_mission_context(mission_id=mission_id)

    print("=" * 65)
    print(f"MISSION CONTEXT RECONSTRUCTION: {mission_id}")
    print("=" * 65)
    print(f"First Observed: {mission_ctx.first_observed}")
    print(f"Last Observed:  {mission_ctx.last_observed}")
    print(f"Total Tracks:   {mission_ctx.track_count}")
    print(f"Active Alerts:  {len(mission_ctx.alert_summaries)}")
    print("-" * 65)

    for track_id, track in sorted(mission_ctx.tracks.items()):
        print(f"\n{track_id} ({track.object_type}):")
        print(f"    observations: {track.observation_count}")
        print(f"    first_seen:   {track.first_seen}")
        print(f"    last_seen:    {track.last_seen}")
        print(f"    zones:        {', '.join(track.observed_zones)}")
        print(f"    activities:   {', '.join(track.observed_activities)}")
        print(f"    current_act:  {track.current_activity}")
        print(f"    frames:       {', '.join(track.frame_ids)}")
        
        # Display episodes
        print("    episodes:")
        for ep in track.episodes:
            dur_str = f"{int(ep.duration_seconds)}s" if ep.duration_seconds.is_integer() else f"{ep.duration_seconds:.1f}s"
            print(
                f"      - {ep.activity} in {ep.zone}: {dur_str} "
                f"({ep.observation_count} obs: {', '.join(ep.frame_ids)})"
            )

    if mission_ctx.alert_summaries:
        print("\n" + "-" * 65)
        print("Alerts:")
        for a in mission_ctx.alert_summaries:
            print(
                f"  - [{a['severity'].upper()}] {a['event_type']} by {a.get('track_id')} "
                f"in {a['zone']} ({a.get('duration_seconds')}s) - status: {a['status']}"
            )
    print("=" * 65)


if __name__ == "__main__":
    main()

