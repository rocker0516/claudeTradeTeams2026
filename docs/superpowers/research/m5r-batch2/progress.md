# SDD ledger — plan: docs/superpowers/plans/2026-08-24-m5r-batch1-postmortem-and-batch2-proposal.md

Working repo: C:\Users\User\Desktop\python\autotrader (main; base commit 961ba08, 479 tests)
Batch-1 archive: docs/superpowers/research/m5r-batch1/ (ledger + reports; holdout 1 shot consumed by c2)
USER RATIFICATION (2026-08-24 23:31, commit 891a485): S5/S6/S7 specs FROZEN; diagnostics reporting columns (top-5 share, long/short split, per-year-by-side; stage-B net_bp_per_bar) APPROVED; ordering-rule change (net_bp_per_bar as stage-C selection key) NOT enabled — if multiple exits pass stage B, ask user for the ordering ruling at that time.
Batch-2 preconditions to land in B2-1 (from batch-1 final review triage): warmup lead-in loading (stop burning first ~20 days of eval window); label in-sample best-horizon selection in stage-B artifacts; win_rate zero-handling made explicit; E3/E4 undefined-entry-ATR event-set note (ATR exits will be evaluated in stage B). No-op-episode fix already landed (961ba08).

Task B2-1: found as abandoned uncommitted WIP by unknown prior session (S5-S7 + diagnostics, 523 tests green, no report); peer session claudetradeteams-24 confirmed not theirs and not active → adopted.
Task B2-1: opus adoption review → 1 Critical (n_dropped_undefined_atr missing) + 3 Important (S6 first-bar level-trigger; wrong best_horizon_selection string; pooled diagnostics) + minors + test gaps.
Task B2-1: RULINGS: S5 event timing = bar containing funding ts, evaluated at its close (rate known at bar start; no look-ahead). Stage-B top5/long/short fields AUTHORIZED (ratified doc line covers 階段 A/B). _build_3h_ohlc_bars refactor accepted (output-identical, verified).
Task B2-1: fix round 1/5 (all 10 items; commit 961ba08..2efff1b as single adopted+fixed commit)
Task B2-1: complete (commit 2efff1b, re-review all ADDRESSED; 544 tests)

== BATCH-2 STAGE A (dev window 2024-01-01..2025-12-31, lead-in 30d, floor 6.7bp) ==
Note: legacy store has no 2023 klines → warmup_leadin_days_actual=0.0 (fallback + warning as specified).
Stage A S5 (funding extreme): FAIL. n=14-23/symbol (≪100, pre-registered risk); 72h avg +48.35bp but cond_b/cond_c fail. JSON: a_s5_20260825_051944.json
Stage A S6 (dual-TF confluence): FAIL. All horizons negative cross-symbol (−0.24..−14.82bp). Diagnostics: long legs positive, short legs negative (BTC long +74/short −25). JSON: a_s6_20260825_051945.json
Stage A S7 (volume anomaly): FAIL. Best 8h 5.55bp < 6.7bp floor; yearly-sign mostly ok, magnitude insufficient. ETH long +92/short −31. JSON: a_s7_20260825_051945.json
BATCH 2 TERMINAL at stage A — no stage B/C, holdout untouched. Postmortem: docs/superpowers/plans/2026-08-25-m5r-batch2-postmortem.md. Cross-batch observation logged: systematic long/short asymmetry (short legs consistently negative in 2024-25 regime). Batch-3 direction = user decision (options A/B/C in postmortem).
