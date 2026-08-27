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

== S11 STAGE B (task 5) ==
Ran stage B for S11 = S8 OI-surge @ 8h horizon (32 bars) across all five
exit families, one invocation each:
`./.venv/Scripts/python.exe scripts/run_research.py --stage b --signal s8
--exit e{1..5} --horizon 32`.

Every run printed the expected divergence warning (copied verbatim, EXPECTED
per the S11 grid amendment above -- 8h is this batch's pre-registered
horizon for S11, distinct from stage-A's in-sample argmax of 72h which the
capture-ratio pairing still uses as its theoretical-return reference):
"WARNING: --horizon 32 differs from the stage-A best horizon (72h=288 bars)
for this signal in the dev window -- this run diverges from the
pre-registered default."

All five runs completed cleanly (no crashes). Results, read from each JSON's
`summary` / `capture_ratio` / `passed` fields:

| exit | mean_net_bp | capture_ratio | net_bp_per_bar | avg_bars_held | n    | n_dropped_undefined_atr | passes_component_gate |
|------|------------:|--------------:|---------------:|--------------:|-----:|:-----------------------:|:----------------------:|
| E1   |        1.58 |          0.133 |           0.049 |          32.0 | 1846 |          n/a            | FAIL                   |
| E2   |       -6.89 |         -0.615 |          -4.503 |           1.5 | 1847 |          n/a            | FAIL                   |
| E3   |       -6.99 |         -0.626 |          -0.257 |          27.2 | 1845 |            0            | FAIL                   |
| E4   |       -2.53 |         -0.218 |          -0.116 |          21.8 | 1846 |            0            | FAIL                   |
| E5   |        1.58 |          0.133 |           0.049 |          32.0 | 1846 |          n/a            | FAIL                   |

Component gate is `capture_ratio >= 0.70 and mean_net_bp > 0`. All five
families FAIL -- no exit reaches even 15% of the theoretical 72h-horizon
return, let alone the 70% capture floor. n_dropped_undefined_atr = 0 for
both ATR-based families (E3, E4) -- no entry-bar ATR96 warm-up drops at 8h,
same as batch-3 at 72h.

Consistency check against batch-3's S8@72h stage B ruling (E1 PASS +11.27bp;
E2 FAIL -6.89bp/1.5 bars; E3 FAIL -6.99bp; E4 FAIL -5.30bp; E5≡E1; ruling:
S8 is an impulse signal, exhaustion exits structurally cannot work):
- E1≡E5 confirmed again at 8h (identical summary values, as designed --
  the frozen and no-stop exit families reduce to the same fixed-horizon
  exit here).
- E2's "instant-reversal" failure mode reproduces exactly: mean net -6.89bp,
  avg held 1.5 bars -- essentially the same numbers as batch-3's 72h run,
  because E2's exhaustion trigger fires within a handful of bars regardless
  of the horizon cap, so the same early-exit events dominate either way.
  Per the brief's instruction to record this "as-is": the pattern holds,
  unchanged by shortening the horizon.
- E3 and E4 remain FAIL at 8h too (-6.99bp, -2.53bp respectively), the same
  qualitative failure mode as batch-3 (ATR-stop / trailing-stop exits give
  back edge on an impulse signal) even though E4's magnitude is smaller than
  its 72h batch-3 reading (-5.30bp).
- The one material difference from batch-3: E1/E5 no longer PASSES at 8h.
  Direction is still positive (+1.58bp, matching the sign of the impulse
  thesis) and E5 >= E3/E4 holds (1.58 > -6.99, -2.53) -- so the underlying
  "S8 does not need a stop" ordering is upheld directionally at 8h too --
  but capture_ratio collapses from batch-3's 72h reading to 0.133 here,
  because the theoretical-return denominator (paired to the 72h argmax,
  +11.27bp) is far larger than what an 8h-capped exit can capture. The
  component gate's absolute capture floor (>=0.70), not the relative
  ordering among exits, is what fails S11 at this horizon.

Ruling: best-performing family is E1≡E5 (fixed-horizon exit, no stop) by a
wide margin over every other exit, confirming the "S8 needs no stop" finding
holds directionally at 8h as well as 72h. However ALL FIVE exit families
fail the component gate at S11's pre-registered 8h horizon -- **S11 is dead
at stage B.** No exit-family rescue is available (E1/E5's own capture ratio
is 0.133, an order of magnitude short of the 0.70 floor). Tasks 6-7 (S11
threshold-scan / c3-slot promotion) are SKIPPED per the brief's legal-outcome
clause. This does not affect S8U (task 4, separate universe-freeze
gate at 72h, already ruled 4/12 alts PASS) or the live M6 c3 slot (S8@72h,
gates 1-3 already passed under M5-R batch-1/2, unaffected by this batch's
S11 8h-frequency finding).

