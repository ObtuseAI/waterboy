# Known Limitations

- Waterboy's current score projections use team scoring history, recency, opponent adjustment,
  and league priors; they do not yet ingest rosters, injuries, starting lineups,
  probable pitchers, coaching changes, travel, officials, or forecast weather.
- The public scoreboard is an operational schedule/final-score source, not a
  licensed tracking feed or a predictive-accuracy certification dataset.
- Some imported historical leagues are stale. Those ratings decay toward league
  priors and surface `sparse_or_stale_team_history` rather than silently presenting
  old form as current.
- In-progress scores are displayed as observations. The current projection model is
  pregame-only and is withheld rather than mislabeled as a live win-probability model.
- F1 event paths are calibrated only to broad reference anchors, not licensed held-out data.
- Player identities, rosters, coaching policies, officials, injuries, fatigue, and
  weather are contract surfaces rather than calibrated models.
- F2 spatial trajectories and F3 physics/rendering are intentionally not fabricated without tracking evidence.
- Rule manifests cover complete-game flow but are not a complete executable transcription of every official rulebook edge case.
- Generic F1 games resolve a winner; competition-specific regular-season tie and
  postseason context is not yet a first-class scenario input.
- The analytical F0 model matches provisional aggregate moments but does not emit
  sport-valid event sequences or prove game-level predictive skill.
- Historical evaluation is implemented, but no licensed point-in-time test manifest
  was supplied, so CRPS, Brier, and coverage results on real games remain unavailable.
- Recursive tuning currently adjusts F0 analytical score distributions and ensemble
  weights. It does not fabricate player, tracking, tactical, F2, or F3 calibration.
- The bundled autonomy audit uses labeled synthetic fixtures solely to prove search,
  weighting, gating, checkpoint, and replay mechanics. Its promotions are not
  real-world champions.
- Windows multi-process calls require an importable script or CLI entrypoint; an
  interactive/stdin caller receives an explicit error and should use F0 or one worker.
- Counterfactual pairing reduces simulation noise but does not by itself establish causality.
- A read-only public scoreboard adapter exists. No wagering, sportsbook, trading,
  brokerage, or capital interface exists.
