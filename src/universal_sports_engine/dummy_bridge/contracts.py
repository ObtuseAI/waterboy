"""Sport-agnostic state, policy, scenario, and evidence contracts."""

from __future__ import annotations

from dataclasses import dataclass

from universal_sports_engine.core.types import Evidence, GameResult, Payload, payload, payload_get


@dataclass(frozen=True, slots=True)
class State:
    state_id: str
    observed: Payload
    latent: Payload
    exogenous: Payload
    history_hash: str


@dataclass(frozen=True, slots=True)
class Action:
    action_id: str
    actor_id: str
    parameters: Payload


@dataclass(frozen=True, slots=True)
class Observation:
    observer_id: str
    state_id: str
    values: Payload
    uncertainty: Payload


@dataclass(frozen=True, slots=True)
class PolicyDecision:
    action_distribution: Payload
    selected_action_id: str
    confidence: float
    explanation_codes: tuple[str, ...]
    abstain: bool


@dataclass(frozen=True, slots=True)
class Scenario:
    scenario_id: str
    initial_state: State
    constraints: Payload
    objective: Payload


@dataclass(frozen=True, slots=True)
class Counterfactual:
    source_scenario_id: str
    intervention: Action
    shared_seed: int


def evidence_from_result(result: GameResult) -> Evidence:
    """Translate a result into a domain-neutral, fail-closed evidence envelope."""

    return Evidence(
        engine_version=str(payload_get(result.metadata, "engine_version")),
        domain_pack_version=str(payload_get(result.metadata, "domain_pack_version")),
        scenario_hash=str(payload_get(result.metadata, "scenario_hash")),
        seed=result.seed,
        validation_tier=str(payload_get(result.metadata, "validation_tier")),
        limitations=(
            "No licensed point-in-time event or tracking data in the local build.",
            "Reference-anchor validation does not certify real-world predictive accuracy.",
            "No wagering or live-action adapter is present.",
        ),
    )


def generic_fixture(seed: int) -> tuple[State, Action, Observation]:
    """Prove the bridge does not require a sport-specific concept."""

    state = State(
        state_id=f"inventory-{seed}",
        observed=payload(inventory=10, demand_signal=0.6),
        latent=payload(true_demand=None),
        exogenous=payload(weather_index=0.2),
        history_hash="fixture",
    )
    action = Action("reorder", "controller", payload(quantity=3))
    observation = Observation(
        "controller",
        state.state_id,
        state.observed,
        payload(demand_signal_sd=0.1),
    )
    return state, action, observation
