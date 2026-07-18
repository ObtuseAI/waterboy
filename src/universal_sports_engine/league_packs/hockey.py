"""Shift/shot/game simulation for the NHL pack."""

from __future__ import annotations

from universal_sports_engine.core.rng import unit
from universal_sports_engine.core.types import EventDraft, GameResult, Phase, payload
from universal_sports_engine.league_packs.common import (
    LeagueIdentity,
    draft_event,
    finalize_result,
)

NHL = LeagueIdentity("nhl", "National Hockey League", "ice_invasion", "nhl-2025-26.2", 2025)


def simulate_nhl(seed: int, home_strength: float, away_strength: float) -> GameResult:
    """Simulate regulation shifts, shots, overtime, and a shootout if needed."""

    drafts: list[EventDraft] = []
    scores = {"home": 0, "away": 0}
    shifts = 120
    for shift in range(shifts):
        side = "home" if shift % 2 == 0 else "away"
        strength = home_strength * 1.02 if side == "home" else away_strength
        shot_probability = min(0.78, max(0.30, 0.52 * strength))
        clock_ms = round((shift + 1) / shifts * 3_600_000)
        if unit(seed, "nhl", "shot", shift) < shot_probability:
            goal_probability = min(0.20, max(0.04, 0.095 * strength))
            goal = unit(seed, "nhl", "goal", shift) < goal_probability
            if goal:
                scores[side] += 1
            drafts.append(
                draft_event(
                    clock_ms,
                    Phase.APPLY,
                    "shot",
                    side,
                    payload(
                        shift=shift,
                        goal=goal,
                        home_score=scores["home"],
                        away_score=scores["away"],
                    ),
                ),
            )
        if (shift + 1) % 40 == 0:
            drafts.append(
                draft_event(
                    clock_ms,
                    Phase.PUBLISH,
                    "period_complete",
                    "official",
                    payload(
                        period=(shift + 1) // 40,
                        home_score=scores["home"],
                        away_score=scores["away"],
                    ),
                ),
            )
    overtime = scores["home"] == scores["away"]
    if overtime:
        overtime_winner = "home" if unit(seed, "nhl", "overtime") < 0.54 else "away"
        scores[overtime_winner] += 1
        drafts.append(
            draft_event(
                3_900_000,
                Phase.RESOLVE,
                "overtime_goal_or_shootout",
                overtime_winner,
                payload(home_score=scores["home"], away_score=scores["away"]),
            )
        )
    return finalize_result(
        NHL,
        scores["home"],
        scores["away"],
        seed,
        tuple(drafts),
        home_strength,
        away_strength,
    )
