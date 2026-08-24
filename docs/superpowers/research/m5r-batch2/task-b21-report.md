# Task B2-1: 第二批訊號（S5–S7）＋已批准申報欄＋批次2前置修正 — Completion Report

## Status: COMPLETE

Working repo: `C:\Users\User\Desktop\python\autotrader` (branch `main`, base `961ba08`).
This task picked up an **abandoned, uncommitted WIP** already sitting in that working
tree (523 tests green at handoff), had it audited by a reviewer against the frozen
spec (`task-b21-brief.md`), and applied the reviewer's controller-adjudicated fix
list before committing. See `review-b21-wip.diff` (in the autotrader repo's own
`.superpowers/sdd/2026-08-23-m5r-research-protocol/`) for the exact WIP diff that
was reviewed.

## What the WIP contained

The abandoned WIP had already implemented the bulk of the task:

- **S5–S7 signals** in `autotrader/research/signals.py`, registered into
  `scripts/run_research.py --signal s5|s6|s7`:
  - S5 (funding-extreme contrarian): crossing trigger on funding rate vs
    ±0.0005, E2 neutral band ±0.0001, funding attributed to the first 15m
    kline bar at/after its own timestamp (no look-ahead).
  - S6 (dual-timeframe mean-reversion confluence): z_fast (S1's own 15m
    z-score, reused) joint with z_slow (same formula on 3h-aggregated
    bars, forward-filled), ±2 threshold, E2 band ±0.5 on z_fast only.
  - S7 (volume-anomaly continuation): population z-score of volume,
    window 96, crossing above +3 with nonzero bar return, E2 band ≤+1.
  - A shared `_build_3h_ohlc_bars` refactor (full OHLC, not just close) so
    S6's z_slow could reuse `sma_close`/`atr_wilder` directly — verified
    output-identical to the old `_build_3h_bars` for S2, left as-is.
- **Approved reporting-only diagnostic fields** (task brief section B):
  stage-A `diagnostics_report` (top-5 gross share, long/short leg bp,
  annual-by-leg) and stage-B `diagnostics_summary` (`net_bp_per_bar`,
  `top5_net_share`, long/short leg bp).
- **Batch-2 precondition fixes** (task brief section C): 30-day warm-up
  lead-in for stage a/b (`_load_klines_with_leadin`,
  `_warmup_leadin_days_actual`), `best_horizon_selection` provenance tag,
  and the win_rate zero-return-exclusion semantic change.
- Test coverage for all of the above (523 tests, all green).

## Fixes applied (controller-adjudicated review list)

1. **CRITICAL — `n_dropped_undefined_atr` for E3/E4.** Added
   `exits.count_dropped_undefined_atr(events, klines_by_symbol, atr_period=96)`:
   counts events whose entry-bar ATR(96, Wilder) is undefined. E4
   (`exit_e4_asymmetric`) already excluded these explicitly; E3
   (`exit_e3_atr_trailing`) has no equivalent check and would otherwise
   silently drop such events into "never triggered" with no distinguishing
   signal — the same helper now counts both families identically. Wired
   into `run_stage_b`: computed only for `exit_name in ("e3", "e4")` (else
   `None`), printed in stdout and written to the JSON artifact as
   `n_dropped_undefined_atr`.

2. **IMPORTANT — S6 first-bar level-triggering bug.** `_s6_raw_triggers`
   initialized `prev_short = prev_long = False`, which made "no prior bar
   exists yet" indistinguishable from "the prior bar's condition was
   False" — if the very first bar of the joint series already satisfied
   the confluence condition, it fired immediately, violating the
   crossing-trigger contract shared with S5/S7 (first bar can never fire).
   Fixed to a `None`-sentinel guard (`prev_short = prev_long = None`,
   firing only when `prev_short is not None and cond_short and not
   prev_short`), matching S5/S7's own convention. Regression test:
   `test_s6_first_joint_bar_never_fires_even_if_condition_already_true`
   (uses `_s6_shock_klines(95, "up")` so the shock bucket IS the very
   first bar at which z_slow becomes defined).

