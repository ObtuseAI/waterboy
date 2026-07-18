"""Content addressing and verification for complete result envelopes."""

from __future__ import annotations

import hashlib
import json

from universal_sports_engine.core.event_log import verify_events
from universal_sports_engine.core.types import Event, EventIntegrityError, GameResult, Payload


def compute_result_hash(
    league: str,
    home_score: int,
    away_score: int,
    seed: int,
    events: tuple[Event, ...],
    metadata: Payload,
) -> str:
    """Hash every externally meaningful result field."""

    if not events:
        raise ValueError("A complete result requires at least one event")
    body = {
        "schema": "USE-RESULT-V1",
        "league": league,
        "home_score": home_score,
        "away_score": away_score,
        "seed": seed,
        "event_count": len(events),
        "final_event_hash": events[-1].event_hash,
        "metadata": list(metadata),
    }
    encoded = json.dumps(
        body,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode()
    return hashlib.sha256(encoded).hexdigest()


def verify_result(result: GameResult) -> None:
    """Verify event integrity and the complete published result envelope."""

    if not result.league or result.seed < 0 or min(result.home_score, result.away_score) < 0:
        raise EventIntegrityError(f"Invalid result envelope values: {result!r}")
    verify_events(result.events)
    expected = compute_result_hash(
        result.league,
        result.home_score,
        result.away_score,
        result.seed,
        result.events,
        result.metadata,
    )
    if result.result_hash != expected:
        raise EventIntegrityError(
            f"Result hash mismatch: expected={expected}, actual={result.result_hash}"
        )
