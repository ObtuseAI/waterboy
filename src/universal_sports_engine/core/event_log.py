"""Content-addressed event creation, verification, and replay."""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Callable

from universal_sports_engine.core.types import (
    Event,
    EventDraft,
    EventIntegrityError,
    WorldState,
)

GENESIS_HASH = "0" * 64
Reducer = Callable[[WorldState, Event], WorldState]


def _event_hash(sequence: int, draft: EventDraft, prior_hash: str) -> str:
    body = {
        "schema": "USE-EVENT-V2",
        "sequence": sequence,
        "clock_ms": draft.clock_ms,
        "phase": int(draft.phase),
        "kind": draft.kind,
        "actor_id": draft.actor_id,
        "payload": list(draft.payload),
        "prior_hash": prior_hash,
    }
    encoded = json.dumps(
        body,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode()
    return hashlib.sha256(encoded).hexdigest()


def _validate_draft(draft: EventDraft) -> None:
    if draft.clock_ms < 0:
        raise ValueError(f"Event clock must be non-negative: {draft.clock_ms}")
    if not draft.kind or not draft.actor_id:
        raise ValueError(f"Event kind and actor_id must be non-empty: {draft!r}")
    keys = tuple(key for key, _ in draft.payload)
    if len(keys) != len(set(keys)):
        raise ValueError(f"Event payload contains duplicate keys: {keys!r}")
    for _, value in draft.payload:
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError(f"Event payload floats must be finite: {value}")


def append_event(events: tuple[Event, ...], draft: EventDraft) -> tuple[Event, ...]:
    """Return a new event tuple containing a correctly chained event."""

    sequence = len(events)
    prior_hash = events[-1].event_hash if events else GENESIS_HASH
    _validate_draft(draft)
    event = Event(
        sequence=sequence,
        clock_ms=draft.clock_ms,
        phase=draft.phase,
        kind=draft.kind,
        actor_id=draft.actor_id,
        payload=draft.payload,
        prior_hash=prior_hash,
        event_hash=_event_hash(sequence, draft, prior_hash),
    )
    return (*events, event)


def chain_drafts(drafts: tuple[EventDraft, ...]) -> tuple[Event, ...]:
    """Hash a complete draft stream in linear time without tuple-copy amplification."""

    events: list[Event] = []
    prior_hash = GENESIS_HASH
    prior_clock = 0
    prior_phase = -1
    for sequence, draft in enumerate(drafts):
        _validate_draft(draft)
        if draft.clock_ms < prior_clock:
            raise ValueError(
                f"Event clock regressed at index {sequence}: {draft.clock_ms} < {prior_clock}"
            )
        if draft.clock_ms == prior_clock and int(draft.phase) < prior_phase:
            raise ValueError(
                "Event phase regressed at a shared clock: "
                f"index={sequence}, phase={draft.phase.name}, prior_phase={prior_phase}"
            )
        event_hash = _event_hash(sequence, draft, prior_hash)
        events.append(
            Event(
                sequence,
                draft.clock_ms,
                draft.phase,
                draft.kind,
                draft.actor_id,
                draft.payload,
                prior_hash,
                event_hash,
            )
        )
        prior_hash = event_hash
        prior_clock = draft.clock_ms
        prior_phase = int(draft.phase)
    return tuple(events)


def verify_events(events: tuple[Event, ...]) -> None:
    """Verify sequence numbers and the complete SHA-256 chain."""

    prior_hash = GENESIS_HASH
    prior_clock = 0
    prior_phase = -1
    for expected_sequence, event in enumerate(events):
        draft = EventDraft(
            clock_ms=event.clock_ms,
            phase=event.phase,
            kind=event.kind,
            actor_id=event.actor_id,
            payload=event.payload,
        )
        _validate_draft(draft)
        if event.clock_ms < prior_clock:
            raise EventIntegrityError(
                f"Event clock regressed at index {expected_sequence}: "
                f"{event.clock_ms} < {prior_clock}"
            )
        if event.clock_ms == prior_clock and int(event.phase) < prior_phase:
            raise EventIntegrityError(
                f"Event phase regressed at shared clock index {expected_sequence}"
            )
        expected_hash = _event_hash(expected_sequence, draft, prior_hash)
        if event.sequence != expected_sequence or event.prior_hash != prior_hash:
            raise EventIntegrityError(
                f"Broken event chain at index {expected_sequence}: "
                f"sequence={event.sequence}, prior_hash={event.prior_hash}"
            )
        if event.event_hash != expected_hash:
            raise EventIntegrityError(
                f"Event hash mismatch at index {expected_sequence}: "
                f"expected={expected_hash}, actual={event.event_hash}"
            )
        prior_hash = event.event_hash
        prior_clock = event.clock_ms
        prior_phase = int(event.phase)


def replay(initial_state: WorldState, events: tuple[Event, ...], reducer: Reducer) -> WorldState:
    """Verify and reduce an event stream into an immutable world state."""

    verify_events(events)
    state = initial_state
    for event in events:
        state = reducer(state, event)
    return state