3. **IMPORTANT — `best_horizon_selection` string.** `run_research.py` wrote
   `"in_sample_dev_window"`; the ratified frozen string is
   `"in_sample_argmax"`. Fixed at both the JSON payload assignment and the
   stdout print line; the pre-existing test asserting the old string was
   updated to the correct one.

4. **IMPORTANT — stage-A diagnostics reworked to per-symbol.**
   `event_study.diagnostics_report` previously pooled events across all
   three symbols into a single per-horizon dict, hiding per-symbol
   concentration/leg-skew and lacking per-leg event counts. Reworked to
   return `{symbol: {...}}`: for each symbol, picks THAT SYMBOL'S OWN best
   horizon (highest mean forward-return bp among horizons with resolved
   events for that symbol — same concept as `run_research.py`'s own
   `_best_horizon`, just scoped per-symbol), then reports at that horizon
   only: `top5_gross_share`, `long_avg_bp`/`long_n`,
   `short_avg_bp`/`short_n`, `annual_long_avg_bp`/`annual_short_avg_bp`. A
   symbol with zero resolved events at every horizon still gets an entry
   (`best_horizon_label: None`, zeroed fields) rather than being omitted.
   No pooled cross-symbol roll-up was kept (optional per the fix list; the
   per-symbol view was judged sufficient and simpler). `run_research.py`'s
   stage-A stdout report was rewritten to iterate per symbol accordingly.
   All of `diagnostics_report`'s tests were rewritten for the new shape,
   including a new test proving each symbol's best horizon is chosen
   independently (`test_diagnostics_report_picks_each_symbols_own_best_horizon`).

5. **CONTROLLER RULING (no code change required) — stage-B fields
   authorized.** `exits.diagnostics_summary`'s `top5_net_share` /
   `long_avg_net_bp` / `short_avg_net_bp` are ratified-spec-covered (the
   ratified doc's "階段 A/B 輸出新增：top-5…多/空分腿…" line covers stage B
   too) and were kept as-is. Per-leg event counts (`long_n`/`short_n`)
   were added to stage B for consistency with the stage-A rework above.

6. **Rename `n_zero_return_events` → `n_zero_return`** in
   `event_study.forward_returns`'s output dict (matches the brief's own
   field name), across all producing/consuming/test code, and updated the
   docstring's key list to mention it.

7. **Lead-in coverage warning.** Added a printed `WARNING: only {X} of 30
   days of warm-up lead-in data were available...` line to both stage-A
   and stage-B stdout reports whenever `warmup_leadin_days_actual <
   WARMUP_LEAD_IN_DAYS`; the numeric field itself was already present and
   unchanged.

8. **Dedup: `_load_metrics_if_needed`'s S5 branch.** Was reimplementing
   `[(t, r) for t, r in load_funding(sym) if warmup_start_ms <= t <=
   end_ms]` inline; now calls the existing `_load_funding_windowed(
   warmup_start_ms, end_ms)` helper (already used by stage c) and
   reshapes its output into the `{"funding": [...]}` shape
   `signals.get_events`/`get_strength` expect.

