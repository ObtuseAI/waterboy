"""Point-in-time historical evaluation with proper distributional scores."""

from __future__ import annotations

import csv
import statistics
from dataclasses import dataclass
from datetime import datetime
from itertools import combinations
from pathlib import Path

from universal_sports_engine.analytical import simulate_many_analytical
from universal_sports_engine.league_packs.registry import league_ids


@dataclass(frozen=True, slots=True)
class HistoricalGame:
    game_id: str
    league: str
    decision_time: datetime
    features_available_at: datetime
    outcome_time: datetime
    home_score: int
    away_score: int
    home_strength: float
    away_strength: float
    split: str


@dataclass(frozen=True, slots=True)
class GameForecast:
    game_id: str
    league: str
    home_samples: tuple[int, ...]
    away_samples: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class AccuracyReport:
    league: str
    games: int
    samples_per_game: int
    home_score_mae: float
    away_score_mae: float
    total_score_mae: float
    home_win_brier: float
    home_score_crps: float
    away_score_crps: float
    score_interval_50_coverage: float
    score_interval_90_coverage: float
    evidence_status: str


def _timestamp(value: str, field: str, game_id: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as error:
        raise ValueError(
            f"Invalid ISO-8601 {field} for game {game_id!r}: {value!r}"
        ) from error
    if parsed.utcoffset() is None:
        raise ValueError(f"Timestamp must include an offset: game={game_id!r}, field={field}")
    return parsed


def load_historical_games(path: Path) -> tuple[HistoricalGame, ...]:
    """Load a strict point-in-time game manifest from CSV."""

    required = {
        "game_id",
        "league",
        "decision_time",
        "features_available_at",
        "outcome_time",
        "home_score",
        "away_score",
        "home_strength",
        "away_strength",
        "split",
    }
    with path.open("r", encoding="utf-8", newline="") as source:
        reader = csv.DictReader(source)
        missing = required.difference(reader.fieldnames or ())
        if missing:
            raise ValueError(f"Historical CSV is missing columns: {sorted(missing)!r}")
        games = tuple(
            HistoricalGame(
                game_id=row["game_id"],
                league=row["league"].strip().lower(),
                decision_time=_timestamp(row["decision_time"], "decision_time", row["game_id"]),
                features_available_at=_timestamp(
                    row["features_available_at"],
                    "features_available_at",
                    row["game_id"],
                ),
                outcome_time=_timestamp(row["outcome_time"], "outcome_time", row["game_id"]),
                home_score=int(row["home_score"]),
                away_score=int(row["away_score"]),
                home_strength=float(row["home_strength"]),
                away_strength=float(row["away_strength"]),
                split=row["split"].strip().lower(),
            )
            for row in reader
        )
    validate_historical_games(games)
    validate_chronological_splits(games)
    return games


def validate_historical_games(games: tuple[HistoricalGame, ...]) -> None:
    """Reject leakage, duplicates, invalid outcomes, and ambiguous evaluation splits."""

    if not games:
        raise ValueError("Historical evaluation requires at least one game")
    identifiers = tuple(game.game_id for game in games)
    if len(set(identifiers)) != len(identifiers):
        raise ValueError("Historical game IDs must be unique")
    supported = set(league_ids())
    for game in games:
        if game.league not in supported:
            raise ValueError(f"Unsupported historical league: {game.league!r}")
        if game.features_available_at > game.decision_time:
            raise ValueError(f"Feature leakage detected for game: {game.game_id}")
        if game.decision_time >= game.outcome_time:
            raise ValueError(f"Outcome must occur after decision time: {game.game_id}")
        if min(game.home_score, game.away_score) < 0:
            raise ValueError(f"Historical scores must be non-negative: {game.game_id}")
        if game.split not in {"train", "calibration", "test", "shadow"}:
            raise ValueError(f"Invalid chronological split for game: {game.game_id}")


def validate_chronological_splits(games: tuple[HistoricalGame, ...]) -> None:
    """Ensure earlier split outcomes precede later split decisions for each league."""

    split_order = ("train", "calibration", "test", "shadow")
    for league in {game.league for game in games}:
        league_games = tuple(game for game in games if game.league == league)
        for earlier, later in combinations(split_order, 2):
            earlier_games = tuple(game for game in league_games if game.split == earlier)
            later_games = tuple(game for game in league_games if game.split == later)
            if not earlier_games or not later_games:
                continue
            latest_outcome = max(game.outcome_time for game in earlier_games)
            earliest_decision = min(game.decision_time for game in later_games)
            if latest_outcome > earliest_decision:
                raise ValueError(
                    "Chronological split overlap detected: "
                    f"league={league}, earlier={earlier}, later={later}"
                )


def forecast_historical_games(
    games: tuple[HistoricalGame, ...],
    samples_per_game: int,
    seed: int,
) -> tuple[GameForecast, ...]:
    """Generate frozen F0 forecasts for a validated historical manifest."""

    validate_historical_games(games)
    if samples_per_game <= 0:
        raise ValueError(f"samples_per_game must be positive: {samples_per_game}")
    forecasts: list[GameForecast] = []
    for index, game in enumerate(games):
        samples = simulate_many_analytical(
            game.league,
            samples_per_game,
            seed + index * 1_000_000,
            game.home_strength,
            game.away_strength,
        )
        forecasts.append(
            GameForecast(
                game.game_id,
                game.league,
                tuple(sample.home_score for sample in samples),
                tuple(sample.away_score for sample in samples),
            )
        )
    return tuple(forecasts)


def _crps(samples: tuple[int, ...], outcome: int) -> float:
    ordered = tuple(sorted(samples))
    count = len(ordered)
    first_term = statistics.fmean(abs(sample - outcome) for sample in ordered)
    pair_term = sum((2 * index - count + 1) * sample for index, sample in enumerate(ordered))
    return first_term - pair_term / count**2


def _quantile(samples: tuple[int, ...], probability: float) -> int:
    ordered = tuple(sorted(samples))
    index = min(len(ordered) - 1, max(0, round(probability * (len(ordered) - 1))))
    return ordered[index]


def _covered(samples: tuple[int, ...], outcome: int, interval: float) -> bool:
    tail = (1.0 - interval) / 2.0
    return _quantile(samples, tail) <= outcome <= _quantile(samples, 1.0 - tail)


def evaluate_forecasts(
    games: tuple[HistoricalGame, ...],
    forecasts: tuple[GameForecast, ...],
) -> AccuracyReport:
    """Evaluate score distributions and outcome probabilities on frozen games."""

    validate_historical_games(games)
    if any(game.split != "test" for game in games):
        raise ValueError("Accuracy reporting accepts only the frozen test split")
    forecast_by_id = {forecast.game_id: forecast for forecast in forecasts}
    if len(forecast_by_id) != len(forecasts) or set(forecast_by_id) != {
        game.game_id for game in games
    }:
        raise ValueError("Forecast IDs must exactly match historical game IDs")
    sample_counts = {len(forecast.home_samples) for forecast in forecasts}
    if len(sample_counts) != 1 or 0 in sample_counts:
        raise ValueError("Every forecast must contain the same positive sample count")
    league_set = {game.league for game in games}
    league = league_set.pop() if len(league_set) == 1 else "multi_league"
    home_errors: list[float] = []
    away_errors: list[float] = []
    total_errors: list[float] = []
    brier_scores: list[float] = []
    home_crps: list[float] = []
    away_crps: list[float] = []
    coverage_50: list[bool] = []
    coverage_90: list[bool] = []
    for game in games:
        forecast = forecast_by_id[game.game_id]
        if forecast.league != game.league or len(forecast.home_samples) != len(
            forecast.away_samples
        ):
            raise ValueError(f"Malformed forecast for game: {game.game_id}")
        predicted_home = statistics.fmean(forecast.home_samples)
        predicted_away = statistics.fmean(forecast.away_samples)
        home_errors.append(abs(predicted_home - game.home_score))
        away_errors.append(abs(predicted_away - game.away_score))
        total_errors.append(
            abs(predicted_home + predicted_away - game.home_score - game.away_score)
        )
        home_win_probability = statistics.fmean(
            float(home > away)
            for home, away in zip(
                forecast.home_samples,
                forecast.away_samples,
                strict=True,
            )
        )
        if game.home_score > game.away_score:
            target = 1.0
        elif game.home_score < game.away_score:
            target = 0.0
        else:
            target = 0.5
        brier_scores.append((home_win_probability - target) ** 2)
        home_crps.append(_crps(forecast.home_samples, game.home_score))
        away_crps.append(_crps(forecast.away_samples, game.away_score))
        coverage_50.extend(
            (
                _covered(forecast.home_samples, game.home_score, 0.50),
                _covered(forecast.away_samples, game.away_score, 0.50),
            )
        )
        coverage_90.extend(
            (
                _covered(forecast.home_samples, game.home_score, 0.90),
                _covered(forecast.away_samples, game.away_score, 0.90),
            )
        )
    return AccuracyReport(
        league,
        len(games),
        sample_counts.pop(),
        statistics.fmean(home_errors),
        statistics.fmean(away_errors),
        statistics.fmean(total_errors),
        statistics.fmean(brier_scores),
        statistics.fmean(home_crps),
        statistics.fmean(away_crps),
        statistics.fmean(coverage_50),
        statistics.fmean(coverage_90),
        "historical_test_evaluation_not_certification",
    )
