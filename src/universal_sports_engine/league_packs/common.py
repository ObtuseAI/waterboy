"""Shared immutable league-pack data types and helpers."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

from universal_sports_engine.core.event_log import append_event, chain_drafts
from universal_sports_engine.core.result_integrity import compute_result_hash
from universal_sports_engine.core.types import (
    Event,
    EventDraft,
    GameResult,
    Payload,
    Phase,
    payload,
)

ENGINE_VERSION = "0.4.0"


@dataclass(frozen=True, slots=True)
class LeagueIdentity:
    league_id: str
    display_name: str
    family: str
    pack_version: str
    season: int


def add_event(
    events: tuple[Event, ...],
    clock_ms: int,
    phase: Phase,
    kind: str,
    actor_id: str,
    values: Payload,
) -> tuple[Event, ...]:
    """Append an event without exposing hash-chain mechanics to league packs."""

    return append_event(
        events,
        EventDraft(
            clock_ms=clock_ms,
            phase=phase,
            kind=kind,
            actor_id=actor_id,
            payload=values,
        ),
    )


def draft_event(
    clock_ms: int,
    phase: Phase,
    kind: str,
    actor_id: str,
    values: Payload,
) -> EventDraft:
    """Create an immutable event draft for linear-time finalization."""

    return EventDraft(clock_ms, phase, kind, actor_id, values)


def scenario_hash(league: str, seed: int, home_strength: float, away_strength: float) -> str:
    body = json.dumps(
        {
            "league": league,
            "seed": seed,
            "home_strength": home_strength,
            "away_strength": away_strength,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    return hashlib.sha256(body).hexdigest()


def finalize_result(
    identity: LeagueIdentity,
    home_score: int,
    away_score: int,
    seed: int,
    drafts: tuple[EventDraft, ...],
    home_strength: float,
    away_strength: float,
) -> GameResult:
    """Verify the event log and build the common result envelope."""

    events = chain_drafts(drafts)
    metadata = payload(
        engine_version=ENGINE_VERSION,
        domain_pack_version=identity.pack_version,
        family=identity.family,
        season=identity.season,
        scenario_hash=scenario_hash(
            identity.league_id,
            seed,
            home_strength,
            away_strength,
        ),
        validation_tier="provisional_reference_anchor",
    )
    result_hash = compute_result_hash(
        identity.league_id,
        home_score,
        away_score,
        seed,
        events,
        metadata,
    )
    return GameResult(
        league=identity.league_id,
        home_score=home_score,
        away_score=away_score,
        seed=seed,
        events=events,
        metadata=metadata,
        result_hash=result_hash,
    )
