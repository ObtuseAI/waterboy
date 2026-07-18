from __future__ import annotations

import pytest

from universal_sports_engine.core.event_log import verify_events
from universal_sports_engine.core.types import UnknownLeagueError, payload_get
from universal_sports_engine.league_packs.registry import league_ids
from universal_sports_engine.league_packs.rule_packs import rule_pack_for
from universal_sports_engine.simulation import (
    counterfactual_game,
    simulate_game,
    simulate_many,
    simulate_scenario,
)


@pytest.mark.parametrize("league", league_ids())
def test_every_league_completes_with_replayable_events(league: str) -> None:
    result = simulate_game(league, 17)
    assert result.league == league
    assert result.home_score >= 0
    assert result.away_score >= 0
    assert result.events
    verify_events(result.events)
    assert payload_get(result.metadata, "validation_tier") == "provisional_reference_anchor"


@pytest.mark.parametrize("league", league_ids())
def test_every_league_is_exactly_deterministic(league: str) -> None:
    assert simulate_game(league, 2718) == simulate_game(league, 2718)


@pytest.mark.parametrize("league", league_ids())
def test_every_league_has_a_valid_versioned_rule_pack(league: str) -> None:
    pack = rule_pack_for(league)
    assert pack.league == league
    assert pack.rules
    assert pack.coverage_status == "complete_game_flow_subset"
    assert pack.source_version


def test_unknown_league_fails_explicitly() -> None:
    with pytest.raises(UnknownLeagueError, match="supported leagues"):
        simulate_game("unknown", 1)


def test_invalid_scenario_fails_explicitly() -> None:
    with pytest.raises(ValueError, match="non-negative"):
        simulate_scenario("nba", -1, 1.0, 1.0)
    with pytest.raises(ValueError, match="Strength"):
        simulate_scenario("nba", 1, 3.0, 1.0)


def test_batch_is_stable_across_worker_counts() -> None:
    sequential = simulate_many("nba", 6, 100, 1)
    parallel = simulate_many("nba", 6, 100, 2)
    assert parallel == sequential


def test_counterfactual_preserves_seed_and_baseline() -> None:
    paired = counterfactual_game("nfl", 99, 1.2, 0.8)
    assert paired.shared_seed == 99
    assert paired.baseline == simulate_game("nfl", 99)
    assert paired.intervention.seed == paired.baseline.seed
