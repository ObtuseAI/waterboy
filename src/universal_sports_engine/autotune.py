"""Deterministic recursive model search and fail-closed champion governance."""

from __future__ import annotations

import hashlib
import json
import math
import os
import statistics
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import cast

from universal_sports_engine.accuracy import HistoricalGame, validate_historical_games
from universal_sports_engine.adaptive import (
    AdaptiveState,
    AnalyticalProfile,
    ModelEnsemble,
    ObservationLoss,
    ScoreInput,
    create_adaptive_state,
    create_ensemble,
    create_profile,
    reference_profile,
    score_observations,
    update_adaptive_state,
    verify_adaptive_state,
    verify_ensemble,
)
from universal_sports_engine.core.rng import normal
from universal_sports_engine.reference import ANCHORS

type JsonValue = bool | int | float | str | list[JsonValue] | dict[str, JsonValue] | None


@dataclass(frozen=True, slots=True)
class TuningConfig:
    """Every autonomous search and promotion limit, declared before outcomes."""

    generations: int
    population_size: int
    elite_count: int
    experts_per_ensemble: int
    mutation_scale: float
    minimum_train_games: int
    minimum_calibration_games: int
    minimum_relative_improvement: float
    maximum_brier_deterioration: float
    maximum_coverage_error_deterioration: float
    brier_weight: float
    coverage_weight: float
    online_learning_rate: float
    interval_learning_rate: float
    target_coverage: float
    short_decay: float
    long_decay: float
    drift_threshold: float
    minimum_drift_observations: int
    seed: int


@dataclass(frozen=True, slots=True)
class AggregateScore:
    """Chronological aggregate of proper scores and coverage diagnostics."""

    games: int
    mean_joint_negative_log_likelihood: float
    home_win_brier: float
    interval_coverage: float
    interval_coverage_error: float
    composite_loss: float


@dataclass(frozen=True, slots=True)
class GenerationReport:
    """Best immutable candidate from one evolutionary generation."""

    generation: int
    candidates_evaluated: int
    best_profile_hash: str
    best_train_score: AggregateScore


@dataclass(frozen=True, slots=True)
class ImprovementResult:
    """Complete evidence for one league's champion/challenger decision."""

    league: str
    promoted: bool
    decision: str
    relative_improvement: float
    incumbent_ensemble: ModelEnsemble
    incumbent_state: AdaptiveState
    challenger_ensemble: ModelEnsemble
    challenger_state: AdaptiveState
    selected_ensemble: ModelEnsemble
    selected_state: AdaptiveState
    incumbent_calibration_score: AggregateScore
    challenger_calibration_score: AggregateScore
    generations: tuple[GenerationReport, ...]


@dataclass(frozen=True, slots=True)
class LeagueChampion:
    """One selected league model plus its rollback lineage."""

    league: str
    ensemble: ModelEnsemble
    state: AdaptiveState
    promoted: bool
    rollback_ensemble: ModelEnsemble
    rollback_state: AdaptiveState


@dataclass(frozen=True, slots=True)
class ChampionBundle:
    """Content-addressed, multi-league model checkpoint."""

    protocol_version: str
    created_at: str
    champions: tuple[LeagueChampion, ...]
    bundle_hash: str


def validate_tuning_config(config: TuningConfig) -> None:
    """Fail before search when a budget or promotion gate is unsafe."""

    positive_integers = (
        config.generations,
        config.population_size,
        config.elite_count,
        config.experts_per_ensemble,
        config.minimum_train_games,
        config.minimum_calibration_games,
        config.minimum_drift_observations,
    )
    if any(value <= 0 for value in positive_integers):
        raise ValueError(f"Tuning integer limits must be positive: {positive_integers!r}")
    if config.elite_count > config.population_size:
        raise ValueError("elite_count cannot exceed population_size")
    if config.experts_per_ensemble > config.population_size + 1:
        raise ValueError("experts_per_ensemble exceeds the available candidate pool")
    bounded = (
        ("mutation_scale", config.mutation_scale, 0.001, 0.50),
        (
            "minimum_relative_improvement",
            config.minimum_relative_improvement,
            0.0,
            0.50,
        ),
        (
            "maximum_brier_deterioration",
            config.maximum_brier_deterioration,
            0.0,
            0.25,
        ),
        (
            "maximum_coverage_error_deterioration",
            config.maximum_coverage_error_deterioration,
            0.0,
            0.25,
        ),
        ("brier_weight", config.brier_weight, 0.0, 20.0),
        ("coverage_weight", config.coverage_weight, 0.0, 20.0),
    )
    for name, value, minimum, maximum in bounded:
        if not math.isfinite(value) or not minimum <= value <= maximum:
            raise ValueError(f"{name} must be within [{minimum}, {maximum}]: {value}")
    if config.seed < 0:
        raise ValueError(f"seed must be non-negative: {config.seed}")
    create_adaptive_state(
        create_ensemble("nba", (reference_profile("nba"),), (1.0,), "config_validation"),
        config.online_learning_rate,
        config.interval_learning_rate,
        config.target_coverage,
        config.short_decay,
        config.long_decay,
        config.drift_threshold,
        config.minimum_drift_observations,
    )


