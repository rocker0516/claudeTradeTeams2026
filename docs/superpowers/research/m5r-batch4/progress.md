# M5-R BATCH-4 RESEARCH LEDGER (frequency batch: S11 + S8U)
Spec: docs/superpowers/specs/2026-08-26-m5r-batch4-frequency-design.md (commit 816bdb8)

== PRE-REGISTRATION AMENDMENTS ==
S11 grid amendment (recorded BEFORE any new run): batch-3 stage A already
produced the full frozen-grid readings for S8
(autotrader data/research/a_s8_20260825_115709.json):
  1h −0.27bp FAIL / 4h +0.56bp FAIL (2025 neg) / 8h +8.25bp PASS (both years pos)
  / 24h +2.03bp FAIL (2024 neg) / 48h +0.03bp FAIL / 72h +18.03bp PASS.
Ruling: S11 = S8@8h(32 bars) only. The spec's 16h cell is DROPPED — inserting
a new grid cell between a known-pass (8h) and known-fail (24h) after seeing
those readings is post-hoc scanning; prohibited. Stage A is NOT re-run.

== TASK LOG ==
(entries appended per task below)
