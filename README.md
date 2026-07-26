<div align="center">

# Waterboy

### Every league. Any matchup. One auditable simulation engine.

Waterboy is a production-capable sports intelligence command center for
current-week score projections and hypothetical games. It combines source-backed
history, deterministic Monte Carlo, visible uncertainty, exact replay, and seven
isolated league packs behind one fast interface.

[![Version](https://img.shields.io/badge/version-0.4.0-b9ff5a?style=for-the-badge&labelColor=0b1215)](./STATUS.md)
[![Tests](https://img.shields.io/badge/tests-74%20passing-74e8ff?style=for-the-badge&labelColor=0b1215)](./reports/RELEASE_EVIDENCE_V4.md)
[![Leagues](https://img.shields.io/badge/leagues-7-f4f3ed?style=for-the-badge&labelColor=0b1215)](#seven-leagues-one-engine)
[![Python](https://img.shields.io/badge/python-3.12%2B-3776ab?style=for-the-badge&logo=python&logoColor=white)](./pyproject.toml)
[![License](https://img.shields.io/badge/license-MIT-f4f3ed?style=for-the-badge&labelColor=0b1215)](./LICENSE)

**Built to make simulation powerful, legible, and falsifiable.**

</div>

![Waterboy dashboard](./docs/assets/waterboy-dashboard.png)

## What Waterboy does

| Surface | Capability |
|---|---|
| Current-week command center | Organizes scheduled, live, and final games across seven leagues |
| Score projections | Decimal team scores, totals, margins, win/tie probabilities, and 80% intervals |
| Winner signal | Places an accessible `✓` immediately beside the higher-probability team |
| Matchup Lab | Simulates any two teams at home or a neutral site with 5K–50K draws |
| Team intelligence | Recency weighting, opponent adjustment, prior shrinkage, and freshness penalties |
| Evidence | Source URL, observation time, payload hash, sample size, data-through time, and limitations |
| Replay | Same model, state, inputs, and seed reproduce the same simulated world |
| Operations | Versioned API, CLI, SQLite provenance store, security headers, and non-root container |

## The Waterboy pipeline

```mermaid
flowchart LR
    A["Read-only schedules<br/>and historical scores"] --> B["Normalized game contract<br/>timestamp + source + SHA-256"]
    B --> C["Provenance SQLite<br/>isolated target-owned store"]
    C --> D["Team-state intelligence<br/>recency + opponent adjustment"]
    D --> E["Posterior parameter worlds<br/>shrinkage + uncertainty"]
    E --> F{"Fidelity router"}
    F -->|"F0"| G["Mass analytical simulation"]
    F -->|"F1"| H["Event-level game paths"]
    G --> I["Decimal projections<br/>probabilities + intervals"]
    H --> J["Replayable event chain<br/>result-envelope hash"]
    I --> K["Current Week + Matchup Lab"]
    J --> K
```

Waterboy does not hide source quality behind a confidence color. Sparse or stale
history is explicitly labeled and shrunk toward transparent league priors.
In-progress scores remain observations; the pregame model is withheld instead of
being mislabeled as a live forecast.

## Showcase snapshot

| Dimension | Verified local evidence |
|---|---:|
| Historical bootstrap | 179,383 valid games copied query-only from Dummy |
| Current seven-day board | 107 games: 92 MLB and 15 WNBA on 2026-07-26 |
| Scheduled pregame projections | 94 |
| League packs | 7 |
| Hypothetical simulation depth | Up to 50,000 draws |
| Current-board latency | Approximately 1.1 seconds at 500 draws/game |
| Automated tests | 74 passed, zero warnings |
| Negative/mechanism controls | 49 passed, zero failures |
| Reference validation | 7/7 provisional league anchors |
| Browser validation | Desktop + mobile, zero console errors/warnings |

This snapshot demonstrates working software and operational data flow. It does
not establish predictive supremacy or profitability; those require independently
governed prospective, point-in-time evaluation.

## Seven leagues, one engine

| UI category | Internal pack | Family |
|---|---|---|
| MLB | `mlb` | Bat and ball |
| NFL | `nfl` | Gridiron |
| NCAAF | `ncaaf` | Gridiron |
| NBA | `nba` | Court invasion |
| WNBA / WBA | `wnba` | Court invasion |
| NCAAM | `ncaambb` | Court invasion |
| NHL | `nhl` | Ice invasion |

Each pack owns its rules, clocks, phases, scoring, stochastic transitions, and
reference anchors. Sport semantics never leak into the domain-neutral event core.

## Quick start

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"

# Query-only historical bootstrap; Dummy is never modified.
.\.venv\Scripts\waterboy.exe import-dummy-history

# Refresh the rolling seven-day board.
.\.venv\Scripts\waterboy.exe refresh-data --days 7

# Start Waterboy.
.\.venv\Scripts\waterboy.exe serve
```

Open [http://127.0.0.1:8765](http://127.0.0.1:8765).

The legacy `sports-engine` command and `universal_sports_engine` Python namespace
remain supported for replay and integration compatibility. New integrations should
use the `waterboy` command or `python -m waterboy`.

## Build any matchup

```powershell
.\.venv\Scripts\waterboy.exe simulate-matchup `
  --league nfl `
  --home KC `
  --away PHI `
  --simulations 50000 `
  --seed 20260726
```

```json
{
  "projected_home_score": 24.8,
  "projected_away_score": 22.1,
  "home_win_probability": 0.557,
  "away_win_probability": 0.431,
  "tie_probability": 0.012,
  "confidence_label": "HIGH_DATA_COVERAGE"
}
```

The example shape illustrates the API contract; actual values depend on the
selected teams, point-in-time history, model version, and seed.

## API

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/health` | Engine and database integrity |
| `GET` | `/api/v1/leagues` | League catalog and aliases |
| `GET` | `/api/v1/leagues/{league}/teams` | Current team picker |
| `GET` | `/api/v1/week` | Rolling current-week projection board |
| `POST` | `/api/v1/simulations/hypothetical` | Reproducible matchup simulation |
| `POST` | `/api/v1/data/refresh` | Bounded public schedule refresh |

OpenAPI is available at `/docs`.

## Determinism and governance

```mermaid
flowchart TD
    T["Point-in-time training"] --> S["Bounded population search"]
    S --> C["Chronological calibration"]
    C --> W["Expert weights + interval adaptation"]
    W --> G{"All promotion gates pass?"}
    G -->|"Yes"| P["Freeze content-addressed champion"]
    G -->|"No"| R["Retain incumbent + record failure"]
    P --> O["Prospective shadow outcomes"]
    R --> O
    O --> D{"Drift detected?"}
    D -->|"No"| W
    D -->|"Yes"| Q["Quarantine, recalibrate, or roll back"]
```

Event streams are immutable and hash-chained. Result envelopes commit to league,
score, seed, event chain, and evidence metadata. Search cannot mutate rules,
evaluators, split boundaries, tests, or quality gates.

## Container

```powershell
docker build -t waterboy:0.4.0 .
docker run --read-only --tmpfs /tmp `
  -p 127.0.0.1:8765:8765 `
  -v waterboy-data:/data `
  waterboy:0.4.0
```

The image runs as a non-root user. Remote binding is explicit and must sit behind
an authenticated TLS reverse proxy with rate limits and network policy.

## Documentation

| Document | Purpose |
|---|---|
| [Architecture](./ARCHITECTURE.md) | Kernel, application, data, and fidelity boundaries |
| [Production runbook](./PRODUCTION_RUNBOOK.md) | Bootstrap, deployment, refresh, backup, and incident response |
| [Pipeline lineage](./DATA_PIPELINE_LINEAGE.md) | Exact Dummy-to-Waterboy reuse and exclusion boundary |
| [Data rights and provenance](./DATA_RIGHTS_AND_PROVENANCE.md) | Source, caching, and permitted-use responsibilities |
| [Known limitations](./KNOWN_LIMITATIONS.md) | What Waterboy does not currently model or prove |
| [Version 0.4 evidence](./reports/RELEASE_EVIDENCE_V4.md) | Current release and browser verification |
| [Autonomous improvement](./AUTONOMOUS_IMPROVEMENT.md) | Search, weighting, drift, promotion, and rollback |

## Evidence boundary

Waterboy is a sophisticated, working simulation platform—not a magic oracle.
Its current projections omit live roster, injury, starting-lineup, probable-pitcher,
coaching, travel, official, and forecast-weather inputs. F2 spatial calibration
and F3 physics remain blocked pending licensed evidence rather than being fabricated.

No wagering, sportsbook, brokerage, order, or capital-execution interface exists.

<div align="center">

### Waterboy

**Carry the data. Run the worlds. Show the evidence.**

</div>