Death-certificate precision (post-review addendum): the FAIL verdicts above
rest on `passes_component_gate` (capture_ratio >= 0.70), whose denominator
is pinned to stage-A's 72h in-sample-argmax theoretical return -- a
harness-definition detail specific to how this batch's capture ratio is
computed, not evidence on its own that the 8h edge is too small to trade.
The stronger, definition-independent kill is the raw cost arithmetic on
E1/E5 (the best-performing family): `b_s8_e1_20260827_003324.json` reports
mean_gross_bp = 8.2809 at 8h. At the base cost floor (6.7bp round trip,
majors), net = 8.2809 - 6.7 = +1.58bp (matches the reported mean_net_bp).
Under Gate-2's frozen x1.5 cost-stress multiplier, the round trip becomes
6.7 * 1.5 = 10.05bp, giving net = 8.2809 - 10.05 ~= -1.77bp -- a guaranteed
Gate-2 failure regardless of how capture_ratio is defined or what
denominator it uses. Conclusion: the 8h S8 edge (+8.25bp gross, matching
the pre-registration amendment's own 8h reading) sits below the stressed
cost floor -- this is genuine edge death at stressed cost, not a
harness-denominator artifact. Both lines of evidence (capture-ratio gate
and raw stressed-cost arithmetic) independently confirm S11 is dead at
stage B.

Output JSONs (autotrader `data/research/`): `b_s8_e1_20260827_003324.json`,
`b_s8_e2_20260827_003333.json`, `b_s8_e3_20260827_003342.json`,
`b_s8_e4_20260827_003352.json`, `b_s8_e5_20260827_003401.json`.

== C7 GATES 1/2 (task 10) ==
Ran c7 (S8U universe composite: BTCUSDT, ETHUSDT, SOLUSDT, SUIUSDT, WLDUSDT,
NEARUSDT, BNBUSDT -- the U* frozen set from task 4) dev-window (2024-01-01
.. 2025-12-31) gate 1/2 backtest, plus a uniform-5bp cost-sensitivity
re-run:
```
./.venv/Scripts/python.exe scripts/run_research.py --stage c --strategy c7 --window dev
./.venv/Scripts/python.exe scripts/run_research.py --stage c --strategy c7 --window dev --uniform-cost-bp 5.0
```
Runs already executed by the controller before this task; this entry only
reads and records the resulting JSONs. No backtest was re-run.

Output JSONs (autotrader `data/research/`):
- `c_c7_20260827_224158.json` -- blended-cost run (`base_cost_effective_fee
  = 0.0004292857142857143` = 4.292857bp/side; base leg + x1.5-cost leg)
- `c_c7_20260827_224502.json` -- uniform-5bp sensitivity run
  (`base_cost_effective_fee = 0.0005` = 5bp/side, confirmed)
- `c_c3_20260827_194550.json` -- the c3 regression re-run the controller
  performed alongside c7 (frozen canonical majors-only strategy,
  `base_cost_effective_fee = 0.000335` = 3.35bp/side blended), used here as
  the majors-only comparison baseline.

All numbers below verified directly against the three JSONs (not taken from
any pre-computed summary).

**Full results table** (dev window 2024-01-01..2025-12-31):

| run                     | leg    | return_pct | 2024 return | 2025 return | max_dd   | n_trades | turnover_x | n_dd_stop_episodes |
|-------------------------|--------|-----------:|-------------:|-------------:|---------:|---------:|-----------:|:-------------------:|
| c7 blended (4.292857bp) | base   | **+153.6126%** | +139.6746% | **+5.8154%**  | 21.6047% | 3464 | 407.70 | 0 |
| c7 blended (4.292857bp) | x1.5   | +109.2218% | +120.9056% | **-5.2890%** | 22.4953% | 3484 | 406.69 | 0 |
| c7 uniform-5bp          | base   | +141.1271% | +133.3617% | +3.3276%     | 21.9534% | 3471 | 407.41 | 0 |
| c7 uniform-5bp          | x1.5   | +98.0886%  | +112.5307% | **-6.7953%** | 22.4460% | 3485 | 406.40 | 0 |
| c3 canonical (majors)   | base   | +48.1081%  | +14.8616%  | +28.9448%    | 27.3660% | 1505 | 401.97 | 1 |
| c3 canonical (majors)   | x1.5   | +35.6876%  | +11.6874%  | +21.4887%    | 27.4280% | 1517 | 401.35 | 1 |

Warmup / data-quality notes: c7 shows `n_insufficient_history = 672` on
both blended and uniform-5bp runs, both legs (identical across all four c7
result blocks) -- consistent, deterministic warmup exclusion, not a
per-run artifact. c7 shows `n_dd_stop_episodes = 0` across all four legs
(no drawdown-stop episode ever triggered in this universe/window), in
contrast to c3 which hit exactly 1 dd-stop episode on each leg (base:
2024-02-21 ts 1708539300000; x1.5: 2024-02-21 ts 1708524900000) despite a
*larger* nominal max_dd number -- i.e. c3's drawdown path crossed the stop
threshold at some point even though its reported max_dd (27.37%/27.43%) is
close in magnitude to c7's (21.60%/22.50%); c7's dd path apparently stayed
under the episodic-stop trigger throughout even while accumulating a
comparable peak-to-trough number. This distinction (peak dd magnitude vs.
whether an episodic stop actually fired) is recorded as-is, not
interpreted further here.

**Majors-only (c3) comparison and marginal-contribution analysis**

Frequency gain: c7 n_trades / c3 n_trades = 3464 / 1505 = **2.302x** (base
leg); 3484 / 1517 = 2.297x (x1.5 leg). turnover_x is nearly flat across all
three strategies (~401-408), so the frequency gain is coming from trading
the 7-symbol composite more often per unit of turnover-normalized
activity, not from a turnover blow-up.

Return delta (c7 blended base vs. c3 base): +153.6126% - 48.1081% =
**+105.5045 pp** (c7's total return is 3.19x c3's on a level basis). x1.5
leg: +109.2218% - 35.6876% = **+73.5342 pp** (3.06x).

Drawdown delta: c7 base max_dd 21.6047% vs. c3 base 27.3660% = **-5.7613
pp** (c7 lower/better). x1.5 leg: 22.4953% vs. 27.4280% = **-4.9327 pp**
(c7 lower/better). On raw max_dd, c7 is both higher-return and lower-dd
than c3 -- but see the dd-stop-episode asymmetry noted above, and the
GATE ADJUDICATION NOTE below on the 2024/2025 return split, before reading
this as an unambiguous improvement.

Marginal-contribution headline: c7 trades ~2.3x more often than c3 (majors
only) at flat turnover, for +105.5pp more dev-window return on the base
leg (+73.5pp on x1.5) and a nominally *lower* max_dd -- a large positive
alt contribution by every total-return metric the harness checks.

---

**GATE ADJUDICATION NOTE -- UNRESOLVED, REQUIRES USER RULING (most
important part of this entry, do not skip)**

The harness's automated Gate 1/2 check (see each JSON's `"gate"` block)
only tests **TOTAL return > 0** for the dev window -- both c7 legs pass
this mechanically (`gate1_dev_positive: true`, `gate2_dev_1p5x_positive:
true` in both `c_c7_20260827_224158.json` and
`c_c7_20260827_224502.json`). But the frozen M5-R protocol's actual Gate 1
wording is **"dev base 兩年皆正"** (both years positive) and Gate 2 is
**"×1.5 仍正"** -- and it is ambiguous from the wording alone whether Gate
2's "仍正" (still positive) is meant on the same both-years basis as Gate
1, or only on the total-return basis the harness actually implements.
Recording precisely, without resolving it:

(a) **c7's base leg** has both years positive: 2024 +139.6746%, 2025
    +5.8154%. Gate 1 PASSES under either reading (total-return or
    both-years).

(b) **c7's x1.5 leg** has 2025 **NEGATIVE**: -5.2890% under blended cost,
    and -6.7953% under the uniform-5bp sensitivity run -- i.e. the sign
    flip is not a cost-calibration artifact, it reproduces under both cost
    specifications. Gate 2 PASSES on the total-return reading (harness's
    mechanical check, since +109.2218%/+98.0886% total > 0) but **FAILS**
    on a both-years-positive reading (2025 is negative in the x1.5 leg
    under both cost runs).

(c) **c3 precedent**: per the batch-3 record, c3's frozen canonical result
    had BOTH years positive in BOTH legs (base and x1.5) -- confirmed
    again in this batch's regression re-run
    (`c_c3_20260827_194550.json`): base 2024 +14.8616%/2025 +28.9448%,
    x1.5 2024 +11.6874%/2025 +21.4887%, all four values positive. c7's
    x1.5 leg is therefore a **materially weaker result than the incumbent
    on the both-years standard**, despite c7's much larger headline total
    return.

(d) This is an **UNRESOLVED ADJUDICATION** -- this entry does NOT decide
    whether c7 passes Gate 2. That ruling belongs to the user. Separately,
    flagging for Task 11: the extreme 2024/2025 asymmetry on c7's base leg
    (+139.6746% vs. +5.8154% -- almost all of the two-year return realized
    in a single year) is a **concentration red flag** matching the
    c2/c5 fragility shape from earlier M5-R batches (a result that reads
    as strong in aggregate but is carried almost entirely by one year's
    performance). Task 11's evidential-quality audit MUST examine this
    concentration pattern before any holdout authorization is requested for
    c7 -- it is not sufficient to cite the total-return headline alone.