def load_tuning_config(path: Path) -> TuningConfig:
    """Load an exact, reviewable tuning contract without implicit defaults."""

    raw = cast(object, json.loads(path.read_text(encoding="utf-8")))
    if not isinstance(raw, dict) or any(not isinstance(key, str) for key in raw):
        raise ValueError(f"Tuning config must be a JSON object: {path}")
    value = cast(dict[str, object], raw)
    expected = {
        "brier_weight",
        "coverage_weight",
        "drift_threshold",
        "elite_count",
        "experts_per_ensemble",
        "generations",
        "interval_learning_rate",
        "long_decay",
        "maximum_brier_deterioration",
        "maximum_coverage_error_deterioration",
        "minimum_calibration_games",
        "minimum_drift_observations",
        "minimum_relative_improvement",
        "minimum_train_games",
        "mutation_scale",
        "online_learning_rate",
        "population_size",
        "seed",
        "short_decay",
        "target_coverage",
    }
    actual = set(value)
    if actual != expected:
        raise ValueError(
            f"Tuning config fields mismatch: missing={sorted(expected - actual)!r}, "
            f"unexpected={sorted(actual - expected)!r}"
        )
    config = TuningConfig(
        _required_int(value, "generations"),
        _required_int(value, "population_size"),
        _required_int(value, "elite_count"),
        _required_int(value, "experts_per_ensemble"),
        _required_float(value, "mutation_scale"),
        _required_int(value, "minimum_train_games"),
        _required_int(value, "minimum_calibration_games"),
        _required_float(value, "minimum_relative_improvement"),
        _required_float(value, "maximum_brier_deterioration"),
        _required_float(value, "maximum_coverage_error_deterioration"),
        _required_float(value, "brier_weight"),
        _required_float(value, "coverage_weight"),
        _required_float(value, "online_learning_rate"),
        _required_float(value, "interval_learning_rate"),
        _required_float(value, "target_coverage"),
        _required_float(value, "short_decay"),
        _required_float(value, "long_decay"),
        _required_float(value, "drift_threshold"),
        _required_int(value, "minimum_drift_observations"),
        _required_int(value, "seed"),
    )
    validate_tuning_config(config)
    return config


