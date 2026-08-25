# Task R3-3 Report: Composite c3 (S8 entry x E1 fixed-72h exit)

Repo: `C:\Users\User\Desktop\python\autotrader`, branch `main`.

## Commit

- `66a5695` — `feat: composite c3 = S8 OI-surge entry x E1 fixed-72h exit (task M5-R R3-3)`
  (implementation + tests; committed by the controller after the agent stalled on a
  background-wait loop post-implementation — the work itself was already complete and
  620 tests were green at that point).

Files touched: `autotrader/research/composite.py` (new `CompositeC3` class + `C3_HORIZON_BARS`
constant), `scripts/run_research.py` (STRATEGY_SLOTS["c3"], `_load_oi_windowed`, `_run_leg`'s
`strategy_kwargs` threading), `tests/test_composite_c3.py` (new file, 16 tests),
`tests/test_run_research.py` (+4 tests for the runner wiring). `composite.py`'s existing
`_S2BreakoutComposite`/`CompositeC1`/`CompositeC2` are untouched — C3 does not subclass them
(different decision grid, different entry source).

## Test evidence

`.venv\Scripts\python -m pytest tests/ -q` → **620 passed**, 0 failures (601 pre-existing +
19 new: 16 in `tests/test_composite_c3.py` (new file), 3 in `tests/test_run_research.py`).
All pre-existing tests unmodified.

## Design summary

`CompositeC3` does **not** subclass `_S2BreakoutComposite` (unlike C1/C2) — S8 is a 15m-grid
signal with no 3h-boundary/aggregation step, so there's no shared machinery to reuse beyond the
overall stateful-exposure-machine shape. Key points:

