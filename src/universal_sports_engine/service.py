"""Application service for schedules, projections, and hypothetical games."""

from __future__ import annotations

import hashlib
from dataclasses import asdict
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any

from universal_sports_engine.data.espn import EspnScoreboardClient
from universal_sports_engine.data.models import GameRecord
from universal_sports_engine.data.pipeline import SportsDataPipeline
from universal_sports_engine.data.store import SportsDataStore
from universal_sports_engine.dumbmoney import DumbMoneyForecastExporter
from universal_sports_engine.league_packs.registry import (
    league_identities,
    normalize_league_id,
)
from universal_sports_engine.projection import PROJECTION_MODEL_VERSION, ProjectionEngine

LEAGUE_PRESENTATION = {
    "mlb": {"short_name": "MLB", "accent": "coral"},
    "nfl": {"short_name": "NFL", "accent": "amber"},
    "ncaaf": {"short_name": "NCAAF", "accent": "gold"},
    "nba": {"short_name": "NBA", "accent": "violet"},
    "wnba": {"short_name": "WNBA", "accent": "rose"},
    "ncaambb": {"short_name": "NCAAM", "accent": "cyan"},
    "nhl": {"short_name": "NHL", "accent": "ice"},
}
LEAGUE_ORDER = ("mlb", "nfl", "ncaaf", "nba", "wnba", "ncaambb", "nhl")
NON_CLUB_TEAM_IDS = {"mlb": {"AL", "NL"}}


def _stable_game_seed(base_seed: int, game_id: str) -> int:
    digest = hashlib.blake2b(game_id.encode(), digest_size=8, person=b"USE-WEEK").digest()
    return base_seed + int.from_bytes(digest, "big") % 1_000_000_000


def _logical_key(game: GameRecord) -> tuple[str, str, str, str]:
    return game.league, game.start_time, game.home_team_id, game.away_team_id


def _record_priority(game: GameRecord) -> tuple[int, int, str]:
    return (
        int(game.source == "espn_public_scoreboard"),
        {"final": 3, "in_progress": 2, "scheduled": 1}.get(game.status, 0),
        game.observed_at,
    )


def _deduplicate(games: tuple[GameRecord, ...]) -> tuple[GameRecord, ...]:
    selected: dict[tuple[str, str, str, str], GameRecord] = {}
    for game in games:
        key = _logical_key(game)
        incumbent = selected.get(key)
        if incumbent is None or _record_priority(game) > _record_priority(incumbent):
            selected[key] = game
    return tuple(sorted(selected.values(), key=lambda game: (game.start_time, game.game_id)))


