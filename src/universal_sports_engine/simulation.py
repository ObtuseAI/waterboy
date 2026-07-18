"""Public simulation, batch, and paired counterfactual APIs."""

from __future__ import annotations

import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass

import __main__
from universal_sports_engine.core.types import (
    GameResult,
    ParallelExecutionUnavailableError,
)
from universal_sports_engine.league_packs.registry import simulator_for


@dataclass(frozen=True, slots=True)
class CounterfactualResult:
    baseline: GameResult
    intervention: GameResult
    home_score_delta: int
    away_score_delta: int
    shared_seed: int


def simulate_scenario(
    league: str,
    seed: int,
    home_strength: float,
    away_strength: float,
) -> GameResult:
    """Simulate one explicit scenario."""

    if seed < 0:
        raise ValueError(f"seed must be non-negative: {seed}")
    if not 0.25 <= home_strength <= 2.0 or not 0.25 <= away_strength <= 2.0:
        raise ValueError(
            "Strength multipliers must be within [0.25, 2.0]: "
            f"home={home_strength}, away={away_strength}"
        )
    return simulator_for(league)(seed, home_strength, away_strength)


def simulate_game(league: str, seed: int) -> GameResult:
    """Simulate a neutral-strength complete game."""

    return simulate_scenario(league, seed, 1.0, 1.0)


def _batch_task(task: tuple[str, int]) -> GameResult:
    league, seed = task
    return simulate_game(league, seed)


def simulate_many(league: str, games: int, seed: int, workers: int) -> tuple[GameResult, ...]:
    """Simulate a reproducible batch, optionally across processes."""

    if games <= 0:
        raise ValueError(f"games must be positive: {games}")
    if workers <= 0:
        raise ValueError(f"workers must be positive: {workers}")
    if workers == 1:
        return tuple(simulate_game(league, seed + index) for index in range(games))
    main_file = str(getattr(__main__, "__file__", ""))
    if os.name == "nt" and (not main_file or main_file.startswith("<")):
        raise ParallelExecutionUnavailableError(
            "Windows process workers require an importable __main__ file; "
            "run through sports-engine, pytest, or a script guarded by "
            "if __name__ == '__main__'"
        )
    tasks = ((league, seed + index) for index in range(games))
    with ProcessPoolExecutor(max_workers=workers) as executor:
        return tuple(executor.map(_batch_task, tasks, chunksize=max(1, games // (workers * 4))))


def counterfactual_game(
    league: str,
    seed: int,
    home_strength: float,
    away_strength: float,
) -> CounterfactualResult:
    """Compare an intervention with a neutral baseline using shared random labels."""

    baseline = simulate_scenario(league, seed, 1.0, 1.0)
    intervention = simulate_scenario(league, seed, home_strength, away_strength)
    return CounterfactualResult(
        baseline=baseline,
        intervention=intervention,
        home_score_delta=intervention.home_score - baseline.home_score,
        away_score_delta=intervention.away_score - baseline.away_score,
        shared_seed=seed,
    )
