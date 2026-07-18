"""Portable JSON export and verified import for simulation results."""

from __future__ import annotations

import json
from pathlib import Path

from universal_sports_engine.core.result_integrity import verify_result
from universal_sports_engine.core.types import Event, GameResult, Phase


def result_to_json(result: GameResult) -> str:
    """Serialize a result without discarding evidence or hash-chain fields."""

    body = {
        "league": result.league,
        "home_score": result.home_score,
        "away_score": result.away_score,
        "seed": result.seed,
        "events": [
            {
                "sequence": event.sequence,
                "clock_ms": event.clock_ms,
                "phase": int(event.phase),
                "kind": event.kind,
                "actor_id": event.actor_id,
                "payload": list(event.payload),
                "prior_hash": event.prior_hash,
                "event_hash": event.event_hash,
            }
            for event in result.events
        ],
        "metadata": list(result.metadata),
        "result_hash": result.result_hash,
    }
    return json.dumps(body, sort_keys=True, separators=(",", ":"))


def result_from_json(encoded: str) -> GameResult:
    """Deserialize a result and fail if its event chain was changed."""

    raw = json.loads(encoded)
    events = tuple(
        Event(
            sequence=int(item["sequence"]),
            clock_ms=int(item["clock_ms"]),
            phase=Phase(int(item["phase"])),
            kind=str(item["kind"]),
            actor_id=str(item["actor_id"]),
            payload=tuple((str(key), value) for key, value in item["payload"]),
            prior_hash=str(item["prior_hash"]),
            event_hash=str(item["event_hash"]),
        )
        for item in raw["events"]
    )
    result = GameResult(
        league=str(raw["league"]),
        home_score=int(raw["home_score"]),
        away_score=int(raw["away_score"]),
        seed=int(raw["seed"]),
        events=events,
        metadata=tuple((str(key), value) for key, value in raw["metadata"]),
        result_hash=str(raw["result_hash"]),
    )
    verify_result(result)
    return result


def write_result(path: Path, result: GameResult) -> None:
    """Write one portable replay artifact."""

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(result_to_json(result), encoding="utf-8")


def read_result(path: Path) -> GameResult:
    """Read and verify one portable replay artifact."""

    return result_from_json(path.read_text(encoding="utf-8"))
