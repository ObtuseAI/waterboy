from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from universal_sports_engine.accuracy import (
    HistoricalGame,
    evaluate_forecasts,
    forecast_historical_games,
    validate_chronological_splits,
    validate_historical_games,
)


def _games() -> tuple[HistoricalGame, ...]:
    decision = datetime(2025, 1, 1, 12, tzinfo=UTC)
    return tuple(
        HistoricalGame(
            f"game-{index}",
            "nba",
            decision + timedelta(days=index),
            decision + timedelta(days=index, hours=-1),
            decision + timedelta(days=index, hours=3),
            112 + index,
            108 + index,
            1.0,
            1.0,
            "test",
        )
        for index in range(4)
    )


def test_historical_forecast_evaluation_is_reproducible() -> None:
    games = _games()
    first = forecast_historical_games(games, 200, 77)
    second = forecast_historical_games(games, 200, 77)
    assert first == second
    report = evaluate_forecasts(games, first)
    assert report.games == 4
    assert report.samples_per_game == 200
    assert 0.0 <= report.home_win_brier <= 1.0
    assert 0.0 <= report.score_interval_90_coverage <= 1.0
    assert report.evidence_status == "historical_test_evaluation_not_certification"


def test_historical_manifest_rejects_temporal_leakage() -> None:
    games = _games()
    leaked = replace(games[0], features_available_at=games[0].decision_time + timedelta(seconds=1))
    with pytest.raises(ValueError, match="leakage"):
        validate_historical_games((leaked, *games[1:]))


def test_accuracy_report_rejects_non_test_records() -> None:
    games = _games()
    forecasts = forecast_historical_games(games, 20, 9)
    with pytest.raises(ValueError, match="test split"):
        evaluate_forecasts((replace(games[0], split="train"), *games[1:]), forecasts)


def test_split_validator_rejects_overlapping_outcomes() -> None:
    games = _games()
    training = replace(
        games[0],
        split="train",
        outcome_time=games[1].decision_time + timedelta(hours=1),
    )
    testing = replace(games[1], split="calibration")
    with pytest.raises(ValueError, match="overlap"):
        validate_chronological_splits((training, testing))
