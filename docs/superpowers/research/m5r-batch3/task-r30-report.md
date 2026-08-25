# Task R3-0: free-data top-up — report

Plan: `.superpowers/sdd/2026-08-25-m5r-batch3/progress.md` (M5-R batch-3, ratified 2026-08-25)
Repos: `claudeTradeTeams` (data warehouse + download tooling, this repo) and `autotrader` (research code, read-only view of the warehouse via `autotrader/research/legacy_data.py`).

## Summary

- **Metrics top-up**: all 31 unique symbols with a 15m klines file (`data/klines/*_15.parquet`) now have Binance Vision futures `metrics` coverage from 2024-01-01 (or listing date) through 2026-08-23 (latest published day as of 2026-08-25). The store was already populated through 2026-07-03 before this task — this was a **refresh/top-up of ~52 days**, not a cold-start download, and it completed in well under a minute per symbol.
- **Coverage inventory**: written to `data/binance/metrics_coverage_report.csv` (gitignored, same convention as the rest of `data/`) and reproduced in full below.
- **bookDepth sample**: 3 months (2024-01 to 2024-03) of BTCUSDT daily zips downloaded to `data/binance/bookdepth_sample/` (91 files, ~42MB). Format inspected; not integrated into any loader (out of scope per spec).
- **Loader verification (autotrader)**: `load_metrics` already surfaces `oi` and `taker_ratio` automatically — no code change needed there. Added a pinning test (`tests/test_legacy_data.py::test_load_metrics_surfaces_taker_and_oi_columns_from_refreshed_schema`) against the real refreshed schema. Full suite: **545 passed** (544 prior + 1 new).
- **Important finding**: Binance Vision's UM futures `metrics` endpoint has **no raw taker buy/sell volume columns** — only `sum_taker_long_short_vol_ratio` (a ratio), which `binance_vision.py` already captures as `taker_ratio`. There is nothing further to "surface" for taker volume; the ratio is the full signal this source provides. See "Concerns / findings" below.

## 1. Pipeline validation (pilot)

Studied `scripts/download_binance_metrics.py` → `tradeteams/data/binance_vision.py::BinanceVisionStore.update_metrics`. Confirmed it is incremental/resumable by design: `update_metrics` reads the existing parquet's last timestamp and starts from `max(requested_start, existing_last_date)`, then merges+dedupes on save. A `--start` earlier than existing data is therefore always safe to pass (idempotent).

Extended `scripts/download_binance_metrics.py` with a `--all-klines-symbols` flag that derives the symbol list from `data/klines/*.parquet` filenames (stripping the `_5`/`_15`/`_60` interval suffix and de-duplicating), so the tool can top up every symbol the warehouse actually has klines for without hand-listing them.

**Pilot** (2 symbols, BTCUSDT + ENAUSDT, chosen to cover a symbol with full 2024-01-01 history and one with a partial/later listing date):
```
python scripts/download_binance_metrics.py --symbols BTCUSDT,ENAUSDT --start 2024-01-01
[metrics] BTCUSDT: 92693 rows (2024-01-01 00:00:00+00:00 ~ 2026-08-23 23:45:00+00:00)
[metrics] ENAUSDT: 83852 rows (2024-04-02 12:30:00+00:00 ~ 2026-08-23 23:45:00+00:00)
```
Re-running the same command against BTCUSDT completed in 0.79s, updating nothing (already at the latest available date) — confirms resumability/idempotency end-to-end.

## 2. Full top-up (all 31 symbols)

Ran:
```
python scripts/download_binance_metrics.py --all-klines-symbols --start 2024-01-01
```
in the background per instructions. It completed cleanly (exit code 0); interim polling during the run showed each symbol advancing from `2026-07-03` to `2026-08-23` as it was processed. No interruption occurred, so the resumability path was validated only by the earlier re-run pilot and by the fact that partially-touched symbols during the earlier failed background-launch attempt (see "Concerns") continued forward correctly rather than re-downloading from scratch.

## 3. Coverage inventory

All 31 symbols, all columns present, `has_oi=True`, `has_taker=True`. Full table also at `data/binance/metrics_coverage_report.csv`.

