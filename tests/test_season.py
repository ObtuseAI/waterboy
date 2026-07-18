from __future__ import annotations

import pytest

from universal_sports_engine.season import (
    round_robin_schedule,
    simulate_season,
    simulate_tournament,
)


def test_round_robin_and_standings_are_reproducible() -> None:
    teams = ("alpha", "beta", "gamma", "delta")
    strengths = tuple((team, 1.0) for team in teams)
    schedule = round_robin_schedule(teams, 2, 55)
    assert len(schedule) == 12
    first = simulate_season("ncaambb", schedule, strengths)
    second = simulate_season("ncaambb", schedule, strengths)
    assert first == second
    assert sum(row.wins for row in first.standings) == len(schedule)
    assert sum(row.losses for row in first.standings) == len(schedule)


def test_knockout_tournament_returns_one_champion() -> None:
    teams = ("alpha", "beta", "gamma", "delta")
    strengths = tuple((team, 1.0) for team in teams)
    result = simulate_tournament("nhl", teams, strengths, 91)
    assert result.champion_team_id in teams
    assert len(result.games) == 3
    assert tuple(len(round_games) for round_games in result.rounds) == (2, 1)


def test_invalid_season_inputs_fail_explicitly() -> None:
    with pytest.raises(ValueError, match="unique"):
        round_robin_schedule(("same", "same"), 1, 1)
    with pytest.raises(ValueError, match="power of two"):
        simulate_tournament("nba", ("one", "two", "three"), (), 1)
    with pytest.raises(ValueError, match="at least one"):
        simulate_season("nba", (), ())
    schedule = round_robin_schedule(("one", "two"), 1, 1)
    with pytest.raises(ValueError, match="exactly cover"):
        simulate_season("nba", schedule, (("one", 1.0),))