def tune_league(
    league: str,
    games: tuple[HistoricalGame, ...],
    config: TuningConfig,
) -> ImprovementResult:
    """Recursively search train data and promote only on chronological calibration data."""

    validate_tuning_config(config)
    validate_historical_games(games)
    normalized = league.strip().lower()
    league_games = tuple(
        sorted(
            (game for game in games if game.league == normalized),
            key=lambda game: game.decision_time,
        )
    )
    training = tuple(game for game in league_games if game.split == "train")
    calibration = tuple(game for game in league_games if game.split == "calibration")
    if len(training) < config.minimum_train_games:
        raise ValueError(
            "Insufficient chronological training evidence: "
            f"league={normalized}, required={config.minimum_train_games}, actual={len(training)}"
        )
    if len(calibration) < config.minimum_calibration_games:
        raise ValueError(
            "Insufficient chronological calibration evidence: "
            f"league={normalized}, required={config.minimum_calibration_games}, "
            f"actual={len(calibration)}"
        )
    incumbent_profile = reference_profile(normalized)
    incumbent = create_ensemble(
        normalized,
        (incumbent_profile,),
        (1.0,),
        incumbent_profile.evidence_status,
    )
    incumbent_score, incumbent_state = evaluate_prequential(incumbent, calibration, config)
    elites: tuple[AnalyticalProfile, ...] = (incumbent_profile,)
    all_candidates: dict[str, AnalyticalProfile] = {
        incumbent_profile.profile_hash: incumbent_profile
    }
    reports: list[GenerationReport] = []
    ranked: tuple[tuple[AggregateScore, AnalyticalProfile], ...] = ()
    for generation in range(1, config.generations + 1):
        population: dict[str, AnalyticalProfile] = {
            profile.profile_hash: profile for profile in elites
        }
        candidate_index = 0
        while len(population) < config.population_size:
            parent = elites[candidate_index % len(elites)]
            candidate = mutate_profile(parent, generation, candidate_index, config)
            population[candidate.profile_hash] = candidate
            all_candidates[candidate.profile_hash] = candidate
            candidate_index += 1
            if candidate_index > config.population_size * 100:
                raise RuntimeError(
                    "Candidate generation could not produce a unique bounded population: "
                    f"league={normalized}, generation={generation}"
                )
        ranked = tuple(
            sorted(
                [
                    (score_profile(profile, training, config), profile)
                    for profile in population.values()
                ],
                key=lambda row: (row[0].composite_loss, row[1].profile_hash),
            )
        )
        score_rows = tuple((score.composite_loss, profile, score) for score, profile in ranked)
        elites = tuple(row[1] for row in score_rows[: config.elite_count])
        best = score_rows[0]
        reports.append(
            GenerationReport(generation, len(population), best[1].profile_hash, best[2])
        )
    if not ranked:
        raise RuntimeError("Recursive tuning produced no evaluated candidates")
    globally_ranked = tuple(
        sorted(
            (
                (score_profile(profile, training, config), profile.profile_hash, profile)
                for profile in all_candidates.values()
            ),
            key=lambda row: (row[0].composite_loss, row[1]),
        )
    )
    selected_profiles: list[AnalyticalProfile] = [incumbent_profile]
    for _, _, profile in globally_ranked:
        if profile.profile_hash != incumbent_profile.profile_hash:
            selected_profiles.append(profile)
        if len(selected_profiles) >= config.experts_per_ensemble:
            break
    selected_train_scores = tuple(
        score_profile(profile, training, config).composite_loss for profile in selected_profiles
    )
    best_train_score = min(selected_train_scores)
    initial_weights = tuple(
        math.exp(
            -config.online_learning_rate
            * min(50.0, score - best_train_score)
        )
        for score in selected_train_scores
    )
    challenger = create_ensemble(
        normalized,
        tuple(selected_profiles),
        initial_weights,
        "chronological_calibration_challenger",
    )
    challenger_score, challenger_state = evaluate_prequential(challenger, calibration, config)
    denominator = max(abs(incumbent_score.composite_loss), 1e-12)
    relative_improvement = (
        incumbent_score.composite_loss - challenger_score.composite_loss
    ) / denominator
    brier_gate = (
        challenger_score.home_win_brier
        <= incumbent_score.home_win_brier + config.maximum_brier_deterioration
    )
    coverage_gate = (
        challenger_score.interval_coverage_error
        <= incumbent_score.interval_coverage_error
        + config.maximum_coverage_error_deterioration
    )
    improvement_gate = relative_improvement >= config.minimum_relative_improvement
    drift_gate = challenger_state.status == "healthy"
    promoted = improvement_gate and brier_gate and coverage_gate and drift_gate
    reasons: list[str] = []
    if not improvement_gate:
        reasons.append("minimum_relative_improvement_not_met")
    if not brier_gate:
        reasons.append("brier_guardrail_failed")
    if not coverage_gate:
        reasons.append("coverage_guardrail_failed")
    if not drift_gate:
        reasons.append("calibration_drift_detected")
    decision = "promoted" if promoted else "retained_incumbent:" + ",".join(reasons)
    selected_ensemble = challenger if promoted else incumbent
    selected_state = challenger_state if promoted else incumbent_state
    return ImprovementResult(
        normalized,
        promoted,
        decision,
        relative_improvement,
        incumbent,
        incumbent_state,
        challenger,
        challenger_state,
        selected_ensemble,
        selected_state,
        incumbent_score,
        challenger_score,
        tuple(reports),
    )