== EVIDENTIAL-QUALITY AUDIT (task 11) ==
Adversarial c2/c5-style evidence audit of c7 (S8 OI-surge x E1 fixed-72h over
the frozen 7-symbol U*), deciding whether c7 is worth the project's ONE-SHOT
holdout. **Read-only. No backtest re-run, no holdout run, no repo file
modified.** All figures below were computed by a scratch analysis script
(system temp scratchpad, not committed) that replays the SAME machinery stage
B uses -- `sig.s8_events(klines, metrics["oi"])` per symbol over the dev
window (2024-01-01..2025-12-31, 30-day warm-up lead-in, events filtered back
to strictly in-window) fed to
`autotrader.research.exits.exit_e1_fixed_horizon(events, {sym: kl}, 288,
cost_bp)` -- at c7's own blended cost 4.292857bp/side (and 6.439286bp/side for
the x1.5 leg), plus the frozen `a_s8_*.json` stage-A tables and
`c_c7_*`/`c_c3_*` stage-C JSONs.

METHOD CAVEAT (stated up front, applies to every per-symbol/per-year number
below): this is an EVENT-LEVEL bp attribution, not a re-run of the
portfolio-level stage-C backtest. Overlapping 72h holds are counted once per
event here, whereas the composite nets them into one position; there is no
compounding, no 1/7 sizing, no funding, no dd-stop. So the pooled bp shares
are **attribution weights, not equity contributions** -- they do not
reconstruct the +153.61%/+109.22% equity figures, and the pooled 2024/2025
bp split (68%/32%) is deliberately NOT the same quantity as the equity split
(+139.67%/+5.82%, which compounds). Signs, per-symbol ordering, per-leg
behaviour and concentration structure are unaffected by this and are what the
verdicts rest on.

Pooled event population: **n = 4448** resolved events (2102 in 2024, 2346 in
2025); total net = **138,916.1 bp** at base cost, **119,821.5 bp** at x1.5.
Mean net 31.23bp (base) / 26.94bp (x1.5). Winners 2252/4448 = 50.6%.

--- ANALYSIS 1: PER-SYMBOL x PER-YEAR DECOMPOSITION (c7 base run) ---

| symbol   |    n | mean net bp | sum net bp | share of total | 2024 mean | 2025 mean | both yrs + ? | x1.5 mean | x1.5 2024 | x1.5 2025 | x1.5 both + ? |
|----------|-----:|------------:|-----------:|---------------:|----------:|----------:|:------------:|----------:|----------:|----------:|:-------------:|
| BTCUSDT  |  632 |       -0.16 |     -100.5 |        -0.07%  |     +4.21 |     -3.84 |   **NO**     |     -4.45 |     -0.08 |     -8.14 |    **NO**     |
| ETHUSDT  |  609 |      +28.21 |   +17178.6 |        12.37%  |    +27.81 |    +28.55 |     YES      |    +23.91 |    +23.52 |    +24.26 |      YES      |
| SOLUSDT  |  598 |       +0.29 |     +173.3 |         0.12%  |    +14.67 |    -12.04 |   **NO**     |     -4.00 |    +10.38 |    -16.33 |    **NO**     |
| SUIUSDT  |  643 |      +40.72 |   +26183.5 |        18.85%  |    +59.81 |    +21.57 |     YES      |    +36.43 |    +55.52 |    +17.28 |      YES      |
| WLDUSDT  |  605 |     +109.95 |   +66519.7 |    **47.88%**  |   +116.49 |   +104.24 |     YES      |   +105.66 |   +112.20 |    +99.94 |      YES      |
| NEARUSDT |  724 |      +19.15 |   +13868.1 |         9.98%  |    +37.33 |     +2.88 |     YES      |    +14.86 |    +33.04 |     -1.41 |    **NO**     |
| BNBUSDT  |  637 |      +23.69 |   +15093.4 |        10.87%  |    +53.34 |     -4.23 |   **NO**     |    +19.40 |    +49.05 |     -8.53 |    **NO**     |
| MAJORS(3)| 1839 |       +9.38 |   +17251.5 |        12.42%  |    +15.48 |     +4.18 |     --       |     +5.09 |    +11.18 | **-0.12** |      --       |
| ALTS(4)  | 2609 |      +46.63 |  +121664.7 |    **87.58%**  |    +64.83 |    +29.77 |     --       |    +42.34 |    +60.54 |    +25.47 |      --       |

Symbols positive in BOTH years: **4 of 7 at base cost** (ETH, SUI, WLD, NEAR);
**3 of 7 under x1.5 cost stress** (ETH, SUI, WLD -- NEAR flips to -1.41bp).

Leave-one-symbol-out on pooled net (base cost, full = 138,916.1bp):

