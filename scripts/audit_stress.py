"""Run deterministic randomized scenario and integrity stress checks."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from universal_sports_engine.core.result_integrity import verify_result
from universal_sports_engine.core.rng import unit
from universal_sports_engine.league_packs.registry import league_ids
from universal_sports_engine.simulation import simulate_scenario


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--games-per-league", required=True, type=int)
    parser.add_argument("--seed", required=True, type=int)
    parser.add_argument("--output", required=True, type=Path)
    return parser.parse_args()


def main() -> None:
    args = _arguments()
    if args.games_per_league <= 0:
        raise ValueError(f"games-per-league must be positive: {args.games_per_league}")
    rows: list[dict[str, object]] = []
    for league_index, league in enumerate(league_ids()):
        started = time.perf_counter()
        event_count = 0
        maximum_events = 0
        for game_index in range(args.games_per_league):
            game_seed = args.seed + league_index * 1_000_000 + game_index
            home_strength = 0.5 + unit(game_seed, league, "stress", "home")
            away_strength = 0.5 + unit(game_seed, league, "stress", "away")
            result = simulate_scenario(league, game_seed, home_strength, away_strength)
            verify_result(result)
            event_count += len(result.events)
            maximum_events = max(maximum_events, len(result.events))
        elapsed = time.perf_counter() - started
        rows.append(
            {
                "league": league,
                "games": args.games_per_league,
                "events": event_count,
                "maximum_events_per_game": maximum_events,
                "failures": 0,
                "elapsed_seconds": elapsed,
            }
        )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(rows, indent=2, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
