# Task R0-1 Report: 舊資料橋接 (legacy data bridge)

Status: **DONE** (see "Fix round 1" below for a post-review correction)
Commit: `81b7ed6` (initial), `4078ab4` (fix round 1) in
`C:\Users\User\Desktop\python\autotrader` (branch `main`)
Tests: `334 passed` initially, `335 passed` after the fix, via
`.venv\Scripts\python -m pytest tests/ -q`

## Data-layout findings (from inspecting real parquet files, not legacy code comments)

Inspected with pyarrow directly (`pq.read_table`), read-only, against
`C:\Users\User\Desktop\python\claudeTradeTeams\data\`:

### `klines/{SYMBOL}_{interval}.parquet`
- Columns: `open, high, low, close, volume, turnover` (float64) + `ts`
  (`timestamp[ns, tz=UTC]`, carries pandas index metadata but no pandas
  needed to read it).
- `interval` in the filename is the raw Bybit interval string with no
  unit suffix: observed `"5"`, `"15"`, `"60"` (e.g. `BTCUSDT_5.parquet`,
  `BTCUSDT_15.parquet`, `BTCUSDT_60.parquet`; most other symbols only have
  a `"15"` file).
- Rows are ascending, evenly spaced by the interval (verified: BTCUSDT_15
  has exactly one distinct diff, `900_000_000_000ns = 900s = 15min`,
  across 87,818 rows spanning 2024-01-01 to 2026-08-...). No explicit
  "confirmed" flag in the file -- every row is a closed historical bar by
  construction, so the bridge always sets `confirm=True`.

### `funding/{SYMBOL}.parquet`
- Columns: `funding_rate` (float64) + `ts` (`timestamp[ns, tz=UTC]`).
- BTCUSDT: 2,745 rows, ascending, uniform 8h spacing
  (`28_800_000_000_000ns`).

### `binance/metrics/{SYMBOL}.parquet`
- Columns: `oi, oi_value, top_position_ratio, global_account_ratio,
  taker_ratio` (float64) + `ts` (`timestamp[ns, tz=UTC]`).
- **Deviation from the brief's assumption**: the brief describes this as
  "5min" data. The actual BTCUSDT file is spaced ~15 minutes (900s) for
  87,700 of 87,703 diffs -- i.e. it's already on the 15m kline grid, not
  5m. This matches the legacy repo's own (uninherited-as-conclusion, just
  read for the data fact) docstring in
  `tradeteams/features/positioning.py`: `"""...資料源：Binance Vision
  metrics，15m"""`. Two irregular gaps observed (1800s, 37800s), presumably
  recorder downtime -- not filled/interpolated by this bridge.
- `load_metrics` does **not** hardcode 5m: it detects the native spacing
  from each file's own timestamps (mode of consecutive diffs) and derives
  the anti-look-ahead shift from that, so it's correct whether a given
  symbol's file is 15m- or genuinely 5m-spaced.

### Other subdirectories present but out of scope for R0-1 (not touched)
`liquidations/`, `onchain/`, `open_interest/`, `regime/`, `ticks/`, `hf/`.

## Design decisions (not "conclusions" -- plumbing/contract choices)

- **`load_klines(symbol, interval, start, end)`**: `start`/`end` are ms
  epoch, both **inclusive** on bar-open time (`start_ms`). Documented in
  the docstring since the brief didn't pin down inclusivity.
- **Anti-look-ahead shift algorithm** (`_shift_and_resample`, used by
  `load_metrics`): a raw observation stamped `t` is treated as not
  knowable until `t + native_interval_ms` (mirrors kline confirm
  semantics -- a bar covering `[t, t+interval)` confirms once that
  interval elapses). The output's 15m grid point `G` holds the latest
  observation whose availability time is `<= G`. Native interval is
  auto-detected per-file (mode of positive consecutive-timestamp diffs);
  falls back to one 15m step if too few points to infer, which still
  cannot look ahead.
- `load_klines` only reads the columns it needs (`ts, open, high, low,
  close, volume`); `turnover` is ignored since `Kline` has no field for
  it.
- Timestamp columns are converted from `timestamp[ns, tz=UTC]` to int ms
  via `.cast(pa.timestamp("ns")).view(pa.int64())` rather than
  `.to_pylist()`/pandas -- this avoids requiring `tzdata`/`pytz` to be
  installed (verified: `to_pylist()` on a tz-aware timestamp column
  raises `ArrowInvalid: The zoneinfo module or pytz package must be
  installed` in this venv; the cast+view path sidesteps that entirely).

## Files

- `autotrader/research/__init__.py` (new)
- `autotrader/research/legacy_data.py` (new) --
  `load_klines`, `load_funding`, `load_metrics`, plus private helpers
  `_resolve_root`, `_ts_ms_column`, `_detect_native_interval_ms`,
  `_shift_and_resample`.
- `tests/test_legacy_data.py` (new) -- 9 tests: klines sort/convert/filter/
  missing-file, funding sort/convert/missing-file, metrics resample+shift
  (both a direct unit test of `_shift_and_resample` and an
  integration-style test through `load_metrics`), empty-input edge case.
- `pyproject.toml` -- one line added: `"pyarrow>=15.0"` to `dependencies`.
  Installed `pyarrow==25.0.1` into `autotrader/.venv`.

## Verification

- `pytest tests/ -q` → `334 passed` (full suite, including the 9 new
  tests), run from `C:\Users\User\Desktop\python\autotrader` with
  `.venv\Scripts\python -m pytest tests/ -q`. Baseline before this task
  was `325 passed`.
- Sanity-ran the three loaders against the **real** legacy data (read-only,
  via a scratch script, not committed) to confirm they work end-to-end
  beyond synthetic fixtures, e.g. `load_klines("BTCUSDT", "15", ...)`
  returned 87,818 bars starting at `1704067200000` with
  `confirm=True`; `load_metrics("BTCUSDT")` returned 5 series, each
  correctly shifted (first grid point `1704068100000` = raw first ts
  `1704067200000` + one 15m step).
- Confirmed via `git status --porcelain -- data` in the claudeTradeTeams
  repo that the legacy data directory is untouched (clean) after all of
  the above.
- Confirmed the autotrader commit (`81b7ed6`) contains only the 4 intended
  files (`git diff --cached --stat` before commit: `+409/-1` across
  `autotrader/research/__init__.py`, `autotrader/research/legacy_data.py`,
  `tests/test_legacy_data.py`, `pyproject.toml`); the pre-existing
  uncommitted changes (`config/config.yaml`, `scripts/_smoke_*`,
  `scripts/_exchange_state.py`, `scripts/_place_foreign_order.py`) remain
  unstaged in the working tree, untouched by this commit.

## Concerns / things worth a second look

- The 15m-vs-5m cadence deviation above is the only place the brief's
  literal wording didn't match the data. It didn't block implementation
  (the auto-detect approach handles either cadence correctly and is
  covered by a synthetic 5m-native test), but flagging it since the brief
  asked to record contradictions rather than silently guess.
- `load_klines`'s inclusive/inclusive `start`/`end` convention differs
  from the half-open `[start, end)` convention used internally by
  `autotrader.backfill.find_gap`. If a future consumer expects half-open
  semantics here too, that's a one-line change (`t < end` instead of
  `t <= end`) but worth confirming with whoever writes the next task that
  consumes this loader.
  (Reviewed in fix round 1: acknowledged as MINOR, no code change --
  documented so downstream tasks consume it knowingly.)

## Fix round 1 (post-review)

Task review returned one Critical finding and one Minor observation.

**CRITICAL** -- `load_metrics`/`_shift_and_resample`: the anti-look-ahead
shift assumes time-ascending input (`_shift_and_resample` walks a single
forward pointer that never backtracks), but `load_metrics` passed
`ts_ms`/`values` straight from the parquet columns without sorting --
unlike `load_klines` and `load_funding`, which both already defensively
sort. Out-of-order rows would silently produce missing/stale values at
grid points (verified: calling `_shift_and_resample` directly with
`ts_ms=[2*M15, 0, M15]` returns `[]` instead of the correct 2-point
series).

Fix: in `load_metrics`, sort `ts_ms` and each column's `values` together
by `ts_ms` (`sorted(zip(ts_ms, values), key=lambda r: r[0])`, unzipped)
before calling `_shift_and_resample`, mirroring the `sorted(zip(...))`
pattern already used in `load_klines`/`load_funding`.

Added `test_load_metrics_sorts_out_of_order_rows` to
`tests/test_legacy_data.py`: writes a synthetic metrics parquet with rows
in the order `[2*M15, 0, M15]` (values `[12.0, 10.0, 11.0]`, i.e. true
chronology `0->10.0, M15->11.0, 2*M15->12.0`) and asserts the same
correctly-shifted output as the already-ascending case. Confirmed this
test fails without the fix (`_shift_and_resample` on the raw unsorted
input returns `[]`, so `dict(out["oi"])[M15]` would raise `KeyError`).

**Real-data monotonicity check** (read-only, no fix needed either way,
done to close out the reviewer's ask): checked `ts` ordering in
`binance/metrics/{BTCUSDT,ETHUSDT,SOLUSDT}.parquet` directly with
pyarrow --

```
BTCUSDT: rows=87703 strictly/non-decreasing ascending=True exact-duplicate-ts=0
ETHUSDT: rows=87703 strictly/non-decreasing ascending=True exact-duplicate-ts=0
SOLUSDT: rows=87703 strictly/non-decreasing ascending=True exact-duplicate-ts=0
```

All three are already strictly ascending with no duplicate timestamps, so
the new sort is a no-op on real data today -- it's a defensive guard
against a future or unusual file, not a fix for an observed real-data
ordering problem.

**MINOR** -- inclusive/inclusive `load_klines` bounds vs. the repo's
half-open convention: no code change, left as documented (see the
Concerns entry above).

### Test evidence (fix round 1)

- `.venv\Scripts\python -m pytest tests/test_legacy_data.py -v` ->
  `10 passed` (9 previous + 1 new regression test).
- `.venv\Scripts\python -m pytest tests/ -q` (full suite) -> `335 passed`
  (334 previous + 1 new).
- `git status --porcelain -- data` in the claudeTradeTeams repo -> clean,
  confirming the read-only constraint held throughout this fix round too.
- Fix commit `4078ab4` contains exactly the 2 intended files
  (`git status --porcelain` after `git add`: `M autotrader/research/legacy_data.py`,
  `M tests/test_legacy_data.py`); the same pre-existing uncommitted files
  (`config/config.yaml`, `scripts/_smoke_*`, `scripts/_exchange_state.py`,
  `scripts/_place_foreign_order.py`) remain unstaged, untouched.