def run_recursive_improvement(
    games: tuple[HistoricalGame, ...],
    config: TuningConfig,
) -> tuple[ImprovementResult, ...]:
    """Tune every league that has explicitly separated train and calibration evidence."""

    validate_tuning_config(config)
    validate_historical_games(games)
    eligible = tuple(
        sorted(
            league
            for league in {game.league for game in games}
            if any(game.league == league and game.split == "train" for game in games)
            and any(game.league == league and game.split == "calibration" for game in games)
        )
    )
    if not eligible:
        raise ValueError("No league has both train and calibration evidence")
    return tuple(tune_league(league, games, config) for league in eligible)


def mutate_profile(
    parent: AnalyticalProfile,
    generation: int,
    candidate_index: int,
    config: TuningConfig,
) -> AnalyticalProfile:
    """Apply deterministic bounded log-space mutations to one parent."""

    if generation <= 0 or candidate_index < 0:
        raise ValueError(
            f"Mutation coordinates must be non-negative: generation={generation}, "
            f"candidate_index={candidate_index}"
        )
    anchor = ANCHORS[parent.league]
    scale = config.mutation_scale / math.sqrt(generation)

    def mutate(value: float, minimum: float, maximum: float, field: str) -> float:
        changed = value * math.exp(
            normal(
                config.seed,
                0.0,
                scale,
                parent.league,
                generation,
                candidate_index,
                field,
            )
        )
        return min(maximum, max(minimum, changed))

    return create_profile(
        parent.league,
        mutate(
            parent.base_home_score,
            anchor.mean_home_score * 0.40,
            anchor.mean_home_score * 1.60,
            "base_home_score",
        ),
        mutate(
            parent.base_away_score,
            anchor.mean_away_score * 0.40,
            anchor.mean_away_score * 1.60,
            "base_away_score",
        ),
        mutate(
            parent.total_score_sd,
            anchor.total_score_sd * 0.35,
            anchor.total_score_sd * 2.50,
            "total_score_sd",
        ),
        mutate(
            parent.margin_sd,
            anchor.margin_sd * 0.35,
            anchor.margin_sd * 2.50,
            "margin_sd",
        ),
        mutate(parent.home_strength_exponent, 0.25, 2.00, "home_strength_exponent"),
        mutate(parent.away_strength_exponent, 0.25, 2.00, "away_strength_exponent"),
        generation,
        parent.profile_hash,
        "train_search_candidate",
    )


def score_profile(
    profile: AnalyticalProfile,
    games: tuple[HistoricalGame, ...],
    config: TuningConfig,
) -> AggregateScore:
    """Score a fixed profile without allowing outcome-dependent weight changes."""

    ensemble = create_ensemble(
        profile.league,
        (profile,),
        (1.0,),
        profile.evidence_status,
    )
    return score_fixed_ensemble(ensemble, ensemble.weights, games, 1.0, config)


def score_fixed_ensemble(
    ensemble: ModelEnsemble,
    weights: tuple[float, ...],
    games: tuple[HistoricalGame, ...],
    interval_scale: float,
    config: TuningConfig,
) -> AggregateScore:
    """Score a frozen ensemble on an explicitly supplied chronological block."""

    if not games:
        raise ValueError("At least one game is required for model scoring")
    inputs = tuple(
        ScoreInput(
            game.home_strength,
            game.away_strength,
            game.home_score,
            game.away_score,
        )
        for game in games
    )
    observations = score_observations(
        ensemble,
        weights,
        inputs,
        interval_scale,
        config.brier_weight,
    )
    return _aggregate(observations, config)


