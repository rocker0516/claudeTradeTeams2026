# Task R0-3 report: event-study engine + exits + signals + runner

Repo: `C:\Users\User\Desktop\python\autotrader`, branch `main`.

Commits:
- `00d299b` feat: event-study engine + S1-S4 entry signals (R0-3 part 1)
- `af9d9f6` feat: exit-family simulators E1-E5 (R0-3 part 2)
- `90547d5` feat: M5-R research runner CLI (R0-3 part 3)

Tests: `.venv\Scripts\python -m pytest tests/ -q` -> **419 passed** (352 pre-existing + 67 new across
`test_event_study.py`, `test_exits.py`, `test_signals.py`, `test_run_research.py`). No existing test
was modified. Also smoke-tested the runner end-to-end against real legacy data for stage a (s1..s4,
including s3's metrics dependency), stage b, and stage c's holdout-refusal path (see "Runner smoke
test" below); output JSON files were deleted afterward (`data/` is gitignored, nothing to clean in git).

Files created, matching the brief's list exactly:
- `autotrader/research/event_study.py`, `autotrader/research/exits.py`, `autotrader/research/signals.py`
- `scripts/run_research.py`
- `tests/test_event_study.py`, `tests/test_exits.py`, `tests/test_signals.py`
- Plus `tests/test_run_research.py` (not in the brief's file list, added anyway -- see "Spec-ambiguity
  resolutions" #7).

Excluded from commits (pre-existing uncommitted, per instructions): `config/config.yaml`,
`scripts/_smoke_bybit.py`, `scripts/_smoke_task8_testnet.py`, `scripts/_exchange_state.py`,
`scripts/_place_foreign_order.py`. `git status` after the three commits confirms only those remain
untracked/modified.

## Design overview

**event_study.py** (pure): `Event(ts_ms, symbol, direction)`; `collect_events(signal_fn, klines)` runs
a per-symbol signal's raw (unfiltered) trigger detector and applies the frozen 16-bar
same-symbol/same-direction cooldown (`ts - prev_ts >= 16*BAR_MS` to keep a trigger, `<` to suppress);
`forward_returns(events, klines_by_symbol, horizons)` returns `{symbol: {horizon_label: stats}}` with
n/mean_bp/median_bp/win_rate/t_stat/annual (mean bp per calendar year, UTC), dropping (not zero-filling)
events whose horizon runs past the end of that symbol's klines; `stage_a_verdict(per_symbol_tables)`
applies the frozen three-condition gate per horizon and returns pass/fail plus per-horizon detail.
`STAGE_A_THRESHOLD_BP = 2 * CostModel().effective_fee * 10_000` is *derived*, not hardcoded (evaluates
to 6.7bp at the frozen maker_mix, verified by `test_stage_a_threshold_derived_from_cost_model`).

**signals.py** (pure): S1-S4, each single-symbol (`klines[0].symbol`), each exposing
`sX_events(klines, ...) -> list[Event]` and `sX_strength(klines, ...) -> list[(ts_ms, float)]` +
`sX_is_neutral(direction, value) -> bool` for E2. Shared `sma_close`/`atr_wilder` (Wilder-smoothed ATR,
seeded from the simple average of the first `period` true ranges) are exported for reuse by `exits.py`.
Every indicator is a trailing window ending at (and including) the current bar, so no signal can see
future bars -- verified per-signal by a prefix-vs-full-series test asserting the same first trigger
appears whether or not later bars are supplied. `get_events`/`get_strength`/`get_is_neutral(name, ...)`
give the runner one dispatch surface across all four signals despite S3's extra `metrics` argument (see
resolution #2 below).

**exits.py** (pure): `ExitResult(ts_ms, symbol, direction, exit_ts_ms, entry_price, exit_price,
bars_held, gross_bp, net_bp, mae_bp)`. `exit_e1_fixed_horizon`, `exit_e2_signal_exhaustion`,
`exit_e3_atr_trailing`, `exit_e4_asymmetric`, `exit_e5_no_stop` (delegates to E1, kept as a separate
name per spec). Every family drops (does not zero-fill) events that can't be resolved within the
supplied klines -- run off the tail before triggering (E1/E4/E5's horizon, E3/E2's open-ended search).
`net_bp = gross_bp - 2*cost_bp` per event, where `cost_bp` is supplied by the caller (the runner derives
it as `CostModel().effective_fee * 10_000`, never hardcoded inside `exits.py`).
`capture_ratio(actual, theoretical)`, `theoretical_net_bp(best_gross_horizon_bp, cost_bp) = best_gross -
2*cost_bp`, `passes_component_gate(cap_ratio, mean_net_bp) = cap_ratio >= 0.70 and mean_net_bp > 0`
implement the frozen component-level standard. `summarize(results)` aggregates n, mean gross/net bp,
MAE mean/p95 (linear-interpolated percentile), and average bars held.

**scripts/run_research.py** (I/O + orchestration only): `--stage a|b|c`. Stage a/b default to the
frozen dev window (2024-01-01..2025-12-31); any date reaching past `2025-12-31` is refused without
`--i-understand-one-shot` (`_validate_no_holdout_leak`). Stage c's `--window holdout` is refused the
same way (`resolve_window`), independent pure function, unit-tested without touching the filesystem.
Every stage prints a human-readable report and writes JSON to
`data/research/{stage}_{signal}[_{exit}]_{timestamp}.json`.

## Spec-ambiguity resolutions (recorded per instructions; none change frozen numeric constants)

1. **S3's function signature needs `metrics`, not just `klines`.** The brief's opening line for
   section 3 says every signal exposes `events(klines) -> list[Event]`, but S3 explicitly needs the
   Binance top-trader ratio series, which isn't derivable from klines. Resolved by giving
   `s3_events`/`s3_strength` an explicit `top_ratio` argument, and adding `get_events`/`get_strength`/
   `get_is_neutral(name, klines, metrics=None)` as a uniform dispatch layer so the runner doesn't need
   to special-case S3's call shape.
2. **S2's E2 neutral band is direction-asymmetric** ("多倉跌破前 80 根低點=衰竭；空倉對稱"), unlike
   S1/S3/S4's symmetric `|value| <= threshold` bands. Resolved by giving `is_neutral(direction, value)`
   a direction parameter across *all four* signals (even though S1/S3/S4 ignore it), and defining S2's
   `strength` as position-within-the-80-bar-range (`(close - lo80) / (hi80 - lo80)`) so `is_neutral`
   just checks `value <= 0.0` for long / `value >= 1.0` for short.
3. **S1/S2/S4 trigger semantics: level vs. crossing.** Only S3's spec explicitly says "穿越制"
   (crossing: prior bar below threshold, current bar at/past it). S1, S2, S4 have no such language, so
   they're implemented as level triggers (any bar satisfying the threshold produces a raw trigger,
   consecutive qualifying bars collapse under the shared cooldown rule). Verified this actually happens
   in practice: `test_s1_cooldown_collapses_sustained_breach_to_boundary_spaced_events` shows 17
   consecutive raw triggers collapsing to events spaced exactly the cooldown boundary apart.
4. **Cooldown boundary is inclusive at exactly 16 bars** ("16 根內不重複計" read as: the next accepted
   trigger must be *at least* 16 bars after the previous one). Implemented as `ts - prev_ts >=
   COOLDOWN_BARS*BAR_MS` to accept, `<` to suppress -- verified by
   `test_collect_events_boundary_16_bars_apart_both_kept` / `..._15_bars_apart_second_suppressed`.
5. **E3's trailing peak includes the current bar's own close** ("自進場後最高 close 回落"): the
   running peak/trough is updated with bar j's close *before* checking whether bar j's close has
   pulled back from it, so a bar making a new peak/trough can never itself trigger the stop (only a
   later pullback can) -- standard chandelier-exit semantics.
6. **E4's fixed stop uses ATR at the entry bar** ("固定止損 2×ATR（自進場價）" -- "fixed", set once),
   contrasted with E3's rolling ATR ("追蹤" -- trailing/rolling). If ATR is undefined at the entry bar
   (possible for S2/S3 entries, which don't require ATR96 themselves), the event is dropped from E4's
   results rather than guessed at.
7. **Stage C's flag-guard/window-split logic "要到位並測試" (must be tested), but the brief's file
   list only names three test files.** Resolved by adding `tests/test_run_research.py`, importing
   `scripts/run_research.py`'s pure guard functions (`resolve_window`, `_validate_no_holdout_leak`) via
   `sys.path` (matching the existing `scripts/*.py` convention of doing the same to reach
   `autotrader/`). This is additive, not a modification of any existing test.
8. **Stage B's `--horizon` default.** The brief marks `--horizon H` optional for stage b but doesn't
   specify a frozen default for E1/E4/E5 when omitted. Resolved by defaulting to 96 bars (24h,
   mid-range of the frozen horizon list) with the choice documented in `run_research.py` as non-frozen
   (a runner convenience, not a research conclusion).
9. **S3's z-score uses population standard deviation** (`ddof=0`) over the 2880-point rolling window;
   the brief doesn't specify sample vs. population. Documented in `s3_strength`'s implementation; not
   expected to matter at n=2880.
10. **MAE and all exit-family price references use bar closes only**, consistent with the brief's
    "所有出場檢查在 bar close 評估...不做盤中細粒度假設" -- no synthetic intrabar high/low path is
    assumed anywhere (including for E3's trailing-stop trigger price or MAE's worst-point calculation).

## Runner smoke test (not part of the pytest suite; manual verification only)

Ran `scripts/run_research.py` against the real legacy data store for a short 2024 Q1 window:
`--stage a --signal s4`, `--stage a --signal s3` (exercises the metrics-dependent path), `--stage b
--signal s4 --exit e3`, and `--stage c --window holdout` (confirmed it refuses with exit code 1 and no
data load). All ran without error, produced sane-looking bp/win-rate/t-stat numbers, and wrote JSON
under `data/research/` (deleted afterward; the directory is gitignored so nothing landed in git).
Stage-A verdicts were FAIL in this short smoke window as expected (single-year window can't satisfy the
2024/2025 same-sign condition, and this is a short window not the real dev-window research run) -- this
was a wiring check, not a pre-registered research result, and none of these outputs are recorded as
conclusions anywhere.

## Concerns / follow-ups for whoever runs stage A/B for real

- Running stage a/b over the full frozen dev window (2024-01-01..2025-12-31) for all four signals
  against three symbols was not done here (out of scope for this infra task, and would itself be a
  pre-registered research result, which the brief reserves for a separate step). The runner is ready
  for that; expect real dev-window mean/n numbers to differ from the Q1-2024 smoke-test numbers above.
- Stage C's actual strategy assembly (entry signal + exit rule -> `Strategy` adapter for
  `run_backtest`/`gate_check`) is explicitly left as a skeleton/TODO per the brief ("這次只需骨架").

---

## Fix report (review round 1)

Coordinator review found 1 Critical + 5 Important findings. All six are fixed below. Minors were
explicitly deferred by the controller and were not touched.

### 1. CRITICAL -- `--window dev` didn't validate `--start`/`--end` (scripts/run_research.py resolve_window)

`resolve_window` returned `start or DEV_START, end or DEV_END` for the dev path with no bound check,
so `--stage c --window dev --start 2026-01-01` loaded holdout data with no flag and no refusal.

Fix: after resolving `(start, end)` for `window == "dev"`, `resolve_window` now runs the same
`start > DEV_END or end > DEV_END` check used by the a/b guard and raises `HoldoutRefused` if either
bound reaches past `DEV_END` -- unconditionally (see finding 2: the flag does not apply here).

### 2. IMPORTANT -- `--i-understand-one-shot` incorrectly unlocked 2026+ in stage a/b

`_validate_no_holdout_leak(start, end, i_understand_one_shot)` returned early when the flag was set,
so stage a/b could load 2026+ data by passing the flag -- but the constraint for stage a/b is
unconditional (there is no "stage a/b holdout path" at all; the flag exists solely to opt into stage
c's `--window holdout`).

Fix: dropped the `i_understand_one_shot` parameter from `_validate_no_holdout_leak` entirely -- it now
takes only `(start, end)` and always refuses past `DEV_END`. Both call sites (`run_stage_a`,
`run_stage_b`) updated to call it without the flag. `resolve_window`'s dev-window branch (fix 1) also
does not consult the flag, for the same reason. Updated `tests/test_run_research.py:56`
(the old `test_validate_no_holdout_leak_with_flag_allows_2026`, which codified the wrong behavior) --
replaced with `test_validate_no_holdout_leak_takes_no_flag_argument` asserting the old 3-arg call now
raises `TypeError`, plus new coverage: `test_resolve_window_dev_with_end_past_dev_window_refused_even_with_flag`
and `test_resolve_window_dev_with_start_past_dev_window_refused_even_with_flag`.

### 3. IMPORTANT -- `stage_a_verdict` silently dropped zero-event symbols from its universe

`forward_returns` omits a symbol key entirely from its result dict when that symbol had zero surviving
events for every horizon (its `by_symbol_events` grouping only ever creates keys for symbols that
appear in the input `events` list). `stage_a_verdict` derived its symbol universe from
`per_symbol_tables.keys()`, so a symbol that produced zero events vanished from the cross-symbol
average and the `>=100 events` check instead of failing them -- two symbols with a strong result could
pass a horizon outright while a third, absent symbol was never checked at all.

Fix: `stage_a_verdict(per_symbol_tables, symbols=None)` now accepts the required symbol universe
explicitly. When `symbols` is given, any symbol missing from `per_symbol_tables` (or missing an entry
for a given horizon) is still iterated over: its `n` is treated as `0` (forces `cond_c` false) and its
absence alone forces `cond_a` false (`cond_a = (not missing) and avg_mean_bp >= threshold` -- a missing
symbol can never be "outvoted" by strong data from the other two). Each horizon's detail dict now also
reports `missing_symbols`. `symbols=None` keeps the old (pre-fix) fallback behavior -- deriving the
universe from `per_symbol_tables`'s own keys -- for backward compatibility with any caller that
doesn't have a fixed universe in mind; `scripts/run_research.py`'s `run_stage_a` now always passes
`symbols=list(SYMBOLS)`. New tests in `tests/test_event_study.py`:
`test_stage_a_verdict_symbol_absent_from_tables_fails_cond_a_and_c`,
`test_stage_a_verdict_symbol_absent_cannot_be_outvoted_by_strong_other_two`, plus two tests pinning the
backward-compatible default and the "explicit symbols matching tables keys is a no-op" case.

### 4. IMPORTANT -- capture-ratio numerator/denominator were pooled over different event sets

Stage b's capture ratio previously computed the theoretical leg as the equal-weighted mean of
per-symbol `forward_returns` means over the horizon with the best cross-symbol average (via
`stage_a_verdict`, over ALL events for that signal) while the actual leg was
`summarize(results)["mean_net_bp"]` -- a pooled mean over only the subset of events the exit family
actually resolved (E1/E4/E5 drop events whose horizon runs off the tail; E2/E3 drop events that never
triggered). These are two different event populations, so the ratio wasn't apples-to-apples.

Fix: added `exits.paired_capture_inputs(results, klines_by_symbol, best_horizon_bars, cost_bp) ->
(actual_net_bps, theoretical_net_bps)`. For each `ExitResult` in the exit family's own resolved-event
list, it looks up that *same* event's forward return at `best_horizon_bars` directly from klines
(`entry_price` is already stored on `ExitResult`, so only the exit-side close needs a lookup), nets it
by the same `2*cost_bp`, and pairs it 1:1 with that event's already-realized `net_bp`. An event whose
`best_horizon_bars` exit runs past the end of that symbol's klines is dropped from *both* lists so the
two means describe exactly the same population. `scripts/run_research.py`'s `run_stage_b` now picks
`best_horizon_bars` via a new local `_best_horizon(tables, symbols)` helper (same "highest cross-symbol
average gross forward return" selection logic as before, just no longer routed through
`stage_a_verdict`), computes `capture_ratio(mean(actual_paired), mean(theoretical_paired))`, and writes
`n_paired_events`, `mean_actual_paired_net_bp`, `mean_theoretical_paired_net_bp`, and a
`capture_ratio_formula` string (module-level `CAPTURE_RATIO_FORMULA` constant) into the stage-b JSON
output, per the "document the formula in the JSON output" instruction. New tests in
`tests/test_exits.py`: `test_paired_capture_inputs_matches_actual_and_theoretical_per_event` (hand-
computed: an event resolved at the exit family's own short horizon but excluded from pairing because
`best_horizon_bars` itself runs past the data), plus empty/defensive cases.

### 5. IMPORTANT -- stage a/b's refusal path raised an uncaught traceback

`run_stage_a`/`run_stage_b` called `_validate_no_holdout_leak(...)` unguarded, so a refused date range
crashed with a raw `HoldoutRefused` traceback instead of the clean `REFUSED: ...` + `exit(1)` stage c
already produced.

Fix: wrapped the guard call in both `run_stage_a` and `run_stage_b` in the same
`try/except HoldoutRefused` + `print(f"REFUSED: {exc}")` + `sys.exit(1)` pattern stage c uses. Verified
manually (see "Fix verification" below) -- both stages now exit cleanly with `REFUSED: ...` and no
traceback.

### 6. IMPORTANT -- `load_metrics` loaded the entire metrics file, including any 2026+ rows

Stage a/b's `_load_metrics_if_needed` called `load_metrics(sym)` with no bounds, so S3's metrics load
read every row in the parquet file regardless of the requested window -- not a statistical leak (S3's
z-score only ever *uses* rows up to the resolved window end), but a literal violation of "2026+ 絕不載
入" if the underlying file ever contains 2026+ rows.

Fix: added optional `start`/`end` (raw-row, ms-epoch, inclusive) parameters to
`autotrader/research/legacy_data.py`'s `load_metrics`, filtering rows to `[start, end]` *before*
resampling -- mirroring `load_klines`'s existing inclusive-bounds filtering style. Both default to
`None` (load everything, byte-identical to the old behavior) for backward compatibility with existing
callers/tests -- confirmed by a new `test_load_metrics_no_bounds_matches_prior_behavior` test.
`scripts/run_research.py`'s `_load_metrics_if_needed(signal, start_ms, end_ms)` now computes
`warmup_start_ms = start_ms - S3_WINDOW * BAR_MS` (2880 bars = 30 days, matching S3's rolling z-score
window) and calls `load_metrics(sym, start=warmup_start_ms, end=end_ms)` -- `end_ms` is always the
resolved window's own end (never relaxed), only the lower bound is pushed back for warm-up, which is
safe since reading further into the *past* isn't a look-ahead leak. New tests in
`tests/test_legacy_data.py`: `test_load_metrics_end_bound_excludes_rows_past_it`,
`test_load_metrics_start_bound_excludes_rows_before_it`,
`test_load_metrics_no_bounds_matches_prior_behavior`.

### Test commands and output

    .venv\Scripts\python -m pytest tests/test_run_research.py tests/test_event_study.py tests/test_exits.py tests/test_legacy_data.py tests/test_signals.py -q

-> `92 passed in 0.37s`

    .venv\Scripts\python -m pytest tests/ -q

-> `434 passed in 0.79s` (up from 419 pre-fix: 6 new/replaced guard tests in test_run_research.py, 4
new stage_a_verdict tests, 3 new paired_capture_inputs tests, 3 new load_metrics bound tests, minus the
1 test that was replaced rather than added = net +15).

### Fix verification (manual smoke tests, not part of the pytest suite)

- `--stage c --window dev --start 2026-01-01 --end 2026-03-31` (no flag): `REFUSED: ... on --window dev
  ...`, exit code 1. Same command **with** `--i-understand-one-shot` appended: still refused,
  identical message -- confirms fix 1 and fix 2 (the flag does not unlock the dev path).
- `--stage a --signal s1 --start 2024-01-01 --end 2026-03-31` (no flag): `REFUSED: ... in stage a/b ...`,
  exit code 1, no traceback. Same command **with** `--i-understand-one-shot` appended: still refused,
  identical message -- confirms fix 2 and fix 5.
- `--stage a --signal s3 --start 2024-01-01 --end 2024-06-30` (metrics windowing, fix 6): ran to
  completion, produced the same per-symbol/per-horizon numbers as the pre-fix smoke test recorded
  above (e.g. SOLUSDT 8h n=68 mean=-64.25bp), confirming the warm-up-extended `load_metrics` call still
  supplies S3 with a full rolling window and doesn't change results.
- `--stage b --signal s4 --exit e3 --start 2024-01-01 --end 2024-03-31` (paired capture ratio, fix 4):
  ran to completion; printed `n=4716` events resolved by E3 vs. `n_paired=4713` for the capture ratio
  (3 events excluded because their 24h best-horizon exit ran past the data), with distinct
  `mean actual net bp (paired)`/`mean theoretical net bp (paired)` lines and a `capture_ratio_formula`
  field in the written JSON.

Output JSON files from the smoke tests were deleted afterward (`data/` is gitignored, so nothing
landed in git either way).

---

## Fix report (final review wave)

Whole-branch review came back with 2 Blocking + 1 Recommended item, all in the runner/exits layer.
All three are fixed below.

### 1. BLOCKING -- stage B's default time-exit horizon contradicted the frozen spec

`DEFAULT_HORIZON_BARS = 96` (24h) was used whenever `--horizon` was omitted, but the frozen spec
defines E1/E4/E5's time exit as "階段A最佳horizon" (the stage-A best horizon), not a fixed 24h -- there
is no separately-frozen fallback number at all.

Fix: `run_stage_b` now computes `tables = forward_returns(...)` and `best_label, best_bars, _ =
_best_horizon(tables, SYMBOLS)` *before* dispatching to the exit family (previously this only happened
afterward, purely for the capture-ratio benchmark). When `--horizon` is omitted, `horizon_bars` defaults
to `best_bars` (`horizon_source = "stage_a_best"`); if `best_bars` is `None` (no stage-A events at all
for this signal in the dev window), the run refuses with a clear message and exits 1 instead of silently
falling back to an arbitrary number. When `--horizon` **is** given and differs from `best_bars`, a
`WARNING: --horizon ... differs from the stage-A best horizon ...` line is printed
(`horizon_source = "cli_override"`). Both the printed report and the written JSON now record
`horizon_source`. The capture ratio's theoretical leg continues to be pegged to `best_bars` regardless
of `--horizon`, since it's the fixed benchmark being measured against, not the thing under test.
`DEFAULT_HORIZON_BARS` was removed entirely (dead now that there's no fixed fallback). New tests in
`tests/test_run_research.py` cover `_best_horizon` directly (pure, no I/O): highest-cross-symbol-average
selection, `(None, None)` when there's no data at all, and a symbol missing a horizon entry being
excluded from that horizon's average rather than raising. Manually verified end-to-end (see below):
omitting `--horizon` picks `24h=96 bars` with `source=stage_a_best`; passing `--horizon 4` prints the
divergence warning and reports `source=cli_override`.

### 2. BLOCKING -- `capture_ratio` could sign-flip on a negative theoretical

`capture_ratio` only guarded the exact `theoretical_net_bp == 0` case. A *negative* theoretical (a
losing benchmark) divided into a negative actual sign-flips to a positive ratio -- e.g. `-7/-10 = 0.7`
-- which could spuriously clear the `>= 0.70` component gate even though both the actual and the
theoretical benchmark lost money.

Fix: changed the guard from `== 0` to `<= 0` -- any non-positive theoretical now returns `0.0` (an
explicit fail), documented in the function's docstring with the exact `-7/-10` scenario as the
motivating example. New tests in `tests/test_exits.py`:
`test_capture_ratio_negative_theoretical_does_not_sign_flip` (`capture_ratio(-7.0, -10.0) == 0.0` and
`capture_ratio(5.0, -10.0) == 0.0`).

### 3. RECOMMENDED (done) -- `HOLDOUT_END` pinned to the plan's actual holdout window

`HOLDOUT_END` was `"2026-12-31"` (calendar year-end), but the plan's holdout window is 2026-01~2026-08;
a stage C holdout run with no explicit `--end` would default to reading all the way through December,
bleeding into the testnet-era "永遠乾淨" (forever-clean) period.

Fix: `HOLDOUT_END = "2026-08-31"`, with a comment explaining why. This only changes the *default* --
an explicit `--end` past `2026-08-31` combined with `--window holdout --i-understand-one-shot` is still
accepted verbatim (the reviewer's ask was specifically about the default bleeding, not adding a new hard
cap on explicit overrides). `tests/test_run_research.py`'s existing `resolve_window` holdout tests
reference `HOLDOUT_END` via the imported constant, so they automatically picked up the new value; added
`test_holdout_end_pinned_to_plan_window_not_year_end` as an explicit regression guard against the
constant drifting back to year-end. Manually verified: `--stage c --window holdout
--i-understand-one-shot` (no explicit dates) now resolves to `[2026-01-01..2026-08-31]`.

### Test commands and output

    .venv\Scripts\python -m pytest tests/test_run_research.py tests/test_exits.py -q

-> `40 passed in 0.22s`

    .venv\Scripts\python -m pytest tests/ -q

-> `439 passed in 0.80s` (up from 434: 1 negative-theoretical capture_ratio test + 1 HOLDOUT_END pin
test + 3 `_best_horizon` tests = +5).

### Fix verification (manual smoke tests, not part of the pytest suite)

- `--stage b --signal s4 --exit e1` (no `--horizon`): `Stage B -- signal=s4 exit=e1 horizon_bars=96
  (source=stage_a_best)` -- confirms fix 1's default now derives from the in-run stage-A best horizon
  (`24h`/96 bars for s4 over the dev window) rather than a hardcoded 24h.
- `--stage b --signal s4 --exit e1 --horizon 4`: printed `WARNING: --horizon 4 differs from the stage-A
  best horizon (24h=96 bars) ... diverges from the pre-registered default.` followed by `horizon_bars=4
  (source=cli_override)` -- confirms the override + warning path.
- `--stage c --window holdout --i-understand-one-shot` (no explicit dates): `window=holdout
  [2026-01-01..2026-08-31]` -- confirms fix 3's pinned default.

Output JSON files from these smoke tests were deleted afterward (`data/` is gitignored, so nothing
landed in git either way).
