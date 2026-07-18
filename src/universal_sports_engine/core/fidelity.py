"""Evidence-gated simulation-fidelity contracts and routing."""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum

from universal_sports_engine.core.types import Payload


class Fidelity(IntEnum):
    """Supported resolution levels in increasing computational detail."""

    ANALYTICAL = 0
    EVENT = 1
    SPATIAL = 2
    PHYSICS = 3


@dataclass(frozen=True, slots=True)
class FidelityRequest:
    requires_event_path: bool
    requires_spatial_path: bool
    requires_physics: bool


@dataclass(frozen=True, slots=True)
class FidelityDecision:
    selected: Fidelity
    supported_maximum: Fidelity
    reason_codes: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Vector2:
    x: float
    y: float


@dataclass(frozen=True, slots=True)
class SpatialState:
    entity_id: str
    position: Vector2
    velocity: Vector2
    uncertainty: Payload


class FidelityUnavailableError(RuntimeError):
    """Raised when a request exceeds the evidence-supported fidelity."""


def route_fidelity(request: FidelityRequest, supported_maximum: Fidelity) -> FidelityDecision:
    """Choose the least expensive fidelity satisfying an explicit request."""

    required = Fidelity.ANALYTICAL
    reason = "aggregate_distribution_requested"
    if request.requires_event_path:
        required = Fidelity.EVENT
        reason = "event_path_requested"
    if request.requires_spatial_path:
        required = Fidelity.SPATIAL
        reason = "spatial_path_requested"
    if request.requires_physics:
        required = Fidelity.PHYSICS
        reason = "physics_resolution_requested"
    if required > supported_maximum:
        raise FidelityUnavailableError(
            "Requested fidelity exceeds the calibrated implementation: "
            f"required={required.name}, supported={supported_maximum.name}"
        )
    return FidelityDecision(required, supported_maximum, (reason,))