def evaluate_prequential(
    ensemble: ModelEnsemble,
    games: tuple[HistoricalGame, ...],
    config: TuningConfig,
) -> tuple[AggregateScore, AdaptiveState]:
    """Predict before each outcome, then adjust weights and intervals exactly once."""

    if not games:
        raise ValueError("Prequential evaluation requires at least one chronological game")
    state = create_adaptive_state(
        ensemble,
        config.online_learning_rate,
        config.interval_learning_rate,
        config.target_coverage,
        config.short_decay,
        config.long_decay,
        config.drift_threshold,
        config.minimum_drift_observations,
    )
    observations = []
    for game in sorted(games, key=lambda item: item.decision_time):
        state, observation = update_adaptive_state(
            state,
            ensemble,
            game.home_strength,
            game.away_strength,
            game.home_score,
            game.away_score,
            config.brier_weight,
        )
        observations.append(observation)
    return _aggregate(tuple(observations), config), state


def create_champion_bundle(
    results: tuple[ImprovementResult, ...],
    protocol_version: str,
    created_at: str,
) -> ChampionBundle:
    """Freeze selected champions with explicit rollback hashes."""

    if not results:
        raise ValueError("Champion bundle requires at least one improvement result")
    _validate_bundle_identity(protocol_version, created_at)
    champions = tuple(
        LeagueChampion(
            result.league,
            result.selected_ensemble,
            result.selected_state,
            result.promoted,
            result.incumbent_ensemble,
            result.incumbent_state,
        )
        for result in sorted(results, key=lambda item: item.league)
    )
    content = {
        "champions": [_champion_to_dict(champion) for champion in champions],
        "created_at": created_at,
        "protocol_version": protocol_version,
    }
    bundle_hash = _json_hash(content, b"USE-BUNDLE-V1")
    return ChampionBundle(protocol_version, created_at, champions, bundle_hash)


def verify_champion_bundle(bundle: ChampionBundle) -> None:
    """Verify all model/state hashes and the bundle checkpoint envelope."""

    if not bundle.champions:
        raise ValueError("Champion bundle must not be empty")
    for champion in bundle.champions:
        verify_ensemble(champion.ensemble)
        verify_adaptive_state(champion.state, champion.ensemble)
        verify_ensemble(champion.rollback_ensemble)
        verify_adaptive_state(champion.rollback_state, champion.rollback_ensemble)
        if champion.league != champion.ensemble.league:
            raise ValueError(f"Champion league mismatch: {champion.league!r}")
        if champion.league != champion.rollback_ensemble.league:
            raise ValueError(f"Rollback league mismatch: {champion.league!r}")
    rebuilt = create_champion_bundle_from_champions(
        bundle.champions,
        bundle.protocol_version,
        bundle.created_at,
    )
    if rebuilt.bundle_hash != bundle.bundle_hash:
        raise ValueError(
            "Champion bundle content hash mismatch: "
            f"expected={rebuilt.bundle_hash}, actual={bundle.bundle_hash}"
        )


def create_champion_bundle_from_champions(
    champions: tuple[LeagueChampion, ...],
    protocol_version: str,
    created_at: str,
) -> ChampionBundle:
    """Rebuild a bundle from parsed champion records."""

    if not champions:
        raise ValueError("Champion bundle requires at least one champion")
    _validate_bundle_identity(protocol_version, created_at)
    content = {
        "champions": [_champion_to_dict(champion) for champion in champions],
        "created_at": created_at,
        "protocol_version": protocol_version,
    }
    return ChampionBundle(
        protocol_version,
        created_at,
        champions,
        _json_hash(content, b"USE-BUNDLE-V1"),
    )


def write_improvement_artifacts(
    output: Path,
    results: tuple[ImprovementResult, ...],
    bundle: ChampionBundle,
    config: TuningConfig,
) -> None:
    """Atomically publish a model checkpoint, report, and chained decision ledger."""

    verify_champion_bundle(bundle)
    output.mkdir(parents=True, exist_ok=True)
    targets = (
        output / "champion_bundle.json",
        output / "improvement_report.json",
        output / "improvement_ledger.jsonl",
    )
    existing = tuple(path for path in targets if path.exists())
    if existing:
        raise FileExistsError(
            "Refusing to overwrite autonomous evidence artifacts: "
            f"{tuple(str(path) for path in existing)!r}"
        )
    bundle_value = _bundle_to_dict(bundle)
    report_value: JsonValue = {
        "bundle_hash": bundle.bundle_hash,
        "config": cast(JsonValue, asdict(config)),
        "results": cast(JsonValue, [asdict(result) for result in results]),
        "status": "chronological_calibration_only_not_real_world_certification",
    }
    ledger = _ledger_records(results, bundle.bundle_hash)
    _atomic_write(targets[0], _json_text(bundle_value))
    _atomic_write(targets[1], _json_text(report_value))
    _atomic_write(
        targets[2],
        "".join(_json_line(record) for record in ledger),
    )


