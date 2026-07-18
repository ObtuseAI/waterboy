from __future__ import annotations

import statistics

import pytest

from universal_sports_engine.analytical import simulate_analytical, simulate_many_analytical
from universal_sports_engine.core.types import UnknownLeagueError
from universal_sports_engine.league_packs.registry import league_ids
from universal_sports_engine.reference import ANCHORS


@pytest.mark.parametrize("league", league_ids())
def test_analytical_path_is_deterministic_and_tracks_reference_moments(league: str) -> None:
    first = simulate_many_analytical(league, 2_000, 44_000, 1.0, 1.0)
    second = simulate_many_analytical(league, 2_000, 44_000, 1.0, 1.0)
    assert first == second
    anchor = ANCHORS[league]
    home_mean = statistics.fmean(result.home_score for result in first)
    away_mean = statistics.fmean(result.away_score for result in first)
    assert abs(home_mean - anchor.mean_home_score) / anchor.mean_home_score < 0.08
    assert abs(away_mean - anchor.mean_away_score) / anchor.mean_away_score < 0.08


def test_analytical_path_rejects_invalid_inputs() -> None:
    with pytest.raises(UnknownLeagueError):
        simulate_analytical("missing", 1, 1.0, 1.0)
    with pytest.raises(ValueError, match="non-negative"):
        simulate_analytical("nba", -1, 1.0, 1.0)
    with pytest.raises(ValueError, match="Strength"):
        simulate_analytical("nba", 1, 3.0, 1.0)
