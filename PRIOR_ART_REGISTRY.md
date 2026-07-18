# Prior-art registry

The architecture was compared against public research interfaces rather than
claiming novelty from naming alone.

| System | Relevant capability | Retained lesson | This engine's actual distinction |
|---|---|---|---|
| Google Research Football | Physics-based multi-agent sports environment | Keep simulation separate from policy learning | Seven league packs share one event/evidence kernel; F2/F3 are not claimed without calibration |
| OpenSpiel | Extensive-form, simultaneous-action, imperfect-information games | Preserve legal actions, histories, observations, and replaceable policies | Sports event logs are content-addressed and coupled to versioned rule manifests |
| PettingZoo Parallel API | Standard simultaneous multi-agent stepping and conformance tests | Keep an adapter boundary for parallel agent research | The core remains dependency-free and uses explicit phase ordering for deterministic game truth |
| EnvPool and Pgx research | Vectorized, accelerator-oriented environment execution | Treat throughput as measured adapter work | Current release parallelizes complete games with deterministic seed namespaces; no GPU speed claim is made |
| Population Based Training | Joint model and hyperparameter population evolution | Preserve champion/challenger lineages and bounded exploit/explore cycles | Search is deterministic, parameter-bounded, data-split aware, and cannot mutate evaluator code |
| Adaptive Conformal Inference | Coverage adaptation under distribution shift | Update interval calibration prospectively and monitor distribution change | A content-addressed state couples interval scaling with expert weights and fail-closed drift quarantine |
| Prediction with expert advice | Sequential distribution aggregation and performance-based weights | Score before outcome reveal, then update expert weights | Joint score likelihood and Brier loss adjust an auditable league expert pool without erasing prior weights |
| Optuna | Search/pruning framework design | Declare the search space and prune weak configurations | This dependency-free engine uses a small deterministic search surface tied directly to immutable simulator profiles |

Primary references:

- Google Research Football paper: https://arxiv.org/abs/1907.11180
- OpenSpiel paper: https://arxiv.org/abs/1908.09453
- PettingZoo Parallel API: https://pettingzoo.farama.org/api/parallel/
- EnvPool paper: https://arxiv.org/abs/2206.10558
- Pgx paper: https://arxiv.org/abs/2303.17503
- Population Based Training: https://arxiv.org/abs/1711.09846
- Adaptive Conformal Inference: https://arxiv.org/abs/2106.00170
- Online aggregation of probabilistic forecasts: https://proceedings.mlr.press/v128/korotin20a/korotin20a.pdf
- Optuna: https://arxiv.org/abs/1907.10902

The defensible contribution through version 0.3.0 is the combination of portable
hash-chained sports event paths, label-addressed randomness, seven isolated league
packs, common-random-number counterfactuals, fail-closed evidence envelopes, and
content-addressed recursive model governance.
It is an engineering synthesis, not a claim to have invented event simulation,
multi-agent environments, digital twins, population search, conformal adaptation,
or expert weighting.