def read_champion_bundle(path: Path) -> ChampionBundle:
    """Load and fully verify a champion checkpoint."""

    value = cast(dict[str, JsonValue], json.loads(path.read_text(encoding="utf-8")))
    champions_value = cast(list[JsonValue], value["champions"])
    champions = tuple(
        _champion_from_dict(cast(dict[str, JsonValue], item)) for item in champions_value
    )
    bundle = ChampionBundle(
        cast(str, value["protocol_version"]),
        cast(str, value["created_at"]),
        champions,
        cast(str, value["bundle_hash"]),
    )
    verify_champion_bundle(bundle)
    return bundle


def champion_for(bundle: ChampionBundle, league: str) -> LeagueChampion:
    """Resolve one verified league champion or fail explicitly."""

    verify_champion_bundle(bundle)
    normalized = league.strip().lower()
    for champion in bundle.champions:
        if champion.league == normalized:
            return champion
    raise KeyError(f"Champion bundle has no league: {normalized!r}")


def adapt_champion_on_shadow(
    bundle: ChampionBundle,
    league: str,
    games: tuple[HistoricalGame, ...],
    config: TuningConfig,
    created_at: str,
) -> ChampionBundle:
    """Update one champion only after chronologically revealed shadow outcomes."""

    validate_tuning_config(config)
    validate_historical_games(games)
    champion = champion_for(bundle, league)
    normalized = champion.league
    shadow = tuple(
        sorted(
            (
                game
                for game in games
                if game.league == normalized and game.split == "shadow"
            ),
            key=lambda game: game.decision_time,
        )
    )
    if not shadow:
        raise ValueError(f"No shadow outcomes available for league: {normalized!r}")
    if any(game.league != normalized or game.split != "shadow" for game in games):
        raise ValueError(
            "Online adaptation accepts exactly one league and shadow-split records only"
        )
    state = champion.state
    for game in shadow:
        state, _ = update_adaptive_state(
            state,
            champion.ensemble,
            game.home_strength,
            game.away_strength,
            game.home_score,
            game.away_score,
            config.brier_weight,
        )
    updated = LeagueChampion(
        champion.league,
        champion.ensemble,
        state,
        champion.promoted,
        champion.rollback_ensemble,
        champion.rollback_state,
    )
    champions = tuple(
        updated if item.league == normalized else item for item in bundle.champions
    )
    return create_champion_bundle_from_champions(
        champions,
        bundle.protocol_version,
        created_at,
    )


def write_champion_bundle(path: Path, bundle: ChampionBundle) -> None:
    """Atomically write one independently verifiable model checkpoint."""

    verify_champion_bundle(bundle)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise FileExistsError(f"Refusing to overwrite champion checkpoint: {path}")
    _atomic_write(path, _json_text(_bundle_to_dict(bundle)))


def verify_improvement_ledger(path: Path, bundle_hash: str) -> int:
    """Verify sequence, bundle binding, and the complete ledger hash chain."""

    lines = tuple(line for line in path.read_text(encoding="utf-8").splitlines() if line)
    if not lines:
        raise ValueError(f"Improvement ledger is empty: {path}")
    previous_hash = "0" * 64
    for sequence, line in enumerate(lines):
        parsed = cast(object, json.loads(line))
        if not isinstance(parsed, dict) or any(not isinstance(key, str) for key in parsed):
            raise ValueError(f"Malformed improvement ledger record: sequence={sequence}")
        record = cast(dict[str, JsonValue], parsed)
        actual_hash = cast(str, record.get("record_hash"))
        content = {key: value for key, value in record.items() if key != "record_hash"}
        if content.get("sequence") != sequence:
            raise ValueError(
                "Improvement ledger sequence mismatch: "
                f"expected={sequence}, actual={content.get('sequence')!r}"
            )
        if content.get("previous_hash") != previous_hash:
            raise ValueError(f"Improvement ledger previous hash mismatch: sequence={sequence}")
        if content.get("bundle_hash") != bundle_hash:
            raise ValueError(f"Improvement ledger bundle mismatch: sequence={sequence}")
        expected_hash = _json_hash(content, b"USE-LEDGER-V1")
        if actual_hash != expected_hash:
            raise ValueError(
                "Improvement ledger record hash mismatch: "
                f"sequence={sequence}, expected={expected_hash}, actual={actual_hash}"
            )
        previous_hash = actual_hash
    return len(lines)


