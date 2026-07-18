"""Benchmark F0 and F1 throughput across supported worker counts."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from universal_sports_engine.analytical import simulate_many_analytical
from universal_sports_engine.league_packs.registry import league_ids
from universal_sports_engine.simulation import simulate_many


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--f1-games", required=True, type=int)
    parser.add_argument("--f0-games", required=True, type=int)
    parser.add_argument("--workers", required=True, type=int, nargs="+")
    parser.add_argument("--seed", required=True, type=int)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--minimum-f0-gps", required=True, type=float)
    parser.add_argument("--minimum-f1-gps", required=True, type=float)
    parser.add_argument("--minimum-speedup", required=True, type=float)
    return parser.parse_args()


def _f1_row(league: str, games: int, workers: int, seed: int) -> dict[str, object]:
    started = time.perf_counter()
    results = simulate_many(league, games, seed, workers)
    elapsed = time.perf_counter() - started
    return {
        "fidelity": "F1_EVENT",
        "league": league,
        "games": games,
        "workers": workers,
        "elapsed_seconds": elapsed,
        "games_per_second": games / elapsed,
        "events": sum(len(result.events) for result in results),
    }


def _f0_row(league: str, games: int, seed: int) -> dict[str, object]:
    started = time.perf_counter()
    results = simulate_many_analytical(league, games, seed, 1.0, 1.0)
    elapsed = time.perf_counter() - started
    return {
        "fidelity": "F0_ANALYTICAL",
        "league": league,
        "games": games,
        "workers": 1,
        "elapsed_seconds": elapsed,
        "games_per_second": games / elapsed,
        "events": 0,
        "results": len(results),
    }


def _numeric(row: dict[str, object], key: str) -> float:
    value = row[key]
    if not isinstance(value, int | float):
        raise TypeError(f"Expected numeric benchmark field: key={key}, value={value!r}")
    return float(value)


def main() -> None:
    args = _arguments()
    if args.f1_games <= 0 or args.f0_games <= 0 or any(worker <= 0 for worker in args.workers):
        raise ValueError("game and worker counts must be positive")
    rows: list[dict[str, object]] = []
    for index, league in enumerate(league_ids()):
        league_seed = args.seed + index * 1_000_000
        rows.append(_f0_row(league, args.f0_games, league_seed))
        rows.extend(
            _f1_row(league, args.f1_games, workers, league_seed)
            for workers in args.workers
        )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(rows, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    failures: list[str] = []
    for league in league_ids():
        league_rows = tuple(row for row in rows if row["league"] == league)
        analytical = next(row for row in league_rows if row["fidelity"] == "F0_ANALYTICAL")
        event_rows = tuple(row for row in league_rows if row["fidelity"] == "F1_EVENT")
        single = next((row for row in event_rows if row["workers"] == 1), None)
        if single is None:
            raise ValueError("Performance gate requires a one-worker benchmark")
        best = max(event_rows, key=lambda row: _numeric(row, "games_per_second"))
        if _numeric(analytical, "games_per_second") < args.minimum_f0_gps:
            failures.append(f"{league}.f0_throughput")
        if _numeric(single, "games_per_second") < args.minimum_f1_gps:
            failures.append(f"{league}.f1_throughput")
        speedup = _numeric(best, "games_per_second") / _numeric(single, "games_per_second")
        if speedup < args.minimum_speedup:
            failures.append(f"{league}.parallel_speedup")
    if failures:
        raise RuntimeError(f"Performance gates failed: {failures!r}")


if __name__ == "__main__":
    main()
