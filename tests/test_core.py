from __future__ import annotations

import json
from dataclasses import replace

import pytest

from universal_sports_engine import __version__
from universal_sports_engine.core.event_log import append_event, chain_drafts, replay, verify_events
from universal_sports_engine.core.fidelity import (
    Fidelity,
    FidelityRequest,
    FidelityUnavailableError,
    route_fidelity,
)
from universal_sports_engine.core.replay_io import result_from_json, result_to_json
from universal_sports_engine.core.rng import choice, normal, unit
from universal_sports_engine.core.types import (
    EventDraft,
    EventIntegrityError,
    Phase,
    WorldState,
    payload,
    payload_get,
)
from universal_sports_engine.league_packs.common import ENGINE_VERSION
from universal_sports_engine.simulation import simulate_game
from waterboy import __version__ as waterboy_version


def test_random_draws_are_label_addressed_and_repeatable() -> None:
    first = unit(42, "game", 1, "shot")
    assert first == unit(42, "game", 1, "shot")
    assert first != unit(42, "game", 2, "shot")
    assert choice(42, (0.2, 0.8), "choice") in (0, 1)
    assert normal(42, 5.0, 2.0, "normal") == normal(42, 5.0, 2.0, "normal")


def test_package_and_evidence_versions_match() -> None:
    assert waterboy_version == __version__ == ENGINE_VERSION == "0.4.0"


def test_rng_rejects_invalid_inputs() -> None:
    with pytest.raises(ValueError, match="non-empty"):
        choice(1, (), "invalid")
    with pytest.raises(ValueError, match="non-negative"):
        choice(1, (1.0, -1.0), "invalid")
    with pytest.raises(ValueError, match="non-negative"):
        normal(1, 0.0, -1.0, "invalid")


def test_unit_draw_is_always_half_open() -> None:
    draws = tuple(unit(99, "draw", index) for index in range(10_000))
    assert all(0.0 <= draw < 1.0 for draw in draws)


def test_event_chain_verifies_and_detects_tampering() -> None:
    events = append_event(
        (),
        EventDraft(10, Phase.APPLY, "increment", "system", payload(amount=2)),
    )
    events = append_event(
        events,
        EventDraft(20, Phase.PUBLISH, "complete", "system", payload(done=True)),
    )
    verify_events(events)
    tampered = (replace(events[0], event_hash="f" * 64), events[1])
    with pytest.raises(EventIntegrityError, match="hash mismatch"):
        verify_events(tampered)


def test_replay_uses_a_pure_reducer() -> None:
    events = append_event(
        (),
        EventDraft(10, Phase.APPLY, "increment", "system", payload(amount=2)),
    )
    initial = WorldState(0, 0, payload(total=1))

    def reducer(state: WorldState, event) -> WorldState:
        total = int(payload_get(state.values, "total"))
        amount = int(payload_get(event.payload, "amount"))
        return WorldState(event.sequence + 1, event.clock_ms, payload(total=total + amount))

    final = replay(initial, events, reducer)
    assert payload_get(initial.values, "total") == 1
    assert payload_get(final.values, "total") == 3


def test_portable_result_round_trip_verifies_hash_chain() -> None:
    result = simulate_game("mlb", 104)
    assert result_from_json(result_to_json(result)) == result


def test_portable_result_rejects_score_tampering() -> None:
    result = simulate_game("mlb", 104)
    body = json.loads(result_to_json(result))
    body["home_score"] += 1
    with pytest.raises(EventIntegrityError, match="Result hash mismatch"):
        result_from_json(json.dumps(body))


def test_fidelity_router_fails_closed_above_supported_level() -> None:
    event_request = FidelityRequest(True, False, False)
    assert route_fidelity(event_request, Fidelity.EVENT).selected is Fidelity.EVENT
    spatial_request = FidelityRequest(True, True, False)
    with pytest.raises(FidelityUnavailableError, match="exceeds"):
        route_fidelity(spatial_request, Fidelity.EVENT)


def test_event_builder_rejects_clock_and_phase_regressions() -> None:
    with pytest.raises(ValueError, match="clock regressed"):
        chain_drafts(
            (
                EventDraft(10, Phase.APPLY, "first", "system", payload(value=1)),
                EventDraft(9, Phase.APPLY, "second", "system", payload(value=2)),
            )
        )
    with pytest.raises(ValueError, match="phase regressed"):
        chain_drafts(
            (
                EventDraft(10, Phase.PUBLISH, "first", "system", payload(value=1)),
                EventDraft(10, Phase.APPLY, "second", "system", payload(value=2)),
            )
        )


def test_event_builder_rejects_nonfinite_payload() -> None:
    with pytest.raises(ValueError, match="finite"):
        chain_drafts(
            (
                EventDraft(
                    0,
                    Phase.APPLY,
                    "invalid",
                    "system",
                    payload(value=float("nan")),
                ),
            )
        )
