# Autonomous recursive upgrade audit — version 0.3

## Determination

**ENGINEERING PASS — REAL-WORLD CALIBRATION STILL BLOCKED BY MISSING DATA.**

The isolated Universal Sports Engine now contains a functioning governed
recursive-improvement system. It can search bounded analytical models, tune
expert mixtures, adapt interval coverage, detect drift, promote challengers,
retain incumbents, reproduce checkpoints, verify decision ledgers, and roll
back a promoted league without changing source code or protected evaluators.

No Dummy workspace or integration was inspected or modified.

## Implemented autonomy stack

- Immutable content-addressed league profiles.
- Deterministic log-space population mutation.
- Eight-generation default champion/challenger search.
- Train-only parameter selection.
- Chronological prequential calibration evaluation.
- Joint total/margin likelihood scoring.
- Home-win Brier guardrail.
- Adaptive 90% interval scaling.
- Multiplicative online expert weighting.
- Short/long loss EWMA drift detection.
- Fail-closed adaptive simulation during drift alerts.
- Fully embedded incumbent ensembles and states for self-contained rollback.
- Hash-verified profile, ensemble, state, bundle, and decision-ledger envelopes.
- Atomic, no-overwrite checkpoint publication.
- Prospective shadow-only weight and interval updates.
- CLI workflows for improve, simulate, adapt, verify, and roll back.

## Seven-league autonomy arena

The arena uses synthetic fixtures solely to test learning mechanics. It is not
real-world evidence.

| Measure | Result |
|---|---:|
| Supported leagues | 7 |
| Search generations per league | 8 |
| Population per generation | 32 |
| Training games per league | 100 |
| Calibration games per league | 50 |
| Shadow games per league | 40 |
| Challengers promoted | 4 |
| Incumbents retained by guardrails | 3 |
| Calibration expert pools reweighted | 7 |
| Shadow expert pools reweighted | 4 |
| Shadow drift alerts | 0 |
| Ledger records verified | 7 |
| Deterministic repeat | PASS |
| Champion bundle reload | PASS |
| Shadow bundle reload | PASS |
| Embedded rollback smoke test | PASS |

MLB was retained despite better aggregate composite loss because its Brier
guardrail deteriorated beyond the configured limit. NCAAF and NFL were retained
because their relative improvements did not reach the preregistered threshold.
This demonstrates that the loop can reject as well as promote.

## Base-engine regression evidence

- Strict MyPy: PASS.
- Ruff: PASS.
- Test suite: 67 passed.
- Randomized stress: 14,000 games, 2,003,304 events, zero integrity failures.
- F0 throughput after hot-loop optimization: 111,365 to 127,129 games/second
  for six leagues and 121,071 for NHL in the final benchmark.
- Single-worker F1: 347 to 1,011 games/second.
- Four-worker F1 speedup: 1.42x to 1.82x.

Exact machine-readable evidence:

- `reports/AUTONOMY_AUDIT_V3.json`
- `reports/autonomy_v3_fixture/champion_bundle.json`
- `reports/autonomy_v3_fixture/shadow_adapted_bundle.json`
- `reports/autonomy_v3_fixture/improvement_ledger.jsonl`
- `reports/PERFORMANCE_AUDIT_V3_FINAL.json`
- `reports/STRESS_AUDIT_V3.json`

## Research basis

The implementation adapts established ideas while making no unsupported novelty
claim:

- Population Based Training: https://arxiv.org/abs/1711.09846
- Adaptive Conformal Inference: https://arxiv.org/abs/2106.00170
- Online probabilistic expert aggregation:
  https://proceedings.mlr.press/v128/korotin20a/korotin20a.pdf
- Optuna search-system design: https://arxiv.org/abs/1907.10902

Its defensible distinction is the evidence architecture: deterministic sports
simulation, point-in-time splits, bounded recursive search, online weighting,
adaptive coverage, drift quarantine, embedded rollback, and complete
content-addressed lineage in one dependency-free package.

## Certification boundary

This release proves autonomous learning mechanics, integrity, reproducibility,
and performance. It cannot prove superior real-world prediction without licensed
point-in-time game, player, roster, injury, event, and tracking data. Current
recursive tuning applies to F0 analytical score models; F1 event calibration,
F2 spatial agents, and F3 physics remain blocked rather than fabricated.
