# Task R3-1 Report: S8/S9/S10 Implementation

Repo: `C:\Users\User\Desktop\python\autotrader`, branch `main`, base `656552d`.

## Commits

- `10a0bce` — S8/S9/S10 implementation (signals.py, event_study.py, legacy_data.py, run_research.py)
- `a7bad42` — Tests for all of the above

## Test evidence

`.venv\Scripts\python -m pytest tests/ -q` → **590 passed** (545 pre-existing + 45 new), 0 failures, 0 skips. All 545 pre-existing tests are byte-for-byte unmodified. Also ran the actual CLI end-to-end against real data (`--stage a --signal s8|s9|s10 --start 2024-01-01 --end 2024-02-15`, read-only, dev window) to confirm the runner wiring doesn't crash outside the unit-test harness; generated JSON artifacts were deleted afterward (not committed — `data/research/` is gitignored).

## Design decisions

**S8 (OI-surge continuation)** and **S9 (taker-flow imbalance continuation)** both slot into the existing S1–S7 two-interface pattern (`sX_events`/`sX_strength`/`sX_is_neutral`) and the `get_events`/`get_strength`/`get_is_neutral` dispatch table, exactly like S3/S5 (extra `metrics` argument) and S7 (crossing-trigger + bar-return-sign gating for S8; S3-style crossing for S9). S8's ΔOI/OI series is restricted to timestamps present in `klines` (mirroring S3/S9's own restriction) so the bar-return-sign check always has a matching bar. S9's imbalance transform `(r-1)/(r+1)` drops `r<=0`/missing points outright per spec, never coercing them.

**S10 (cross-sectional reversal)** is architecturally different — universe-wide, not per-symbol — so it is *deliberately excluded* from `get_events`/`get_strength`/`get_is_neutral` (calling any of them with `"s10"` raises `ValueError`, tested explicitly) and instead exposes its own `s10_events_universe`/`s10_strength_by_symbol`/`s10_is_neutral` taking a `{symbol: klines}` dict. `s10_events_universe` reuses `collect_events`'s existing cooldown algorithm unmodified by passing the universe dict through as the (unused-by-the-lambda) pass-through `klines` argument, rather than duplicating the cooldown logic — `event_study.py`'s `collect_events`/`stage_a_verdict` are untouched. A new `discover_universe_symbols()` in `legacy_data.py` dynamically enumerates the 31 `{SYMBOL}_15.parquet` files (verified against the real store: exactly 31, alphabetically sorted).

**`stage_a_verdict_universe`** (new function in `event_study.py`, `stage_a_verdict` itself untouched) implements the amended gate: (a) event-count-weighted pooled mean bp across all universe events at a horizon ≥ 6.7bp (`STAGE_A_THRESHOLD_BP`, reused — not re-derived); (b) 2024/2025 same-sign annual average; (c) total events ≥1000 AND symbols-with-events ≥20.

**Runner**: `s8`/`s9` reuse the existing 3-symbol `SYMBOLS`/`WARMUP_LEAD_IN_MS` machinery via a new branch in `_load_metrics_if_needed` (same `load_metrics` call S3 makes, since 96-bar windows need far less than the shared 30-day lead-in). `s10` gets an isolated path (`run_stage_a_s10`, `_load_universe_klines_with_leadin`) that loads only the dynamically-discovered universe, never touching the S1–S9 `SYMBOLS`-only loading paths — `run_stage_a` dispatches to it before any of the existing logic runs. Stage B explicitly refuses `--signal s10` with a clear message (exit code 2) since S10 has no per-symbol interface for exit simulation; this wasn't specified by the brief but avoids an unhandled `ValueError` leaking out of `sig.get_events`.

## Spec-ambiguity resolutions (flagged for review)

