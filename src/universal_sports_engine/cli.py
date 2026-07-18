"""Command-line interface for simulation, validation, and evidence inspection."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from universal_sports_engine.accuracy import (
    evaluate_forecasts,
    forecast_historical_games,
    load_historical_games,
)
from universal_sports_engine.analytical import (
    simulate_analytical,
    simulate_ensemble_analytical,
)
from universal_sports_engine.autotune import (
    adapt_champion_on_shadow,
    champion_for,
    create_champion_bundle,
    load_tuning_config,
    read_champion_bundle,
    rollback_champion,
    run_recursive_improvement,
    verify_improvement_ledger,
    write_champion_bundle,
    write_improvement_artifacts,
)
from universal_sports_engine.core.replay_io import read_result, write_result
from universal_sports_engine.core.types import GameResult
from universal_sports_engine.league_packs.registry import league_identities, league_ids
from universal_sports_engine.season import round_robin_schedule, simulate_season
from universal_sports_engine.simulation import counterfactual_game, simulate_game
from universal_sports_engine.validation import validate_all, validate_league


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="sports-engine")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("list-leagues")

    simulate = subparsers.add_parser("simulate")
    simulate.add_argument("--league", required=True, choices=league_ids())
    simulate.add_argument("--seed", required=True, type=int)
    simulate.add_argument("--export", required=False, type=Path)

    simulate_fast = subparsers.add_parser("simulate-fast")
    simulate_fast.add_argument("--league", required=True, choices=league_ids())
    simulate_fast.add_argument("--seed", required=True, type=int)
    simulate_fast.add_argument("--home-strength", required=True, type=float)
    simulate_fast.add_argument("--away-strength", required=True, type=float)

    season = subparsers.add_parser("simulate-season")
    season.add_argument("--league", required=True, choices=league_ids())
    season.add_argument("--teams", required=True, type=int)
    season.add_argument("--rounds", required=True, type=int)
    season.add_argument("--seed", required=True, type=int)

    replay = subparsers.add_parser("verify-replay")
    replay.add_argument("--path", required=True, type=Path)

    evaluate = subparsers.add_parser("evaluate-historical")
    evaluate.add_argument("--csv", required=True, type=Path)
    evaluate.add_argument("--samples", required=True, type=int)
    evaluate.add_argument("--seed", required=True, type=int)

    auto_improve = subparsers.add_parser("auto-improve")
    auto_improve.add_argument("--csv", required=True, type=Path)
    auto_improve.add_argument("--config", required=True, type=Path)
    auto_improve.add_argument("--output", required=True, type=Path)

    adaptive = subparsers.add_parser("simulate-adaptive")
    adaptive.add_argument("--bundle", required=True, type=Path)
    adaptive.add_argument("--league", required=True, choices=league_ids())
    adaptive.add_argument("--seed", required=True, type=int)
    adaptive.add_argument("--home-strength", required=True, type=float)
    adaptive.add_argument("--away-strength", required=True, type=float)

    adapt_online = subparsers.add_parser("adapt-online")
    adapt_online.add_argument("--csv", required=True, type=Path)
    adapt_online.add_argument("--config", required=True, type=Path)
    adapt_online.add_argument("--bundle", required=True, type=Path)
    adapt_online.add_argument("--league", required=True, choices=league_ids())
    adapt_online.add_argument("--output", required=True, type=Path)

    verify_autonomy = subparsers.add_parser("verify-autonomy")
    verify_autonomy.add_argument("--bundle", required=True, type=Path)
    verify_autonomy.add_argument("--ledger", required=True, type=Path)

    rollback = subparsers.add_parser("rollback-champion")
    rollback.add_argument("--bundle", required=True, type=Path)
    rollback.add_argument("--league", required=True, choices=league_ids())
    rollback.add_argument("--created-at", required=True)
    rollback.add_argument("--output", required=True, type=Path)

    validate = subparsers.add_parser("validate")
    validate.add_argument("--league", required=True, choices=("all", *league_ids()))
    validate.add_argument("--games", required=True, type=int)
    validate.add_argument("--seed", required=True, type=int)
    validate.add_argument("--workers", required=False, type=int, default=1)

    counterfactual = subparsers.add_parser("counterfactual")
    counterfactual.add_argument("--league", required=True, choices=league_ids())
    counterfactual.add_argument("--seed", required=True, type=int)
    counterfactual.add_argument("--home-strength", required=True, type=float)
    counterfactual.add_argument("--away-strength", required=True, type=float)
    return parser


def _result_summary(result: GameResult) -> dict[str, object]:
    return {
        "league": result.league,
        "home_score": result.home_score,
        "away_score": result.away_score,
        "seed": result.seed,
        "event_count": len(result.events),
        "final_event_hash": result.events[-1].event_hash,
        "result_hash": result.result_hash,
        "metadata": dict(result.metadata),
    }


def main() -> None:
    args = _parser().parse_args()
    output: object
    if args.command == "list-leagues":
        output = [asdict(identity) for identity in league_identities()]
    elif args.command == "simulate":
        result = simulate_game(args.league, args.seed)
        if args.export is not None:
            write_result(args.export, result)
        output = _result_summary(result)
    elif args.command == "simulate-fast":
        output = asdict(
            simulate_analytical(
                args.league,
                args.seed,
                args.home_strength,
                args.away_strength,
            )
        )
    elif args.command == "simulate-season":
        if args.teams < 2:
            raise ValueError(f"teams must be at least two: {args.teams}")
        teams = tuple(f"team-{index:02d}" for index in range(args.teams))
        strengths = tuple((team, 1.0) for team in teams)
        schedule = round_robin_schedule(teams, args.rounds, args.seed)
        season_result = simulate_season(args.league, schedule, strengths)
        output = {
            "league": season_result.league,
            "games": len(season_result.games),
            "standings": [asdict(row) for row in season_result.standings],
        }
    elif args.command == "verify-replay":
        output = _result_summary(read_result(args.path))
    elif args.command == "evaluate-historical":
        manifest_games = load_historical_games(args.csv)
        games = tuple(game for game in manifest_games if game.split == "test")
        if not games:
            raise ValueError("Historical manifest contains no test-split games")
        output = asdict(
            evaluate_forecasts(
                games,
                forecast_historical_games(games, args.samples, args.seed),
            )
        )
    elif args.command == "auto-improve":
        manifest_games = load_historical_games(args.csv)
        config = load_tuning_config(args.config)
        results = run_recursive_improvement(manifest_games, config)
        calibration_games = tuple(
            game for game in manifest_games if game.split == "calibration"
        )
        if not calibration_games:
            raise ValueError("Historical manifest contains no calibration-split games")
        evidence_cutoff = max(game.outcome_time for game in calibration_games).isoformat()
        bundle = create_champion_bundle(results, "recursive-calibration-v1", evidence_cutoff)
        write_improvement_artifacts(args.output, results, bundle, config)
        output = {
            "bundle_hash": bundle.bundle_hash,
            "champions": [
                {
                    "league": result.league,
                    "promoted": result.promoted,
                    "decision": result.decision,
                    "relative_improvement": result.relative_improvement,
                    "ensemble_hash": result.selected_ensemble.ensemble_hash,
                    "adaptive_state_hash": result.selected_state.state_hash,
                }
                for result in results
            ],
            "output": str(args.output.resolve()),
            "status": "chronological_calibration_only_not_real_world_certification",
        }
    elif args.command == "simulate-adaptive":
        bundle = read_champion_bundle(args.bundle)
        champion = champion_for(bundle, args.league)
        output = asdict(
            simulate_ensemble_analytical(
                champion.ensemble,
                champion.state,
                args.seed,
                args.home_strength,
                args.away_strength,
            )
        )
    elif args.command == "adapt-online":
        manifest_games = load_historical_games(args.csv)
        shadow_games = tuple(
            game
            for game in manifest_games
            if game.league == args.league and game.split == "shadow"
        )
        if not shadow_games:
            raise ValueError(
                f"Historical manifest contains no shadow games for league: {args.league!r}"
            )
        config = load_tuning_config(args.config)
        bundle = read_champion_bundle(args.bundle)
        evidence_cutoff = max(game.outcome_time for game in shadow_games).isoformat()
        adapted = adapt_champion_on_shadow(
            bundle,
            args.league,
            shadow_games,
            config,
            evidence_cutoff,
        )
        if args.output.exists():
            raise FileExistsError(f"Refusing to overwrite adaptive checkpoint: {args.output}")
        write_champion_bundle(args.output, adapted)
        updated = champion_for(adapted, args.league)
        output = {
            "bundle_hash": adapted.bundle_hash,
            "league": updated.league,
            "observations": updated.state.observations,
            "status": updated.state.status,
            "drift_score": updated.state.drift_score,
            "weights": updated.state.weights,
            "output": str(args.output.resolve()),
        }
    elif args.command == "verify-autonomy":
        bundle = read_champion_bundle(args.bundle)
        output = {
            "bundle_hash": bundle.bundle_hash,
            "champions": len(bundle.champions),
            "ledger_records": verify_improvement_ledger(args.ledger, bundle.bundle_hash),
            "status": "verified",
        }
    elif args.command == "rollback-champion":
        bundle = read_champion_bundle(args.bundle)
        rolled_back = rollback_champion(
            bundle,
            args.league,
            args.created_at,
        )
        if args.output.exists():
            raise FileExistsError(f"Refusing to overwrite rollback checkpoint: {args.output}")
        write_champion_bundle(args.output, rolled_back)
        restored = champion_for(rolled_back, args.league)
        output = {
            "bundle_hash": rolled_back.bundle_hash,
            "league": restored.league,
            "ensemble_hash": restored.ensemble.ensemble_hash,
            "state_hash": restored.state.state_hash,
            "status": "rolled_back_to_embedded_incumbent",
            "output": str(args.output.resolve()),
        }
    elif args.command == "validate":
        reports = (
            validate_all(args.games, args.seed, args.workers)
            if args.league == "all"
            else (validate_league(args.league, args.games, args.seed, args.workers),)
        )
        output = [asdict(report) for report in reports]
    elif args.command == "counterfactual":
        paired = counterfactual_game(
            args.league,
            args.seed,
            args.home_strength,
            args.away_strength,
        )
        output = {
            "baseline": _result_summary(paired.baseline),
            "intervention": _result_summary(paired.intervention),
            "home_score_delta": paired.home_score_delta,
            "away_score_delta": paired.away_score_delta,
            "shared_seed": paired.shared_seed,
        }
    else:
        raise AssertionError(f"Unhandled command: {args.command}")
    print(json.dumps(output, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
