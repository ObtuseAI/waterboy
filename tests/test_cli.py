from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


def _run(*arguments: str) -> object:
    completed = subprocess.run(
        [sys.executable, "-m", "universal_sports_engine.cli", *arguments],
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(completed.stdout)


def test_list_leagues_cli() -> None:
    output = _run("list-leagues")
    assert {item["league_id"] for item in output} == {
        "mlb",
        "nba",
        "wnba",
        "ncaambb",
        "nfl",
        "ncaaf",
        "nhl",
    }


def test_simulate_cli() -> None:
    output = _run("simulate", "--league", "wnba", "--seed", "123")
    assert output["league"] == "wnba"
    assert output["event_count"] > 0


def test_simulate_fast_cli() -> None:
    output = _run(
        "simulate-fast",
        "--league",
        "nba",
        "--seed",
        "123",
        "--home-strength",
        "1.0",
        "--away-strength",
        "1.0",
    )
    assert output["league"] == "nba"
    assert output["fidelity"] == "F0_ANALYTICAL"


def test_export_and_verify_replay_cli(tmp_path) -> None:
    replay_path = tmp_path / "game.json"
    created = _run("simulate", "--league", "nfl", "--seed", "9", "--export", str(replay_path))
    verified = _run("verify-replay", "--path", str(replay_path))
    assert created == verified


def test_simulate_season_cli() -> None:
    output = _run(
        "simulate-season",
        "--league",
        "wnba",
        "--teams",
        "4",
        "--rounds",
        "1",
        "--seed",
        "9",
    )
    assert output["games"] == 6
    assert len(output["standings"]) == 4


def test_evaluate_historical_cli(tmp_path) -> None:
    csv_path = tmp_path / "historical.csv"
    csv_path.write_text(
        "game_id,league,decision_time,features_available_at,outcome_time,"
        "home_score,away_score,home_strength,away_strength,split\n"
        "g1,nhl,2025-01-01T12:00:00+00:00,2025-01-01T11:00:00+00:00,"
        "2025-01-01T15:00:00+00:00,3,2,1.0,1.0,test\n",
        encoding="utf-8",
    )
    output = _run(
        "evaluate-historical",
        "--csv",
        str(csv_path),
        "--samples",
        "100",
        "--seed",
        "7",
    )
    assert output["games"] == 1
    assert output["evidence_status"] == "historical_test_evaluation_not_certification"


def test_windows_interactive_parallelism_fails_with_actionable_error() -> None:
    if sys.platform != "win32":
        return
    completed = subprocess.run(
        [
            sys.executable,
            "-c",
            "from universal_sports_engine.simulation import simulate_many; "
            "simulate_many('nba', 2, 1, 2)",
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed.returncode != 0
    assert "importable __main__ file" in completed.stderr


def test_auto_improve_and_adaptive_simulation_cli(tmp_path: Path) -> None:
    csv_path = tmp_path / "autonomy.csv"
    rows = [
        "game_id,league,decision_time,features_available_at,outcome_time,"
        "home_score,away_score,home_strength,away_strength,split"
    ]
    for index in range(8):
        day = index + 1
        split = "train" if index < 4 else "calibration"
        rows.append(
            f"g{index},nhl,2025-01-{day:02d}T12:00:00+00:00,"
            f"2025-01-{day:02d}T11:00:00+00:00,"
            f"2025-01-{day:02d}T15:00:00+00:00,3,2,1.0,1.0,{split}"
        )
    csv_path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    config_path = tmp_path / "config.json"
    config_path.write_text(
        json.dumps(
            {
                "brier_weight": 2.0,
                "coverage_weight": 1.0,
                "drift_threshold": 1.0,
                "elite_count": 2,
                "experts_per_ensemble": 2,
                "generations": 1,
                "interval_learning_rate": 0.04,
                "long_decay": 0.03,
                "maximum_brier_deterioration": 0.1,
                "maximum_coverage_error_deterioration": 0.1,
                "minimum_calibration_games": 4,
                "minimum_drift_observations": 10,
                "minimum_relative_improvement": 0.0,
                "minimum_train_games": 4,
                "mutation_scale": 0.1,
                "online_learning_rate": 0.2,
                "population_size": 4,
                "seed": 7,
                "short_decay": 0.2,
                "target_coverage": 0.9,
            }
        ),
        encoding="utf-8",
    )
    artifacts = tmp_path / "artifacts"
    improved = _run(
        "auto-improve",
        "--csv",
        str(csv_path),
        "--config",
        str(config_path),
        "--output",
        str(artifacts),
    )
    assert improved["champions"][0]["league"] == "nhl"
    adaptive = _run(
        "simulate-adaptive",
        "--bundle",
        str(artifacts / "champion_bundle.json"),
        "--league",
        "nhl",
        "--seed",
        "12",
        "--home-strength",
        "1.0",
        "--away-strength",
        "1.0",
    )
    assert adaptive["fidelity"] == "F0_ADAPTIVE_ENSEMBLE"