1. **`SIGNAL_NAMES` left unchanged.** An existing test (`test_signal_names_includes_batch2_signals`) pins `SIGNAL_NAMES == ("s1",...,"s7")` exactly, and the brief requires existing tests to stay unmodified. Rather than break that pin, s8/s9/s10 are exposed via a new `BATCH3_SIGNAL_NAMES = ("s8","s9","s10")` constant, and `run_research.py`'s `--signal` argparse choices are `sig.SIGNAL_NAMES + BATCH3_SIGNAL_NAMES`. Functionally identical CLI surface; just doesn't touch the pinned constant.
2. **`stage_a_verdict_universe` cond_a is event-count-weighted; cond_b is not.** The brief's phrase "全宇宙**事件**平均前向報酬" (universe *event* average) read as deliberately event-weighted, reconstructed exactly from each symbol's `(mean_bp, n)` pair (`sum(mean_bp_s * n_s) / sum(n_s)`, mathematically identical to pooling raw per-event bps). Condition (b), however, has no per-year event counts available in `forward_returns`'s output (`annual` only carries a per-symbol per-year *mean*) — extending that function's return shape felt out of scope for this task, so (b) does a plain average over symbols with a resolved annual figure, mirroring `stage_a_verdict`'s own (unweighted) cond_b treatment for the identical reason. Documented in the docstring; flagging in case the intended reading was symbol-weighted throughout, or event-weighted-including-annual (which would require a `forward_returns` schema change).
3. **S10's "prev" for crossing is the symbol's own strength-series predecessor, not the calendar-adjacent bar.** When a bar's universe has <10 valid symbols (or zero cross-sectional variance), *no* symbol gets a z-value that bar — so a symbol's crossing check compares against its last *defined* z point, which may be several bars earlier. This mirrors the established convention S3/S5/S9's own crossing triggers already use for their own strength-series gaps, so treated as the natural reading rather than a new judgment call, but noting it since S10 is the first case where gaps happen at the *universe* level (many symbols simultaneously) rather than per-symbol data unavailability.
4. **Universe diagnostics (top-5/long-short legs) pooled directly in `run_research.py`, not added to `event_study.diagnostics_report`.** The brief's Runner section asked for these fields "at the universe level," but `event_study.diagnostics_report` is inherently per-symbol; rather than reshape that shared function (used by S1–S9), a small pooling helper (`_s10_universe_diagnostics`) was added locally in the runner, scoped to S10's report only.

## Files touched

- `autotrader/research/signals.py` — S8, S9, S10 implementations + dispatch table + `BATCH3_SIGNAL_NAMES`
- `autotrader/research/event_study.py` — `stage_a_verdict_universe` (new; `stage_a_verdict` untouched)
- `autotrader/research/legacy_data.py` — `discover_universe_symbols`
- `scripts/run_research.py` — s8/s9 metrics loading, s10's isolated universe stage-A path, CLI choices, stage-B guard
- `tests/test_signals.py`, `tests/test_event_study.py`, `tests/test_legacy_data.py`, `tests/test_run_research.py` — new tests only, all pre-existing tests unmodified

## Concerns