class SportsEngineService:
    """Cohesive, framework-neutral facade used by the CLI and web API."""

    def __init__(
        self,
        store: SportsDataStore,
        pipeline: SportsDataPipeline,
        projections: ProjectionEngine,
    ) -> None:
        self.store = store
        self.pipeline = pipeline
        self.projections = projections
        self.dumbmoney = DumbMoneyForecastExporter(store, projections)

    @classmethod
    def from_paths(cls, data_path: Path, cache_dir: Path) -> SportsEngineService:
        store = SportsDataStore(data_path)
        client = EspnScoreboardClient(cache_dir)
        return cls(store, SportsDataPipeline(store, client), ProjectionEngine(store))

    def leagues(self) -> list[dict[str, Any]]:
        identities = {identity.league_id: identity for identity in league_identities()}
        output: list[dict[str, Any]] = []
        for league in LEAGUE_ORDER:
            identity = identities[league]
            output.append(
                {
                    **asdict(identity),
                    **LEAGUE_PRESENTATION[league],
                    "aliases": {
                        "wnba": ["wba"],
                        "ncaambb": ["ncaam", "ncaamb"],
                    }.get(league, []),
                }
            )
        return output

    def teams(self, league: str) -> list[dict[str, Any]]:
        normalized = normalize_league_id(league)
        excluded = NON_CLUB_TEAM_IDS.get(normalized, set())
        return [
            asdict(team)
            for team in self.store.teams(normalized)
            if team.team_id not in excluded
        ]

    def refresh_current_week(
        self,
        *,
        start: date | None = None,
        days: int = 7,
        force: bool = False,
    ) -> dict[str, Any]:
        results = self.pipeline.refresh_current_week(start=start, days=days, force=force)
        return {
            "status": "ok" if all(result.status == "ok" for result in results) else "partial",
            "results": [asdict(result) for result in results],
            "remote_writes": 0,
            "data_contract": "read_only_public_scoreboard",
        }

    def week(
        self,
        *,
        start: date | None = None,
        days: int = 7,
        league: str | None = None,
        simulations: int = 2_000,
        seed: int = 20_260_726,
    ) -> dict[str, Any]:
        if not 1 <= days <= 14:
            raise ValueError(f"days must be within [1, 14]: {days}")
        if not 100 <= simulations <= 20_000:
            raise ValueError(f"simulations must be within [100, 20000]: {simulations}")
        window_start = start or datetime.now(UTC).date()
        window_end = window_start + timedelta(days=days)
        start_iso = datetime.combine(window_start, time.min, UTC).isoformat()
        end_iso = datetime.combine(window_end, time.min, UTC).isoformat()
        normalized_league = normalize_league_id(league) if league else None
        games = _deduplicate(
            self.store.games_between(start_iso, end_iso, league=normalized_league)
        )
        contexts = {
            league_id: self.projections.prepare_context(league_id)
            for league_id in sorted({game.league for game in games if game.status == "scheduled"})
        }
        rows: list[dict[str, Any]] = []
        for game in games:
            projection = None
            if game.status == "scheduled":
                projection = self.projections.project_game(
                    game,
                    simulations=simulations,
                    seed=_stable_game_seed(seed, game.game_id),
                    context=contexts[game.league],
                )
            rows.append(
                {
                    "game": asdict(game),
                    "projection": asdict(projection) if projection is not None else None,
                }
            )
        by_league = {
            league_id: sum(row["game"]["league"] == league_id for row in rows)
            for league_id in LEAGUE_ORDER
        }
        return {
            "window": {
                "start": window_start.isoformat(),
                "end_exclusive": window_end.isoformat(),
                "days": days,
                "label": "rolling_current_week",
            },
            "generated_at": datetime.now(UTC).isoformat(),
            "games": rows,
            "counts_by_league": by_league,
            "simulations_per_projection": simulations,
            "evidence_status": "simulation_outputs_not_certified_forecasts",
        }

    def hypothetical(
        self,
        *,
        league: str,
        home_team_id: str,
        away_team_id: str,
        home_team_name: str | None = None,
        away_team_name: str | None = None,
        neutral_site: bool = False,
        simulations: int = 10_000,
        seed: int = 20_260_726,
    ) -> dict[str, Any]:
        projection = self.projections.project(
            league,
            home_team_id,
            away_team_id,
            home_team_name=home_team_name,
            away_team_name=away_team_name,
            neutral_site=neutral_site,
            simulations=simulations,
            seed=seed,
        )
        return asdict(projection)

    def dumbmoney_forecast(
        self,
        *,
        game_id: str,
        as_of: datetime,
        draws: int = 5_000,
        seed: int = 20_260_726,
        champion_id: str = "waterboy.projection-incumbent",
        champion_version: str = PROJECTION_MODEL_VERSION,
        fidelity: str = "F0",
        valid_for_seconds: int = 900,
    ) -> dict[str, Any]:
        """Export a candidate-only, point-in-time DumbMoney forecast envelope."""

        envelope = self.dumbmoney.export(
            game_id,
            as_of=as_of,
            draws=draws,
            seed=seed,
            champion_id=champion_id,
            champion_version=champion_version,
            fidelity=fidelity,
            valid_for=timedelta(seconds=valid_for_seconds),
        )
        return envelope.as_dict()

    def health(self) -> dict[str, Any]:
        database = self.store.health()
        return {
            "status": "healthy" if database["integrity"] == "ok" else "degraded",
            "engine_name": "Waterboy",
            "engine_version": "0.4.0",
            "database": database,
            "candidate_only": True,
            "execution_authority": False,
            "order_authority": False,
            "capital_authority": False,
            "remote_writes": False,
            "supported_leagues": list(LEAGUE_ORDER),
        }