```
  drop BTCUSDT  -> 139016.6 (100.07% of full)   [BTC REMOVES value: -0.07%]
  drop SOLUSDT  -> 138742.8 ( 99.88%)           [SOL contributes 0.12%]
  drop NEARUSDT -> 125048.0 ( 90.02%)
  drop BNBUSDT  -> 123822.7 ( 89.13%)
  drop ETHUSDT  -> 121737.5 ( 87.63%)
  drop SUIUSDT  -> 112732.7 ( 81.15%)
  drop WLDUSDT  ->  72396.5 ( 52.12%)           <-- ONE SYMBOL = 47.88%
  drop WLDUSDT+SUIUSDT -> 46213.0 (33.27%)      <-- TWO SYMBOLS = 66.73%
```

**VERDICT 1: FAIL.** The return is carried by WLDUSDT (47.9% of net from 13.6%
of events) plus SUIUSDT (18.9%); those two alone are two-thirds of c7. Three
symbols are negative in 2025 at base cost (BTC -3.84, SOL -12.04, BNB -4.23),
four under x1.5 (add NEAR -1.41). Critically, **two of the three majors --
BTCUSDT and SOLUSDT, symbols the LIVE c3 slot is already trading -- are net
~zero or negative over the full dev window at c7's blended cost** (BTC
-0.16bp/event, SOL +0.29bp/event) and outright negative under x1.5 (-4.45,
-4.00). The majors block as a whole is **-0.12bp/event in 2025 under x1.5**,
i.e. the incumbent's own universe contributes nothing to c7 under stress; c7
is an alt-only bet wearing c3's clothes.

--- ANALYSIS 2: CONCENTRATION (c2/c5 precedent) ---

Two different concentration metrics are on record in this project and they do
NOT agree; both are reported rather than cherry-picking.

(a) **c5's disqualifying metric** (top-N trade net_bp / TOTAL net_bp), computed
identically for every strategy on the same event-level machinery:

```
  c3 incumbent (3 majors @3.35bp/side) n=1839  total=  20719.3bp  top-5= 80.31%  top-20=223.84%
  c3 incumbent x1.5                    n=1839  total=  14558.6bp  top-5=114.18%  top-20=318.11%
  c7 (7 symbols @4.292857bp/side)      n=4448  total= 138916.1bp  top-5= 29.92%  top-20= 80.94%
  c7 x1.5                              n=4448  total= 119821.5bp  top-5= 34.67%  top-20= 93.77%
  c7 ALTS ONLY (4 symbols)             n=2609  total= 121664.7bp  top-5= 34.16%  top-20= 91.65%
  WLDUSDT alone                        n= 605  total=  66519.7bp  top-5= 62.49%  top-20=143.46%
  (c5, DISQUALIFIED precedent: top-5 = 164.9% of net, top-20 = 354%)
```

On this metric c7 is **far cleaner than c5 (29.92% vs 164.9%) and cleaner than
the live incumbent c3 itself (80.31%)**. Recording the reason honestly: the
ratio is denominator-sensitive -- c3's event-level mean is only 11.27bp, so a
small numerator dominates a small denominator. **This metric does not
disqualify c7, and it must not be quoted as if it did.**

(b) **c3's "healthy profile" metric** (stage-A `top5_gross_share`, top-5 share
of POSITIVE gross returns, per symbol at that symbol's own best horizon --
c3's reading was 6.4-8.9%):

```
  BTCUSDT  48h n=633  6.40%     SUIUSDT  72h n=643   9.04%
  ETHUSDT  72h n=609  8.91%     WLDUSDT  72h n=605  12.88%
  SOLUSDT  72h n=598  7.54%     NEARUSDT 24h n=724   6.02%
                                BNBUSDT  72h n=637   6.22%
```

All seven sit in or just above c3's healthy band (WLD highest at 12.88%). Pooled
c7 top-5 share of positives = 2.94%, top-20 = 7.96%. **Also not disqualifying.**

(c) **Episode clustering (the read that does bite).** The top-20 events are not
20 independent draws: overlapping 72h holds on the same symbol are ONE market
move. Collapsing them:

```
  WLDUSDT  2025-09-05..2025-09-08  5 events  38501bp  = 27.72% of TOTAL c7 net
  WLDUSDT  2024-02-13..2024-02-16  3 events  19965bp  = 14.37%
  SUIUSDT  2025-04-22 (same day)   2 events  11248bp  =  8.10%
  NEARUSDT 2025-11-04..2025-11-06  2 events  10176bp  =  7.32%
  SUIUSDT  2024-01-09..2024-01-11  2 events   8582bp  =  6.18%
  SUIUSDT  2024-08-07 (same day)   2 events   8209bp  =  5.91%
  WLDUSDT  2024-03-07              1 event    4577bp  =  3.29%
  SOLUSDT  2025-01-16              1 event    3860bp  =  2.78%
  ETHUSDT  2025-05-08              1 event    3802bp  =  2.74%
  WLDUSDT  2024-11-09              1 event    3522bp  =  2.54%
```

**Top-20 = 80.94% of net from only 10 independent market episodes. TWO WLDUSDT
episodes (Sep-2025, Feb-2024) alone = 42.09% of the entire c7 dev-window net.**
Removing just the top-5 events leaves 70.1% of full. All 20 top events are
direction = +1 (long).

