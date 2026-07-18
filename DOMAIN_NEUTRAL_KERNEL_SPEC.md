# Domain-neutral kernel specification

The kernel owns only immutable events, world-state payloads, phase ordering,
versioned rules, deterministic random draws, replay verification, fidelity routing,
and evidence metadata. It contains no sports entities or timing assumptions.

## Invariants

- Sequence numbers are contiguous and zero-based.
- Every event hash commits to its body and prior event hash.
- Identical root seed and semantic labels produce the same draw.
- An unavailable fidelity raises instead of silently returning a lower-fidelity answer.
- A league pack must verify its event stream before publishing a result.
- Portable replay import verifies the complete chain before returning a result.

## Extension points

- League pack: complete-game resolver and rule manifest.
- Learned transition: replaces a league transition function without changing evidence contracts.
- Spatial adapter: produces `SpatialState` values only after league-specific validation.
- Physics adapter: remains independent of rendering and uses the same event sink.
- Policy adapter: consumes observations and permitted actions, never omniscient state by default.
