"""Typed records shared by sports data sources, storage, and projection."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class GameRecord:
    """One source-backed game observation.

    Scores are populated only for completed or in-progress games. Scheduled
    records never receive synthetic scores in the data layer.
    """

    game_id: str
    league: str
    season: int | None
    start_time: str
    status: str
    home_team_id: str
    away_team_id: str
    home_name: str
    away_name: str
    home_score: int | None
    away_score: int | None
    neutral_site: bool
    venue: str | None
    source: str
    source_url: str
    observed_at: str
    payload_hash: str


@dataclass(frozen=True, slots=True)
class GameObservationRevision:
    """One immutable, content-addressed revision of a game observation."""

    revision_id: str
    game: GameRecord


@dataclass(frozen=True, slots=True)
class TeamRecord:
    league: str
    team_id: str
    display_name: str
    games: int
    last_game_at: str | None


@dataclass(frozen=True, slots=True)
class IngestResult:
    source: str
    league: str
    window_start: str
    window_end: str
    fetched: int
    stored: int
    status: str
    observed_at: str
    error: str | None = None
