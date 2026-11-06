"""Domain models for object context, observation episodes, and mission history."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass
class ObservationEpisode:
    """A contiguous period during which a track was observed with constant activity and zone.
    
    An episode breaks when:
    1. The object's activity changes (e.g., from 'standing' to 'walking').
    2. The object's zone changes (e.g., from 'main_gate' to 'perimeter_east').
    3. The time gap between consecutive observations exceeds MAX_EPISODE_GAP_SECONDS (45.0s).
    """

    mission_id: str
    track_id: str
    object_type: str
    zone: str
    activity: str
    start_time: str
    end_time: str
    duration_seconds: float
    frame_ids: list[str] = field(default_factory=list)
    observation_count: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "mission_id": self.mission_id,
            "track_id": self.track_id,
            "object_type": self.object_type,
            "zone": self.zone,
            "activity": self.activity,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "duration_seconds": self.duration_seconds,
            "frame_ids": list(self.frame_ids),
            "observation_count": self.observation_count,
        }


@dataclass
class TrackContext:
    """Accumulated temporal history and lifecycle state of a trusted track within a mission."""

    mission_id: str
    track_id: str
    object_type: str
    first_seen: str
    last_seen: str
    last_zone: str
    observation_count: int = 0
    frame_ids: list[str] = field(default_factory=list)
    observed_activities: list[str] = field(default_factory=list)
    observed_zones: list[str] = field(default_factory=list)
    current_activity: str = ""
    episodes: list[ObservationEpisode] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "mission_id": self.mission_id,
            "track_id": self.track_id,
            "object_type": self.object_type,
            "first_seen": self.first_seen,
            "last_seen": self.last_seen,
            "last_zone": self.last_zone,
            "observation_count": self.observation_count,
            "frame_ids": list(self.frame_ids),
            "observed_activities": list(self.observed_activities),
            "observed_zones": list(self.observed_zones),
            "current_activity": self.current_activity,
            "episodes": [ep.to_dict() for ep in self.episodes],
        }


@dataclass
class MissionContext:
    """Mission-level rollup aggregating all tracked objects, observation episodes, and alerts."""

    mission_id: str
    first_observed: str | None = None
    last_observed: str | None = None
    track_count: int = 0
    tracks: dict[str, TrackContext] = field(default_factory=dict)
    episode_summaries: list[ObservationEpisode] = field(default_factory=list)
    alert_summaries: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "mission_id": self.mission_id,
            "first_observed": self.first_observed,
            "last_observed": self.last_observed,
            "track_count": self.track_count,
            "tracks": {t_id: ctx.to_dict() for t_id, ctx in self.tracks.items()},
            "episode_summaries": [ep.to_dict() for ep in self.episode_summaries],
            "alert_summaries": [dict(a) for a in self.alert_summaries],
        }

