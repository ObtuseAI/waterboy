"""Immutable domain-neutral simulation contracts."""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum

type Scalar = str | int | float | bool | None
type Payload = tuple[tuple[str, Scalar], ...]


class Phase(IntEnum):
    """Stable total ordering for simultaneous simulation work."""

    PERCEIVE = 0
    DECIDE = 1
    ARBITRATE = 2
    RESOLVE = 3
    APPLY = 4
    PUBLISH = 5


@dataclass(frozen=True, slots=True)
class Event:
    """One immutable, content-addressed state transition record."""

    sequence: int
    clock_ms: int
    phase: Phase
    kind: str
    actor_id: str
    payload: Payload
    prior_hash: str
    event_hash: str


@dataclass(frozen=True, slots=True)
class EventDraft:
    """Hash-free event description accepted by the event log."""

    clock_ms: int
    phase: Phase
    kind: str
    actor_id: str
    payload: Payload


@dataclass(frozen=True, slots=True)
class WorldState:
    """Immutable generic state represented as sorted key/value pairs."""

    sequence: int
    clock_ms: int
    values: Payload


@dataclass(frozen=True, slots=True)
class GameResult:
    """League-neutral result emitted by every complete-game simulator."""

    league: str
    home_score: int
    away_score: int
    seed: int
    events: tuple[Event, ...]
    metadata: Payload
    result_hash: str


@dataclass(frozen=True, slots=True)
class Evidence:
    """Versioned evidence metadata for downstream consumers."""

    engine_version: str
    domain_pack_version: str
    scenario_hash: str
    seed: int
    validation_tier: str
    limitations: tuple[str, ...]


class SimulationError(RuntimeError):
    """Base class for explicit simulation failures."""


class InvalidStateError(SimulationError):
    """Raised when a transition would produce an illegal state."""


class EventIntegrityError(SimulationError):
    """Raised when an event hash chain cannot be verified."""


class UnknownLeagueError(SimulationError):
    """Raised when no registered league pack matches the requested ID."""


class ParallelExecutionUnavailableError(SimulationError):
    """Raised when the current host cannot safely spawn deterministic workers."""


def payload(**values: Scalar) -> Payload:
    """Create a deterministic immutable payload."""

    return tuple(sorted(values.items()))


def payload_get(values: Payload, key: str) -> Scalar:
    """Read a payload key or raise an actionable error."""

    for item_key, value in values:
        if item_key == key:
            return value
    raise KeyError(f"Payload key is missing: {key}")
