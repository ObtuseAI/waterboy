"""Waterboy public API under the original import-compatible namespace."""

from universal_sports_engine.analytical import (
    AdaptiveAnalyticalResult,
    AnalyticalResult,
    simulate_analytical,
    simulate_ensemble_analytical,
    simulate_many_analytical,
    simulate_profile_analytical,
)
from universal_sports_engine.dumbmoney import (
    DumbMoneyForecastExporter,
    SportsForecastEnvelopeV1,
)
from universal_sports_engine.simulation import (
    counterfactual_game,
    simulate_game,
    simulate_many,
)

__version__ = "0.4.0"

__all__ = [
    "AdaptiveAnalyticalResult",
    "AnalyticalResult",
    "DumbMoneyForecastExporter",
    "SportsForecastEnvelopeV1",
    "counterfactual_game",
    "simulate_analytical",
    "simulate_ensemble_analytical",
    "simulate_game",
    "simulate_many",
    "simulate_many_analytical",
    "simulate_profile_analytical",
]
