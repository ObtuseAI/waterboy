# Domain-Neutral Dummy Bridge

The bridge exposes immutable `State`, `Action`, `Observation`, `PolicyDecision`,
`Scenario`, `Counterfactual`, and `Evidence` records. No record imports league,
player, possession, ball, puck, score, or wagering semantics.

Required adapter operations:

```text
initialize(scenario, seed) -> state
observe(state, observer) -> observation
enumerate_actions(observation, constraints) -> actions
transition(state, actions, seed_labels) -> state, events
score(state, objective) -> distribution
branch(state, intervention, shared_seed) -> paired evidence
```

The included generic inventory-control fixture is the compatibility proof that the
contracts are reusable outside sports. A future Dummy adapter must provide its own
domain pack and must not import sports rules or reference anchors.
