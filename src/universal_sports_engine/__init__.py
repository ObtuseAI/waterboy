"""Universal Sports Engine public API."""

from universal_sports_engine.analytical import (
    AdaptiveAnalyticalResult,
    AnalyticalResult,
    simulate_analytical,
    simulate_ensemble_analytical,
    simulate_many_analytical,
    simulate_profile_analytical,
)
from universal_sports_engine.simulation import (
    counterfactual_game,
    simulate_game,
    simulate_many,
)

__version__ = "0.3.0"

__all__ = [
    "AdaptiveAnalyticalResult",
    "AnalyticalResult",
    "counterfactual_game",
    "simulate_analytical",
    "simulate_ensemble_analytical",
    "simulate_game",
    "simulate_many",
    "simulate_many_analytical",
    "simulate_profile_analytical",
]
