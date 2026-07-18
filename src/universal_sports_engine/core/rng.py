"""Order-independent deterministic random primitives."""

from __future__ import annotations

import hashlib
import math


def _digest(root_seed: int, labels: tuple[str | int, ...]) -> bytes:
    encoded = "\x1f".join((str(root_seed), *(str(label) for label in labels))).encode()
    return hashlib.blake2b(encoded, digest_size=8, person=b"USE-RNG2").digest()


def unit(root_seed: int, *labels: str | int) -> float:
    """Return a deterministic U[0, 1) draw addressed by semantic labels."""

    return int.from_bytes(_digest(root_seed, labels), "big") / 2**64


def choice(root_seed: int, weights: tuple[float, ...], *labels: str | int) -> int:
    """Select a weighted index without mutable global or shared RNG state."""

    if not weights or any(weight < 0 for weight in weights):
        raise ValueError(f"Weights must be a non-empty non-negative tuple: {weights!r}")
    total = math.fsum(weights)
    if total <= 0:
        raise ValueError(f"At least one weight must be positive: {weights!r}")
    threshold = unit(root_seed, *labels) * total
    cumulative = 0.0
    for index, weight in enumerate(weights):
        cumulative += weight
        if threshold < cumulative:
            return index
    return len(weights) - 1


def normal(root_seed: int, mean: float, standard_deviation: float, *labels: str | int) -> float:
    """Return a deterministic normal draw via Box-Muller."""

    if standard_deviation < 0:
        raise ValueError("standard_deviation must be non-negative")
    u1 = max(unit(root_seed, *labels, "u1"), 1e-15)
    u2 = unit(root_seed, *labels, "u2")
    z = math.sqrt(-2.0 * math.log(u1)) * math.cos(2.0 * math.pi * u2)
    return mean + standard_deviation * z
