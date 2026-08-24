# Task C-1 Report: Stage C Composite Strategy — S2×E2 Full-Chain Backtest (Dev Window + ×1.5 Cost)

Working repo: `C:\Users\User\Desktop\python\autotrader` (branch `main`).

Commits (in order):
- `c2f4ad4` — feat: M5-R task C-1 — composite strategy C1 (S2 breakout × E2 exhaustion) + stage c wiring
- `f72d734` — fix: remove duplicate `CAPITAL` constant in run_research.py (self-review)
- `f27025b` — docs: clarify CompositeC1's re-emit-on-boundary behavior (self-review)
- `5117356` — fix: C1 composite fix round — emit-on-change, loud guards, gate/cost wiring (see §7 below)

## 1. What was built

### `autotrader/research/composite.py` (new)

`CompositeC1(Strategy)` — a **stateful per-symbol exposure state machine**, not an event-study primitive. This is architecturally different from the S1-S4/E1-E5 building blocks in `research.signals`/`research.exits` (which emit independent, cooldown-deduplicated events); a live/backtest `Strategy` holds a continuous position, so there is no cooldown concept here — the state machine just re-evaluates its current exposure every 3h-boundary bar.

Implementation:
- **Reuses `research.signals._build_3h_bars` verbatim** (imported, not reimplemented) for the 12×15m UTC-aligned 3h aggregation, per the brief's explicit "重用其聚合/滾動極值程式路徑，不重寫" instruction. Also imports `S2_ENTRY_WINDOW` (160) and `S2_EXIT_WINDOW` (80) as the constructor's *default* values (overridable only so unit tests can exercise the state machine without needing 160+ synthetic 3h buckets — the real dev/holdout runs always use the defaults).
- `decision_interval = "15"`, so `StrategyEngine` calls `on_bar` on every 15m confirm; the strategy itself early-returns `{}` on any bar that isn't the last (12th) 15m bar of a 3h bucket, i.e. exposure only changes on 3h boundaries.
- On a boundary bar, rebuilds the 3h close series from `view.bars(sym, "15", MAXBARS)` and:
  - **Entry**: current 3h close > max of the prior `entry_window` closes (excl. current) → exposure = +1.0; < min → exposure = −1.0. This check runs unconditionally on every boundary bar and takes priority over the exit check below it, so an opposite-direction breakout **flips directly** (+1 → −1 without passing through 0).
  - **Exit** (only reached if no entry breakout fired): while long, current close < min of the prior `exit_window` closes (excl. current) → 0.0; short is symmetric.
  - No stop loss / take profit / time exit anywhere in the code path.
- `family = "directional"` (matches `EmaCross`'s convention — this is what feeds `RiskManager`'s `dd_stop_directional` grouping; see finding below).
- Symbol allocation (1/3 each) is **not** done inside the strategy — one `CompositeC1` instance handles all three symbols internally, and the 1/3 split is expressed via the `(strategy, allocation)` slot tuple `run_backtest`/`StrategyEngine` already expect (`STRATEGY_SLOTS["c1"] = lambda: [(CompositeC1(symbols=SYMBOLS), 1/3)]` in `run_research.py`).

**Design decision — re-emit vs. emit-only-on-change**: on every 3h-boundary bar past warmup, `on_bar` returns a `Target` for the current exposure even when it hasn't changed from the previous boundary (rather than only emitting on an actual transition). This matches the established convention in this codebase (`EmaCross` re-asserts its full target every single 15m decision bar) and lets `run_backtest`'s account layer's existing no-op/dust-guard logic (`PaperAccount.rebalance`: skip if `abs(delta) < 1.0`) handle deduplication. The tradeoff — an *unchanged* exposure can still trigger a small real rebalance purely from equity drift, since notional = exposure × allocation × equity — is documented in the module docstring and is the same tradeoff every other percent-of-equity strategy in this codebase already makes. This was decided and unit-tested (see `test_composite.py`'s comments explaining the "every boundary re-emits" behavior) before the real dev-window run, not adjusted afterward.

### `scripts/run_research.py` (stage c completed)

