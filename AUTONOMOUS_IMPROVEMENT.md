# Autonomous recursive improvement

Version 0.3 adds a bounded model-improvement system around the deterministic
simulation kernel. It changes analytical model parameters and ensemble weights;
it cannot edit source code, official rule packs, historical outcomes, split
boundaries, evaluators, promotion gates, or live-action interfaces.

## Evidence loop

```text
point-in-time train block
        -> deterministic population search
        -> diverse bounded expert pool
        -> chronological calibration predictions
        -> outcome revealed once
        -> expert weights and interval scale updated
        -> challenger compared with incumbent
        -> promote or retain
        -> content-addressed checkpoint and chained ledger
        -> shadow outcomes update weights and drift state
        -> healthy, quarantine, recalibrate, or roll back
```

Training outcomes select bounded score-model parameters. Calibration outcomes
are consumed prequentially: the ensemble predicts first, then receives the
outcome exactly once. Test outcomes are excluded from tuning and promotion.
Shadow outcomes may update an already selected champion but cannot rewrite its
lineage or erase prior decisions.

## Adjustable state

Each expert contains league-specific home and away score locations, total and
margin dispersion, and strength-response exponents. Recursive search uses
deterministic log-space mutations, retains a diverse elite set, and reduces the
mutation radius by generation.

The selected ensemble applies multiplicative expert weighting using joint score
likelihood and home-win Brier loss. A separate online calibration state adjusts
the 90% interval radius. Short- and long-horizon loss estimates produce a drift
score. A drift alert blocks adaptive simulation until a new governed checkpoint
or explicit rollback is selected.

## Promotion gates

A challenger must satisfy every preregistered requirement in
`AUTONOMY_CONFIG.json`:

- minimum composite-loss improvement;
- no excessive Brier deterioration;
- no excessive interval-coverage deterioration;
- finite scores and normalized non-negative weights;
- healthy calibration state;
- sufficient non-overlapping train and calibration evidence;
- valid profile, ensemble, adaptive-state, bundle, and ledger hashes.

Synthetic fixtures can validate learning mechanics but can never certify
real-world accuracy. Real promotion claims require licensed point-in-time data
and an untouched test audit after the champion is frozen.

## Commands

```powershell
.\.venv\Scripts\sports-engine.exe auto-improve `
  --csv data\point-in-time\historical.csv `
  --config AUTONOMY_CONFIG.json `
  --output reports\improvement-run-001

.\.venv\Scripts\sports-engine.exe simulate-adaptive `
  --bundle reports\improvement-run-001\champion_bundle.json `
  --league nba --seed 42 --home-strength 1.0 --away-strength 1.0

.\.venv\Scripts\sports-engine.exe adapt-online `
  --csv data\point-in-time\shadow.csv `
  --config AUTONOMY_CONFIG.json `
  --bundle reports\improvement-run-001\champion_bundle.json `
  --league nba --output reports\nba-shadow-checkpoint-001.json
```

Output paths are fail-closed: existing improvement artifacts and adaptive
checkpoints are not overwritten.