**VERDICT 2: PASS on the frozen c5 threshold, FAIL on episode structure.** c7 is
NOT a c5-shaped artifact by the metric that killed c5 (29.92% vs 164.9%), and
saying otherwise would be wrong. But the effective sample behind the headline is
~10 market episodes, two of which are the same coin's two pumps -- the same
"strong in aggregate, carried by a handful of moves" shape c2 showed (c2 audit:
top-5 episodes = 67% of gross).

--- ANALYSIS 3: THE 2024/2025 ASYMMETRY (4 alts vs 3 majors) ---

Group attribution of the c7 headline: **the 4 alts carry 87.58% of the pooled
net (121,664.7 of 138,916.1bp) from 58.7% of the events; the 3 majors carry
12.42%.** Per year, base cost: majors 2024 +15.48bp / 2025 +4.18bp; alts 2024
+64.83bp / 2025 +29.77bp. Under x1.5: majors +11.18 / **-0.12**; alts +60.54 /
+25.47. So on the surface the alts look like the stable half. **The long/short
decomposition shows that is an artifact of two sign-inverted legs cancelling:**

```
                        2024 mean      2025 mean      (base cost)
  ALTS  LONG  (n=1277)   +183.57bp       -2.10bp   <-- alt long edge GONE in 2025
  ALTS  SHORT (n=1332)    -48.19bp      +60.53bp   <-- alt short edge sign-flips
  MAJORS LONG (n= 915)    +58.56bp      +28.19bp
  MAJORS SHORT(n= 924)    -24.94bp      -20.72bp   <-- negative in BOTH years
  ALL   LONG  (n=2192)   +133.42bp      +10.97bp
  ALL   SHORT (n=2256)    -38.78bp      +26.88bp
  (x1.5: ALTS LONG +179.28 -> -6.40; ALTS SHORT -52.48 -> +56.23)
```

**Every leg except majors-long sign-flips between the two years.** The 2024
headline is a long-alt capture (+183.57bp/event on 612 alt-long events, in the
year alts ran); in 2025 that same leg is -2.10bp (-6.40 under x1.5) and what
keeps c7's 2025 above water is the alt SHORT leg, which was -48.19bp in 2024.
No leg of this strategy is stable across the two dev years.

Stage-A per-year confirmation for the 4 survivors (gross 72h mean, from the
frozen `a_s8_{SYM}_*.json`): SUI 68.40 -> 30.16 (-56%); NEAR 45.91 -> 11.47
(-75%); BNB 61.93 -> 4.35 (-93%); WLD 125.08 -> 112.82 (-10%, the only one
that holds). **Three of the four survivors lose 56-93% of their edge from 2024
to 2025**, and BNB (-93%) is already net-negative in 2025 at c7's cost.

**VERDICT 3: FAIL, decisively.** The 2024 outperformance is a long-alt beta
capture in the year alts ran, not a persistent OI-surge edge. This is the exact
mechanism behind the x1.5 leg's negative 2025 (-5.29% blended / -6.80%
uniform-5bp) that task 10 flagged.

--- ANALYSIS 4: SIGNAL OVERLAP WITH THE LIVE INCUMBENT (Gate-4 scheduling) ---

c7 contains c3's exact 3 majors with the **identical** signal (`s8_events`) and
**identical** exit (E1 @ 288 bars): the c7 strategy slot is literally
`CompositeC3(symbols=C7_UNIVERSE, horizon_bars=288)`. Overlap is therefore not
"correlated" -- it is **100% event-for-event identical** on BTC/ETH/SOL. Only
the sizing weight differs (1/3 each in c3, 1/7 each in c7).

Measured exposure (c7 base run, dev window ~70,175 15m bars):

```
  1839 of 4448 c7 events (41.3%) fall on c3's 3 majors
  BTCUSDT in-position 65,290 bars = 93.0% of the dev window
  SOLUSDT in-position 65,428 bars = 93.2%
  ETHUSDT in-position 65,923 bars = 93.9%
  >=1 major in position on 69,288 bars = 98.7% of the dev window
```

Because a 72h hold is re-entered almost continuously, each major is in position
~93% of the time. **Running c7 alongside the live M6 c3 testnet slot would put
double, perfectly-correlated exposure on the same three symbols for ~99% of all
bars** -- that is levering the existing c3 book by ~1.6x on the majors (3/7 of
c7's notional stacked on top of c3's full notional), while adding four alts, not
diversifying. **VERDICT 4: FAIL as a concurrent slot.** If c7 were ever
promoted, it would have to REPLACE c3 in the single slot, never run beside it;
and any such replacement would need its own gate-4 clock from day 0, discarding
M6's accumulated testnet days.

--- ANALYSIS 5: SELECTION-BIAS ACCOUNTING (multiple comparisons) ---

