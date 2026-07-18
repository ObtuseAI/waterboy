"""High-throughput F0 score-distribution simulator."""

from __future__ import annotations

from dataclasses import dataclass

from universal_sports_engine.adaptive import (
    AdaptiveState,
    AnalyticalProfile,
    ModelEnsemble,
    sample_ensemble_scores,
    sample_profile_scores,
    verify_adaptive_state,
    verify_ensemble,
    verify_profile,
)
from universal_sports_engine.core.rng import normal
from universal_sports_engine.core.types import UnknownLeagueError
from universal_sports_engine.reference import ANCHORS, ReferenceAnchor


@dataclass(frozen=True, slots=True)
class AnalyticalResult:
    league: str
    home_score: int
    away_score: int
    seed: int
    fidelity: str
    evidence_status: str


@dataclass(frozen=True, slots=True)
class AdaptiveAnalyticalResult:
    """F0 result with complete adaptive-model lineage."""

    league: str
    home_score: int
    away_score: int
    seed: int
    fidelity: str
    evidence_status: str
    ensemble_hash: str
    selected_profile_hash: str
    adaptive_state_hash: str


def _legalize_score(league: str, value: float) -> int:
    score = max(0, round(value))
    if league in {"nfl", "ncaaf"} and score == 1:
        return 2
    return score


def simulate_analytical(
    league: str,
    seed: int,
    home_strength: float,
    away_strength: float,
) -> AnalyticalResult:
    """Sample a fast aggregate score pair from explicit provisional moments."""

    normalized = league.strip().lower()
    anchor = ANCHORS.get(normalized)
    if anchor is None:
        raise UnknownLeagueError(f"No analytical model for league: {league!r}")
    if seed < 0:
        raise ValueError(f"seed must be non-negative: {seed}")
    if not 0.25 <= home_strength <= 2.0 or not 0.25 <= away_strength <= 2.0:
        raise ValueError(
            "Strength multipliers must be within [0.25, 2.0]: "
            f"home={home_strength}, away={away_strength}"
        )
    return _simulate_analytical_validated(
        normalized,
        anchor,
        seed,
        home_strength,
        away_strength,
    )


def _simulate_analytical_validated(
    league: str,
    anchor: ReferenceAnchor,
    seed: int,
    home_strength: float,
    away_strength: float,
) -> AnalyticalResult:
    home_mean = anchor.mean_home_score * home_strength
    away_mean = anchor.mean_away_score * away_strength
    total = normal(
        seed,
        home_mean + away_mean,
        anchor.total_score_sd,
        league,
        "analytical_total",
    )
    margin = normal(
        seed,
        home_mean - away_mean,
        anchor.margin_sd,
        league,
        "analytical_margin",
    )
    home_score = _legalize_score(league, (total + margin) / 2.0)
    away_score = _legalize_score(league, (total - margin) / 2.0)
    return AnalyticalResult(
        league,
        home_score,
        away_score,
        seed,
        "F0_ANALYTICAL",
        anchor.evidence_status,
    )


def simulate_many_analytical(
    league: str,
    games: int,
    seed: int,
    home_strength: float,
    away_strength: float,
) -> tuple[AnalyticalResult, ...]:
    """Run aggregate simulations without F1 event construction overhead."""

    if games <= 0:
        raise ValueError(f"games must be positive: {games}")
    normalized = league.strip().lower()
    anchor = ANCHORS.get(normalized)
    if anchor is None:
        raise UnknownLeagueError(f"No analytical model for league: {league!r}")
    if seed < 0:
        raise ValueError(f"seed must be non-negative: {seed}")
    if not 0.25 <= home_strength <= 2.0 or not 0.25 <= away_strength <= 2.0:
        raise ValueError(
            "Strength multipliers must be within [0.25, 2.0]: "
            f"home={home_strength}, away={away_strength}"
        )
    return tuple(
        _simulate_analytical_validated(
            normalized,
            anchor,
            seed + index,
            home_strength,
            away_strength,
        )
        for index in range(games)
    )


def simulate_profile_analytical(
    profile: AnalyticalProfile,
    seed: int,
    home_strength: float,
    away_strength: float,
) -> AdaptiveAnalyticalResult:
    """Sample an explicitly versioned analytical profile."""

    verify_profile(profile)
    home_score, away_score = sample_profile_scores(
        profile,
        seed,
        home_strength,
        away_strength,
    )
    return AdaptiveAnalyticalResult(
        profile.league,
        home_score,
        away_score,
        seed,
        "F0_ADAPTIVE_PROFILE",
        profile.evidence_status,
        profile.profile_hash,
        profile.profile_hash,
        "",
    )


def simulate_ensemble_analytical(
    ensemble: ModelEnsemble,
    state: AdaptiveState,
    seed: int,
    home_strength: float,
    away_strength: float,
) -> AdaptiveAnalyticalResult:
    """Sample a governed ensemble using its current adaptive weights."""

    verify_ensemble(ensemble)
    verify_adaptive_state(state, ensemble)
    if state.status != "healthy":
        raise RuntimeError(
            "Adaptive simulation is fail-closed while drift is unresolved: "
            f"status={state.status}, drift_score={state.drift_score}"
        )
    home_score, away_score, profile_hash = sample_ensemble_scores(
        ensemble,
        state.weights,
        seed,
        home_strength,
        away_strength,
    )
    return AdaptiveAnalyticalResult(
        ensemble.league,
        home_score,
        away_score,
        seed,
        "F0_ADAPTIVE_ENSEMBLE",
        ensemble.evidence_status,
        ensemble.ensemble_hash,
        profile_hash,
        state.state_hash,
    )