def rollback_champion(
    bundle: ChampionBundle,
    league: str,
    created_at: str,
) -> ChampionBundle:
    """Create a new checkpoint with one league restored to its embedded incumbent."""

    champion = champion_for(bundle, league)
    restored = LeagueChampion(
        champion.league,
        champion.rollback_ensemble,
        champion.rollback_state,
        False,
        champion.rollback_ensemble,
        champion.rollback_state,
    )
    champions = tuple(
        restored if item.league == champion.league else item for item in bundle.champions
    )
    return create_champion_bundle_from_champions(
        champions,
        bundle.protocol_version,
        created_at,
    )


def _aggregate(
    observations: tuple[ObservationLoss, ...],
    config: TuningConfig,
) -> AggregateScore:
    if not observations:
        raise ValueError("Cannot aggregate an empty observation sequence")
    nll = statistics.fmean(
        observation.joint_negative_log_likelihood for observation in observations
    )
    brier = statistics.fmean(
        observation.home_win_brier for observation in observations
    )
    coverage = statistics.fmean(
        (
            float(observation.total_covered)
            + float(observation.margin_covered)
        )
        / 2.0
        for observation in observations
    )
    coverage_error = abs(coverage - config.target_coverage)
    composite = nll + config.brier_weight * brier + config.coverage_weight * coverage_error
    if any(not math.isfinite(value) for value in (nll, brier, coverage, composite)):
        raise RuntimeError("Non-finite model score blocks autonomous promotion")
    return AggregateScore(
        len(observations),
        nll,
        brier,
        coverage,
        coverage_error,
        composite,
    )


def _champion_to_dict(champion: LeagueChampion) -> dict[str, JsonValue]:
    return {
        "ensemble": _ensemble_to_dict(champion.ensemble),
        "league": champion.league,
        "promoted": champion.promoted,
        "rollback_ensemble": _ensemble_to_dict(champion.rollback_ensemble),
        "rollback_state": cast(JsonValue, asdict(champion.rollback_state)),
        "state": cast(JsonValue, asdict(champion.state)),
    }


def _champion_from_dict(value: dict[str, JsonValue]) -> LeagueChampion:
    ensemble = _ensemble_from_dict(cast(dict[str, JsonValue], value["ensemble"]))
    rollback_ensemble = _ensemble_from_dict(
        cast(dict[str, JsonValue], value["rollback_ensemble"])
    )
    state = _state_from_dict(cast(dict[str, JsonValue], value["state"]))
    rollback_state = _state_from_dict(cast(dict[str, JsonValue], value["rollback_state"]))
    return LeagueChampion(
        cast(str, value["league"]),
        ensemble,
        state,
        cast(bool, value["promoted"]),
        rollback_ensemble,
        rollback_state,
    )


def _state_from_dict(state_value: dict[str, JsonValue]) -> AdaptiveState:
    return AdaptiveState(
        cast(str, state_value["ensemble_hash"]),
        tuple(cast(list[float], state_value["weights"])),
        cast(float, state_value["learning_rate"]),
        cast(float, state_value["interval_scale"]),
        cast(float, state_value["interval_learning_rate"]),
        cast(float, state_value["target_coverage"]),
        cast(float, state_value["short_loss_ewma"]),
        cast(float, state_value["long_loss_ewma"]),
        cast(float, state_value["short_decay"]),
        cast(float, state_value["long_decay"]),
        cast(float, state_value["drift_threshold"]),
        cast(int, state_value["minimum_drift_observations"]),
        cast(int, state_value["observations"]),
        cast(float, state_value["drift_score"]),
        cast(str, state_value["status"]),
        cast(str, state_value["state_hash"]),
    )