9. **New tests added** (beyond the fixes' own regression tests above):
   - S5: exact-threshold-edge pins for ±0.0005 and the 0.0001 neutral-band
     edge (`test_s5_exact_threshold_edges_pin`,
     `test_s5_neutral_band_exact_edge_pin`).
   - S6: exact-edge pins for ±2.0/0.5 and the 96/96 window constants
     (`test_s6_exact_threshold_and_band_edges_pin`,
     `test_s6_slow_windows_are_96_and_96_pin`); a z_slow mid-bucket
     staleness test proving forward-fill holds the last CLOSED 3h
     bucket's value until the bucket's own close bar
     (`test_s6_z_slow_holds_last_closed_3h_value_mid_bucket`); a
     cooldown-independent sustained-confluence test proving the joint
     condition staying true for ~28 bars (empirically confirmed against
     the real implementation, well beyond the 16-bar cooldown) fires
     exactly once — this would fail under level-triggering
     (`test_s6_sustained_confluence_beyond_cooldown_window_fires_once`).
   - S7: an equivalent cooldown-independent sustained-spike test using
     escalating volume to keep vol_z ≥ 3 for ~25 consecutive bars
     (`test_s7_sustained_spike_beyond_cooldown_window_fires_once`).
   - Lead-in end-boundary regression guards: lead-in only ever pushes the
     START bound backward, never the end bound forward
     (`test_load_klines_with_leadin_extends_only_start_not_end`), and
     stage a's holdout refusal still fires before any lead-in load is
     attempted (`test_run_stage_a_leadin_never_loads_past_dev_end`).
   - `n_dropped_undefined_atr` unit tests
     (`test_exits.py::test_count_dropped_undefined_atr_*`) and integration
     tests against `run_stage_b` for both e3 and e4, using an S5 fixture
     (S5 doesn't depend on ATR96 to trigger, unlike S1/S4/S6, so it can
     genuinely fire on a bar where ATR96 isn't warmed up yet).
   - Lead-in warning stdout assertions for both stage a and stage b.
   - A dedup regression test for `_load_metrics_if_needed`'s S5 path
     verifying it delegates to `_load_funding_windowed`.

## Controller adjudications (recorded verbatim per instruction)

**(a) win_rate semantic change** — zeros excluded from the denominator,
`n_zero_return` reported: implemented per ratified precondition.

**(b) S5 event-timing reading** — the event lands on the 15m bar whose
interval contains the funding timestamp and is evaluated at that bar's
close (rate known since bar start — no look-ahead; controller-ruled
interpretation of "資金費時戳後的首根 15m bar").

## Constraints honored

- S1–S4 behavior unchanged (`_build_3h_ohlc_bars` refactor accepted as
  output-identical; left in place).
- Holdout guards untouched — `_validate_no_holdout_leak` and stage c's
  one-shot flag logic were not modified, and a new regression test
  confirms the lead-in change never loads past `DEV_END`.
- Full suite green: **544 passed** (up from 523 at WIP handoff; net +21
  from the review-fix regression tests above, after also removing/
  rewriting the pooled-diagnostics tests that no longer apply to the
  reworked per-symbol shape).
- Commit excludes pre-existing dirty/untracked files: `config/config.yaml`,
  `scripts/_smoke_bybit.py`, `scripts/_smoke_task8_testnet.py`,
  `scripts/_exchange_state.py`, `scripts/_place_foreign_order.py`.

## Files changed (autotrader repo)

```
autotrader/research/event_study.py   (diagnostics_report rework, n_zero_return rename)
autotrader/research/exits.py         (count_dropped_undefined_atr, diagnostics_summary leg counts)
autotrader/research/signals.py       (S6 first-bar crossing-trigger fix)
scripts/run_research.py              (best_horizon_selection string, n_dropped_undefined_atr wiring,
                                       lead-in warning, per-symbol diagnostics print, S5 dedup)
tests/test_event_study.py            (n_zero_return rename; diagnostics_report tests rewritten per-symbol)
tests/test_exits.py                  (leg-count assertions; count_dropped_undefined_atr tests)
tests/test_run_research.py           (best_horizon_selection fix; diagnostics per-symbol; new
                                       n_dropped_undefined_atr / lead-in-warning / lead-in-boundary /
                                       S5-dedup tests)
tests/test_signals.py                (S6 first-bar regression + edge-pin + staleness + sustained-
                                       confluence tests; S7 sustained-spike test; S5 edge-pin tests)
```

## Concerns / follow-ups

None blocking. Running the numbers themselves (stage A/B against real
legacy data) is explicitly out of scope for this task per the brief
("跑數字不在本任務範圍（controller 執行階段 A）") and was not attempted.

---

**Date:** 2026-08-25
**Engineer:** Claude (subagent, adopting + fixing abandoned B2-1 WIP)
