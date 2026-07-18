"""Pitch/plate-appearance/inning simulation for the MLB pack."""

from __future__ import annotations

from dataclasses import dataclass

from universal_sports_engine.core.rng import choice, unit
from universal_sports_engine.core.types import EventDraft, GameResult, Phase, payload
from universal_sports_engine.league_packs.common import (
    LeagueIdentity,
    draft_event,
    finalize_result,
)

MLB = LeagueIdentity("mlb", "Major League Baseball", "bat_and_ball", "mlb-2026.2", 2026)


@dataclass(frozen=True, slots=True)
class BaseballConfig:
    innings: int
    outcome_weights: tuple[float, ...]
    outcome_names: tuple[str, ...]
    home_outcome_shift: float


CONFIG = BaseballConfig(
    innings=9,
    outcome_weights=(0.693, 0.083, 0.137, 0.047, 0.005, 0.035),
    outcome_names=("out", "walk", "single", "double", "triple", "home_run"),
    home_outcome_shift=0.010,
)


def _adjusted_weights(
    config: BaseballConfig,
    strength: float,
    outcome_shift: float,
) -> tuple[float, ...]:
    delta = max(-0.08, min(0.08, (strength - 1.0) * 0.08 + outcome_shift))
    return (
        config.outcome_weights[0] - delta,
        config.outcome_weights[1],
        config.outcome_weights[2] + delta * 0.50,
        config.outcome_weights[3] + delta * 0.25,
        config.outcome_weights[4],
        config.outcome_weights[5] + delta * 0.25,
    )


def _advance(
    outcome: str,
    bases: tuple[bool, bool, bool],
    seed: int,
    labels: tuple[str | int, ...],
) -> tuple[tuple[bool, bool, bool], int, int]:
    first, second, third = bases
    if outcome == "out":
        return bases, 0, 1
    if outcome == "walk":
        runs = int(first and second and third)
        return (True, first or second, (second and first) or third), runs, 0
    if outcome == "single":
        second_scores = second and unit(seed, *labels, "second_scores") < 0.72
        third_scores = third
        new_third = (second and not second_scores) or (
            first and unit(seed, *labels, "first_to_third") < 0.28
        )
        return (True, first, new_third), int(second_scores) + int(third_scores), 0
    if outcome == "double":
        first_scores = first and unit(seed, *labels, "first_scores") < 0.52
        runs = int(second) + int(third) + int(first_scores)
        return (False, True, first and not first_scores), runs, 0
    if outcome == "triple":
        return (False, False, True), int(first) + int(second) + int(third), 0
    if outcome == "home_run":
        return (False, False, False), 1 + int(first) + int(second) + int(third), 0
    raise ValueError(f"Unknown baseball outcome: {outcome}")


def simulate_mlb(seed: int, home_strength: float, away_strength: float) -> GameResult:
    """Simulate a complete game with deterministic plate-appearance events."""

    drafts: list[EventDraft] = []
    scores = {"home": 0, "away": 0}
    inning = 1
    clock_ms = 0
    while inning <= CONFIG.innings or scores["home"] == scores["away"]:
        if inning > 20:
            winner = "home" if unit(seed, "mlb", "tie_break") < 0.5 else "away"
            scores[winner] += 1
            clock_ms += 1
            drafts.append(
                draft_event(
                clock_ms,
                Phase.RESOLVE,
                "administrative_tie_break",
                winner,
                payload(inning=inning, runs=1),
                )
            )
            break
        for batting in ("away", "home"):
            if inning >= CONFIG.innings and batting == "home" and scores["home"] > scores["away"]:
                break
            strength = away_strength if batting == "away" else home_strength
            outcome_shift = CONFIG.home_outcome_shift if batting == "home" else 0.0
            bases = (False, inning >= 10, False)
            outs = 0
            plate_appearance = 0
            while outs < 3:
                outcome_index = choice(
                    seed,
                    _adjusted_weights(CONFIG, strength, outcome_shift),
                    "mlb",
                    inning,
                    batting,
                    plate_appearance,
                )
                outcome = CONFIG.outcome_names[outcome_index]
                labels: tuple[str | int, ...] = ("mlb", inning, batting, plate_appearance)
                bases, runs, outs_added = _advance(outcome, bases, seed, labels)
                outs += outs_added
                scores[batting] += runs
                clock_ms += 24_000
                drafts.append(
                    draft_event(
                        clock_ms,
                        Phase.APPLY,
                        "plate_appearance",
                        batting,
                        payload(
                            inning=inning,
                            half=batting,
                            outcome=outcome,
                            outs=outs,
                            runs=runs,
                            home_score=scores["home"],
                            away_score=scores["away"],
                        ),
                    )
                )
                plate_appearance += 1
                if plate_appearance > 100:
                    raise RuntimeError(f"MLB half-inning exceeded safety bound: inning={inning}")
                if (
                    inning >= CONFIG.innings
                    and batting == "home"
                    and scores["home"] > scores["away"]
                ):
                    break
        drafts.append(
            draft_event(
                clock_ms,
                Phase.PUBLISH,
                "inning_complete",
                "official",
                payload(
                    inning=inning,
                    home_score=scores["home"],
                    away_score=scores["away"],
                ),
            )
        )
        inning += 1
    return finalize_result(
        MLB,
        scores["home"],
        scores["away"],
        seed,
        tuple(drafts),
        home_strength,
        away_strength,
    )