| symbol | rows | first_ts | last_ts | gap_count_gt_1h | max_gap |
|---|---|---|---|---|---|
| AAVEUSDT | 92689 | 2024-01-01 | 2026-08-23 23:45 | 1 | 10:30:00 |
| ADAUSDT | 92689 | 2024-01-01 | 2026-08-23 23:45 | 1 | 10:30:00 |
| APTUSDT | 92689 | 2024-01-01 | 2026-08-23 23:45 | 1 | 10:30:00 |
| ARBUSDT | 92691 | 2024-01-01 | 2026-08-23 23:45 | 1 | 10:30:00 |
| ATOMUSDT | 92693 | 2024-01-01 | 2026-08-23 23:45 | 1 | 10:30:00 |
| AVAXUSDT | 92693 | 2024-01-01 | 2026-08-23 23:45 | 1 | 10:30:00 |
| BCHUSDT | 92693 | 2024-01-01 | 2026-08-23 23:45 | 1 | 10:30:00 |
| BNBUSDT | 92693 | 2024-01-01 | 2026-08-23 23:45 | 1 | 10:30:00 |
| BTCUSDT | 92693 | 2024-01-01 | 2026-08-23 23:45 | 1 | 10:30:00 |
| DOGEUSDT | 92693 | 2024-01-01 | 2026-08-23 23:45 | 1 | 10:30:00 |
| DOTUSDT | 92693 | 2024-01-01 | 2026-08-23 23:45 | 1 | 10:30:00 |
| ENAUSDT | 83852 | 2024-04-02 12:30 | 2026-08-23 23:45 | 0 | — |
| ETCUSDT | 92693 | 2024-01-01 | 2026-08-23 23:45 | 1 | 10:30:00 |
| ETHUSDT | 92693 | 2024-01-01 | 2026-08-23 23:45 | 1 | 10:30:00 |
| FILUSDT | 92693 | 2024-01-01 | 2026-08-23 23:45 | 1 | 10:30:00 |
| HBARUSDT | 92693 | 2024-01-01 | 2026-08-23 23:45 | 1 | 10:30:00 |
| ICPUSDT | 92693 | 2024-01-01 | 2026-08-23 23:45 | 1 | 10:30:00 |
| INJUSDT | 92693 | 2024-01-01 | 2026-08-23 23:45 | 1 | 10:30:00 |
| LINKUSDT | 92693 | 2024-01-01 | 2026-08-23 23:45 | 1 | 10:30:00 |
| LTCUSDT | 92693 | 2024-01-01 | 2026-08-23 23:45 | 1 | 10:30:00 |
| NEARUSDT | 92693 | 2024-01-01 | 2026-08-23 23:45 | 1 | 10:30:00 |
| OPUSDT | 92693 | 2024-01-01 | 2026-08-23 23:45 | 1 | 10:30:00 |
| SEIUSDT | 92693 | 2024-01-01 | 2026-08-23 23:45 | 1 | 10:30:00 |
| SOLUSDT | 92693 | 2024-01-01 | 2026-08-23 23:45 | 1 | 10:30:00 |
| SUIUSDT | 92693 | 2024-01-01 | 2026-08-23 23:45 | 1 | 10:30:00 |
| TIAUSDT | 92693 | 2024-01-01 | 2026-08-23 23:45 | 1 | 10:30:00 |
| TONUSDT | 81079 | 2024-03-01 12:30 | 2026-08-23 01:30 | 61 | 1 day 02:45:00 |
| TRXUSDT | 92693 | 2024-01-01 | 2026-08-23 23:45 | 1 | 10:30:00 |
| UNIUSDT | 92693 | 2024-01-01 | 2026-08-23 23:45 | 1 | 10:30:00 |
| WLDUSDT | 92693 | 2024-01-01 | 2026-08-23 23:45 | 1 | 10:30:00 |
| XRPUSDT | 92693 | 2024-01-01 | 2026-08-23 23:45 | 1 | 10:30:00 |

