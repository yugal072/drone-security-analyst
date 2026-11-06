"""Stateful Context Manager for tracking object and mission histories across observations."""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import Any

from app.context.models import MissionContext, ObservationEpisode, TrackContext
from app.database import DEFAULT_DB_PATH
from app.repository import get_alerts, list_observations

logger = logging.getLogger(__name__)

# Continuity boundary consistent with security rules
MAX_EPISODE_GAP_SECONDS: float = 45.0


def parse_iso_timestamp(timestamp_str: str) -> datetime:
    """Parse and validate an ISO 8601 timestamp with mandatory timezone information."""
    if not isinstance(timestamp_str, str) or not timestamp_str.strip():
        raise ValueError(f"Timestamp must be a non-empty string, got: {timestamp_str!r}")
    try:
        dt = datetime.fromisoformat(timestamp_str)
    except ValueError as exc:
        raise ValueError(f"Invalid ISO 8601 timestamp string: {timestamp_str!r}") from exc
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError(f"Timestamp is missing required timezone offset: {timestamp_str!r}")
    return dt


class ContextManager:
    """Maintains object histories, observation episodes, and mission context.
    
    This manager provides an in-memory working representation of temporal context
    reconstructed faithfully from SQLite or ingested stream-by-stream.
    
    Core Principles:
    1. Only accepts observations with trusted track_id (simulated ground truth).
    2. VLM image-scoped detections are explicitly rejected from persistent tracking.
    3. Handles out-of-order or invalid observations strictly.
    4. Separates distinct missions even if track_id strings collide.
    """

    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = Path(db_path) if db_path is not None else DEFAULT_DB_PATH
        # Key: (mission_id, track_id) -> list of raw observation dicts sorted chronologically
        self._track_observations: dict[tuple[str, str], list[dict[str, Any]]] = {}
        # Key: mission_id -> list of raw observation dicts across all tracks
        self._mission_observations: dict[str, list[dict[str, Any]]] = {}

    def add_observation(self, observation: dict[str, Any]) -> None:
        """Add a single structured observation into context.
        
        Expected fields:
            - mission_id (str)
            - track_id (str)
            - object_type (str)
            - timestamp (str, ISO 8601 with tz)
            - zone (str)
            - activity (str)
            - frame_id (str)
        """
        if not isinstance(observation, dict):
            raise ValueError("Observation must be a dictionary.")

        mission_id = observation.get("mission_id")
        if not mission_id or not isinstance(mission_id, str):
            raise ValueError("Observation missing required string field 'mission_id'.")

        track_id = observation.get("track_id")
        if not track_id or not isinstance(track_id, str):
            raise ValueError("Observation missing required string field 'track_id'.")

        # Explicit safeguard against VLM detection pollution
        if observation.get("is_vlm_detection") or observation.get("detection_id") or "visual_evidence" in observation:
            raise ValueError(
                f"VLM detections cannot be treated as persistent tracks without a re-identification tracker: {observation}"
            )

        timestamp_str = observation.get("timestamp")
        obs_dt = parse_iso_timestamp(timestamp_str)

        key = (mission_id, track_id)
        existing = self._track_observations.setdefault(key, [])

        # Check chronology
        if existing:
            last_dt = parse_iso_timestamp(existing[-1]["timestamp"])
            if obs_dt < last_dt:
                raise ValueError(
                    f"Out-of-order observation detected for track {track_id}: "
                    f"new timestamp {timestamp_str} is earlier than previous {existing[-1]['timestamp']}"
                )

        # Store normalized observation copy
        normalized_obs = dict(observation)
        existing.append(normalized_obs)
        self._mission_observations.setdefault(mission_id, []).append(normalized_obs)

    def load_from_database(self, mission_id: str | None = None) -> None:
        """Reconstruct in-memory context from existing SQLite observations and frames.
        
        Survives application restarts by querying list_observations() from repository.
        """
        observations = list_observations(mission_id=mission_id, db_path=self.db_path)
        for obs in observations:
            # Ensure observations have required mission_id and track_id
            if obs.get("mission_id") and obs.get("track_id"):
                self.add_observation(obs)

    def get_track_context(self, mission_id: str, track_id: str) -> TrackContext | None:
        """Retrieve aggregated lifecycle context for a specific track within a mission."""
        key = (mission_id, track_id)
        obs_list = self._track_observations.get(key)
        if not obs_list:
            return None

        # Sort just in case
        sorted_obs = sorted(obs_list, key=lambda o: parse_iso_timestamp(o["timestamp"]))

        first_seen = sorted_obs[0]["timestamp"]
        last_seen = sorted_obs[-1]["timestamp"]
        object_type = sorted_obs[0]["object_type"]
        last_zone = sorted_obs[-1]["zone"]
        current_activity = sorted_obs[-1]["activity"]

        frame_ids: list[str] = []
        observed_activities: list[str] = []
        observed_zones: list[str] = []

        for o in sorted_obs:
            fid = o.get("frame_id")
            if fid and fid not in frame_ids:
                frame_ids.append(fid)
            act = o.get("activity")
            if act and act not in observed_activities:
                observed_activities.append(act)
            z = o.get("zone")
            if z and z not in observed_zones:
                observed_zones.append(z)

        episodes = self._build_episodes(mission_id, track_id, sorted_obs)

        return TrackContext(
            mission_id=mission_id,
            track_id=track_id,
            object_type=object_type,
            first_seen=first_seen,
            last_seen=last_seen,
            last_zone=last_zone,
            observation_count=len(sorted_obs),
            frame_ids=frame_ids,
            observed_activities=observed_activities,
            observed_zones=observed_zones,
            current_activity=current_activity,
            episodes=episodes,
        )

    def get_mission_context(self, mission_id: str) -> MissionContext:
        """Aggregate mission-level context including tracks, episodes, and alert summaries."""
        track_keys = [k for k in self._track_observations.keys() if k[0] == mission_id]
        
        tracks: dict[str, TrackContext] = {}
        all_episodes: list[ObservationEpisode] = []
        all_timestamps: list[datetime] = []

        for m_id, t_id in track_keys:
            ctx = self.get_track_context(m_id, t_id)
            if ctx:
                tracks[t_id] = ctx
                all_episodes.extend(ctx.episodes)
                all_timestamps.append(parse_iso_timestamp(ctx.first_seen))
                all_timestamps.append(parse_iso_timestamp(ctx.last_seen))

        first_observed = min(all_timestamps).isoformat() if all_timestamps else None
        last_observed = max(all_timestamps).isoformat() if all_timestamps else None

        # Fetch alerts if available in database
        alerts = []
        try:
            alerts = get_alerts(mission_id=mission_id, db_path=self.db_path)
        except Exception as exc:
            logger.debug("Could not fetch alerts for mission %s: %s", mission_id, exc)

        return MissionContext(
            mission_id=mission_id,
            first_observed=first_observed,
            last_observed=last_observed,
            track_count=len(tracks),
            tracks=tracks,
            episode_summaries=all_episodes,
            alert_summaries=alerts,
        )

    def _build_episodes(
        self,
        mission_id: str,
        track_id: str,
        sorted_obs: list[dict[str, Any]],
    ) -> list[ObservationEpisode]:
        """Group observations into contiguous episodes based on activity, zone, and time continuity."""
        if not sorted_obs:
            return []

        episodes: list[ObservationEpisode] = []
        current_batch: list[dict[str, Any]] = [sorted_obs[0]]

        for obs in sorted_obs[1:]:
            prev = current_batch[-1]
            prev_dt = parse_iso_timestamp(prev["timestamp"])
            curr_dt = parse_iso_timestamp(obs["timestamp"])
            gap_seconds = (curr_dt - prev_dt).total_seconds()

            same_activity = obs["activity"] == prev["activity"]
            same_zone = obs["zone"] == prev["zone"]
            within_gap = gap_seconds <= MAX_EPISODE_GAP_SECONDS

            if same_activity and same_zone and within_gap:
                current_batch.append(obs)
            else:
                episodes.append(self._create_episode_from_batch(mission_id, track_id, current_batch))
                current_batch = [obs]

        if current_batch:
            episodes.append(self._create_episode_from_batch(mission_id, track_id, current_batch))

        return episodes

    def _create_episode_from_batch(
        self,
        mission_id: str,
        track_id: str,
        batch: list[dict[str, Any]],
    ) -> ObservationEpisode:
        start_time = batch[0]["timestamp"]
        end_time = batch[-1]["timestamp"]
        start_dt = parse_iso_timestamp(start_time)
        end_dt = parse_iso_timestamp(end_time)
        duration_seconds = max(0.0, (end_dt - start_dt).total_seconds())

        frame_ids: list[str] = []
        for o in batch:
            fid = o.get("frame_id")
            if fid and fid not in frame_ids:
                frame_ids.append(fid)

        return ObservationEpisode(
            mission_id=mission_id,
            track_id=track_id,
            object_type=batch[0]["object_type"],
            zone=batch[0]["zone"],
            activity=batch[0]["activity"],
            start_time=start_time,
            end_time=end_time,
            duration_seconds=duration_seconds,
            frame_ids=frame_ids,
            observation_count=len(batch),
        )

