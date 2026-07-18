# Historical game evaluation contract

The `evaluate-historical` command accepts a UTF-8 CSV with these exact columns:

| Column | Meaning |
|---|---|
| `game_id` | Stable unique identifier |
| `league` | One supported lowercase league ID |
| `decision_time` | Offset-aware ISO-8601 forecast timestamp |
| `features_available_at` | Latest feature timestamp; must not exceed decision time |
| `outcome_time` | Offset-aware ISO-8601 completion timestamp |
| `home_score`, `away_score` | Non-negative final scores |
| `home_strength`, `away_strength` | Frozen multipliers within `[0.25, 2.0]` |
| `split` | `train`, `calibration`, `test`, or prospective `shadow` |

For each league, outcomes in an earlier split must precede decisions in the next
split. Reporting accepts only test-split games and returns score MAE, home-win Brier
score, score CRPS, and 50%/90% interval coverage. A successful run is historical
evaluation evidence, not automatic predictive certification.

Autonomous search may read `train` and perform prequential promotion checks on
`calibration`. It may not tune on `test`. An already frozen champion may update
weights, interval scale, and drift state from `shadow` records only after each
outcome is chronologically available.
