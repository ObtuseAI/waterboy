"""Audit recursive improvement on explicitly synthetic, non-certifying fixtures."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from pathlib import Path

from universal_sports_engine.accuracy import HistoricalGame
from universal_sports_engine.adaptive import (
    create_profile,
    reference_profile,
    sample_profile_scores,
)
from universal_sports_engine.autotune import (
    adapt_champion_on_shadow,
    champion_for,
    create_champion_bundle,
    load_tuning_config,
    read_champion_bundle,
    run_recursive_improvement,
    verify_improvement_ledger,
    write_champion_bundle,
    write_improvement_artifacts,
)
from universal_sports_engine.league_packs.registry import league_ids
from universal_sports_engine.reference import ANCHORS


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--artifacts", required=True, type=Path)
    return parser.parse_args()


def _fixtures(config_path: Path) -> tuple[HistoricalGame, ...]:
    config = load_tuning_config(config_path)
    games: list[HistoricalGame] = []
    base_time = datetime(2020, 1, 1, 12, tzinfo=UTC)
    for league_index, league in enumerate(league_ids()):
        anchor = ANCHORS[league]
        reference = reference_profile(league)
        target = create_profile(
            league,
            anchor.mean_home_score * (0.86 + league_index * 0.01),
            anchor.mean_away_score * (0.88 + league_index * 0.008),
            anchor.total_score_sd * (0.72 + league_index * 0.02),
            anchor.margin_sd * (0.76 + league_index * 0.015),
            1.12,
            0.92,
            1,
            reference.profile_hash,
            "synthetic_autonomy_audit_target",
        )
        shadow_games = config.minimum_drift_observations
        count = (
            config.minimum_train_games
            + config.minimum_calibration_games
            + shadow_games
        )
        for index in range(count):
            if index < config.minimum_train_games:
                split = "train"
            elif index < config.minimum_train_games + config.minimum_calibration_games:
                split = "calibration"
            else:
                split = "shadow"
            decision = base_time + timedelta(days=league_index * 1_000 + index)
            home_strength = 0.75 + (index % 11) * 0.05
            away_strength = 0.78 + (index % 9) * 0.05
            home_score, away_score = sample_profile_scores(
                target,
                config.seed + league_index * 100_000 + index,
                home_strength,
                away_strength,
            )
            games.append(
                HistoricalGame(
                    f"{league}-synthetic-{index:04d}",
                    league,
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


def main() -> None:
    args = _arguments()
    config = load_tuning_config(args.config)
    games = _fixtures(args.config)
    first = run_recursive_improvement(games, config)
    second = run_recursive_improvement(games, config)
    deterministic = first == second
    calibration_games = tuple(game for game in games if game.split == "calibration")
    evidence_cutoff = max(game.outcome_time for game in calibration_games).isoformat()
    bundle = create_champion_bundle(first, "recursive-calibration-v1", evidence_cutoff)
    write_improvement_artifacts(args.artifacts, first, bundle, config)
    reloaded = read_champion_bundle(args.artifacts / "champion_bundle.json")
    bundle_reproduced = reloaded == bundle
    ledger_records = verify_improvement_ledger(
        args.artifacts / "improvement_ledger.jsonl",
        bundle.bundle_hash,
    )
    adapted = bundle
    for league in league_ids():
        shadow = tuple(
            game
            for game in games
            if game.league == league and game.split == "shadow"
        )
        adapted = adapt_champion_on_shadow(
            adapted,
            league,
            shadow,
            config,
            max(game.outcome_time for game in shadow).isoformat(),
        )
    shadow_path = args.artifacts / "shadow_adapted_bundle.json"
    write_champion_bundle(shadow_path, adapted)
    shadow_reproduced = read_champion_bundle(shadow_path) == adapted
    shadow_weight_adjustments = sum(
        champion_for(adapted, league).state.weights
        != champion_for(bundle, league).state.weights
        for league in league_ids()
    )
    shadow_drift_alerts = sum(
        champion_for(adapted, league).state.status == "drift_alert"
        for league in league_ids()
    )
    promotions = sum(result.promoted for result in first)
    adjusted_weights = sum(
        result.challenger_state.weights != result.challenger_ensemble.weights
        for result in first
    )
    report = {
        "bundle_hash": bundle.bundle_hash,
        "bundle_reproduced": bundle_reproduced,
        "deterministic_recursive_search": deterministic,
        "evidence_status": "synthetic_autonomy_audit_not_real_world_certification",
        "leagues": [
            {
                "challenger_score": asdict(result.challenger_calibration_score),
                "decision": result.decision,
                "generations": len(result.generations),
                "incumbent_score": asdict(result.incumbent_calibration_score),
                "league": result.league,
                "promoted": result.promoted,
                "relative_improvement": result.relative_improvement,
                "selected_ensemble_hash": result.selected_ensemble.ensemble_hash,
                "selected_state_hash": result.selected_state.state_hash,
            }
            for result in first
        ],
        "promotions": promotions,
        "shadow_bundle_hash": adapted.bundle_hash,
        "shadow_bundle_reproduced": shadow_reproduced,
        "shadow_drift_alerts": shadow_drift_alerts,
        "shadow_weight_adjustments": shadow_weight_adjustments,
        "verified_ledger_records": ledger_records,
        "total_leagues": len(first),
        "weight_adjustments": adjusted_weights,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    if args.output.exists():
        raise FileExistsError(f"Refusing to overwrite autonomy audit: {args.output}")
    args.output.write_text(
        json.dumps(report, allow_nan=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    if not deterministic or not bundle_reproduced or not shadow_reproduced:
        raise RuntimeError(
            "Autonomy audit failed reproducibility: "
            f"deterministic={deterministic}, bundle_reproduced={bundle_reproduced}, "
            f"shadow_reproduced={shadow_reproduced}"
        )
    if promotions == 0 or adjusted_weights == 0 or shadow_weight_adjustments == 0:
        raise RuntimeError(
            "Autonomy audit failed learning controls: "
            f"promotions={promotions}, weight_adjustments={adjusted_weights}, "
            f"shadow_weight_adjustments={shadow_weight_adjustments}"
        )


if __name__ == "__main__":
    main()
