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

== UNIVERSE FREEZE (task 2) ==
S8U universe freeze: rank all 31 legacy-store symbols by mean per-bar quote
turnover over the dev window (2024-01-01T00:00:00Z .. 2025-12-31T23:59:59.999Z,
15m bars), deterministic and parameter-free (rank-based, no threshold).
Implementation: `autotrader/research/universe.py` (`rank_universe`,
`frozen_universe`, `UNIVERSE_SIZE = 15`), consuming a new
`legacy_data.load_turnover` reader (see deviation note below). Real run
command: `./.venv/Scripts/python.exe -c "from autotrader.research.universe
import rank_universe; [print(f'{i+1:2d} {s:12s} {t:.3e}') for i, (s, t) in
enumerate(rank_universe())]"`.

Full 31-symbol ranking (mean per-bar turnover, descending):

```
 1 BTCUSDT      8.868e+07   [major]
 2 ETHUSDT      4.482e+07   [major]
 3 SOLUSDT      1.866e+07   [major]
 4 XRPUSDT      9.513e+06   [alt]
 5 DOGEUSDT     6.062e+06   [alt]
 6 SUIUSDT      3.168e+06   [alt]
 7 ADAUSDT      2.198e+06   [alt]
 8 ENAUSDT      1.661e+06   [alt]
 9 LINKUSDT     1.511e+06   [alt]
10 AVAXUSDT     1.329e+06   [alt]
11 WLDUSDT      1.114e+06   [alt]
12 NEARUSDT     1.077e+06   [alt]
13 BNBUSDT      1.076e+06   [alt]
14 LTCUSDT      1.014e+06   [alt]
15 TIAUSDT      8.773e+05   [alt]      <-- freeze cutoff (top-15)
16 SEIUSDT      8.769e+05   [alt]
17 ARBUSDT      7.784e+05   [alt]
18 AAVEUSDT     7.670e+05   [alt]
19 TONUSDT      6.897e+05   [alt]      <-- TONUSDT: did NOT make the cut
20 APTUSDT      6.474e+05   [alt]
21 INJUSDT      6.401e+05   [alt]
22 HBARUSDT     6.344e+05   [alt]
23 OPUSDT       6.236e+05   [alt]
24 BCHUSDT      6.121e+05   [alt]
25 DOTUSDT      5.801e+05   [alt]
26 UNIUSDT      5.024e+05   [alt]
27 ETCUSDT      3.574e+05   [alt]
28 FILUSDT      3.508e+05   [alt]
29 ATOMUSDT     3.039e+05   [alt]
30 ICPUSDT      2.741e+05   [alt]
31 TRXUSDT      2.433e+05   [alt]
```

Frozen top-15 (S8U universe): BTCUSDT, ETHUSDT, SOLUSDT (majors, ranks 1-3),
XRPUSDT, DOGEUSDT, SUIUSDT, ADAUSDT, ENAUSDT, LINKUSDT, AVAXUSDT, WLDUSDT,
NEARUSDT, BNBUSDT, LTCUSDT, TIAUSDT (12 alts, ranks 4-15).

TONUSDT (rank 19, mean turnover 6.897e+05) did NOT make the top-15 cut --
it ranks below TIAUSDT (rank 15, 8.773e+05) and just below SEIUSDT/ARBUSDT/
AAVEUSDT (ranks 16-18).

Cost floors for this universe (per batch-4 spec sec on cost stratification):
majors (BTCUSDT/ETHUSDT/SOLUSDT) 6.7bp round trip; alts (all other 12 in
the frozen top-15, and any alt considered outside it) 10bp round trip.

Deviation from the task-2 brief (documented in
`.superpowers/sdd/2026-08-26-m5r-batch4-frequency/task-2-report.md`): the
brief assumed `bybit_ws.Kline` carries a `turnover` field consumed via
`legacy_data.load_klines`. Verified against the real source: `Kline` has no
`turnover` field, and `load_klines` never reads that parquet column (it
exists in the file but was already silently dropped before this task).
Since `Kline`/`bybit_ws.py` sit outside `autotrader/research/` (out of
scope here), `universe.py` instead consumes a new sibling reader,
`legacy_data.load_turnover(symbol, interval, start, end, root=None) ->
list[float]`, that reads the `turnover` column directly from the same
parquet file (same shape as `load_funding`, no `Kline` involved). Ranking
logic, dev-window bounds, `UNIVERSE_SIZE = 15`, and the `(-turnover,
symbol)` deterministic tie-break all match the brief's Step 3 design
otherwise.

Tests: `tests/research/test_universe.py` (5 tests, adapted to the real
`load_turnover` interface, incl. one end-to-end test against real parquet
fixtures) + full fast suite `pytest tests -q`: 862 passed, 0 failed
(1069.26s).

== S8U STAGE A (task 4) ==
Ran stage A (S8, OI-surge) per alt symbol in the frozen top-15 (task 2),
one symbol per invocation, sequentially:
`./.venv/Scripts/python.exe scripts/run_research.py --stage a --signal s8
--symbols {SYMBOL}` (dev window 2024-01-01..2025-12-31, same as the
canonical run). BTCUSDT/ETHUSDT/SOLUSDT skipped -- canonical frozen-3-symbol
results already exist (batch-3). All 12 alt runs completed cleanly, no
crashes, no missing-OI errors -- no FAIL-by-no-data cases. All 12 runs show
`warmup_leadin_days_actual=0.0`, matching the canonical (non-`--symbols`)
run's own value (`a_s8_20260825_115709.json`) -- a pre-existing property of
the legacy data window, not introduced by this task's `--symbols` path.

