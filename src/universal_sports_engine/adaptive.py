"""Immutable adaptive analytical profiles, ensembles, and online calibration state."""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass

from universal_sports_engine.core.rng import choice, normal
from universal_sports_engine.core.types import UnknownLeagueError
from universal_sports_engine.reference import ANCHORS


@dataclass(frozen=True, slots=True)
class AnalyticalProfile:
    """One bounded, content-addressed analytical score model."""

    league: str
    base_home_score: float
    base_away_score: float
    total_score_sd: float
    margin_sd: float
    home_strength_exponent: float
    away_strength_exponent: float
    generation: int
    parent_hash: str
    evidence_status: str
    profile_hash: str


@dataclass(frozen=True, slots=True)
class ModelEnsemble:
    """A content-addressed mixture of independently scored profiles."""

    league: str
    profiles: tuple[AnalyticalProfile, ...]
    weights: tuple[float, ...]
    evidence_status: str
    ensemble_hash: str


@dataclass(frozen=True, slots=True)
class ForecastMoments:
    """Distribution moments used for scoring and calibrated intervals."""

    home_mean: float
    away_mean: float
    total_mean: float
    margin_mean: float
    total_sd: float
    margin_sd: float
    home_win_probability: float


@dataclass(frozen=True, slots=True)
class ObservationLoss:
    """Proper and diagnostic scores for one resolved game."""

    joint_negative_log_likelihood: float
    home_win_brier: float
    total_covered: bool
    margin_covered: bool
    composite_loss: float


@dataclass(frozen=True, slots=True)
class ScoreInput:
    """One immutable outcome supplied to a batch scoring boundary."""

    home_strength: float
    away_strength: float
    home_score: int
    away_score: int


@dataclass(frozen=True, slots=True)
class AdaptiveState:
    """Online expert weights, interval calibration, and drift state."""

    ensemble_hash: str
    weights: tuple[float, ...]
    learning_rate: float
    interval_scale: float
    interval_learning_rate: float
    target_coverage: float
    short_loss_ewma: float
    long_loss_ewma: float
    short_decay: float
    long_decay: float
    drift_threshold: float
    minimum_drift_observations: int
    observations: int
    drift_score: float
    status: str
    state_hash: str