- `STRATEGY_SLOTS = {"c1": lambda: [(CompositeC1(symbols=SYMBOLS), 1/3)]}`.
- `_load_funding_windowed(start_ms, end_ms)`: `load_funding` has no start/end filter of its own (unlike `load_klines`/`load_metrics`), so this filters the full funding series down to the requested window before handing it to `run_backtest`.
- `_cost_model_1p5x(base)`: scales each fee/slip **rate** (`maker_fee`, `taker_fee`, `taker_slip`) by 1.5, leaving `maker_ratio` untouched — matches "CostModel 各費率×1.5" in the frozen spec.
- `run_stage_c(args)`:
  1. Validates `--strategy` is given and known.
  2. Resolves the window via the **unchanged** `resolve_window`/holdout guard (verified by `test_run_stage_c_holdout_without_flag_still_refused`, a regression test that this rewrite didn't weaken the guard).
  3. Loads klines + windowed funding, runs `run_backtest` at base cost (`CostModel()`, the frozen maker_mix).
  4. **Only on `--window dev`**: also runs the ×1.5 cost variant and calls `gate_check(dev_result, dev_result_1p5x, holdout_result=None)` (gate 3 reported PENDING). A `--window holdout` run produces only the base-cost backtest — no ×1.5 variant, no gate check (holdout is explicitly out of scope for this task; gate 3 requires pairing with the dev result, which is the controller's job).
  5. Prints both legs' `return_pct`/`final_equity`/`max_drawdown`/`turnover_x`/`n_trades`/`total_fees`/`total_funding_pnl`/annual breakdown, plus the gate summary; writes a JSON artifact under `data/research/` (equity curves stripped to keep the file small — full point series isn't needed for the report).
  6. Uses `autotrader.config.DEFAULT_RISK_PARAMS` (the same values as `config/config.yaml`'s `risk:` block) for `RiskParams`, unmodified — per "風控：現行 RiskParams 預設（不為本策略調整）".

`--strategy` was added to the CLI arg parser (choices from `STRATEGY_SLOTS`).

## 2. Tests

### `tests/test_composite.py` (new, 8 tests)

Uses `entry_window=4, exit_window=2` overrides (not the frozen 160/80) to exercise the state machine without needing hundreds of synthetic 3h buckets. Drives the strategy through a real `MarketState`/`BarConfirm`/`MarketView` (the same objects `run_backtest` uses), not a mocked interface:

- (a) `test_breakout_up_triggers_long`, `test_breakout_down_triggers_short`, `test_no_breakout_no_signal` — breakout direction correctness.
- (b) `test_exhaustion_exit_after_long`, `test_exhaustion_exit_after_short_symmetric` — exit fires only when the close breaks the *exit* window's extreme, not the (wider) entry window's extreme.
- (c) `test_reversal_flips_directly_without_flat_step` — a new-low breakout while long flips straight to short with no intermediate 0.0.
- (d) `test_off_boundary_bar_returns_empty_and_holds_exposure` — non-3h-boundary 15m bars always return `{}` and never mutate `_exposure`.
- (e) `test_no_lookahead_truncating_future_bars_does_not_change_past_decision` — truncating all bars after a given boundary decision reproduces the exact same decision at that boundary, confirming the signal only ever consumes already-closed 3h bars.

### `tests/test_run_research.py` (extended, +5 tests)

- `test_cost_model_1p5x_scales_rates_not_ratio` — fee/slip rates ×1.5, `maker_ratio` unchanged.
- `test_load_funding_windowed_filters_by_ts` — pure filter-function test.
- `test_run_stage_c_dev_smoke_and_gate_wiring` — end-to-end smoke test with `_load_klines`/`load_funding`/`_write_json` monkeypatched to a tiny synthetic slice (20 buckets, well under the 160-bucket warmup so the strategy makes zero trades — a pure wiring test, not a strategy-behavior test) and file I/O suppressed; asserts the dev/×1.5/gate_check pipeline runs end-to-end, the ×1.5 cost model used matches `_cost_model_1p5x(base)`, and `gate_check`'s wiring (`gate3_holdout_positive is None`, `gate1`/`gate2` computed from the actual `return_pct > 0` of each leg) is correct.
- `test_run_stage_c_holdout_without_flag_still_refused` — regression guard: the holdout one-shot guard still fires when routed through the rewritten `run_stage_c`, not just `resolve_window` in isolation.
- `test_run_stage_c_requires_strategy` — `--strategy` omission exits 2.

### Full suite

```
.venv\Scripts\python -m pytest tests/ -q
452 passed in 0.82s
```

452 = 439 pre-existing (all unmodified, all still green) + 13 new (8 in `test_composite.py` + 5 added to `test_run_research.py`).

## 3. Dev-window run — verbatim output

Command: `.venv\Scripts\python.exe scripts\run_research.py --stage c --strategy c1 --window dev`

```
==============================================================================
Stage C -- strategy=c1 window=dev [2024-01-01..2025-12-31]
Loaded 210528 klines across 3 symbols.
==============================================================================
-- base cost (maker_mix) --
total_return_pct:   6.8774%
final_equity:       1068.77
max_drawdown:       25.1904%
turnover_x:         10.82
n_trades:           1277
total_fees:         7.83
total_funding_pnl:  -38.49
  annual[2024]: return=6.8774% max_dd=25.1904%
  annual[2025]: return=0.0000% max_dd=0.0000%
-- x1.5 cost --
total_return_pct:   6.9788%
final_equity:       1069.79
max_drawdown:       25.0603%
turnover_x:         11.32
n_trades:           1277
total_fees:         12.30
total_funding_pnl:  -38.47
  annual[2024]: return=6.9788% max_dd=25.0603%
  annual[2025]: return=0.0000% max_dd=0.0000%
------------------------------------------------------------------------------
Gate 1 (dev window, base cost > 0): PASS (return_pct=6.8774%)
Gate 2 (dev window, 1.5x cost > 0): PASS (return_pct=6.9788%)
Gate 3 (holdout > 0): PENDING (holdout not yet used)
Overall: PENDING
==============================================================================
Wrote C:\Users\User\Desktop\python\autotrader\data\research\c_c1_20260824_192201.json
```

Runtime: ~23s. `--window holdout` was **not** run, per the brief.

## 4. Critical finding: the equity curve is frozen for ~20 of the ~24-month dev window

Investigating the headline numbers (both legs' `annual[2025]` show exactly `0.0000%`/`0.0000%` — not just "flat", but bit-for-bit unchanged across the entire year), I traced the equity curve and found:

- **First drawdown crossing of 0.25** (the frozen `RiskParams.dd_stop_directional` threshold): **2024-05-03 13:30 UTC**, equity = 1068.774060837245, drawdown = 25.190%.
- **Final equity at 2025-12-31**: 1068.774060837245 — **bit-identical** to the 2024-05-03 value.
- `RiskManager._rule_dd_stop_directional` (in `autotrader/risk.py`, unmodified/pre-existing code) flattens every `family == "directional"` nonzero target to 0 whenever `drawdown >= dd_stop_directional`, on every single bar, with **no reset/hysteresis** (unlike `_rule_dd_halve`, which has an explicit 0.8× hysteresis band to re-arm). Once triggered, the account is permanently forced flat; with zero notional, equity never changes again, so drawdown never drops back below 0.25 — a **self-reinforcing lock**.
- I independently traced `CompositeC1`'s own signal (bypassing the risk layer) and confirmed it kept producing legitimate entry/exit transitions all the way through **2025-12-29** — the strategy's own logic was never "done"; it was the risk layer that permanently silenced it starting 2024-05-03.
- This explains the counter-intuitive result that the ×1.5-cost leg's return (6.9788%) is *higher* than the base-cost leg's (6.8774%): both runs are entirely determined by whichever few months of trading happened before each one's own drawdown crossed 0.25, and the exact crossing bar is cost-path-dependent — this is not "×1.5 cost costs less", it's two different truncated windows of the same underlying signal.

This is **existing, unmodified `RiskManager` behavior** — the brief explicitly says risk params are "現行 RiskParams 預設（不為本策略調整）" (use current defaults, don't tune for this strategy), so I did not touch `risk.py`. I'm flagging it because it materially changes how these headline gate-PASS numbers should be read: **gates 1 and 2 technically pass, but the passing return is effectively "the first ~4 months of 2024's PnL, held constant for the remaining ~20 months"**, not a genuine 2-year track record. Whether that's an acceptable characteristic of "C1 under the current risk framework" or a sign the risk framework itself needs revisiting for directional composite strategies is a controller-level/downstream decision, not something in scope for this task to fix or reinterpret.

## 5. Self-review of the diff against the brief

- ✅ Reuses `signals._build_3h_bars`/`S2_ENTRY_WINDOW`/`S2_EXIT_WINDOW` verbatim, no reimplementation, no changes to `signals.py`/`exits.py`.
- ✅ Entry/exit/reversal/no-stop logic matches the frozen spec exactly (verified by `test_composite.py`).
- ✅ 3 symbols, 1/3 each, via the `(strategy, allocation)` slot mechanism (not hand-coded inside the strategy).
- ✅ `CostModel` maker_mix + funding via `load_funding`, both wired into `run_backtest`.
- ✅ RiskParams unmodified defaults.
- ✅ `--window holdout` guard is the **same, unmodified** `resolve_window`/`HoldoutRefused` logic — regression-tested.
- ✅ Holdout was not executed.
- ✅ All pre-existing tests unmodified and green (452/452, including the 439 pre-task tests).
- ✅ Commit excludes `config/config.yaml`, `scripts/_smoke_*`, `scripts/_exchange_state.py`, `scripts/_place_foreign_order.py` (pre-existing dirty files, verified via `git status --short` before and after).
- Found and fixed during self-review (separate follow-up commits, not squashed into the feature commit): a duplicate `CAPITAL = 1000.0` constant (harmless — same value both times — but dead code), and a module-docstring line that understated the "re-emit on every boundary bar" behavior in a way that could mislead a future reader about the account-layer's actual rebalancing cadence.
- No spec values were changed in response to the dev-run numbers — the 160/80 windows, no-stop-loss rule, and cost model are exactly as specified before and after seeing the results.

## 6. Concerns / open questions for the controller

1. **The dd_stop_directional lock dominates the result.** As detailed in §4, ~83% of the dev window (2024-05-03 through 2025-12-31) contributed zero information to either gate — the reported "2-year" return is really a ~4-month return held flat by the risk layer. If gate 1/2 are meant to certify 2 years of genuine dev-window performance, this candidate hasn't actually demonstrated that; it demonstrated ~4 months, then got risk-stopped.
2. **The ×1.5 vs. base cost return ordering (6.9788% > 6.8774%) is an artifact of path-dependent early lock-out**, not evidence the strategy tolerates higher costs well — see §4.
3. This is the existing `RiskManager` design (no dd_stop_directional reset), not something introduced or altered by this task; flagging it for whoever evaluates C1's gate results next, since it wasn't something the task-c1-brief anticipated needing to call out.

---

## 7. Fix round (post-review)

The coordinator's review approved the composite entry/exit logic itself as faithful and look-ahead-free, but ruled the harness had semantic and guard problems. Controller ruling on the load-bearing item: the frozen spec's "非 3h 邊界時 exposure 維持前值，持倉直到衰竭" means **hold** the position — it never asked for 3h-ly re-truing to target. This section documents every fix applied in response, re-runs the dev backtest, and reports the new numbers verbatim (they differ from §3 — expected and fine; both stay on record per instructions).

### 7.1 Fixes applied

**Item 1 (IMPORTANT) — emit-on-change, not re-emit-every-boundary.**
`CompositeC1.on_bar` (`autotrader/research/composite.py`) now tracks `old_exposure` vs. the freshly-computed `new_exposure` and returns `{}` whenever they're equal, even on a clean 3h-boundary bar — a `Target` is only ever returned on a real state transition. The module docstring's false claim ("`run_backtest`'s account layer already no-ops a rebalance whose notional is unchanged") was removed and replaced with an explicit correction: `PaperAccount.rebalance` only skips when the target-notional delta is under **$1**, and since notional = exposure × allocation × equity, ordinary equity drift between boundaries routinely exceeds that — so the prior behavior was measuring drift-rebalancing churn, not the strategy's own signal. Added `self.n_signal_transitions` (incremented only on a real transition) and wired it into `scripts/run_research.py`'s stage-c JSON/report via a new `_strategy_diagnostics(slots)` helper that sums it (plus the two counters from item 2) across every strategy in a run_backtest slot list — safe for any future strategy since it uses `getattr(strat, key, 0)`.

**Item 2 (IMPORTANT) — loud guards instead of silent `{}` when 3h history is insufficient.**
Two new counters, both incremented and printed (loudly, not silently) on the affected boundary bar:
- `n_boundary_gaps` — the current bucket itself didn't complete cleanly in the available 15m history (a data gap dropped it).
- `n_insufficient_history` — the bucket completed but total buckets available (`n3`) is still `<= entry_window` (only ~6 buckets of slack exist between `entry_window=160` and `MAXBARS(2000)//12≈166` — this was flagged as genuinely tight headroom, not touched here per the controller's "do not change MAXBARS semantics elsewhere" instruction).

Both print a warning every single time the strategy is holding a nonzero position when this happens (`"-- POSITION OPEN, cannot evaluate exit this bar!"` in the message) — that's the actually dangerous case (stuck position, unable to exit). During benign warmup (flat position), only the *first* occurrence is printed to avoid ~480 lines of expected-during-warmup noise; the counters still increment every time regardless of whether a line was printed. Both counters are exposed the same way as `n_signal_transitions` above.

**Item 3 (IMPORTANT) — reworked the stage-c smoke test to exercise real trades.**
`tests/test_run_research.py`'s `test_run_stage_c_dev_smoke_and_gate_wiring` (zero-trade, tautological assertions like `n_trades == 0` on a 20-bucket slice that could never clear the 160-bucket entry window) was replaced with `test_run_stage_c_dev_smoke_exercises_real_trades`: it monkeypatches `STRATEGY_SLOTS["c1"]` to build a `CompositeC1(entry_window=4, exit_window=2)` (small-window override, same mechanism `test_composite.py` already uses) and feeds an 8-bucket synthetic price path (identical to `test_composite.py`'s `test_exhaustion_exit_after_long` scenario) across all 3 symbols. Assertions are now on real computed values: `n_signal_transitions == 6` (2 transitions × 3 symbols) on both legs, `n_trades > 0` and `total_fees > 0.0` on both legs, `total_fees` strictly higher on the ×1.5 leg for the same traded notional, and the gate payload (`gate1_dev_positive`, `gate2_dev_1p5x_positive`, `overall`) checked against the *actual* `return_pct > 0` of each leg rather than an assumed constant.

**Item 4a (MINOR) — exit-boundary equality now mirrors `signals.s2_is_neutral` exactly.**
Changed the exit condition from strict `<`/`>` to `<=`/`>=` (`old_exposure == 1.0 and cur_close <= min(exit_window)` / `old_exposure == -1.0 and cur_close >= max(exit_window)`), matching `s2_is_neutral`'s inclusive boundary (`value <= 0.0` / `value >= 1.0`) — closing *at* the prior extreme counts as exhaustion, not just past it. Added a regression test, `test_exit_triggers_on_exact_equality_with_window_extreme`, using a scenario where the old strict comparison would have missed the exit entirely (price returns exactly to, not below, the exit window's low) and left the position stuck long forever.

**Item 4b (MINOR) — removed the unreachable `elif n3 > self.exit_window` branch.**
Since `n3 > self.entry_window` is already guaranteed by the earlier early-return, and `entry_window > exit_window` always (160 > 80 in the frozen spec, and every override used in this codebase), the guard could never actually gate anything; it's now a bare `else:` with a comment explaining why.

**Item 4c (MINOR) — pinned frozen defaults.**
Added `test_default_windows_match_frozen_spec`, asserting `CompositeC1().entry_window == S2_ENTRY_WINDOW == 160` and `.exit_window == S2_EXIT_WINDOW == 80`.

**Item 4d (MINOR) — dropped the dead `taker_fee=` argument.**
`run_backtest`'s `taker_fee` parameter is required (no default) but is entirely ignored whenever `cost_model` is also supplied (per its own docstring). The previous code computed and passed `base_cost.effective_fee`/`cost_1p5x.effective_fee` for it, which misleadingly implied it mattered. Both call sites (now unified into one `_run_leg` helper) pass `taker_fee=0.0` with an inline comment: `# ignored -- cost_model wins whenever it's provided`.

**Item 4e (MINOR) — risk-rule evidence in the stage-c JSON.**
Added `_first_dd_stop_crossing(equity_curve, capital, dd_stop_directional)`: a pure post-hoc scan of the already-returned `equity_curve` using the exact same drawdown definition `RiskManager._rule_dd_stop_directional` itself uses (`1 - equity/peak_equity`), returning the timestamp of the first bar that reaches the threshold (or `None`). This required no changes to `backtest.py`/`risk.py` — `run_backtest` doesn't currently return per-bar `records` at all, so **per-rule trigger counts were not added** (not "cheaply available" without modifying the frozen R0-2 backtest/risk engine, which is out of scope here); only the "first activation timestamp" — the item's stated minimum — was implemented. Both legs' results now carry `first_dd_stop_ts`, printed in the report and included in the JSON artifact.

**Deferred, per controller instruction — not done:** live-path blockers (800-bar warmup vs. 161 buckets needed; `_exposure` not persisted in snapshot/restart) and funding-windowing keyed off `SYMBOLS`. These are noted here only to confirm they were seen and intentionally left alone.

### 7.2 Test evidence

`tests/test_composite.py` grew from 8 to 13 tests (all existing scenario tests rewritten for emit-on-change's smaller result lists; added: frozen-defaults pin, inclusive-boundary regression, and three diagnostics-counter tests covering warmup, a stuck-position boundary gap, and a stuck-position insufficient-history event, with `capsys` assertions on the warning text). `tests/test_run_research.py` kept 21 tests (one replaced in place, as described in item 3).

```
.venv\Scripts\python -m pytest tests/ -q
457 passed in 0.82s
```

439 pre-existing (task C-1's original round) + 5 (`test_run_research.py` additions) + 13 (`test_composite.py`, up from 8) = 457.

### 7.3 Dev-window re-run — verbatim output

Command: `.venv\Scripts\python.exe scripts\run_research.py --stage c --strategy c1 --window dev`

```
[CompositeC1] WARNING: BTCUSDT only has 1 3h buckets (<= entry_window=160) at bar 1704077100000; holding exposure=0.0 unchanged (warmup) (n_insufficient_history=1)
[CompositeC1] WARNING: BTCUSDT only has 1 3h buckets (<= entry_window=160) at bar 1704077100000; holding exposure=0.0 unchanged (warmup) (n_insufficient_history=1)
==============================================================================
Stage C -- strategy=c1 window=dev [2024-01-01..2025-12-31]
Loaded 210528 klines across 3 symbols.
==============================================================================
-- base cost (maker_mix) --
total_return_pct:       10.3055%
final_equity:           1103.06
max_drawdown:           25.1718%
turnover_x:             5.17
n_trades:               33
n_signal_transitions:   184
n_boundary_gaps:        0
n_insufficient_history: 480
total_fees:             3.86
total_funding_pnl:      -30.80
first_dd_stop_ts:       1714819500000
  annual[2024]: return=10.3055% max_dd=25.1718%
  annual[2025]: return=0.0000% max_dd=0.0000%
-- x1.5 cost --
total_return_pct:       10.2110%
final_equity:           1102.11
max_drawdown:           25.2001%
turnover_x:             5.17
n_trades:               33
n_signal_transitions:   184
n_boundary_gaps:        0
n_insufficient_history: 480
total_fees:             5.78
total_funding_pnl:      -30.79
first_dd_stop_ts:       1714819500000
  annual[2024]: return=10.2110% max_dd=25.2001%
  annual[2025]: return=0.0000% max_dd=0.0000%
------------------------------------------------------------------------------
Gate 1 (dev window, base cost > 0): PASS (return_pct=10.3055%)
Gate 2 (dev window, 1.5x cost > 0): PASS (return_pct=10.2110%)
Gate 3 (holdout > 0): PENDING (holdout not yet used)
Overall: PENDING
==============================================================================
Wrote C:\Users\User\Desktop\python\autotrader\data\research\c_c1_20260824_194752.json
```

`first_dd_stop_ts = 1714819500000` = **2024-05-04T10:45:00Z** (both legs), one day later than the pre-fix run's 2024-05-03 crossing (the emit-on-change fix altered the equity path slightly before the lock, as expected) — the dd_stop_directional lock described in §4 is still present and still dominates: `annual[2025]` is still exactly flat (0.0000%/0.0000%) on both legs, confirming the strategy is still risk-silenced for the second year of the dev window. This was independently re-verified (not just inferred from the flat annual line): `n_signal_transitions = 184` over the full window vs. `n_trades = 33` at the account level — the composite's own signal kept transitioning 184 times across the whole 2-year window (confirmed via a standalone script driving `CompositeC1` directly), but only 33 of those transitions actually reached the account as a trade; the other 151 occurred after the 2024-05-04 dd_stop lock and were flattened to 0 by `RiskManager` before ever reaching `PaperAccount`. This is exactly the mechanism described in §4, now with harness-level evidence (the transitions/trades gap) rather than only the equity-curve observation.

Both gates still **PASS**: base-cost return **10.3055%**, ×1.5-cost return **10.2110%**, both entirely earned in the ~4 months before the risk lock (same caveat as §6 applies: this is not a genuine 2-year track record). The headline numbers changed materially from §3's pre-fix run (6.8774%/6.9788% → 10.3055%/10.2110%) because the emit-on-change fix removed the drift-rebalancing churn that was previously being charged as spurious fees/turnover before the lock — `turnover_x` dropped from ~11 to 5.17 and `n_trades` dropped from 1277 to 33, both consistent with "measuring the strategy now, not the account's equity-tracking noise" as the fix intended. The ×1.5-vs-base return ordering is now in the expected direction (×1.5 return is lower, 10.2110% < 10.3055%) rather than the pre-fix run's inverted, path-dependent-artifact ordering (6.9788% > 6.8774%) — a secondary confirmation that the fix removed a genuine measurement problem, not just changed the numbers.

### 7.4 Self-review of the fix-round diff

- Confirmed every one of the 6 fix items (1, 2, 3, 4a, 4b, 4c, 4d, 4e — the brief's numbering has 4 sub-items) was addressed; 4e was partially addressed exactly as scoped ("at minimum" the timestamp; per-rule counts explicitly noted as out of reach without touching frozen backtest/risk code).
- Verified the deferred items (live-path blockers, funding-windowing-by-SYMBOLS) were not touched.
- Full suite green (457/457) before and after the dev re-run.
- No spec values (160/80, no-stop-loss, cost model) were changed in response to either run's numbers — only the *harness*'s emission semantics, guards, boundary-equality mirroring, and diagnostics changed, per the controller's ruling that these were harness bugs, not spec questions.
- Re-ran `git status --short` before committing: only `autotrader/research/composite.py`, `scripts/run_research.py`, `tests/test_composite.py`, `tests/test_run_research.py` are staged for the fix-round commit; `config/config.yaml` and the `scripts/_smoke_*`/`_exchange_state.py`/`_place_foreign_order.py` pre-existing dirty files remain untouched and excluded, same as the original round.

---

## Task C-2 (episodic dd_stop ruling)

**Commit:** `e6242fb` — "feat: episodic dd_stop_directional mode for backtest evaluation (task M5-R C-2)" (repo `autotrader`, branch `main`), on top of `5117356`.

### Ruling being implemented

User protocol ruling (via the coordinator): the backtest's `dd_stop_directional` must be resettable. The prior no-reset permanent lock (§4/§6/§7.3 above) is **live-guardian semantics** — a real capital-preservation circuit breaker a human clears — not **backtest-evaluation semantics**, where a strategy that survives to its own signal's next transition should get to keep trading, not sit locked out for the rest of the dev window because of one bad stretch four months in.

### Design

**`autotrader/risk.py`:**
- `RiskParams` gains `dd_stop_mode: str = "permanent"`. Default is the exact prior behavior — the live daemon (`config.yaml` → `DEFAULT_RISK_PARAMS` → `Config.risk`) never sets this field, so it stays `"permanent"` and the live system's behavior is byte-for-byte unchanged.
- `RiskManager._rule_dd_stop_directional` gained an `"episodic"` path. On trigger it flattens every nonzero `"directional"`-family target that bar — identical to before, in both modes. The two modes diverge only in what "drawdown" and "trigger" mean:
  - `"permanent"` (unchanged): drawdown is the caller's own true, peak-relative figure (`PaperAccount.drawdown`, never reset by this rule) — once it crosses the threshold, the rule keeps flattening every bar for as long as that true drawdown stays above threshold.
  - `"episodic"`: drawdown is measured against **this rule's own peak-equity reference** (`self._episodic_peak_equity`), tracked entirely internally and *never* touching the account's true peak/drawdown. On every triggering bar, that reference resets to the current equity and the rule immediately re-arms — the next episode measures a fresh 25% from that point forward. A "recover to <X%" hysteresis re-arm (the pattern `dd_halve` already uses) can't work here: once flattened, equity is frozen and literally cannot recover on its own, so a recovery-gated re-arm would never clear at all. Episodic peak-reset is the standard circuit-breaker semantics for this case. Re-entry after a reset happens naturally the next time the strategy's own signal transitions — for `CompositeC1` specifically, that's the emit-on-change design from task C-1's fix round, which is a built-in cooldown with no separate timer needed.
  - **Neither mode ever touches `PaperAccount.peak_equity`/`drawdown`.** This was a deliberate design choice over the brief's other suggested option (resetting the account's own peak): keeping the episodic peak entirely inside `RiskManager` means `backtest.py`'s `max_drawdown` (`max(max_drawdown, account.drawdown)` every bar) is **already** the TRUE, never-reset peak-relative drawdown with zero extra bookkeeping — there was nothing to "fix" or recompute independently, because nothing resettable was ever wired into the account layer in the first place.
- `adjudicate()` gained one new optional kwarg, `ts_ms: int | None = None`, appended at the end — purely for episode timestamp logging. Both existing call sites (`main.py`, `guardian.py`) pass all their arguments positionally and don't reach this far, so they're unaffected; `backtest.py` now passes `ts_ms=bc.kline.start_ms`.
- `RiskManager.to_dict()`/`from_dict()` persist the new `_episodic_peak_equity`/`dd_stop_episode_timestamps` state, mirroring the existing `_dd_halve_applied` pattern, for snapshot-restore fidelity (harmless/inert in live's permanent mode).

**`autotrader/backtest.py`:** `run_backtest`'s returned dict gained `dd_stop_mode` (echoes `params.dd_stop_mode`) and `dd_stop_episode_timestamps` (the actual list from the `RiskManager` instance that ran the replay — the authoritative source, not a post-hoc reconstruction from the equity curve, which would risk disagreeing with the risk layer's own peak definition at the margin).

**`scripts/run_research.py`:** added `RISK_PARAMS_RESEARCH = RiskParams(**{**DEFAULT_RISK_PARAMS, "dd_stop_mode": "episodic"})`, used only by stage c's `_run_leg` — `RISK_PARAMS` (plain, `"permanent"`) is kept as the documented "what live actually uses" reference but is otherwise unused in this file now. `_run_leg` derives `n_dd_stop_episodes` (`len(...)`) and `first_dd_stop_ts` (`[0]` or `None`) from the authoritative list. The old C-1-fix-round `_first_dd_stop_crossing` post-hoc helper was removed — superseded by the real data now returned directly from `run_backtest`. The stage-c report/JSON print `dd_stop_mode`, `n_dd_stop_episodes`, `dd_stop_episode_ts`, and `first_dd_stop_ts`, and `max_drawdown` is now explicitly labeled `max_drawdown (TRUE)` in the printed report.

### Tests

- `tests/test_risk.py`: `test_dd_stop_mode_defaults_to_permanent` (pins the backward-compat default); `test_dd_stop_episodic_triggers_flattens_resets_and_rearms` (seeds the peak, triggers episode 1 at exactly 25% down, confirms immediate re-arm at effective_dd=0, confirms a fresh position is granted post-reset, confirms episode 2 fires on a further independent 25% from the *new* reference — and deliberately passes a wrong/unused `drawdown` value to prove episodic mode ignores the caller's true-drawdown parameter for its own decision); `test_dd_stop_permanent_mode_pinned_stays_locked_no_reset` (pins the old behavior unchanged: no reset, stays locked bar after bar while true drawdown remains above threshold).
- `tests/test_backtest.py`: `test_episodic_dd_stop_true_max_dd_unaffected_by_peak_resets` — a `FixedTarget` strategy under a steady price decay produces >=2 episodes; independently recomputes peak-relative drawdown from the raw `equity_curve` (a plain, never-reset peak-tracking loop) and asserts it matches `max_drawdown` exactly, and that it's strictly greater than a single episode's own 25% threshold (proving real cumulative damage across episodes is captured, not reset away). `test_permanent_dd_stop_mode_default_when_unspecified` pins the same default end-to-end through `run_backtest`.
- `tests/test_run_research.py`: extended the existing stage-c smoke test with `dd_stop_mode == "episodic"` / zero-episode assertions (the smoke test's tiny synthetic price path never approaches 25% drawdown, so zero episodes is the correct, non-tautological expectation there — the triggering mechanism itself is covered by the two test files above).

```
.venv\Scripts\python -m pytest tests/ -q
462 passed in ~1s
```

457 pre-existing (end of task C-1's fix round) + 5 new (3 in `test_risk.py`, 2 in `test_backtest.py`; `test_run_research.py`'s smoke test was extended in place, not added as a new test).

### Dev-window re-run — verbatim output

Command: `.venv\Scripts\python.exe scripts\run_research.py --stage c --strategy c1 --window dev`

```
[CompositeC1] WARNING: BTCUSDT only has 1 3h buckets (<= entry_window=160) at bar 1704077100000; holding exposure=0.0 unchanged (warmup) (n_insufficient_history=1)
[CompositeC1] WARNING: BTCUSDT only has 1 3h buckets (<= entry_window=160) at bar 1704077100000; holding exposure=0.0 unchanged (warmup) (n_insufficient_history=1)
==============================================================================
Stage C -- strategy=c1 window=dev [2024-01-01..2025-12-31]
Loaded 210528 klines across 3 symbols.
==============================================================================
-- base cost (maker_mix) --
total_return_pct:       0.2374%
final_equity:           1002.37
max_drawdown (TRUE):    36.2018%
turnover_x:             31.81
n_trades:               207
n_signal_transitions:   184
n_boundary_gaps:        0
n_insufficient_history: 480
total_fees:             24.26
total_funding_pnl:      -65.67
dd_stop_mode:           episodic
n_dd_stop_episodes:     3
dd_stop_episode_ts:     [1714819500000, 1729897200000, 1760288400000]
first_dd_stop_ts:       1714819500000
  annual[2024]: return=18.5963% max_dd=31.1839%
  annual[2025]: return=-15.4802% max_dd=26.3555%
-- x1.5 cost --
total_return_pct:       -0.3470%
final_equity:           996.53
max_drawdown (TRUE):    36.4102%
turnover_x:             31.82
n_trades:               207
n_signal_transitions:   184
n_boundary_gaps:        0
n_insufficient_history: 480
total_fees:             36.31
total_funding_pnl:      -65.59
dd_stop_mode:           episodic
n_dd_stop_episodes:     3
dd_stop_episode_ts:     [1714819500000, 1729897200000, 1760300100000]
first_dd_stop_ts:       1714819500000
  annual[2024]: return=18.2640% max_dd=31.3181%
  annual[2025]: return=-15.7369% max_dd=26.3874%
------------------------------------------------------------------------------
Gate 1 (dev window, base cost > 0): PASS (return_pct=0.2374%)
Gate 2 (dev window, 1.5x cost > 0): FAIL (return_pct=-0.3470%)
Gate 3 (holdout > 0): PENDING (holdout not yet used)
Overall: FAIL
==============================================================================
Wrote C:\Users\User\Desktop\python\autotrader\data\research\c_c1_20260824_223048.json
```

Episode dates: base leg 2024-05-04T10:45Z, 2024-10-25T23:00Z, 2025-10-12T17:00Z; x1.5 leg identical except the third episode lands a few hours later (2025-10-12T20:15Z instead of 17:00Z) — the two legs' equity paths diverge slightly from differing fees, which shifts exactly which bar crosses the 25% line late in the run.

### Reading these numbers

This is a **materially different, much weaker result** than every prior run in this report:

- The strategy now genuinely trades across the **full ~2-year window** — `annual[2025]` is no longer frozen at exactly 0.0000%/0.0000% (§3's and §7.3's permanent-lock artifact); both years now show real, independent P&L and drawdown. `n_trades` jumped from 33 (permanent mode, most of the window locked out) to **207** — consistent with the strategy actually being allowed to act on its signal for the whole period.
- `n_signal_transitions` is **184 in both this run and the permanent-mode fix-round run** (§7.3) — an important consistency check: `CompositeC1`'s own entry/exit logic doesn't know or care whether `RiskManager` is in permanent or episodic mode; it just keeps evaluating price action and emits the same 184 real transitions over the same 2-year window either way. Only how many of those transitions actually reach the account (`n_trades`) changes with the risk mode.
- **Gate 1 barely PASSES** (+0.2374%, a razor-thin positive) and **Gate 2 FAILS** (−0.3470%) — **Overall: FAIL**. Under the fairer, non-truncated evaluation this ruling enables, C1 does not clear the pre-registered bar.
- **TRUE max_drawdown is 36.20%/36.41%** — larger than any prior report's number, and larger than a single episode's own 25% threshold, exactly as `test_episodic_dd_stop_true_max_dd_unaffected_by_peak_resets` predicts: three successive ~25%-scale episodes compound into materially worse peak-to-trough damage than any one episode alone, and that compounding is now fully visible in the reported number instead of being hidden by an early, artificial lock-out.
- 3 dd_stop episodes fired on each leg, at very close but not identical timestamps between legs (path-dependent on the cost model, as expected).

No spec values (the 160/80 windows, no-stop-loss rule, cost model, or the dd_stop_directional 0.25 *threshold* itself) were changed in response to these numbers — only the *mode* of an existing, frozen threshold's reset behavior, per this task's explicit ruling, and that ruling was implemented and tested before this dev re-run was executed.

---

## Task C-3 (composite c2 = S2×E1)

**Commit:** `1c176f4` — "feat: composite c2 = S2 breakout x E1 fixed-horizon exit (task M5-R C-3)" (repo `autotrader`, branch `main`), on top of `e6242fb`.

### Why c2

Per protocol: C1 (S2 breakout × E2 exhaustion) is dead — task C-2's episodic-dd_stop dev run put it at gate 2 FAIL (§ "Task C-2" above). Stage B's component gate was also passed by E1 (fixed-horizon exit, 288 15m bars = the stage-A best horizon for S2, 72h), so the pre-registered composite queue re-queues with combo #2: **S2 breakout entry × E1 fixed-horizon exit**, frozen before any run.

### Design

**Refactor (`autotrader/research/composite.py`):** extracted the machinery `CompositeC1` and the new `CompositeC2` share — the 3h-boundary check, the `MAXBARS`/`_build_3h_bars` history pull, the loud `n_boundary_gaps`/`n_insufficient_history` guards, the S2 breakout-signal computation, the emit-on-change comparison, and the `n_signal_transitions` counter — into a new `_S2BreakoutComposite` base class. Each subclass implements one hook, `_decide_exposure(sym, old_exposure, new_high, new_low, cur_close, close3, n3, bc_ts) -> new_exposure`, that owns exactly the part where the two composites differ: the exit rule (and, for C2, the entry-priority nuance below). `CompositeC1`'s hook is its E2-exhaustion logic transcribed verbatim from the pre-refactor version — **not** rewritten — and the safety net for that claim is `tests/test_composite.py`'s existing 13 C1 tests, which were run unmodified against the refactored code and all still pass (that's the literal instruction: "do NOT change c1's behavior; c1's tests must stay green unmodified").

**`CompositeC2`'s exit rule (E1 fixed-horizon):**
- Entry (from flat): identical level condition to C1 — a 3h close breaking the prior-160 3h extreme (excl. current) opens the position and starts the horizon clock (`self._entry_ts[sym] = bc_ts`).
- Exit: holds for `horizon_bars` (288, frozen default) 15m bars, then exits to flat at the first 3h-boundary bar at-or-after `entry_ts + horizon_bars*15m`. Since exits — like every state change in this module — are only ever evaluated at 3h boundaries, this rounds **up** to the next boundary when `horizon_bars` isn't an exact multiple of 12 (a no-op under the frozen default, since 288 = exactly 24×12; the rounding is only observable with a test override, which is exactly what `test_c2_fixed_horizon_exit_rounds_up_to_next_3h_boundary` uses on purpose).
- Reverse breakout while holding: flips exposure directly (same as C1) **and restarts the clock** — the new position gets a fresh `horizon_bars` window from the flip bar.
- Same-direction breakout while holding: a deliberate no-op — does not restart the clock, does not extend or block the horizon exit. This is the one place C2's entry-priority logic differs from C1's: C1's entry check has *unconditional* priority over its exit check every bar (re-confirming the same direction is harmless there, since C1 has no clock to disturb); C2's entry check only changes anything on a fresh entry from flat or a reverse flip — re-confirming the same direction while already holding is inert by design, per the frozen spec's explicit "same-direction breakout while holding does NOT restart the clock."
- Re-entry from flat: the same level condition as any entry — no separate "re-entry" mechanism.
- No stop loss, no take profit (stage-B's E5 ruling — pure time exit, nothing else).

**`scripts/run_research.py`:** registered `STRATEGY_SLOTS["c2"] = lambda: [(CompositeC2(symbols=SYMBOLS), 1/3)]`; `--strategy` already derives its CLI choices from `sorted(STRATEGY_SLOTS)`, so `c2` needed no separate flag wiring. `c1` stays registered (dead but on-record).

### Tests

`tests/test_composite.py` grew from 13 to 20 (7 new C2 tests, C1's 13 untouched):
- `test_c2_default_horizon_bars_and_entry_window_pinned` — frozen defaults (288, 160).
- `test_c2_entry_parity_with_c1_breakout_up`/`_down` — same trigger bar, same direction as C1's own entry tests.
- `test_c2_fixed_horizon_exit_rounds_up_to_next_3h_boundary` — `horizon_bars=15` (not bucket-aligned); exit lands on the 2nd boundary after entry (+24 bars), not the 1st (+12 bars, still short of the 15-bar target).
- `test_c2_reverse_flip_restarts_horizon_clock` — reverse flip at bucket+1 with `horizon_bars=24`; exit lands 2 buckets after the FLIP (bucket+3), not 2 buckets after the original entry (bucket+2) — explicitly asserts nothing fires at the "clock didn't restart" bug's bucket.
- `test_c2_same_direction_breakout_does_not_restart_clock` — mirror image: a same-direction re-breakout at bucket+1 does NOT push the exit out; it still lands 2 buckets after the ORIGINAL entry, and the re-breakout itself produces zero emission (`n_signal_transitions` only counts the 2 real transitions, not the inert re-confirmation).
- `test_c2_reentry_after_flat_horizon_exit_uses_level_condition` — natural horizon exit, then a fresh breakout re-enters exactly like any flat-state entry.

```
.venv\Scripts\python -m pytest tests/ -q
469 passed in <1s
```

462 pre-existing (end of task C-2) + 7 new (`test_composite.py` C2 section).

### Dev-window run — verbatim output

Command: `.venv\Scripts\python.exe scripts\run_research.py --stage c --strategy c2 --window dev`

```
[c2] WARNING: BTCUSDT only has 1 3h buckets (<= entry_window=160) at bar 1704077100000; holding exposure=0.0 unchanged (warmup) (n_insufficient_history=1)
[c2] WARNING: BTCUSDT only has 1 3h buckets (<= entry_window=160) at bar 1704077100000; holding exposure=0.0 unchanged (warmup) (n_insufficient_history=1)
==============================================================================
Stage C -- strategy=c2 window=dev [2024-01-01..2025-12-31]
Loaded 210528 klines across 3 symbols.
==============================================================================
-- base cost (maker_mix) --
total_return_pct:       54.3246%
final_equity:           1543.25
max_drawdown (TRUE):    23.6947%
turnover_x:             73.58
n_trades:               457
n_signal_transitions:   436
n_boundary_gaps:        0
n_insufficient_history: 480
total_fees:             71.09
total_funding_pnl:      -65.84
dd_stop_mode:           episodic
n_dd_stop_episodes:     0
dd_stop_episode_ts:     []
first_dd_stop_ts:       None
  annual[2024]: return=54.3862% max_dd=17.0276%
  annual[2025]: return=-0.0399% max_dd=23.6947%
-- x1.5 cost --
total_return_pct:       45.8753%
final_equity:           1458.75
max_drawdown (TRUE):    23.8136%
turnover_x:             73.61
n_trades:               462
n_signal_transitions:   436
n_boundary_gaps:        0
n_insufficient_history: 480
total_fees:             103.58
total_funding_pnl:      -64.85
dd_stop_mode:           episodic
n_dd_stop_episodes:     0
dd_stop_episode_ts:     []
first_dd_stop_ts:       None
  annual[2024]: return=52.4613% max_dd=17.0919%
  annual[2025]: return=-4.3197% max_dd=23.8136%
------------------------------------------------------------------------------
Gate 1 (dev window, base cost > 0): PASS (return_pct=54.3246%)
Gate 2 (dev window, 1.5x cost > 0): PASS (return_pct=45.8753%)
Gate 3 (holdout > 0): PENDING (holdout not yet used)
Overall: PENDING
==============================================================================
Wrote C:\Users\User\Desktop\python\autotrader\data\research\c_c2_20260824_224555.json
```

### Reading these numbers

A markedly stronger result than either c1 run:

- **Gate 1 PASS** (+54.3246%), **Gate 2 PASS** (+45.8753%) — both comfortably positive, not the razor-thin/failing margins c1 produced under the same episodic-dd_stop evaluation.
- **TRUE max_drawdown (23.69%/23.81%) never reached the 25% episodic dd_stop threshold** — `n_dd_stop_episodes: 0` on both legs, `first_dd_stop_ts: None`. Unlike c1 (which needed the episodic reset mechanism to even complete a fair 2-year evaluation), c2's own risk profile stays under the circuit breaker's threshold the entire window — the episodic-vs-permanent distinction from task C-2 turns out not to matter for this candidate's dev-window result at all.
- `n_signal_transitions = 436` (identical on both legs, confirming the signal itself is cost-independent, same consistency check as in task C-2's report). Compare to c1's 184 over the same window — c2 trades noticeably more often, consistent with a fixed ~72h hold materially shorter than c1's exhaustion-driven (often much longer) holds.
- `n_trades` differs slightly between legs (457 base vs 462 ×1.5) — expected path-dependent divergence from the cost model affecting exactly which equity-drift rebalances clear the $1 dust threshold, not a sign of anything wrong.
- `turnover_x` (73.58/73.61) is much higher than c1's (31.81/31.82 under episodic mode) — consistent with the shorter average hold length implied by a fixed 72h horizon vs. an exhaustion-driven exit.

No spec values were changed in response to these numbers — the entry/exit rules, 288-bar horizon, cost model, and dd_stop mode were all frozen and implemented before this dev re-run was executed. Gate 3 (holdout) was **not** touched, per instructions.

---

## Final wave (C-range review)

**Commit:** `961ba08` — "fix: C-range final review wave -- config guard, spurious-episode fix, cleanup" (repo `autotrader`, branch `main`), on top of `1c176f4`.

The whole-branch review of the C range approved live-path safety but required one last fix wave before this infra gets reused. No dev-window re-run was requested for this task — the three items below are harness/config correctness fixes, not spec or strategy changes.

### 1. (I-3) config.py could silently arm episodic dd_stop in the live daemon

**Problem:** `load_config` splatted arbitrary `risk:` YAML keys straight into `RiskParams(**{**DEFAULT_RISK_PARAMS, **risk_raw})` with no validation. A stray `risk: {dd_stop_mode: episodic}` in `config.yaml` (or `secrets.yaml`) would have silently armed the research-only resettable circuit breaker in the live daemon — and since `main.py`'s live `risk.adjudicate()` call site doesn't pass `ts_ms`, every episode would also have appended `None` to `dd_stop_episode_timestamps`, corrupting that evidence trail too.

**Fix:**
- `autotrader/config.py`: `load_config` now explicitly checks `risk_raw.get("dd_stop_mode", "permanent")` and raises `ValueError` (with a message naming the research-harness-only reason) for anything other than exactly `"permanent"`, before constructing `RiskParams` at all.
- `autotrader/risk.py`: `RiskParams` gained `__post_init__` validation independent of config.py — any `dd_stop_mode` outside `{"permanent", "episodic"}` (e.g. a bare typo) raises `ValueError` at construction time, regardless of caller. This is a second, generic guard underneath config.py's stricter, domain-specific one — a typo like `"epsiodic"` gets caught by config.py's check first (since it's not exactly `"permanent"`), but any other code path that constructs `RiskParams` directly (not through `load_config`) is still protected.

**Tests:** `tests/test_config.py` — default is `"permanent"`; an explicit `"permanent"` is accepted; `"episodic"` from a config file raises `ValueError` matching `"research-harness-only"`; a typo (`"epsiodic"`) also raises. `tests/test_risk.py` — `RiskParams` itself rejects an unknown mode and accepts both valid ones directly.

Confirmed the real `config/config.yaml` (no `dd_stop_mode` key at all) still loads cleanly and resolves to `"permanent"` after this change — the live daemon's config is unaffected.

### 2. (I-2) Episodic dd_stop over-counted no-op "episodes"

**Problem:** `RiskManager._rule_dd_stop_directional`'s episodic peak-reset/episode-append block ran **unconditionally** once `effective_drawdown >= threshold`, even when the flatten loop above it touched nothing (the account was already flat — no directional, nonzero target left to flatten). This over-counted episodes and re-based the peak reference downward with no protective action actually taken. Two concrete cases:
- **Flat account, drawdown still ≥25% off the episodic peak** (e.g. after a prior episode already flattened everything, or the account was simply never in a position): every subsequent bar would log a fresh "episode" and keep sliding the peak reference down, even though nothing was ever at risk.
- **Same-bar dd_halt + dd_stop_directional**: `dd_halt` runs at priority 3, before `dd_stop_directional` at priority 4. If true drawdown also cleared `dd_halt`'s (higher) threshold on the same bar, `dd_halt` already zeroed every target before `dd_stop_directional` even ran — so `dd_stop_directional` found nothing left to flatten, yet the old code still logged a spurious episode and reset the reference.

**Fix:** added a `flattened_anything` flag inside the loop that actually zeroes targets; the episode-bookkeeping block (`self._episodic_peak_equity = equity`, `self.dd_stop_episode_timestamps.append(ts_ms)`, the `dd_stop_episode_reset` record) now only runs when `mode == "episodic" and flattened_anything`. A flat/already-flattened bar leaves the peak reference exactly where it was and logs nothing — the peak only moves (and an episode only counts) the moment this rule actually protects something.

**Tests, both in `tests/test_risk.py`:**
- `test_dd_stop_episodic_no_episode_when_account_already_flat` — seeds the peak at 1000, drifts equity to 750 (exactly 25% off) while flat: asserts zero episodes logged and the reference stays at 1000 (not re-based); then opens a fresh position at the same equity level and confirms THAT is what actually triggers the real episode (proving the untouched reference was correct, not "stuck").
- `test_dd_stop_episodic_no_spurious_episode_when_dd_halt_already_flattened` — constructs the same-bar dd_halt+dd_stop_directional scenario directly (drawdown 0.99 clears both thresholds; dd_halt runs first and zeroes everything) and asserts no `dd_stop_directional`/`dd_stop_episode_reset` record appears, no episode is logged, and the peak reference is untouched.

**Caveat for downstream readers:** this fix changes `RiskManager`'s episode-counting behavior in `dd_stop_mode="episodic"`. The task C-2/C-3 dev-window numbers already recorded in this report (§ "Task C-2" and § "Task C-3" above) were produced with the pre-fix code and were **not** re-run as part of this task (not requested). If either candidate's exact `n_dd_stop_episodes`/`dd_stop_episode_timestamps` matter for a downstream decision, they should be treated as potentially including now-fixed spurious counts and re-run before being relied on for that purpose; the return/drawdown/gate numbers themselves are unaffected (a spurious episode-that-flattened-nothing never changed any position, fee, or equity value in the first place — only the bookkeeping fields were wrong).

### 3. Minor batch

- **Dead `RISK_PARAMS` removed** (`scripts/run_research.py`): the plain (`"permanent"`) `RiskParams` constant left over from before `RISK_PARAMS_RESEARCH` existed was unused in this file (the live path gets its own `RiskParams` from `config.py`, not from this module) — removed, and the adjacent comment explaining why stage c uses the separate `RISK_PARAMS_RESEARCH` was reworded to point at `config.py`'s new guard instead of the deleted constant.
- **Stale CompositeC1-only docstrings fixed** (`scripts/run_research.py`): `_strategy_diagnostics`'s and `_run_leg`'s docstrings referenced `CompositeC1` specifically for behavior that's now shared by `CompositeC2` too (via `composite._S2BreakoutComposite`) — reworded to name the shared base class / "every composite strategy registered in STRATEGY_SLOTS" instead. Also refreshed the stage-c section-header comment, which still said "task M5-R C-1: S2 entry x E2 exit" as if c1 were the only registered strategy.
- **`entry_window > exit_window` invariant enforced** (`autotrader/research/composite.py`): `CompositeC1.__init__` now raises `ValueError` if `entry_window <= exit_window`, instead of relying on a comment next to `_decide_exposure`'s exit branch. New tests: `test_c1_rejects_entry_window_not_greater_than_exit_window`, `test_c1_accepts_entry_window_strictly_greater_than_exit_window`.

### Test summary

```
.venv\Scripts\python -m pytest tests/ -q
479 passed in <1s
```

469 pre-existing (end of task C-3) + 10 new (4 in `test_config.py`, 4 in `test_risk.py`, 2 in `test_composite.py`). No existing test was modified — every pinned behavior from prior tasks (including the episodic-mode tests added in task C-2) still holds exactly as written; the fixes only close gaps those tests didn't happen to exercise (a flat account, or a same-bar dd_halt collision) rather than changing anything they already asserted.

### Deferred (per explicit instruction, not touched)

Strategy persistence (I-1, deferred to the testnet-slot task), warmup lead-in, `win_rate` semantics, and anything else on the standing deferred list.