Notes:
- Every symbol except ENAUSDT and TONUSDT carries exactly one >1h gap, all on **2024-02-17** — a single Binance-Vision-side missing daily metrics file, common across the whole universe that day (not a per-symbol download defect; confirmed by checking BTCUSDT's gap timestamp directly).
- **TONUSDT is the one symbol worth a closer look**: 61 gaps >1h (vs. 0–1 for everyone else) and its last timestamp trails the rest by ~22.75h (2026-08-23 01:30 vs 23:45). This looks like TON's metrics file is intermittently missing/late on Binance Vision's side rather than a bug in the downloader (the same incremental logic ran cleanly for it, it just has less to find). Flagging for whoever consumes TON metrics in S8/S9/S10 signal work.
- `ENAUSDT` and `TONUSDT` start later than 2024-01-01 because their perpetual futures listed later (2024-04-02 and 2024-03-01 respectively) — expected, not a gap.
- Columns present in every file: `oi, oi_value, top_position_ratio, global_account_ratio, taker_ratio` — unchanged from before this task; the top-up only extended the time range, no schema change was made.

## 4. bookDepth sample (BTCUSDT, 2024-01 to 2024-03)

Downloaded via a one-off script (`scripts/_download_bookdepth_sample.py`) from `data/futures/um/daily/bookDepth/BTCUSDT/` — 91 daily zip files, all present (0 missing/404), total ~42MB in `data/binance/bookdepth_sample/`.

Format, inspected from `BTCUSDT-bookDepth-2024-01-15.zip`:
- Each daily zip contains one CSV, columns: `timestamp, percentage, depth, notional`.
- `timestamp`: naive UTC datetime string, one snapshot every **30 seconds** (2880 unique timestamps/day = 86400s / 30s).
- `percentage`: integer band relative to mid-price, values `{-5,-4,-3,-2,-1,1,2,3,4,5}` (i.e. 10 rows per snapshot) — negative = bid side, positive = ask side, in 1% steps from mid out to 5%.
- `depth`: cumulative base-asset quantity resting within that percentage band.
- `notional`: cumulative quote-asset (USDT) value of that same depth.
- 28,800 rows/day (2880 snapshots × 10 bands), ~475-481KB/day compressed.

**Verdict: usable for future batches.** The format is a clean, small, well-structured order-book-imbalance snapshot (30s cadence is plenty for 15m-grid feature engineering) — extrapolating, a full year of one symbol is roughly ~170MB compressed, cheap to store for the whole 31-symbol universe if a future batch wants book-imbalance features. No format surprises; would need a small parser (unzip + resample-to-15m + pivot bands into imbalance ratios) to integrate, but nothing in the raw data itself is a blocker. Per scope, **not wired into any loader/store** in this task.

## 5. Loader verification (autotrader)

`autotrader/research/legacy_data.py::load_metrics` iterates a hardcoded whitelist `_METRIC_COLUMNS = ["oi", "oi_value", "top_position_ratio", "global_account_ratio", "taker_ratio"]` and includes each column only if present in the parquet — this exactly matches what `binance_vision.py::aggregate_metrics` writes, so **`oi` and `taker_ratio` already flow through automatically** with no code change required. (The R0-1 module docstring's "returns all columns present" phrasing is functionally accurate here since the whitelist and the on-disk schema are identical; there's no drift to fix.)

Per the "if columns flow automatically, just add a pinning test" instruction, added:
`tests/test_legacy_data.py::test_load_metrics_surfaces_taker_and_oi_columns_from_refreshed_schema` — writes a synthetic parquet with the exact 5-column schema found in the real (refreshed) warehouse and asserts `load_metrics` returns all 5 keys, with `oi` and `taker_ratio` values correctly anti-look-ahead-shifted. This follows the existing test file's convention (synthetic `tmp_path` fixtures via `pyarrow`, no dependency on the real data root — the suite has no precedent for touching real files).

Full suite: `.venv\Scripts\python -m pytest tests/ -q` → **545 passed** (0 failed), up from the pre-existing 544.

## Concerns / findings

1. **No raw taker buy/sell volume in this data source.** The spec asked to verify columns "especially OI... and taker buy/sell volume columns." Binance Vision's UM futures daily `metrics` file has exactly 8 raw columns (`create_time, symbol, sum_open_interest, sum_open_interest_value, count_toptrader_long_short_ratio, sum_toptrader_long_short_ratio, count_long_short_ratio, sum_taker_long_short_vol_ratio`) — confirmed by fetching a raw day directly. There is **no raw buy-volume / sell-volume pair**, only the pre-computed ratio, which is already captured as `taker_ratio`. If a future batch wants actual taker buy/sell *volumes* (not a ratio), this free source cannot provide them — would need a different source (e.g. aggTrades classified by `is_buyer_maker`, which is a much larger download).
2. **`count_toptrader_long_short_ratio`** (the count-based, as opposed to sum/position-based, top-trader ratio) is present in the raw daily file but is not captured by `aggregate_metrics` (only `sum_toptrader_long_short_ratio` → `top_position_ratio` is kept). This was an existing R0-1 design choice, unchanged by this task — noted here in case a future signal wants it; extending `aggregate_metrics` would require a backward-compatible parquet schema migration (out of scope for a top-up task).
3. **TONUSDT data quality** — see coverage table note above; 61 gaps and a shorter tail than the rest of the universe. Likely a Binance Vision publishing gap for that symbol, not a downloader bug, but flag for anyone building TON-specific signals.
4. **Background-launch pitfall (process, not data)**: the first attempt to launch the full top-up used `nohup ... &` *inside* an already-backgrounded shell tool call on this Windows/Git-Bash environment — the wrapper reported "exited with code 0" almost immediately and only 2 of 31 symbols had actually advanced. Relaunching the same command directly (no `nohup`/`&`, just passed straight to the backgrounding tool) completed correctly for all 31 symbols. No data corruption resulted (the incremental/resumable design meant the partial first attempt was silently subsumed by the second full run), but this is worth knowing for future long-running downloads in this environment: don't double-background.

## Files touched (claudeTradeTeams)

- `scripts/download_binance_metrics.py` — added `--all-klines-symbols` CLI flag (backward compatible; default behavior unchanged).
- `scripts/_build_metrics_coverage_report.py` — new, one-off coverage inventory builder (writes `data/binance/metrics_coverage_report.csv`).
- `scripts/_download_bookdepth_sample.py` — new, one-off bookDepth sample downloader (not part of the regular tooling surface, not wired into any store).
- `data/binance/metrics/*.parquet` — refreshed (all 31 symbols, top-up only; **not committed**, `data/` is gitignored per existing repo convention — confirmed via `git ls-files data` returning empty before this task).
- `data/binance/metrics_coverage_report.csv`, `data/binance/bookdepth_sample/*.zip` — new data artifacts under gitignored `data/`, not committed.
- `.superpowers/sdd/2026-08-25-m5r-batch3/task-r30-report.md` — this report.

## Files touched (autotrader)

- `tests/test_legacy_data.py` — added one pinning test for the taker/OI column contract (see §5).
