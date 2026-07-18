"""Reference-anchor validation and negative controls."""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass

from universal_sports_engine.core.event_log import verify_events
from universal_sports_engine.core.result_integrity import verify_result
from universal_sports_engine.league_packs.registry import league_ids
from universal_sports_engine.reference import ANCHORS
from universal_sports_engine.simulation import simulate_game, simulate_many, simulate_scenario


@dataclass(frozen=True, slots=True)
class ValidationReport:
    league: str
    games: int
    observed_home_mean: float
    observed_away_mean: float
    observed_total_sd: float
    anchor_total_sd: float
    total_sd_relative_error: float
    anchor_home_mean: float
    anchor_away_mean: float
    maximum_relative_error: float
    home_advantage_z_score: float
    home_advantage_not_materially_reversed: bool
    status: str


def validate_league(league: str, games: int, seed: int, workers: int) -> ValidationReport:
    """Compare simulations with transparent non-certifying reference anchors."""

    anchor = ANCHORS[league]
    results = simulate_many(league, games, seed, workers)
    home_scores = tuple(result.home_score for result in results)
    away_scores = tuple(result.away_score for result in results)
    totals = tuple(home + away for home, away in zip(home_scores, away_scores, strict=True))
    margins = tuple(home - away for home, away in zip(home_scores, away_scores, strict=True))
    observed_home = statistics.fmean(home_scores)
    observed_away = statistics.fmean(away_scores)
    relative_home = abs(observed_home - anchor.mean_home_score) / max(1.0, anchor.mean_home_score)
    relative_away = abs(observed_away - anchor.mean_away_score) / max(1.0, anchor.mean_away_score)
    maximum_error = max(relative_home, relative_away)
    observed_total_sd = statistics.pstdev(totals)
    total_sd_error = abs(observed_total_sd - anchor.total_score_sd) / anchor.total_score_sd
    margin_standard_error = statistics.pstdev(margins) / math.sqrt(games)
    home_advantage_z_score = (
        (observed_home - observed_away) / margin_standard_error
        if margin_standard_error > 0
        else math.inf
    )
    home_advantage_not_materially_reversed = home_advantage_z_score >= -1.96
    status = (
        anchor.evidence_status
        if max(maximum_error, total_sd_error) <= anchor.tolerance_fraction
        and home_advantage_not_materially_reversed
        else "failed_reference_anchor"
    )
    return ValidationReport(
        league=league,
        games=games,
        observed_home_mean=observed_home,
        observed_away_mean=observed_away,
        observed_total_sd=observed_total_sd,
        anchor_total_sd=anchor.total_score_sd,
        total_sd_relative_error=total_sd_error,
        anchor_home_mean=anchor.mean_home_score,
        anchor_away_mean=anchor.mean_away_score,
        maximum_relative_error=maximum_error,
        home_advantage_z_score=home_advantage_z_score,
        home_advantage_not_materially_reversed=home_advantage_not_materially_reversed,
        status=status,
    )


def validate_all(games: int, seed: int, workers: int) -> tuple[ValidationReport, ...]:
    return tuple(
        validate_league(league, games, seed + index * 10_000, workers)
        for index, league in enumerate(league_ids())
    )


def run_negative_controls(seed: int) -> tuple[tuple[str, bool, str], ...]:
    """Run deterministic, integrity, independence, and finite-output controls."""

    controls: list[tuple[str, bool, str]] = []
    for league in league_ids():
        first = simulate_game(league, seed)
        second = simulate_game(league, seed)
        deterministic = first == second
        controls.append((f"{league}.deterministic_replay", deterministic, "same seed and version"))
        finite = math.isfinite(first.home_score) and math.isfinite(first.away_score)
        controls.append((f"{league}.finite_scores", finite, "scores must be finite"))
        try:
            verify_events(first.events)
            integrity = True
        except RuntimeError:
            integrity = False
        controls.append((f"{league}.event_integrity", integrity, "SHA-256 chain verification"))
        try:
            verify_result(first)
            result_integrity = True
        except RuntimeError:
            result_integrity = False
        controls.append(
            (
                f"{league}.result_integrity",
                result_integrity,
                "complete result envelope hash verification",
            )
        )
        changed = simulate_game(league, seed + 1) != first
        controls.append((f"{league}.seed_sensitivity", changed, "different seed changes the path"))
        strong = tuple(
            simulate_scenario(league, seed + index, 1.25, 1.0).home_score
            for index in range(64)
        )
        weak = tuple(
            simulate_scenario(league, seed + index, 0.75, 1.0).home_score
            for index in range(64)
        )
        monotonic = statistics.fmean(strong) > statistics.fmean(weak)
        controls.append(
            (
                f"{league}.strength_monotonicity",
                monotonic,
                "paired stronger home input must increase mean home score",
            )
        )
        neutral = tuple(simulate_game(league, seed + 1_000 + index) for index in range(512))
        home_mean = statistics.fmean(result.home_score for result in neutral)
        away_mean = statistics.fmean(result.away_score for result in neutral)
        margins = tuple(result.home_score - result.away_score for result in neutral)
        margin_standard_error = statistics.pstdev(margins) / math.sqrt(len(margins))
        z_score = (home_mean - away_mean) / margin_standard_error
        home_advantage = z_score >= -1.96
        controls.append(
            (
                f"{league}.home_advantage_direction",
                home_advantage,
                "home advantage must not be statistically materially reversed",
            )
        )
    return tuple(controls)
