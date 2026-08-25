# Task report: kline/funding top-up (2026-08-25)

## Status
Done. All 31 symbols topped up, no tooling changes required.

## Method
Used existing `scripts/download_data.py` (Bybit linear-perp source), which is
already incremental: `ParquetStore.last_kline_time()` finds each symbol's last
bar and `fetch_klines(..., start=last)` resumes from there; `_upsert` dedupes
on the timestamp index. Ran via `.venv/Scripts/python.exe scripts/download_data.py
--symbol <SYM> --interval 15 --skip-oi` for each of the 31 symbols in the
`backfill_2024.py` UNIVERSE list, in 6 small foreground batches (open interest
skipped — out of scope, not requested). Piloted on BTCUSDT first and verified
before running the rest.

## What got topped up
**Klines (`data/klines/*_15.parquet`)**: 30 of 31 symbols now run through
**2026-08-25 05:30 UTC** (today, i.e. "latest available"), up from ~2026-07-03/04.
Row count 92,855 for symbols live since 2024-01-01; ENAUSDT (listed later)
83,977 rows from 2024-04-02.

**TONUSDT is the one exception**: it stops at **2026-06-15 09:00 UTC**, not
today. Investigated and confirmed this is correct, not a bug: Bybit's
`get_instruments_info` shows TONUSDT `status: "Closed"`, `deliveryTime`
1781514000000ms → 2026-06-15, i.e. the contract was delisted/delivered that
day. No more data exists to fetch.

**Funding (`data/funding/*.parquet`)**: topped up for all 31 symbols as a side
effect of `download_data.py` bundling funding with klines (script always
refetches funding from `--start` default 2024-01-01, not incrementally, but
`_upsert` dedupes so the result is correct, just slightly redundant work).
BTC/ETH/SOL funding now run through **2026-08-25 00:00 UTC**, 2902 rows each,
funding_rate values sane (~0.0001 = 1bp, typical).

Metrics (`data/binance` etc.) were left untouched as instructed.

## Verification
- BTCUSDT pilot: schema unchanged (open/high/low/close/volume/turnover),
  index strictly ascending, zero duplicate timestamps, zero gaps >15min
  across the full 92,855-row series, close prices sane (~$62k pre-splice,
  ~$80k current, no outliers).
- Full-universe pass (all 31 symbols): monotonic index, zero duplicates, zero
  >15min gaps for every symbol including at the splice point.
- BTCUSDT/ETHUSDT/SOLUSDT kline summary:
  - BTCUSDT: first 2024-01-01 00:00:00+00:00, last 2026-08-25 05:30:00+00:00, rows 92855
  - ETHUSDT: first 2024-01-01 00:00:00+00:00, last 2026-08-25 05:30:00+00:00, rows 92855
  - SOLUSDT: first 2024-01-01 00:00:00+00:00, last 2026-08-25 05:30:00+00:00, rows 92855
- BTC/ETH/SOL funding: first 2024-01-01 00:00:00+00:00, last 2026-08-25
  00:00:00+00:00, rows 2902 each, no duplicates, monotonic.

## Commit
None. `data/` is gitignored/untracked per repo convention (confirmed via
`git ls-files data` → empty). No tooling code was modified — the existing
incremental-download script worked as-is — so `git status` only shows an
unrelated pre-existing modification to `.sf/skill-dispatch-state.json` that
this task did not touch.

## Concerns
- TONUSDT klines/funding cannot be extended past 2026-06-15 — contract
  delisted on Bybit. Any research using TONUSDT in the holdout window needs
  to account for this early cutoff.
- `download_data.py`'s funding fetch is not incremental (always starts from
  `--start`, default 2024-01-01) — worked fine here (small 8h-interval
  series, dedup handles it) but would be slow/wasteful if used for a
  higher-frequency series. Not fixed since out of scope (no tooling changes
  requested) and not a data-correctness issue.
- Did not touch `data/open_interest/` — not requested, and only partially
  populated (BTC/ETH/SOL) prior to this task; left as-is.
