"""Possession-level basketball family with distinct league packs."""

from __future__ import annotations

from dataclasses import dataclass

from universal_sports_engine.core.rng import choice, normal
from universal_sports_engine.core.types import EventDraft, GameResult, Phase, payload
from universal_sports_engine.league_packs.common import (
    LeagueIdentity,
    draft_event,
    finalize_result,
)


@dataclass(frozen=True, slots=True)
class BasketballConfig:
    identity: LeagueIdentity
    team_possessions: int
    possession_sd: float
    outcome_weights: tuple[float, ...]
    game_minutes: int
    home_outcome_shift: float


CONFIGS = {
    "nba": BasketballConfig(
        LeagueIdentity(
            "nba",
            "National Basketball Association",
            "court_invasion",
            "nba-2025-26.2",
            2025,
        ),
        99,
        4.5,
        (0.13, 0.34, 0.07, 0.29, 0.17),
        48,
        0.009,
    ),
    "wnba": BasketballConfig(
        LeagueIdentity(
            "wnba",
            "Women's National Basketball Association",
            "court_invasion",
            "wnba-2026.2",
            2026,
        ),
        80,
        4.0,
        (0.16, 0.34, 0.09, 0.29, 0.12),
        40,
        0.0075,
    ),
    "ncaambb": BasketballConfig(
        LeagueIdentity(
            "ncaambb",
            "NCAA Men's Basketball",
            "court_invasion",
            "ncaambb-2025-26.2",
            2025,
        ),
        69,
        5.0,
        (0.18, 0.34, 0.09, 0.28, 0.11),
        40,
        0.013,
    ),
}

OUTCOMES = ("turnover", "empty", "free_throw", "two_pointer", "three_pointer")
POINTS = (0, 0, 1, 2, 3)


def _weights(
    config: BasketballConfig,
    strength: float,
    outcome_shift: float,
) -> tuple[float, ...]:
    delta = max(-0.06, min(0.06, (strength - 1.0) * 0.10 + outcome_shift))
    return (
        config.outcome_weights[0],
        config.outcome_weights[1] - delta,
        config.outcome_weights[2],
        config.outcome_weights[3] + delta * 0.65,
        config.outcome_weights[4] + delta * 0.35,
    )


def simulate_basketball(
    league: str,
    seed: int,
    home_strength: float,
    away_strength: float,
) -> GameResult:
    """Simulate a regulation game plus deterministic overtime possessions."""

    config = CONFIGS[league]
    possessions_per_team = max(
        40,
        round(normal(seed, config.team_possessions, config.possession_sd, league, "pace")),
    )
    drafts: list[EventDraft] = []
    scores = {"home": 0, "away": 0}
    total_possessions = possessions_per_team * 2
    clock_total_ms = config.game_minutes * 60_000
    possession = 0
    overtime = 0
    while possession < total_possessions or scores["home"] == scores["away"]:
        if possession >= total_possessions:
            overtime += 1
            if overtime > 8:
                side = "home" if possession % 2 == 0 else "away"
                scores[side] += 1
                drafts.append(
                    draft_event(
                    clock_total_ms + overtime * 300_000,
                    Phase.RESOLVE,
                    "administrative_tie_break",
                    side,
                    payload(points=1, overtime=overtime),
                    )
                )
                break
            total_possessions += 20
        side = "home" if possession % 2 == 0 else "away"
        strength = home_strength if side == "home" else away_strength
        outcome_shift = config.home_outcome_shift if side == "home" else 0.0
        outcome_index = choice(
            seed,
            _weights(config, strength, outcome_shift),
            league,
            "possession",
            possession,
        )
        points = POINTS[outcome_index]
        scores[side] += points
        regulation_fraction = min(1.0, (possession + 1) / max(1, possessions_per_team * 2))
        clock_ms = round(regulation_fraction * clock_total_ms) + overtime * 300_000
        drafts.append(
            draft_event(
                clock_ms,
                Phase.APPLY,
                "possession",
                side,
                payload(
                    possession=possession,
                    outcome=OUTCOMES[outcome_index],
                    points=points,
                    overtime=overtime,
                    home_score=scores["home"],
                    away_score=scores["away"],
                ),
            ),
        )
        possession += 1
    drafts.append(
        draft_event(
            drafts[-1].clock_ms,
            Phase.PUBLISH,
            "game_complete",
            "official",
            payload(
                home_score=scores["home"],
                away_score=scores["away"],
                overtime=overtime,
            ),
        )
    )
    return finalize_result(
        config.identity,
        scores["home"],
        scores["away"],
        seed,
        tuple(drafts),
        home_strength,
        away_strength,
    )
