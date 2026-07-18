# Universal Sports Engine Rules

- Keep the simulation truth independent from rendering.
- Preserve deterministic replay: identical versions, inputs, and seed must produce identical events.
- Keep sport semantics in league packs; the core API must remain domain-neutral.
- Fail explicitly on invalid state, unknown league IDs, corrupted event chains, and invalid rules.
- Do not claim real-world calibration from synthetic fixtures or reference anchors.
- Do not add wagering, sportsbook, brokerage, or live-capital behavior.
- Keep changes typed, functional, minimal, and covered by integration or replay tests.
- Never weaken a quality gate because a candidate or league pack fails it.