The selection funnel: 31 legacy-store symbols -> top-15 by turnover (task 2,
parameter-free, no debt) -> 12 alts tested at stage A (task 4) -> **4 survived**.
cond_c (n >= min events) passes for all 12 (n = 536-724), so the gate is
effectively **two** conditions: `mean_bp >= 10bp` AND `2024 > 0 AND 2025 > 0`.
That is **12 hypotheses tested with no correction.**

Per-symbol standard error of the 72h mean, derived from each symbol's own
frozen stage-A table as se = |mean_bp| / |t_stat|:

```
  symbol      n   mean_bp  t_stat  se(mean)     2024     2025   gate
  ADAUSDT   630   -49.98   -1.36     36.84    -43.20   -56.06   fail
  AVAXUSDT  622    24.54    0.73     33.46     -7.59   +57.09   fail
  BNBUSDT   637   +32.28   +1.64     19.68    +61.93    +4.35   PASS
  DOGEUSDT  678   -33.73   -0.78     43.49   -112.18   +46.59   fail
  ENAUSDT   536   -53.97   -1.00     53.81   -142.25   +23.20   fail
  LINKUSDT  612   -27.13   -0.81     33.55     +4.95   -54.73   fail
  LTCUSDT   689   -13.18   -0.49     27.17    +26.37   -53.08   fail
  NEARUSDT  724   +27.74   +0.74     37.31    +45.91   +11.47   PASS
  SUIUSDT   643   +49.31   +1.15     42.90    +68.40   +30.16   PASS
  TIAUSDT   635   +59.08   +1.49     39.71     -4.03  +125.25   fail
  WLDUSDT   605  +118.54   +2.03     58.44   +125.08  +112.82   PASS
  XRPUSDT   566   -17.04   -0.44     38.68    -25.83    -9.46   fail
```

Monte-Carlo under H0 (true edge = 0 for every alt; each symbol's year means
drawn ~ N(0, se*sqrt(2)) using its OWN observed se; total mean = average of the
two years; gate = mean >= 10bp AND both years > 0; 10,000 draws/symbol,
seed 20260827):

```
  P(pass | H0) per symbol = 0.212 - 0.249  (ENA .2487, NEAR .2438, WLD .2433,
    SUI .2431, TIA .2406, XRP .2405, DOGE .2379, ADA .2373, AVAX .2350,
    LTC .2350, LINK .2337, BNB .2124)
  EXPECTED number of the 12 alts passing BY CHANCE ALONE = 2.85
  OBSERVED passes = 4
  P(>= 4 of 12 pass | H0) = 0.3125     (Poisson-binomial MC, 200k draws)
```

**Observing 4 of 12 survivors is statistically indistinguishable from pure
noise (p = 0.31).** The gate's own structure guarantees ~24% pass-through per
symbol under a true null, because with se = 20-58bp a 10bp mean floor is a
fraction of one standard error and the both-years condition is close to two
coin flips.

Are the survivors' large means (SUI +49, WLD +118, NEAR +28, BNB +32bp)
evidence of real edge, or right-tail selection? **Right-tail selection.** Their
t-statistics are 1.15, 2.03, 0.74, 1.64. A Bonferroni threshold at alpha = 0.05
over 12 comparisons requires |t| ~ 2.87; a Benjamini-Hochberg FDR pass at
alpha = 0.10 requires the smallest p to beat 0.10/12 = 0.0083 (|t| ~ 2.64).
**Not one of the four survivors clears either bar** -- the best, WLDUSDT at
t = 2.03 (nominal p ~ 0.043), is exactly the kind of single 2-sigma reading that
appears with ~40% probability somewhere in a family of 12 pure-noise tests. The
observed means are precisely the magnitude the right tail of a mean-zero
distribution with se 20-58bp produces when you keep the top third of 12 draws.

**VERDICT 5: FAIL.** The multiple-comparisons debt is unpaid and large: 12
uncorrected hypotheses, expected 2.85 chance passes, observed 4, p = 0.31, zero
survivors individually significant after correction. **U* is a right-tail
selection, not a discovered universe.** And because the 4 alts carry 87.58% of
c7's return (Analysis 3), that unpaid debt sits directly under the entire
headline.

--- SUMMARY OF VERDICTS ---

