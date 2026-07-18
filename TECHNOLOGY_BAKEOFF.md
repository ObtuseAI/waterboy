# Technology Bake-off

## Compared architectures

1. Event-sourced immutable kernel with explicit phase ordering and pure reducers.
2. Coroutine/process-oriented discrete-event simulation with serialized continuation state.

The event-sourced design won because exact replay, branching, failure recovery, and
cross-platform pickling are direct properties rather than special-case machinery.
The process-oriented design's strongest ideas were retained: phase frontiers,
single-timeline determinism, game-level parallelism, and replaceable resolvers.

## Stack decision

The core uses Python 3.12+ and the standard library. This minimizes supply-chain and
installation risk while preserving multiprocessing and ML interoperability.
Columnar/GPU accelerators remain optional adapter work once a licensed dataset and a
measured bottleneck justify them. Rendering is separate from simulation truth.

## Version 0.2 performance decision

Profiling identified tuple-copy event construction, repeated `random.Random`
initialization, and redundant result-time chain verification as the binding costs.
Version 0.2 replaced them with linear draft finalization, direct digest-to-uniform
draws, and one trusted construction pass followed by verification at external
boundaries.

A binary event encoding prototype was rejected after profiling showed that many
small `hash.update` and `struct.pack` calls were slower in CPython than one canonical
JSON serialization. Rejection evidence was preserved instead of retaining an
architecturally fashionable regression.
