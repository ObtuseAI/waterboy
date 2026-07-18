# Architecture

## Decision

The kernel uses immutable event drafts and a content-addressed event log as the
source of truth, pure reducers for replay, fixed phase ordering, and label-addressed random draws. This
combines the strongest parts of the two architectures recovered from the stalled
Kimi build:

1. Event-sourced state plus hierarchical domain state.
2. Explicit `PERCEIVE -> DECIDE -> ARBITRATE -> RESOLVE -> APPLY -> PUBLISH` phases.
3. Independent random namespaces and common-random-number counterfactuals.
4. Game-granularity parallelism; a single game timeline remains deterministic.
5. A result-envelope hash that commits to league, final score, seed, event chain,
   and evidence metadata.

## Layers

```text
CLI / SDK / domain-neutral bridge
          |
Champion governance, recursive calibration, adaptive weights, drift quarantine
          |
F0/F1 routing, batch, historical evaluation, counterfactuals
          |
League packs and sport-family resolvers
          |
Domain-neutral event log, state, rules, RNG, replay
```

League packs own scoring, timing, possession/inning/drive/shift semantics, and
reference anchors. The kernel contains no player, ball, puck, inning, possession,
or scoreboard type.

## Fidelity

- F0: analytical/batch score distribution (implemented; no event path).
- F1: event-level paths (implemented for every league).
- F2: spatial-agent contracts and escalation interface (API complete; no tracking calibration).
- F3: rendering/physics adapter boundary (not implemented without tracking/physics evidence).

The fidelity router selects the lowest evidence-supported fidelity and rejects
unsupported F2/F3 requests. It never uses visual
plausibility as a substitute for held-out calibration.

## Integrity and performance

League packs accumulate immutable drafts locally and content-address them once in
linear time. External replay import recomputes the event chain and result envelope.
The RNG maps semantic labels directly to BLAKE2b uniform draws, so unrelated model
changes do not perturb other random namespaces.

## Recursive model governance

The adaptive layer is outside the neutral kernel. Profiles, expert mixtures,
online calibration state, champion bundles, and decision ledgers are immutable
and content-addressed. Search may mutate only bounded analytical parameters.
Promotion is decided on chronological calibration forecasts made before each
outcome is revealed. Test data, rule packs, evaluators, and quality gates are not
mutable search inputs.

Online shadow adaptation changes expert weights and interval scale, while two
loss EWMAs monitor drift. Drifted checkpoints remain auditable but are rejected
by adaptive simulation until a healthy successor or rollback is selected.
