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