| # | Analysis | Verdict |
|---|----------|---------|
| 1 | Per-symbol x per-year decomposition | **FAIL** -- 3/7 (base) and 4/7 (x1.5) negative in 2025; WLD alone 47.9%, WLD+SUI 66.7%; BTC & SOL contribute ~0 / negative |
| 2 | Concentration (c5 metric) | **PASS** on the frozen c5 threshold (top-5 29.92% vs c5's 164.9%; stage-A top5 shares 6.0-12.9% in c3's healthy band) -- **but FAIL on episode structure**: top-20 = 80.94% of net from only 10 episodes, 2 WLD episodes = 42.09% |
| 3 | 2024/2025 asymmetry | **FAIL** -- alts = 87.58% of net; alt LONG +183.57bp (2024) -> -2.10bp (2025); alt SHORT -48.19 -> +60.53; 3 of 4 survivors lose 56-93% of edge YoY |
| 4 | Overlap with live c3 | **FAIL as a concurrent slot** -- 100% event-for-event identical signal+exit on the 3 majors, >=1 major in position 98.7% of bars; c7 beside c3 = ~1.6x levering the same book, not diversification |
| 5 | Selection-bias accounting | **FAIL** -- 12 uncorrected hypotheses, E[chance passes] = 2.85, observed 4, P(>=4 given H0) = 0.31; no survivor significant after Bonferroni/BH |

--- RECOMMENDATION: (B) DO NOT SPEND THE HOLDOUT ON c7 ---

**Single strongest justification:** the U* universe that produces 87.58% of
c7's return is not a discovered edge -- it is the right tail of 12 uncorrected
coin flips. Under an explicit no-edge null calibrated to each alt's OWN observed
standard error, the task-4 gate passes 2.85 alts by chance; it passed 4
(P(>=4 given H0) = 0.31), and not one of SUI/WLD/NEAR/BNB survives a Bonferroni
or BH correction over the family of 12 (best t = 2.03 vs a required ~2.87/~2.64).
Spending the one-shot holdout on c7 would be spending it to test a selection
artifact.

Justification against the frozen precedents:

- **vs c2 (PASSED gates 1/2, then FAILED holdout):** c2's audit found "strong in
  aggregate, carried by top-5 episodes = 67% of gross, 2024 +14,903bp vs 2025
  +274bp". c7 reproduces that shape one level up: top-20 = 80.94% of net from
  10 episodes, 2 WLD episodes = 42.09%, and the leg that produced 2024
  (alt-long +183.57bp) is -2.10bp in 2025. c2 is the precedent for exactly this
  failing on holdout, and it did.
- **vs c5 (DISQUALIFIED pre-holdout on this audit):** the user's c5 ruling cited
  three grounds -- concentration (165% top-5), single-symbol dependence, and
  mining debt. c7 **clears the concentration ground** (29.92%, honestly
  reported above, better than c3's own 80.31%) but **fails the other two even
  harder**: single-symbol dependence is worse in kind (WLD = 47.88% of net, and
  dropping WLD+SUI leaves 33.27% of the strategy), and c5's "mining debt (16
  examined -> 3 survivors)" has a direct, larger analogue here in the
  12-alts-tested/4-survived funnel with a measured chance-pass expectation of
  2.85. The c5 ruling's own logic, applied consistently, removes c7.
- **vs c3 (PASSED with a healthy profile):** c3's qualifying profile was BOTH
  years positive in BOTH legs -- re-confirmed this batch in
  `c_c3_20260827_194550.json` (base +14.86/+28.94, x1.5 +11.69/+21.49, all four
  positive). c7's x1.5 leg is **negative in 2025** (-5.29% blended, -6.80%
  uniform-5bp -- reproduces under both cost specs, so not a calibration
  artifact). On the standard the incumbent actually met, c7 does not qualify;
  its only advantage is a headline total return concentrated in one year, one
  direction, and two coins.

Rejected alternatives, stated explicitly so they are not revisited informally:

- **(A) request holdout authorization** -- rejected. The holdout is one-shot and
  already burned twice (2/inf); spending shot 3 on a candidate whose selection
  is p=0.31-consistent with noise and whose x1.5 2025 is already negative in
  sample is the worst available use of it.
- **(C) further dev-window analysis** -- rejected as a *recommendation*, and the
  obvious C-variants are named here as PROHIBITED, not merely unattractive:
  re-running c7 restricted to {ETH, SUI, WLD} (the only 3 both-years-positive
  symbols under x1.5), or dropping WLD to "check robustness" and keeping
  whatever survives, would be post-hoc universe selection conditioned on
  results already seen -- the same class of move the S11 grid amendment at the
  top of this ledger already ruled prohibited. No dev-window analysis can repay
  the multiple-comparisons debt; only a pre-registered, correction-aware
  re-test on data not yet used could, and that is a new research line, not a
  Task-12 holdout.

Recommended disposition: **c7 candidacy TERMINATED pre-holdout (c5 treatment,
not retained).** The live M6 c3 testnet slot is unaffected -- it continues its
gate-4 clock; nothing in this audit touches c3's own frozen qualification.
Holdout consumption stays at **2/inf**. Task 12 remains FORBIDDEN absent an
explicit user override of this recommendation.

Scratch analysis scripts were written to the system temp scratchpad and are NOT
committed; every input they read (`a_s8_*.json`, `c_c7_*.json`,
`c_c3_20260827_194550.json`, legacy parquet klines/OI) is already frozen and
on record, so all numbers above are reproducible from the recorded method.