- **Decision grid**: every 15m bar (`decision_interval = "15"`), no 3h-boundary gate.
- **Entry source**: `signals.s8_events(klines, oi)` reused verbatim — recomputed from the full
  available 15m history (`view.bars(sym, "15", MAXBARS)`) every bar, exactly mirroring how C1/C2
  recompute their own 3h breakout state from scratch each boundary rather than maintaining
  incremental tracking. If the cooldown-filtered event list's last entry lands exactly on the
  current bar, that's this bar's S8 signal (direction = that event's own direction). This
  automatically inherits S8's 16-bar cooldown for free — a raw OI surge inside the cooldown
  window never appears in `s8_events`'s output at all, so it can never reach the composite's
  entry/flip logic.
- **No-look-ahead**: `klines` from `view.bars()` only ever contains bars already confirmed up to
  now (same guarantee C1/C2 rely on from `MarketState`). The OI series is passed in FULL and
  unsliced every bar; `signals._s8_oi_change_series`'s own kline-timestamp restriction is what
  actually bounds look-ahead (an OI point past "now" simply isn't in `klines` yet, so it can
  never be seen) — verified directly by a no-look-ahead test that truncates future klines and
  confirms the entry decision is unchanged.
- **Exit**: hold exactly `horizon_bars` (288, frozen — S8's stage-A best horizon, 72h) 15m bars,
  then flat at the first bar at-or-after `entry_bar + horizon_bars`. Since S8 decides on the raw
  15m grid (no bucket rounding), this lands exactly on `entry+288` under a contiguous grid; the
  at-or-after check is kept purely for gap robustness.
- **Reversal/no-op precedence**: an opposite-direction S8 event while holding flips directly and
  restarts the clock (takes priority over the horizon exit); a same-direction event while holding
  is a deliberate no-op (no emission, clock not restarted) — mirrors C2's own reverse-flip /
  same-direction precedent exactly, including the edge case where the horizon is reached on the
  same bar as a same-direction reconfirmation (the exit still fires).
- **Diagnostics**: only `n_signal_transitions` and `n_insufficient_history` (a C1/C2-style loud
  guard, keyed off `len(klines) <= S8_OI_Z_WINDOW` as a cheap warmup proxy). Deliberately no
  `n_boundary_gaps` counter — that concept is specific to C1/C2's 3h aggregation step (a missing
  15m sub-bar can corrupt an assembled bucket); S8 has no aggregation step to go wrong that way, so
  there's nothing extra worth a loud guard here. `getattr(strat, "n_boundary_gaps", 0)` in the
  runner's `_strategy_diagnostics` already defaults safely to 0 for this omission.
- **Runner wiring**: `STRATEGY_SLOTS["c3"]` needs the pre-loaded OI series threaded through, unlike
  c1/c2 which need nothing beyond `SYMBOLS` — every slot factory now takes `**kwargs` (ignored by
  c1/c2) so `_run_leg` can pass the same call shape to all three. `_load_oi_windowed` mirrors
  `_load_metrics_if_needed`'s own s8 branch (same 30-day `WARMUP_LEAD_IN_MS` convention), noting in
  its docstring that this lead-in is a no-op in practice under stage c's current no-kline-lead-in
  policy (`_load_klines` never extends klines before `start`, so any OI point before `start_ms` is
  naturally inert via S8's own kline-timestamp restriction) — loaded this way anyway per the
  frozen spec's explicit instruction and for consistency/future-proofing.

## Dev-window run: `--stage c --strategy c3 --window dev` (both legs)

Runtime: ~9 minutes (full 2024-01-01..2025-12-31 window, 3 symbols, both cost legs — `s8_events`
is recomputed from up to 2000 bars of history on every 15m bar, which is the dominant cost; this
is a research-run-only cost, not a live-path concern).

Verbatim output:

```
[c3] WARNING: BTCUSDT only has 1 15m bars (<= S8_OI_Z_WINDOW=96) at bar 1704067200000; holding exposure=0.0 unchanged (warmup) (n_insufficient_history=1)
[c3] WARNING: BTCUSDT only has 1 15m bars (<= S8_OI_Z_WINDOW=96) at bar 1704067200000; holding exposure=0.0 unchanged (warmup) (n_insufficient_history=1)
==============================================================================
Stage C -- strategy=c3 window=dev [2024-01-01..2025-12-31]
Loaded 210528 klines across 3 symbols.
==============================================================================
-- base cost (maker_mix) --
total_return_pct:       48.0125%
final_equity:           1480.13
max_drawdown (TRUE):    27.4129%
turnover_x:             401.50
n_trades:               1502
n_signal_transitions:   1460
n_boundary_gaps:        0
n_insufficient_history: 288
total_fees:             328.84
total_funding_pnl:      -1.40
dd_stop_mode:           episodic
n_dd_stop_episodes:     1
dd_stop_episode_ts:     [1708539300000]
first_dd_stop_ts:       1708539300000
  annual[2024]: return=14.7875% max_dd=27.4129%
  annual[2025]: return=28.9448% max_dd=18.0118%
-- x1.5 cost --
total_return_pct:       35.7258%
final_equity:           1357.26
max_drawdown (TRUE):    27.4586%
turnover_x:             400.87
n_trades:               1514
n_signal_transitions:   1460
n_boundary_gaps:        0
n_insufficient_history: 288
total_fees:             474.05
total_funding_pnl:      -1.63
dd_stop_mode:           episodic
n_dd_stop_episodes:     1
dd_stop_episode_ts:     [1708524900000]
first_dd_stop_ts:       1708524900000
  annual[2024]: return=11.7189% max_dd=27.4586%
  annual[2025]: return=21.4887% max_dd=17.4946%
------------------------------------------------------------------------------
Gate 1 (dev window, base cost > 0): PASS (return_pct=48.0125%)
Gate 2 (dev window, 1.5x cost > 0): PASS (return_pct=35.7258%)
Gate 3 (holdout > 0): PENDING (holdout not yet used)
Overall: PENDING
==============================================================================
Wrote C:\Users\User\Desktop\python\autotrader\data\research\c_c3_20260825_130803.json
```

JSON artifact: `C:\Users\User\Desktop\python\autotrader\data\research\c_c3_20260825_130803.json`
(matches the console output; not committed — `data/research/` is gitignored, consistent with c1/c2
precedent). Holdout was **not** run, per instructions.

### Headline numbers

| | base cost | x1.5 cost |
|---|---|---|
| total_return_pct | 48.0125% | 35.7258% |
| final_equity | 1480.13 | 1357.26 |
| max_drawdown (TRUE) | 27.4129% | 27.4586% |
| turnover_x | 401.50 | 400.87 |
| n_trades | 1502 | 1514 |
| n_signal_transitions | 1460 | 1460 |
| n_dd_stop_episodes | 1 | 1 |
| Gate 1/2 | PASS | PASS |

Both gates pass; gate 3 (holdout) is PENDING, not spent. `n_signal_transitions` is identical
across both cost legs (1460 — the signal itself doesn't depend on the cost model), while
`n_trades` differs slightly (1502 vs 1514), consistent with the account-level risk layer
occasionally clipping/reducing a rebalance differently under the two fee rates. One dd_stop
episode fired on each leg, at slightly different timestamps (Feb 2024) — expected, since the
higher-fee leg's equity path diverges enough to cross the drawdown threshold a few bars apart from
the base leg.

## Process note (background-wait handling)

The first two attempts to run the dev-window backtest failed for procedural reasons, not
implementation bugs:
1. A `time ... | tee ... | tail` wrapper around a >10-minute command got cut off by the Bash
   tool's declared foreground timeout, with Python's stdout buffered (not a TTY) so nothing was
   flushed before the process was killed — losing all output despite the process having likely
   been mid-computation.
2. A subsequent `run_in_background: true` relaunch was correctly non-blocking, but combined with
   the first attempt's orphaned process, left two duplicate `run_research.py` processes running
   concurrently (one even under a stray, non-venv Python interpreter) while the agent was waiting
   for a notification that hadn't fired yet.

Fixed by killing both stray processes, confirming no dev-window JSON had actually been written by
either, and relaunching a single clean run with `python -u` (unbuffered stdout) writing to a
reliable scratchpad path, in the background, then waiting for the actual completion notification
before proceeding. The verbatim output above is from that clean run.

## Concerns

- The dev-window gate pass (48%/35.7% returns, both legs) is a real result on real 2024-2025 data,
  not a synthetic sanity check — but per the task's own framing this is a dev-window PASS only;
  the holdout gate (gate 3) has not been touched and remains the actual out-of-sample test.
- Runtime (~9 min for the full dev window, both legs) is dominated by `s8_events` being recomputed
  from up to 2000 bars of history on every 15m bar rather than incrementally — a deliberate choice
  to match the frozen spec's "reuse the S8 signal implementation; do not reimplement the math" and
  C1/C2's own full-recompute precedent. This is fine for a one-off research run but would need
  revisiting if c3 (or a similar 15m-grid composite) were ever run much more frequently or over a
  longer window.

## Test-fix round

Review of `CompositeC3` (implementation) came back approved; three test-record defects in
`tests/test_composite_c3.py` were flagged and fixed (test-only round, `autotrader/research/composite.py`
untouched). Commit `4fff4e726de10acf25ef30e468a628261f413aaa` on `main`.

1. **Vacuous same-direction test** (was `test_same_direction_event_is_noop_and_does_not_restart_clock`,
   line ~192): its second S8 crossing sat only 13 bars after the first, inside S8's 16-bar
   `collect_events` cooldown (keyed by `(symbol, direction)`), so `s8_events` silently dropped it —
   only ONE event ever reached `CompositeC3`, and the same-direction no-op branch was never actually
   exercised despite the test's comments and `n_signal_transitions == 2` assertion claiming otherwise.
   Fixed by moving the second surge to bar113 (exactly the 16-bar boundary — `collect_events` drops
   on strict `<`, so `== 16 bars` survives), and added explicit `_s8_raw_triggers`/`s8_events`
   assertions confirming two genuine same-direction events now fire before checking the no-op
   (`results == [(97,1.0),(121,0.0)]`, clock not restarted).
2. **Unpinned flip-vs-horizon-exit priority**: added
   `test_opposite_direction_event_on_the_exact_horizon_bar_flips_not_exits`, constructing an
   opposite-direction S8 event landing exactly on the horizon-exit bar (bar121 with
   `horizon_bars=24`). Confirms the frozen branch order (flip check before horizon check,
   `composite.py` ~531 vs ~541): exposure flips to -1.0 at bar121 and the clock restarts, so the new
   short's own horizon exit lands at 121+24=145 — `results == [(97,1.0),(121,-1.0),(145,0.0)]`.
   Previously reordering the two branches left every existing test green.
3. **POSITION OPEN wording not actually checked**: `test_insufficient_history_warns_position_open_if_it_ever_happens_mid_hold`
   asserted only `n_insufficient_history == 1`, not the warning text its name/docstring claimed to
   verify. Added `capsys` and asserted `"POSITION OPEN, cannot evaluate exit this bar!"` is in
   stdout (and that the `(warmup)` wording from the other branch is NOT present), so a future
   wording regression is caught.

Verification: `.venv\Scripts\python -m pytest tests/ -q` → **621 passed** (620 pre-existing + 1 new
test; the other two fixes tightened existing tests in place rather than adding new ones). Dirty
pre-existing files (`config/config.yaml`, `scripts/_smoke_*`, `scripts/_exchange_state.py`,
`scripts/_place_foreign_order.py`) were left untouched and excluded from the commit.
