"""Public Waterboy package with compatibility exports from the proven kernel."""

from universal_sports_engine import (
    AdaptiveAnalyticalResult,
    AnalyticalResult,
    __version__,
    counterfactual_game,
    simulate_analytical,
    simulate_ensemble_analytical,
    simulate_game,
    simulate_many,
    simulate_many_analytical,
    simulate_profile_analytical,
)

__all__ = [
    "AdaptiveAnalyticalResult",
    "AnalyticalResult",
    "__version__",
    "counterfactual_game",
    "simulate_analytical",
    "simulate_ensemble_analytical",
    "simulate_game",
    "simulate_many",
    "simulate_many_analytical",
    "simulate_profile_analytical",
]