- Item 2 above (annual unweighted averaging for the universe gate's cond_b) is the one place I made a genuine judgment call under data constraints rather than a clean spec read — worth a controller sanity-check before this gate is used for real batch-3 numbers.
- Actual stage-A numbers were not run/interpreted (out of scope per the brief — "跑數字不在本任務"); the smoke runs above only confirm the pipeline executes without error, not that any signal passes or fails the gate meaningfully.

## Fix round (post-review)

Controller-ratified review verdict addressed. Commit: `506abad` (event_study.py, signals.py, tests — `scripts/run_research.py` untouched, per the deferred items below).

### F1 (IMPORTANT) — `stage_a_verdict_universe` cond_b: event-weighted, not symbol-weighted

Controller ruling: cond_b must be the year-split of the SAME event-weighted pooled statistic cond_a uses. This retracts my earlier judgment call (report item 2 above), which is now superseded.

Implementation: `forward_returns` (`event_study.py`) gains a new `annual_n` field alongside its existing `annual` field — `{year: event_count}` per symbol/horizon, purely additive (no existing key changed, no existing caller affected; `stage_a_verdict`'s own cond_b still reads only `annual` and is byte-for-byte unchanged). `stage_a_verdict_universe`'s cond_b now computes, per year, `sum(annual_mean_bp_s_y * annual_n_s_y) / sum(annual_n_s_y)` across every symbol with a resolved figure that year — identical weighting scheme to cond_a, just sliced by year instead of pooled across the whole horizon. Output key renamed `annual_avg_bp` → `annual_pooled_bp` to reflect the new semantics (no test or caller referenced the old key name).

Test added: `test_stage_a_verdict_universe_cond_b_is_event_weighted_not_symbol_weighted` — a two-symbol fixture (900 events at +10bp vs. 100 events at -50bp for 2024) where the unweighted symbol average is negative (-20bp) but the event-weighted pooled average is positive (+4bp), pinning the ratified (event-weighted) answer. The existing `_sym_table` test helper gained optional `n_2024`/`n_2025` parameters (default to `n`, so every pre-existing call is unaffected) to let this fixture control annual weight independently of the overall horizon count.

### F3 (IMPORTANT) — vacuous S8 cooldown test; missing S9/S10 cooldown and sustained-threshold tests

Root cause confirmed: the original `test_s8_cooldown_suppresses_second_surge_within_16_bars` used a flat close price from bar 97 onward, so its "second surge" at bar 108 crossed the OI z-score back above +3 (verified directly) but produced **zero** raw triggers — S8 additionally requires the bar's own kline return to be nonzero, and a flat close gives `bar_ret == 0`, gating the second crossing out before cooldown ever mattered. The test was green regardless of whether cooldown logic worked.

Fixed by making the close price keep moving (alternating/climbing) after the first surge, so both crossings genuinely produce raw triggers (confirmed via `_s8_raw_triggers` directly inside the test, asserting `len(raw) == 2` and the exact 11-bar gap, before asserting cooldown collapses them to one event).

Added, mirroring the same rigor, for all three signals:
- `test_s9_cooldown_suppresses_second_crossing_within_16_bars`, `test_s10_cooldown_suppresses_second_crash_within_16_bars` — each asserts the raw-trigger count/gap directly before checking cooldown collapses them.
- `test_s8_sustained_surge_beyond_cooldown_window_fires_once`, `test_s9_sustained_imbalance_beyond_cooldown_window_fires_once`, `test_s10_sustained_crash_beyond_cooldown_window_fires_once` — z (or cross-sectional z) is asserted `>=`/`<=` threshold for a run of bars well past the 16-bar cooldown window (via direct `strength`/`s10_strength_by_symbol` assertions), then confirms exactly one event fires — isolating crossing-trigger semantics from cooldown semantics, per the request.

### F2 (RECOMMENDED, done) — S10 ret24 anchored by timestamp, not array index

`_s10_symbol_ret24` now builds a `{ts_ms: close}` map and looks up the anchor by `t - 96*BAR_MS` directly, instead of `klines[i-96]`. Previously, a single missing bar anywhere in a symbol's history would silently shift every later index-based anchor by one slot, computing a wrong-span return while still including that symbol in the cross-section. Now a bar whose exact anchor timestamp isn't present is excluded — for that symbol, that bar only.

Tests added: `test_s10_ret24_anchor_missing_bar_excludes_that_bar_not_wrong_span` (unit-level: one gapped bar excludes exactly the one dependent `ret24` point, its immediate neighbor is provably unaffected) and `test_s10_universe_excludes_only_the_gapped_symbol_that_bar` (end-to-end: in a 10-symbol universe, a gap in one symbol drops only that bar's cross-section below `S10_MIN_UNIVERSE`, confirmed no other symbol gets a spurious z there either).

### Minor batch — done in the same commit

- `_s8_oi_change_series` docstring now explains the deliberate window-composition divergence from S3/S9: S8 filters to kline-aligned timestamps *before* a delta point ever reaches `s8_strength`'s rolling window, whereas S3/S9 build their window over the raw (unfiltered) metrics series and only gate *output emission* by kline timestamp afterward. Documented why (S8's bar-return-sign check needs every emitted point to already have a matching kline bar), and that the two approaches are indistinguishable in the common case (both series on the identical 15m grid).
- Crossing-boundary ("exactly at threshold triggers") pins added for S8 (+3.0), S9 (+2.0 and -2.0), and S10 (+2.0 and -2.0). Each is a hand-solved fixture (population z-score equation solved directly for the window value landing exactly at the threshold, verified against a standalone reimplementation of the same sum/sumsq formula) realized through the real data pipeline (OI compounding for S8, taker-ratio inversion for S9, close-price ratios for S10). Realizing an exact algebraic target through that real pipeline reintroduces a tiny (~1e-13 to ~1e-15) floating-point residual whose *sign* isn't controllable — confirmed empirically to sometimes land the realized z a single ULP on the wrong side of an inclusive `>=`/`<=` boundary. S8/S9's residuals happened to land on the safe (triggering) side; S10's did not on the first attempt, so S10's target was solved for `threshold ± 1e-6` (nudged past the edge in the triggering direction, documented inline) rather than the bare threshold, keeping it robustly "at the edge" while guaranteeing the realized value survives the pipeline's own rounding on the correct side.

### Deferred (per controller instruction — not done)

- F4 (universe diagnostics annual split) — `run_research.py` untouched this round.
- F7 (S10 E2 unexercised until a universe stage-b exists) — no stage-b work done for S10, consistent with the brief's existing stage-b guard that refuses `--signal s10`.

### Re-verification

`.venv\Scripts\python -m pytest tests/ -q` → **601 passed** (590 prior + 11 new test functions added this round: 1 for F1, 6 for F3's cooldown/sustained-threshold tests across S8/S9/S10, 2 for F2, 3 crossing-boundary pins for S8/S9/S10 — S9's covers both directions in one test), run twice back-to-back to confirm no flakiness. All pre-existing 545 tests from the original base remain unmodified and green throughout; no test was deleted, only the one vacuous S8 cooldown test was rewritten in place (it's part of this task's own batch-3 additions, not the pre-existing 545).