def _canonical_hash(value: object, personalization: bytes) -> str:
    encoded = json.dumps(
        value,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode()
    return hashlib.blake2b(encoded, digest_size=32, person=personalization).hexdigest()


def _profile_content(
    league: str,
    base_home_score: float,
    base_away_score: float,
    total_score_sd: float,
    margin_sd: float,
    home_strength_exponent: float,
    away_strength_exponent: float,
    generation: int,
    parent_hash: str,
    evidence_status: str,
) -> dict[str, str | int | float]:
    return {
        "away_strength_exponent": away_strength_exponent,
        "base_away_score": base_away_score,
        "base_home_score": base_home_score,
        "evidence_status": evidence_status,
        "generation": generation,
        "home_strength_exponent": home_strength_exponent,
        "league": league,
        "margin_sd": margin_sd,
        "parent_hash": parent_hash,
        "total_score_sd": total_score_sd,
    }


def create_profile(
    league: str,
    base_home_score: float,
    base_away_score: float,
    total_score_sd: float,
    margin_sd: float,
    home_strength_exponent: float,
    away_strength_exponent: float,
    generation: int,
    parent_hash: str,
    evidence_status: str,
) -> AnalyticalProfile:
    """Validate and content-address a candidate profile."""

    normalized = league.strip().lower()
    if normalized not in ANCHORS:
        raise UnknownLeagueError(f"No analytical model for league: {league!r}")
    values = (
        base_home_score,
        base_away_score,
        total_score_sd,
        margin_sd,
        home_strength_exponent,
        away_strength_exponent,
    )
    if any(not math.isfinite(value) for value in values):
        raise ValueError(f"Profile parameters must be finite: league={normalized!r}")
    anchor = ANCHORS[normalized]
    bounds = (
        (base_home_score, anchor.mean_home_score * 0.40, anchor.mean_home_score * 1.60),
        (base_away_score, anchor.mean_away_score * 0.40, anchor.mean_away_score * 1.60),
        (total_score_sd, anchor.total_score_sd * 0.35, anchor.total_score_sd * 2.50),
        (margin_sd, anchor.margin_sd * 0.35, anchor.margin_sd * 2.50),
        (home_strength_exponent, 0.25, 2.00),
        (away_strength_exponent, 0.25, 2.00),
    )
    for value, minimum, maximum in bounds:
        if not minimum <= value <= maximum:
            raise ValueError(
                "Profile parameter is outside its fail-closed bound: "
                f"league={normalized!r}, value={value}, bounds=[{minimum}, {maximum}]"
            )
    if generation < 0:
        raise ValueError(f"generation must be non-negative: {generation}")
    if generation == 0 and parent_hash:
        raise ValueError("Generation-zero profiles must not declare a parent hash")
    if generation > 0 and (
        len(parent_hash) != 64
        or any(character not in "0123456789abcdef" for character in parent_hash)
    ):
        raise ValueError(
            "Non-root profiles require a lowercase 64-character parent hash: "
            f"generation={generation}, parent_hash={parent_hash!r}"
        )
    if not evidence_status:
        raise ValueError("evidence_status must be non-empty")
    content = _profile_content(
        normalized,
        base_home_score,
        base_away_score,
        total_score_sd,
        margin_sd,
        home_strength_exponent,
        away_strength_exponent,
        generation,
        parent_hash,
        evidence_status,
    )
    profile_hash = _canonical_hash(content, b"USE-PROFILE-V1")
    return AnalyticalProfile(
        normalized,
        base_home_score,
        base_away_score,
        total_score_sd,
        margin_sd,
        home_strength_exponent,
        away_strength_exponent,
        generation,
        parent_hash,
        evidence_status,
        profile_hash,
    )


def reference_profile(league: str) -> AnalyticalProfile:
    """Return the immutable built-in reference profile for one league."""

    normalized = league.strip().lower()
    anchor = ANCHORS.get(normalized)
    if anchor is None:
        raise UnknownLeagueError(f"No analytical model for league: {league!r}")
    return create_profile(
        normalized,
        anchor.mean_home_score,
        anchor.mean_away_score,
        anchor.total_score_sd,
        anchor.margin_sd,
        1.0,
        1.0,
        0,
        "",
        anchor.evidence_status,
    )


def verify_profile(profile: AnalyticalProfile) -> None:
    """Reject mutated, malformed, or unsupported profile objects."""

    rebuilt = create_profile(
        profile.league,
        profile.base_home_score,
        profile.base_away_score,
        profile.total_score_sd,
        profile.margin_sd,
        profile.home_strength_exponent,
        profile.away_strength_exponent,
        profile.generation,
        profile.parent_hash,
        profile.evidence_status,
    )
    if rebuilt.profile_hash != profile.profile_hash:
        raise ValueError(
            "Profile content hash mismatch: "
            f"expected={rebuilt.profile_hash}, actual={profile.profile_hash}"
        )


def profile_moments(
    profile: AnalyticalProfile,
    home_strength: float,
    away_strength: float,
) -> ForecastMoments:
    """Calculate analytical moments without sampling."""

    verify_profile(profile)
    return _profile_moments_unchecked(profile, home_strength, away_strength)


def create_ensemble(
    league: str,
    profiles: tuple[AnalyticalProfile, ...],
    weights: tuple[float, ...],
    evidence_status: str,
) -> ModelEnsemble:
    """Create a normalized immutable ensemble with no hidden experts."""

    normalized = league.strip().lower()
    if not evidence_status:
        raise ValueError("Ensemble evidence_status must be non-empty")
    if not profiles or len(profiles) != len(weights):
        raise ValueError("Ensemble profiles and weights must have the same positive length")
    if len({profile.profile_hash for profile in profiles}) != len(profiles):
        raise ValueError("Ensemble profile hashes must be unique")
    for profile in profiles:
        verify_profile(profile)
        if profile.league != normalized:
            raise ValueError(
                f"Ensemble league mismatch: ensemble={normalized!r}, profile={profile.league!r}"
            )
    normalized_weights = _normalize_weights(weights, len(profiles))
    content = {
        "evidence_status": evidence_status,
        "league": normalized,
        "profiles": [profile.profile_hash for profile in profiles],
        "weights": list(normalized_weights),
    }
    ensemble_hash = _canonical_hash(content, b"USE-ENSEMBLE1")
    return ModelEnsemble(
        normalized,
        profiles,
        normalized_weights,
        evidence_status,
        ensemble_hash,
    )


def verify_ensemble(ensemble: ModelEnsemble) -> None:
    """Verify every expert and the complete ensemble envelope."""

    rebuilt = create_ensemble(
        ensemble.league,
        ensemble.profiles,
        ensemble.weights,
        ensemble.evidence_status,
    )
    if rebuilt.ensemble_hash != ensemble.ensemble_hash:
        raise ValueError(
            "Ensemble content hash mismatch: "
            f"expected={rebuilt.ensemble_hash}, actual={ensemble.ensemble_hash}"
        )


def ensemble_moments(
    ensemble: ModelEnsemble,
    weights: tuple[float, ...],
    home_strength: float,
    away_strength: float,
) -> ForecastMoments:
    """Combine expert distributions with full between-expert variance."""

    verify_ensemble(ensemble)
    normalized_weights = _normalize_weights(weights, len(ensemble.profiles))
    return _ensemble_moments_unchecked(
        ensemble,
        normalized_weights,
        home_strength,
        away_strength,
    )


def _ensemble_moments_unchecked(
    ensemble: ModelEnsemble,
    normalized_weights: tuple[float, ...],
    home_strength: float,
    away_strength: float,
) -> ForecastMoments:
    moments = tuple(
        _profile_moments_unchecked(profile, home_strength, away_strength)
        for profile in ensemble.profiles
    )
    total_mean = math.fsum(
        weight * item.total_mean for weight, item in zip(normalized_weights, moments, strict=True)
    )
    margin_mean = math.fsum(
        weight * item.margin_mean
        for weight, item in zip(normalized_weights, moments, strict=True)
    )
    total_variance = math.fsum(
        weight * (item.total_sd**2 + (item.total_mean - total_mean) ** 2)
        for weight, item in zip(normalized_weights, moments, strict=True)
    )
    margin_variance = math.fsum(
        weight * (item.margin_sd**2 + (item.margin_mean - margin_mean) ** 2)
        for weight, item in zip(normalized_weights, moments, strict=True)
    )
    home_win_probability = math.fsum(
        weight * item.home_win_probability
        for weight, item in zip(normalized_weights, moments, strict=True)
    )
    return ForecastMoments(
        (total_mean + margin_mean) / 2.0,
        (total_mean - margin_mean) / 2.0,
        total_mean,
        margin_mean,
        math.sqrt(total_variance),
        math.sqrt(margin_variance),
        home_win_probability,
    )


def score_observation(
    ensemble: ModelEnsemble,
    weights: tuple[float, ...],
    home_strength: float,
    away_strength: float,
    home_score: int,
    away_score: int,
    interval_scale: float,
    brier_weight: float,
) -> ObservationLoss:
    """Score one outcome under the exact Gaussian mixture."""

    verify_ensemble(ensemble)
    normalized_weights = _normalize_weights(weights, len(ensemble.profiles))
    return _score_observation_unchecked(
        ensemble,
        normalized_weights,
        home_strength,
        away_strength,
        home_score,
        away_score,
        interval_scale,
        brier_weight,
    )


def score_observations(
    ensemble: ModelEnsemble,
    weights: tuple[float, ...],
    inputs: tuple[ScoreInput, ...],
    interval_scale: float,
    brier_weight: float,
) -> tuple[ObservationLoss, ...]:
    """Score a batch after verifying model integrity exactly once."""

    verify_ensemble(ensemble)
    normalized_weights = _normalize_weights(weights, len(ensemble.profiles))
    return tuple(
        _score_observation_unchecked(
            ensemble,
            normalized_weights,
            item.home_strength,
            item.away_strength,
            item.home_score,
            item.away_score,
            interval_scale,
            brier_weight,
        )
        for item in inputs
    )


def _score_observation_unchecked(
    ensemble: ModelEnsemble,
    normalized_weights: tuple[float, ...],
    home_strength: float,
    away_strength: float,
    home_score: int,
    away_score: int,
    interval_scale: float,
    brier_weight: float,
) -> ObservationLoss:
    if min(home_score, away_score) < 0:
        raise ValueError(f"Scores must be non-negative: home={home_score}, away={away_score}")
    if not math.isfinite(interval_scale) or interval_scale <= 0.0:
        raise ValueError(f"interval_scale must be finite and positive: {interval_scale}")
    if not math.isfinite(brier_weight) or brier_weight < 0.0:
        raise ValueError(f"brier_weight must be finite and non-negative: {brier_weight}")
    total = home_score + away_score
    margin = home_score - away_score
    log_components: list[float] = []
    expert_moments: list[ForecastMoments] = []
    for weight, profile in zip(normalized_weights, ensemble.profiles, strict=True):
        moments = _profile_moments_unchecked(profile, home_strength, away_strength)
        expert_moments.append(moments)
        if weight > 0.0:
            log_components.append(
                math.log(weight)
                + _normal_log_density(total, moments.total_mean, moments.total_sd)
                + _normal_log_density(margin, moments.margin_mean, moments.margin_sd)
            )
    joint_nll = -_log_sum_exp(tuple(log_components))
    win_probability = math.fsum(
        weight * moments.home_win_probability
        for weight, moments in zip(normalized_weights, expert_moments, strict=True)
    )
    target = 1.0 if margin > 0 else 0.0 if margin < 0 else 0.5
    brier = (win_probability - target) ** 2
    combined = _ensemble_moments_unchecked(
        ensemble,
        normalized_weights,
        home_strength,
        away_strength,
    )
    z_value = 1.6448536269514722 * interval_scale
    total_covered = abs(total - combined.total_mean) <= z_value * combined.total_sd
    margin_covered = abs(margin - combined.margin_mean) <= z_value * combined.margin_sd
    return ObservationLoss(
        joint_nll,
        brier,
        total_covered,
        margin_covered,
        joint_nll + brier_weight * brier,
    )


def expert_losses(
    ensemble: ModelEnsemble,
    home_strength: float,
    away_strength: float,
    home_score: int,
    away_score: int,
    brier_weight: float,
) -> tuple[float, ...]:
    """Score each expert independently for online multiplicative weighting."""

    verify_ensemble(ensemble)
    return _expert_losses_unchecked(
        ensemble,
        home_strength,
        away_strength,
        home_score,
        away_score,
        brier_weight,
    )


def create_adaptive_state(
    ensemble: ModelEnsemble,
    learning_rate: float,
    interval_learning_rate: float,
    target_coverage: float,
    short_decay: float,
    long_decay: float,
    drift_threshold: float,
    minimum_drift_observations: int,
) -> AdaptiveState:
    """Initialize a bounded adaptive state from a verified champion."""

    verify_ensemble(ensemble)
    if not 0.0 < learning_rate <= 2.0:
        raise ValueError(f"learning_rate must be within (0, 2]: {learning_rate}")
    if not 0.0 < interval_learning_rate <= 0.25:
        raise ValueError(
            "interval_learning_rate must be within (0, 0.25]: "
            f"{interval_learning_rate}"
        )
    if not 0.5 <= target_coverage < 1.0:
        raise ValueError(f"target_coverage must be within [0.5, 1): {target_coverage}")
    if not 0.0 < long_decay < short_decay < 1.0:
        raise ValueError(
            "EWMA decays must satisfy 0 < long_decay < short_decay < 1: "
            f"long={long_decay}, short={short_decay}"
        )
    if drift_threshold <= 0.0 or not math.isfinite(drift_threshold):
        raise ValueError(f"drift_threshold must be finite and positive: {drift_threshold}")
    if minimum_drift_observations <= 0:
        raise ValueError(
            f"minimum_drift_observations must be positive: {minimum_drift_observations}"
        )
    return _state(
        ensemble.ensemble_hash,
        ensemble.weights,
        learning_rate,
        1.0,
        interval_learning_rate,
        target_coverage,
        0.0,
        0.0,
        short_decay,
        long_decay,
        drift_threshold,
        minimum_drift_observations,
        0,
        0.0,
        "healthy",
    )


def update_adaptive_state(
    state: AdaptiveState,
    ensemble: ModelEnsemble,
    home_strength: float,
    away_strength: float,
    home_score: int,
    away_score: int,
    brier_weight: float,
) -> tuple[AdaptiveState, ObservationLoss]:
    """Update weights, coverage, and drift after one chronologically revealed outcome."""

    verify_adaptive_state(state, ensemble)
    normalized_weights = _normalize_weights(state.weights, len(ensemble.profiles))
    observation = _score_observation_unchecked(
        ensemble,
        normalized_weights,
        home_strength,
        away_strength,
        home_score,
        away_score,
        state.interval_scale,
        brier_weight,
    )
    losses = _expert_losses_unchecked(
        ensemble,
        home_strength,
        away_strength,
        home_score,
        away_score,
        brier_weight,
    )
    best_loss = min(losses)
    raw_weights = tuple(
        weight * math.exp(-state.learning_rate * min(50.0, loss - best_loss))
        for weight, loss in zip(state.weights, losses, strict=True)
    )
    new_weights = _normalize_weights(raw_weights, len(raw_weights))
    miss_rate = 1.0 - (float(observation.total_covered) + float(observation.margin_covered)) / 2.0
    target_miss_rate = 1.0 - state.target_coverage
    interval_scale = min(
        4.0,
        max(
            0.25,
            state.interval_scale
            * math.exp(state.interval_learning_rate * (miss_rate - target_miss_rate)),
        ),
    )
    observations = state.observations + 1
    short_loss = (
        observation.composite_loss
        if state.observations == 0
        else state.short_decay * observation.composite_loss
        + (1.0 - state.short_decay) * state.short_loss_ewma
    )
    long_loss = (
        observation.composite_loss
        if state.observations == 0
        else state.long_decay * observation.composite_loss
        + (1.0 - state.long_decay) * state.long_loss_ewma
    )
    drift_score = max(0.0, short_loss - long_loss) / max(1.0, abs(long_loss))
    status = (
        "drift_alert"
        if observations >= state.minimum_drift_observations
        and drift_score > state.drift_threshold
        else "healthy"
    )
    return (
        _state(
            state.ensemble_hash,
            new_weights,
            state.learning_rate,
            interval_scale,
            state.interval_learning_rate,
            state.target_coverage,
            short_loss,
            long_loss,
            state.short_decay,
            state.long_decay,
            state.drift_threshold,
            state.minimum_drift_observations,
            observations,
            drift_score,
            status,
        ),
        observation,
    )


def verify_adaptive_state(state: AdaptiveState, ensemble: ModelEnsemble) -> None:
    """Verify state lineage and its content-addressed envelope."""

    verify_ensemble(ensemble)
    if state.ensemble_hash != ensemble.ensemble_hash:
        raise ValueError(
            "Adaptive state belongs to a different ensemble: "
            f"state={state.ensemble_hash}, ensemble={ensemble.ensemble_hash}"
        )
    rebuilt = _state(
        state.ensemble_hash,
        state.weights,
        state.learning_rate,
        state.interval_scale,
        state.interval_learning_rate,
        state.target_coverage,
        state.short_loss_ewma,
        state.long_loss_ewma,
        state.short_decay,
        state.long_decay,
        state.drift_threshold,
        state.minimum_drift_observations,
        state.observations,
        state.drift_score,
        state.status,
    )
    if rebuilt.state_hash != state.state_hash:
        raise ValueError(
            "Adaptive state content hash mismatch: "
            f"expected={rebuilt.state_hash}, actual={state.state_hash}"
        )


def sample_profile_scores(
    profile: AnalyticalProfile,
    seed: int,
    home_strength: float,
    away_strength: float,
) -> tuple[int, int]:
    """Sample a score pair from one verified profile."""

    if seed < 0:
        raise ValueError(f"seed must be non-negative: {seed}")
    moments = profile_moments(profile, home_strength, away_strength)
    total = normal(
        seed,
        moments.total_mean,
        moments.total_sd,
        profile.league,
        profile.profile_hash,
        "adaptive_total",
    )
    margin = normal(
        seed,
        moments.margin_mean,
        moments.margin_sd,
        profile.league,
        profile.profile_hash,
        "adaptive_margin",
    )
    return (
        _legalize_score(profile.league, (total + margin) / 2.0),
        _legalize_score(profile.league, (total - margin) / 2.0),
    )


def sample_ensemble_scores(
    ensemble: ModelEnsemble,
    weights: tuple[float, ...],
    seed: int,
    home_strength: float,
    away_strength: float,
) -> tuple[int, int, str]:
    """Sample a mixture expert deterministically, then sample its score distribution."""

    verify_ensemble(ensemble)
    normalized_weights = _normalize_weights(weights, len(ensemble.profiles))
    index = choice(seed, normalized_weights, ensemble.league, ensemble.ensemble_hash, "expert")
    profile = ensemble.profiles[index]
    home_score, away_score = sample_profile_scores(
        profile,
        seed,
        home_strength,
        away_strength,
    )
    return home_score, away_score, profile.profile_hash


def _state(
    ensemble_hash: str,
    weights: tuple[float, ...],
    learning_rate: float,
    interval_scale: float,
    interval_learning_rate: float,
    target_coverage: float,
    short_loss_ewma: float,
    long_loss_ewma: float,
    short_decay: float,
    long_decay: float,
    drift_threshold: float,
    minimum_drift_observations: int,
    observations: int,
    drift_score: float,
    status: str,
) -> AdaptiveState:
    numeric = (
        learning_rate,
        interval_scale,
        interval_learning_rate,
        target_coverage,
        short_loss_ewma,
        long_loss_ewma,
        short_decay,
        long_decay,
        drift_threshold,
        drift_score,
    )
    if any(not math.isfinite(value) for value in numeric):
        raise ValueError("Adaptive state numeric fields must be finite")
    if not 0.0 < learning_rate <= 2.0:
        raise ValueError(f"Adaptive learning_rate is invalid: {learning_rate}")
    if not 0.25 <= interval_scale <= 4.0:
        raise ValueError(f"Adaptive interval_scale is invalid: {interval_scale}")
    if not 0.0 < interval_learning_rate <= 0.25:
        raise ValueError(
            f"Adaptive interval_learning_rate is invalid: {interval_learning_rate}"
        )
    if not 0.5 <= target_coverage < 1.0:
        raise ValueError(f"Adaptive target_coverage is invalid: {target_coverage}")
    if not 0.0 < long_decay < short_decay < 1.0:
        raise ValueError(
            "Adaptive EWMA decays are invalid: "
            f"long_decay={long_decay}, short_decay={short_decay}"
        )
    if drift_threshold <= 0.0 or drift_score < 0.0:
        raise ValueError(
            "Adaptive drift values are invalid: "
            f"threshold={drift_threshold}, score={drift_score}"
        )
    if minimum_drift_observations <= 0 or observations < 0:
        raise ValueError(
            "Adaptive observation counts are invalid: "
            f"minimum={minimum_drift_observations}, observations={observations}"
        )
    if status not in {"healthy", "drift_alert"}:
        raise ValueError(f"Adaptive status is invalid: {status!r}")
    normalized_weights = _normalize_weights(weights, len(weights))
    content: dict[str, object] = {
        "drift_score": drift_score,
        "drift_threshold": drift_threshold,
        "ensemble_hash": ensemble_hash,
        "interval_learning_rate": interval_learning_rate,
        "interval_scale": interval_scale,
        "learning_rate": learning_rate,
        "long_decay": long_decay,
        "long_loss_ewma": long_loss_ewma,
        "minimum_drift_observations": minimum_drift_observations,
        "observations": observations,
        "short_decay": short_decay,
        "short_loss_ewma": short_loss_ewma,
        "status": status,
        "target_coverage": target_coverage,
        "weights": list(normalized_weights),
    }
    state_hash = _canonical_hash(content, b"USE-ADAPT-V1")
    return AdaptiveState(
        ensemble_hash,
        normalized_weights,
        learning_rate,
        interval_scale,
        interval_learning_rate,
        target_coverage,
        short_loss_ewma,
        long_loss_ewma,
        short_decay,
        long_decay,
        drift_threshold,
        minimum_drift_observations,
        observations,
        drift_score,
        status,
        state_hash,
    )


def _profile_moments_unchecked(
    profile: AnalyticalProfile,
    home_strength: float,
    away_strength: float,
) -> ForecastMoments:
    if not 0.25 <= home_strength <= 2.0 or not 0.25 <= away_strength <= 2.0:
        raise ValueError(
            "Strength multipliers must be within [0.25, 2.0]: "
            f"home={home_strength}, away={away_strength}"
        )
    home_mean = profile.base_home_score * home_strength**profile.home_strength_exponent
    away_mean = profile.base_away_score * away_strength**profile.away_strength_exponent
    margin_mean = home_mean - away_mean
    home_win_probability = _normal_cdf(margin_mean / profile.margin_sd)
    return ForecastMoments(
        home_mean,
        away_mean,
        home_mean + away_mean,
        margin_mean,
        profile.total_score_sd,
        profile.margin_sd,
        home_win_probability,
    )


def _expert_losses_unchecked(
    ensemble: ModelEnsemble,
    home_strength: float,
    away_strength: float,
    home_score: int,
    away_score: int,
    brier_weight: float,
) -> tuple[float, ...]:
    total = home_score + away_score
    margin = home_score - away_score
    target = 1.0 if margin > 0 else 0.0 if margin < 0 else 0.5
    losses = []
    for profile in ensemble.profiles:
        moments = _profile_moments_unchecked(profile, home_strength, away_strength)
        joint_nll = -(
            _normal_log_density(total, moments.total_mean, moments.total_sd)
            + _normal_log_density(margin, moments.margin_mean, moments.margin_sd)
        )
        brier = (moments.home_win_probability - target) ** 2
        losses.append(joint_nll + brier_weight * brier)
    return tuple(losses)


def _normalize_weights(weights: tuple[float, ...], expected: int) -> tuple[float, ...]:
    if len(weights) != expected or expected <= 0:
        raise ValueError(
            f"Weight count mismatch: expected={expected}, actual={len(weights)}"
        )
    if any(not math.isfinite(weight) or weight < 0.0 for weight in weights):
        raise ValueError(f"Weights must be finite and non-negative: {weights!r}")
    total = math.fsum(weights)
    if total <= 0.0:
        raise ValueError("At least one weight must be positive")
    if abs(total - 1.0) <= 1e-12:
        return weights
    return tuple(weight / total for weight in weights)


def _normal_log_density(value: float, mean: float, standard_deviation: float) -> float:
    if standard_deviation <= 0.0:
        raise ValueError(f"standard_deviation must be positive: {standard_deviation}")
    standardized = (value - mean) / standard_deviation
    return (
        -0.5 * standardized**2
        - math.log(standard_deviation)
        - 0.5 * math.log(2.0 * math.pi)
    )


def _normal_cdf(value: float) -> float:
    return 0.5 * (1.0 + math.erf(value / math.sqrt(2.0)))


def _log_sum_exp(values: tuple[float, ...]) -> float:
    if not values:
        raise ValueError("log-sum-exp requires at least one value")
    maximum = max(values)
    return maximum + math.log(math.fsum(math.exp(value - maximum) for value in values))


def _legalize_score(league: str, value: float) -> int:
    score = max(0, round(value))
    if league in {"nfl", "ncaaf"} and score == 1:
        return 2
    return score