def _ensemble_to_dict(ensemble: ModelEnsemble) -> dict[str, JsonValue]:
    return {
        "ensemble_hash": ensemble.ensemble_hash,
        "evidence_status": ensemble.evidence_status,
        "league": ensemble.league,
        "profiles": cast(JsonValue, [asdict(profile) for profile in ensemble.profiles]),
        "weights": cast(JsonValue, list(ensemble.weights)),
    }


def _ensemble_from_dict(value: dict[str, JsonValue]) -> ModelEnsemble:
    profiles = tuple(
        AnalyticalProfile(
            cast(str, profile["league"]),
            cast(float, profile["base_home_score"]),
            cast(float, profile["base_away_score"]),
            cast(float, profile["total_score_sd"]),
            cast(float, profile["margin_sd"]),
            cast(float, profile["home_strength_exponent"]),
            cast(float, profile["away_strength_exponent"]),
            cast(int, profile["generation"]),
            cast(str, profile["parent_hash"]),
            cast(str, profile["evidence_status"]),
            cast(str, profile["profile_hash"]),
        )
        for profile in cast(list[dict[str, JsonValue]], value["profiles"])
    )
    return ModelEnsemble(
        cast(str, value["league"]),
        profiles,
        tuple(cast(list[float], value["weights"])),
        cast(str, value["evidence_status"]),
        cast(str, value["ensemble_hash"]),
    )


def _bundle_to_dict(bundle: ChampionBundle) -> JsonValue:
    return {
        "bundle_hash": bundle.bundle_hash,
        "champions": [_champion_to_dict(champion) for champion in bundle.champions],
        "created_at": bundle.created_at,
        "protocol_version": bundle.protocol_version,
    }


def _ledger_records(
    results: tuple[ImprovementResult, ...],
    bundle_hash: str,
) -> tuple[dict[str, JsonValue], ...]:
    previous_hash = "0" * 64
    records: list[dict[str, JsonValue]] = []
    for sequence, result in enumerate(sorted(results, key=lambda item: item.league)):
        content: dict[str, JsonValue] = {
            "bundle_hash": bundle_hash,
            "challenger_ensemble_hash": result.challenger_ensemble.ensemble_hash,
            "decision": result.decision,
            "incumbent_ensemble_hash": result.incumbent_ensemble.ensemble_hash,
            "league": result.league,
            "previous_hash": previous_hash,
            "promoted": result.promoted,
            "relative_improvement": result.relative_improvement,
            "selected_ensemble_hash": result.selected_ensemble.ensemble_hash,
            "sequence": sequence,
        }
        record_hash = _json_hash(content, b"USE-LEDGER-V1")
        record = {**content, "record_hash": record_hash}
        records.append(record)
        previous_hash = record_hash
    return tuple(records)


def _json_hash(value: object, personalization: bytes) -> str:
    encoded = json.dumps(
        value,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode()
    return hashlib.blake2b(encoded, digest_size=32, person=personalization).hexdigest()


def _json_text(value: JsonValue) -> str:
    return json.dumps(value, allow_nan=False, indent=2, sort_keys=True) + "\n"


def _json_line(value: JsonValue) -> str:
    return json.dumps(value, allow_nan=False, separators=(",", ":"), sort_keys=True) + "\n"


def _atomic_write(path: Path, content: str) -> None:
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(content, encoding="utf-8")
    os.replace(temporary, path)


def _required_int(value: dict[str, object], key: str) -> int:
    item = value[key]
    if isinstance(item, bool) or not isinstance(item, int):
        raise ValueError(f"Tuning config field must be an integer: key={key!r}, value={item!r}")
    return item


def _required_float(value: dict[str, object], key: str) -> float:
    item = value[key]
    if isinstance(item, bool) or not isinstance(item, (int, float)):
        raise ValueError(f"Tuning config field must be numeric: key={key!r}, value={item!r}")
    return float(item)


def _validate_bundle_identity(protocol_version: str, created_at: str) -> None:
    if not protocol_version:
        raise ValueError("protocol_version must be non-empty")
    try:
        timestamp = datetime.fromisoformat(created_at)
    except ValueError as error:
        raise ValueError(f"created_at must be ISO-8601: {created_at!r}") from error
    if timestamp.utcoffset() is None:
        raise ValueError(f"created_at must include an offset: {created_at!r}")
