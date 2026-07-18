from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from universal_sports_engine.accuracy import HistoricalGame
from universal_sports_engine.adaptive import (
    create_adaptive_state,
    create_ensemble,
    create_profile,
    reference_profile,
    sample_profile_scores,
    update_adaptive_state,
)
from universal_sports_engine.analytical import simulate_ensemble_analytical
from universal_sports_engine.autotune import (
    TuningConfig,
    champion_for,
    create_champion_bundle,
    read_champion_bundle,
    rollback_champion,
    tune_league,
    verify_improvement_ledger,
    write_improvement_artifacts,
)
from universal_sports_engine.reference import ANCHORS


def _config() -> TuningConfig:
    return TuningConfig(
        3,
        10,
        3,
        4,
        0.18,
        24,
        16,
        0.0,
        0.03,
        0.08,
        2.0,
        1.0,
        0.35,
        0.04,
        0.90,
        0.20,
        0.03,
        0.50,
        20,
        77,
    )


def _synthetic_games() -> tuple[HistoricalGame, ...]:
    anchor = ANCHORS["nba"]
    target = create_profile(
        "nba",
        anchor.mean_home_score * 0.84,
        anchor.mean_away_score * 0.86,
        anchor.total_score_sd * 0.72,
        anchor.margin_sd * 0.78,
        1.18,
        0.91,
        1,
        reference_profile("nba").profile_hash,
        "synthetic_test_target",
    )
    start = datetime(2024, 1, 1, 12, tzinfo=UTC)
    games: list[HistoricalGame] = []
    for index in range(48):
        split = "train" if index < 30 else "calibration"
        decision = start + timedelta(days=index)
        home_strength = 0.80 + (index % 9) * 0.05
        away_strength = 0.82 + (index % 7) * 0.05
        home_score, away_score = sample_profile_scores(
            target,
            9_000 + index,
            home_strength,
            away_strength,
        )
        games.append(
            HistoricalGame(
                f"nba-synthetic-{index:03d}",
                "nba",
                decision,
                decision - timedelta(hours=1),
                decision + timedelta(hours=3),
                home_score,
                away_score,
                home_strength,
                away_strength,
                split,
            )
        )
    return tuple(games)


def test_recursive_tuning_is_deterministic_and_checkpointed(tmp_path) -> None:
    games = _synthetic_games()
    first = tune_league("nba", games, _config())
    second = tune_league("nba", games, _config())
    assert first == second
    assert len(first.generations) == 3
    assert first.selected_state.observations == 18
    bundle = create_champion_bundle(
        (first,),
        "test-recursive-v1",
        max(game.outcome_time for game in games).isoformat(),
    )
    artifacts = tmp_path / "artifacts"
    write_improvement_artifacts(artifacts, (first,), bundle, _config())
    path = artifacts / "champion_bundle.json"
    loaded = read_champion_bundle(path)
    assert loaded == bundle
    assert (
        verify_improvement_ledger(
            artifacts / "improvement_ledger.jsonl",
            bundle.bundle_hash,
        )
        == 1
    )
    champion = champion_for(loaded, "nba")
    result = simulate_ensemble_analytical(champion.ensemble, champion.state, 12, 1.0, 1.0)
    assert result.ensemble_hash == champion.ensemble.ensemble_hash
    rolled_back = rollback_champion(loaded, "nba", "2025-01-01T00:00:00+00:00")
    restored = champion_for(rolled_back, "nba")
    assert restored.ensemble == champion.rollback_ensemble
    assert restored.state == champion.rollback_state
    ledger_path = artifacts / "improvement_ledger.jsonl"
    record = json.loads(ledger_path.read_text(encoding="utf-8"))
    record["decision"] = "tampered"
    ledger_path.write_text(json.dumps(record) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="record hash mismatch"):
        verify_improvement_ledger(ledger_path, bundle.bundle_hash)


def test_online_weights_reward_the_better_expert() -> None:
    anchor = ANCHORS["nba"]
    good = create_profile(
        "nba",
        anchor.mean_home_score * 0.82,
        anchor.mean_away_score * 0.83,
        anchor.total_score_sd * 0.75,
        anchor.margin_sd * 0.80,
        1.0,
        1.0,
        1,
        reference_profile("nba").profile_hash,
        "synthetic_good",
    )
    bad = reference_profile("nba")
    ensemble = create_ensemble("nba", (good, bad), (0.5, 0.5), "synthetic_ensemble")
    state = create_adaptive_state(ensemble, 0.4, 0.04, 0.90, 0.20, 0.03, 1.0, 20)
    for index in range(40):
        home_score, away_score = sample_profile_scores(good, 20_000 + index, 1.0, 1.0)
        state, _ = update_adaptive_state(
            state,
            ensemble,
            1.0,
            1.0,
            home_score,
            away_score,
            2.0,
        )
    assert state.weights[0] > state.weights[1]
    assert state.observations == 40


def test_adaptive_simulation_fails_closed_on_drift() -> None:
    profile = reference_profile("nhl")
    ensemble = create_ensemble("nhl", (profile,), (1.0,), "test")
    state = create_adaptive_state(ensemble, 0.2, 0.04, 0.90, 0.20, 0.03, 0.10, 4)
    drifted = replace(state, status="drift_alert")
    with pytest.raises(ValueError, match="content hash mismatch"):
        simulate_ensemble_analytical(ensemble, drifted, 1, 1.0, 1.0)


def test_tuning_rejects_insufficient_chronological_evidence() -> None:
    with pytest.raises(ValueError, match="Insufficient chronological training"):
        tune_league("nba", _synthetic_games()[:10], _config())
