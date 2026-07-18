# Release Evidence

## Determination

**PROVISIONAL MULTI-LEAGUE F0/F1 ENGINE COMPLETE.**

This bundle verifies mechanics, determinism, replay integrity, league coverage,
reference-anchor sanity, headless execution, and the content-addressed autonomy
surface. It does not certify real-world predictive accuracy. No licensed point-in-time
event or tracking dataset was available.

## Reference-anchor validation

| League | Games | Home mean | Away mean | Mean error | Total SD error | Home z | Status |
|---|---:|---:|---:|---:|---:|---:|---|
| mlb | 500 | 4.942 | 4.426 | 0.086 | 0.021 | 2.58 | provisional_reference_anchor |
| nba | 500 | 116.606 | 115.722 | 0.024 | 0.003 | 1.18 | provisional_reference_anchor |
| wnba | 500 | 84.146 | 83.096 | 0.039 | 0.000 | 1.68 | provisional_reference_anchor |
| ncaambb | 500 | 69.156 | 67.136 | 0.078 | 0.003 | 3.47 | provisional_reference_anchor |
| nfl | 500 | 25.882 | 24.500 | 0.124 | 0.022 | 2.26 | provisional_reference_anchor |
| ncaaf | 500 | 33.456 | 29.822 | 0.154 | 0.057 | 5.46 | provisional_reference_anchor |
| nhl | 500 | 3.204 | 3.018 | 0.023 | 0.006 | 1.77 | provisional_reference_anchor |

## Negative controls

- Controls executed: 49
- Failures: 0

## Headless benchmark

| Fidelity | League | Games | Events | Seconds | Games/second |
|---|---|---:|---:|---:|---:|
| F0_ANALYTICAL | mlb | 10000 | 0 | 0.122 | 81808.22 |
| F1_EVENT | mlb | 100 | 8830 | 0.303 | 329.54 |
| F0_ANALYTICAL | nba | 10000 | 0 | 0.082 | 122630.17 |
| F1_EVENT | nba | 100 | 19954 | 0.412 | 242.44 |
| F0_ANALYTICAL | wnba | 10000 | 0 | 0.135 | 74133.11 |
| F1_EVENT | wnba | 100 | 16098 | 0.394 | 254.05 |
| F0_ANALYTICAL | ncaambb | 10000 | 0 | 0.153 | 65491.53 |
| F1_EVENT | ncaambb | 100 | 13938 | 0.348 | 287.61 |
| F0_ANALYTICAL | nfl | 10000 | 0 | 0.137 | 73156.80 |
| F1_EVENT | nfl | 100 | 16529 | 0.371 | 269.87 |
| F0_ANALYTICAL | ncaaf | 10000 | 0 | 0.098 | 101801.06 |
| F1_EVENT | ncaaf | 100 | 17952 | 0.432 | 231.39 |
| F0_ANALYTICAL | nhl | 10000 | 0 | 0.140 | 71293.42 |
| F1_EVENT | nhl | 100 | 6583 | 0.291 | 343.34 |

## Reproducibility

- Source manifest SHA-256: `7de72acb29259942070b5d8c0bd1532e8c6a58a5a5ecce6cf8ef76634175e272`
- Every event stream is invariant-checked and SHA-256 chained during construction.
- External replay imports reverify both the event chain and complete result envelope.
- Same input and seed equality is exercised for every league.
- Cross-worker batch equality is exercised by the integration suite.
- Recursive profiles, ensembles, adaptive states, champion bundles, and promotion
  ledgers have independent content hashes.
- Autonomous search cannot mutate rules, evaluators, split boundaries, or source code.

## Certification boundary

`provisional_reference_anchor` is the strongest supported status. F2 spatial
calibration, F3 physics/rendering, player/team models, exhaustive rulebooks, and
held-out predictive validity remain blocked pending licensed data and scoped evidence.
