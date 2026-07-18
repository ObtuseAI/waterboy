"""League-pack registry and strict dispatcher."""

from __future__ import annotations

from collections.abc import Callable

from universal_sports_engine.core.types import GameResult, UnknownLeagueError
from universal_sports_engine.league_packs.baseball import MLB, simulate_mlb
from universal_sports_engine.league_packs.basketball import CONFIGS as BASKETBALL_CONFIGS
from universal_sports_engine.league_packs.basketball import simulate_basketball
from universal_sports_engine.league_packs.common import LeagueIdentity
from universal_sports_engine.league_packs.football import CONFIGS as FOOTBALL_CONFIGS
from universal_sports_engine.league_packs.football import simulate_football
from universal_sports_engine.league_packs.hockey import NHL, simulate_nhl

Simulator = Callable[[int, float, float], GameResult]


def league_identities() -> tuple[LeagueIdentity, ...]:
    """Return every supported league in stable order."""

    basketball = tuple(config.identity for config in BASKETBALL_CONFIGS.values())
    football = tuple(config.identity for config in FOOTBALL_CONFIGS.values())
    return (MLB, *basketball, *football, NHL)


def league_ids() -> tuple[str, ...]:
    return tuple(identity.league_id for identity in league_identities())


def simulator_for(league: str) -> Simulator:
    """Resolve a simulator or fail explicitly with the supported set."""

    normalized = league.strip().lower()
    if normalized == "mlb":
        return simulate_mlb
    if normalized in BASKETBALL_CONFIGS:
        return lambda seed, home, away: simulate_basketball(normalized, seed, home, away)
    if normalized in FOOTBALL_CONFIGS:
        return lambda seed, home, away: simulate_football(normalized, seed, home, away)
    if normalized == "nhl":
        return simulate_nhl
    raise UnknownLeagueError(
        f"Unknown league {league!r}; supported leagues: {', '.join(league_ids())}"
    )
