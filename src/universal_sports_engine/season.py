"""Deterministic schedules, standings, seasons, and knockout tournaments."""

from __future__ import annotations

from dataclasses import dataclass

from universal_sports_engine.core.types import GameResult
from universal_sports_engine.simulation import simulate_scenario


@dataclass(frozen=True, slots=True)
class ScheduledGame:
    game_id: str
    home_team_id: str
    away_team_id: str
    seed: int


@dataclass(frozen=True, slots=True)
class Standing:
    team_id: str
    wins: int
    losses: int
    points_for: int
    points_against: int


@dataclass(frozen=True, slots=True)
class SeasonResult:
    league: str
    schedule: tuple[ScheduledGame, ...]
    games: tuple[GameResult, ...]
    standings: tuple[Standing, ...]


@dataclass(frozen=True, slots=True)
class TournamentResult:
    league: str
    rounds: tuple[tuple[ScheduledGame, ...], ...]
    games: tuple[GameResult, ...]
    champion_team_id: str


def round_robin_schedule(
    team_ids: tuple[str, ...],
    rounds: int,
    seed: int,
) -> tuple[ScheduledGame, ...]:
    """Create a reproducible round-robin schedule using the circle method."""

    if len(team_ids) < 2 or len(set(team_ids)) != len(team_ids):
        raise ValueError(f"team_ids must contain at least two unique values: {team_ids!r}")
    if rounds <= 0:
        raise ValueError(f"rounds must be positive: {rounds}")
    rotation: tuple[str | None, ...] = team_ids if len(team_ids) % 2 == 0 else (*team_ids, None)
    games: list[ScheduledGame] = []
    sequence = 0
    for repetition in range(rounds):
        current = rotation
        for round_index in range(len(current) - 1):
            half = len(current) // 2
            left = current[:half]
            right = tuple(reversed(current[half:]))
            for pair_index, (first, second) in enumerate(zip(left, right, strict=True)):
                if first is None or second is None:
                    continue
                reverse = (round_index + repetition + pair_index) % 2 == 1
                home, away = (second, first) if reverse else (first, second)
                games.append(ScheduledGame(f"game-{sequence:05d}", home, away, seed + sequence))
                sequence += 1
            current = (current[0], current[-1], *current[1:-1])
    return tuple(games)


def _strength(team_id: str, strengths: tuple[tuple[str, float], ...]) -> float:
    for candidate_id, value in strengths:
        if candidate_id == team_id:
            return value
    raise KeyError(f"Missing team strength: {team_id}")


def _validate_strengths(
    team_ids: tuple[str, ...],
    strengths: tuple[tuple[str, float], ...],
) -> None:
    strength_ids = tuple(team_id for team_id, _ in strengths)
    if len(strength_ids) != len(set(strength_ids)):
        raise ValueError("Team strength IDs must be unique")
    if set(strength_ids) != set(team_ids):
        raise ValueError("Team strengths must exactly cover scheduled teams")
    for team_id, value in strengths:
        if not 0.25 <= value <= 2.0:
            raise ValueError(f"Team strength is outside [0.25, 2.0]: {team_id}={value}")


def simulate_season(
    league: str,
    schedule: tuple[ScheduledGame, ...],
    strengths: tuple[tuple[str, float], ...],
) -> SeasonResult:
    """Simulate a frozen schedule and calculate deterministic standings."""

    if not schedule:
        raise ValueError("Season schedule must contain at least one game")
    game_ids = tuple(game.game_id for game in schedule)
    if len(game_ids) != len(set(game_ids)):
        raise ValueError("Scheduled game IDs must be unique")
    if any(game.home_team_id == game.away_team_id for game in schedule):
        raise ValueError("A team cannot play itself")
    scheduled_team_ids = tuple(
        sorted(
            {
                team
                for game in schedule
                for team in (game.home_team_id, game.away_team_id)
            }
        )
    )
    _validate_strengths(scheduled_team_ids, strengths)
    games = tuple(
        simulate_scenario(
            league,
            game.seed,
            _strength(game.home_team_id, strengths),
            _strength(game.away_team_id, strengths),
        )
        for game in schedule
    )
    team_ids = scheduled_team_ids
    standings: list[Standing] = []
    for team_id in team_ids:
        wins = 0
        points_for = 0
        points_against = 0
        for scheduled, result in zip(schedule, games, strict=True):
            if scheduled.home_team_id == team_id:
                points_for += result.home_score
                points_against += result.away_score
                wins += int(result.home_score > result.away_score)
            elif scheduled.away_team_id == team_id:
                points_for += result.away_score
                points_against += result.home_score
                wins += int(result.away_score > result.home_score)
        played = sum(team_id in (game.home_team_id, game.away_team_id) for game in schedule)
        standings.append(Standing(team_id, wins, played - wins, points_for, points_against))
    ordered = tuple(
        sorted(
            standings,
            key=lambda row: (
                -row.wins,
                -(row.points_for - row.points_against),
                row.team_id,
            ),
        )
    )
    return SeasonResult(league, schedule, games, ordered)


def simulate_tournament(
    league: str,
    team_ids: tuple[str, ...],
    strengths: tuple[tuple[str, float], ...],
    seed: int,
) -> TournamentResult:
    """Simulate a seeded single-elimination bracket with no hidden reshuffling."""

    if (
        len(team_ids) < 2
        or len(team_ids) & (len(team_ids) - 1)
        or len(set(team_ids)) != len(team_ids)
    ):
        raise ValueError(f"team count must be a power of two greater than one: {len(team_ids)}")
    _validate_strengths(team_ids, strengths)
    remaining = team_ids
    rounds: list[tuple[ScheduledGame, ...]] = []
    all_games: list[GameResult] = []
    game_index = 0
    while len(remaining) > 1:
        scheduled_round: list[ScheduledGame] = []
        winners: list[str] = []
        for pair_index in range(0, len(remaining), 2):
            home = remaining[pair_index]
            away = remaining[pair_index + 1]
            scheduled = ScheduledGame(f"tournament-{game_index:05d}", home, away, seed + game_index)
            result = simulate_scenario(
                league,
                scheduled.seed,
                _strength(home, strengths),
                _strength(away, strengths),
            )
            scheduled_round.append(scheduled)
            all_games.append(result)
            winners.append(home if result.home_score > result.away_score else away)
            game_index += 1
        rounds.append(tuple(scheduled_round))
        remaining = tuple(winners)
    return TournamentResult(league, tuple(rounds), tuple(all_games), remaining[0])