Authoritative gate: `verdict_per_symbol` at 72h (own-symbol floor 10bp,
both STAGE_A_YEARS annual means strictly positive, n >=
STAGE_A_MIN_EVENTS_PER_SYMBOL), read directly from each run's JSON --
never inferred from the printed frozen-3-symbol aggregate verdict (which
uses a different, cross-symbol-averaged rule and is not the per-symbol
gate).

Per-alt 72h results (n=566-724 across all alts, so cond_c/event-count floor
passes everywhere -- the deciding conditions are cond_a [own mean_bp >=
10bp floor] and cond_b [both 2024 and 2025 annual mean_bp > 0]):

| symbol   | 72h mean_bp | n   | annual 2024 | annual 2025 | cond_a | cond_b | cond_c | passed |
|----------|------------:|----:|------------:|------------:|:------:|:------:|:------:|:------:|
| XRPUSDT  |      -17.04 | 566 |      -25.83 |       -9.46 |  F     |  F     |  T     | FAIL   |
| DOGEUSDT |      -33.73 | 678 |     -112.18 |       46.59 |  F     |  F     |  T     | FAIL   |
| SUIUSDT  |       49.31 | 643 |       68.40 |       30.16 |  T     |  T     |  T     | PASS   |
| ADAUSDT  |      -49.98 | 630 |      -43.20 |      -56.06 |  F     |  F     |  T     | FAIL   |
| ENAUSDT  |      -53.97 | 536 |     -142.25 |       23.20 |  F     |  F     |  T     | FAIL   |
| LINKUSDT |      -27.13 | 612 |        4.95 |      -54.73 |  F     |  F     |  T     | FAIL   |
| AVAXUSDT |       24.54 | 622 |       -7.59 |       57.09 |  T     |  F     |  T     | FAIL   |
| WLDUSDT  |      118.54 | 605 |      125.08 |      112.82 |  T     |  T     |  T     | PASS   |
| NEARUSDT |       27.74 | 724 |       45.91 |       11.47 |  T     |  T     |  T     | PASS   |
| BNBUSDT  |       32.28 | 637 |       61.93 |        4.35 |  T     |  T     |  T     | PASS   |
| LTCUSDT  |      -13.18 | 689 |       26.37 |      -53.08 |  F     |  F     |  T     | FAIL   |
| TIAUSDT  |       59.08 | 635 |       -4.03 |      125.25 |  T     |  F     |  T     | FAIL   |

4 of 12 alts pass: SUIUSDT, WLDUSDT, NEARUSDT, BNBUSDT. The 8 failures split
into two failure modes: clearly negative 72h mean (XRPUSDT, DOGEUSDT,
ADAUSDT, ENAUSDT, LINKUSDT, LTCUSDT -- cond_a and cond_b both fail) vs. a
large positive 72h mean driven by one lopsided year (AVAXUSDT: 2024 -7.59bp
/ 2025 +57.09bp; TIAUSDT: 2024 -4.03bp / 2025 +125.25bp -- cond_a passes but
cond_b fails on year-sign consistency).

8h readings (record-only per task brief -- NOT used for this batch's c7
gate, since S11's grid amendment already fixed S8's frequency cell at 8h
for a *different* purpose (S11) and this task's per-symbol U* gate is
defined at 72h only):

| symbol   | 8h mean_bp | n   | annual 2024 | annual 2025 |
|----------|-----------:|----:|------------:|------------:|
| XRPUSDT  |      -0.15 | 568 |        6.09 |       -5.50 |
| DOGEUSDT |       5.99 | 683 |       22.64 |      -10.81 |
| SUIUSDT  |      -6.95 | 644 |       -8.87 |       -5.03 |
| ADAUSDT  |       8.12 | 633 |       -8.08 |       22.53 |
| ENAUSDT  |     -11.79 | 538 |       -7.29 |      -15.70 |
| LINKUSDT |      -6.23 | 614 |       -5.14 |       -7.16 |
| AVAXUSDT |      -1.97 | 625 |        5.20 |       -9.17 |
| WLDUSDT  |      19.75 | 609 |       28.38 |       12.31 |
| NEARUSDT |      23.34 | 724 |       36.52 |       11.53 |
| BNBUSDT  |      -4.28 | 642 |        4.30 |      -12.25 |
| LTCUSDT  |       1.21 | 691 |       17.34 |      -14.96 |
| TIAUSDT  |      24.16 | 636 |       18.47 |       30.10 |

U* FROZEN (per-symbol passing alts ∪ majors): **BTCUSDT, ETHUSDT, SOLUSDT,
SUIUSDT, WLDUSDT, NEARUSDT, BNBUSDT** (7 symbols). This is the c7 universe
for Task 9.

Output JSONs (autotrader `data/research/`):
`a_s8_XRPUSDT_20260827_002604.json`, `a_s8_DOGEUSDT_20260827_002617.json`,
`a_s8_SUIUSDT_20260827_002629.json`, `a_s8_ADAUSDT_20260827_002637.json`,
`a_s8_ENAUSDT_20260827_002647.json`, `a_s8_LINKUSDT_20260827_002656.json`,
`a_s8_AVAXUSDT_20260827_002705.json`, `a_s8_WLDUSDT_20260827_002714.json`,
`a_s8_NEARUSDT_20260827_002722.json`, `a_s8_BNBUSDT_20260827_002731.json`,
`a_s8_LTCUSDT_20260827_002740.json`, `a_s8_TIAUSDT_20260827_002748.json`.

Legal-outcome note: at least one alt passed (4 of 12), so S8U does NOT
terminate here -- Tasks 8-10 proceed against the frozen U* above.
