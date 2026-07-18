"""Play/drive/game simulation for professional and college football."""

from __future__ import annotations

from dataclasses import dataclass

from universal_sports_engine.core.rng import choice, unit
from universal_sports_engine.core.types import EventDraft, GameResult, Phase, payload
from universal_sports_engine.league_packs.common import (
    LeagueIdentity,
    draft_event,
    finalize_result,
)


@dataclass(frozen=True, slots=True)
class FootballConfig:
    identity: LeagueIdentity
    drives_per_team: int
    drive_outcome_weights: tuple[float, ...]
    home_outcome_shift: float


CONFIGS = {
    "nfl": FootballConfig(
        LeagueIdentity("nfl", "National Football League", "gridiron", "nfl-2025.2", 2025),
        11,
        (0.58, 0.02, 0.16, 0.24),
        0.028,
    ),
    "ncaaf": FootballConfig(
        LeagueIdentity("ncaaf", "NCAA Football", "gridiron", "ncaaf-2025.2", 2025),
        12,
        (0.55, 0.01, 0.16, 0.28),
        0.037,
    ),
}

DRIVE_OUTCOMES = ("no_score", "safety", "field_goal", "touchdown")
DRIVE_POINTS = (0, 2, 3, 7)


def _weights(
    config: FootballConfig,
    strength: float,
    outcome_shift: float,
) -> tuple[float, ...]:
    delta = max(-0.08, min(0.08, (strength - 1.0) * 0.10 + outcome_shift))
    return (
        config.drive_outcome_weights[0] - delta,
        config.drive_outcome_weights[1],
        config.drive_outcome_weights[2] + delta * 0.35,
        config.drive_outcome_weights[3] + delta * 0.65,
    )


def _play_count(seed: int, league: str, drive: int, side: str) -> int:
    return 3 + int(unit(seed, league, "drive", drive, side, "plays") * 8)


def simulate_football(
    league: str,
    seed: int,
    home_strength: float,
    away_strength: float,
) -> GameResult:
    """Simulate play events grouped into drives, regulation, and overtime."""

    config = CONFIGS[league]
    drafts: list[EventDraft] = []
    scores = {"home": 0, "away": 0}
    total_drives = config.drives_per_team * 2
    drive = 0
    clock_ms = 0
    overtime = 0
    while drive < total_drives or scores["home"] == scores["away"]:
        if drive >= total_drives:
            overtime += 1
            total_drives += 2
            if overtime > 8:
                scores["home"] += 1
                clock_ms += 1
                drafts.append(
                    draft_event(
                        clock_ms,
                        Phase.RESOLVE,
                        "administrative_tie_break",
                        "home",
                        payload(points=1, overtime=overtime),
                    )
                )
                break
        side = "home" if drive % 2 == 0 else "away"
        strength = home_strength if side == "home" else away_strength
        outcome_shift = config.home_outcome_shift if side == "home" else 0.0
        plays = _play_count(seed, league, drive, side)
        field_position = 25
        for play in range(plays):
            yards = round((unit(seed, league, drive, play, "yards") - 0.35) * 18)
            field_position = max(0, min(100, field_position + yards))
            clock_ms += 34_000
            drafts.append(
                draft_event(
                    clock_ms,
                    Phase.APPLY,
                    "play",
                    side,
                    payload(
                        drive=drive,
                        play=play,
                        yards=yards,
                        field_position=field_position,
                        overtime=overtime,
                    ),
                ),
            )
        outcome_index = choice(
            seed,
            _weights(config, strength, outcome_shift),
            league,
            "drive_result",
            drive,
        )
        points = DRIVE_POINTS[outcome_index]
        scores[side] += points
        drafts.append(
            draft_event(
                clock_ms,
                Phase.PUBLISH,
                "drive_complete",
                side,
                payload(
                    drive=drive,
                    outcome=DRIVE_OUTCOMES[outcome_index],
                    points=points,
                    overtime=overtime,
                    home_score=scores["home"],
                    away_score=scores["away"],
                ),
            ),
        )
        drive += 1
    return finalize_result(
        config.identity,
        scores["home"],
        scores["away"],
        seed,
        tuple(drafts),
        home_strength,
        away_strength,
    )
