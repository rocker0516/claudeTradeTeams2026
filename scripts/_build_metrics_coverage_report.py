"""One-off report builder for M5-R batch-3 task R3-0 step 2: per-symbol
coverage inventory of data/binance/metrics/*.parquet for every symbol that
has a 15m klines file. Writes a CSV under data/binance/ (gitignored, same
convention as the rest of data/) for future reference.

Usage:
    python scripts/_build_metrics_coverage_report.py
"""
from __future__ import annotations

import pathlib

import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parents[1]
METRICS_DIR = ROOT / "data" / "binance" / "metrics"
KLINES_DIR = ROOT / "data" / "klines"
OUT_CSV = ROOT / "data" / "binance" / "metrics_coverage_report.csv"

EXPECTED_COLS = ["oi", "oi_value", "top_position_ratio", "global_account_ratio", "taker_ratio"]
GRID = pd.Timedelta("15min")


def main() -> None:
    klines_syms = sorted({p.stem.rsplit("_", 1)[0] for p in KLINES_DIR.glob("*.parquet")})
    rows = []
    for sym in klines_syms:
        p = METRICS_DIR / f"{sym}.parquet"
        if not p.exists():
            rows.append({
                "symbol": sym, "present": False, "rows": 0, "first_ts": None, "last_ts": None,
                "gap_count_gt_1h": None, "max_gap": None, "columns": None,
                "has_oi": False, "has_taker": False,
            })
            continue
        df = pd.read_parquet(p)
        idx = df.index.sort_values()
        deltas = idx.to_series().diff().dropna()
        gaps = deltas[deltas > pd.Timedelta("1h")]
        cols = list(df.columns)
        rows.append({
            "symbol": sym,
            "present": True,
            "rows": len(df),
            "first_ts": idx.min(),
            "last_ts": idx.max(),
            "gap_count_gt_1h": int(len(gaps)),
            "max_gap": str(gaps.max()) if len(gaps) else "0",
            "columns": ",".join(cols),
            "has_oi": "oi" in cols,
            "has_taker": "taker_ratio" in cols,
        })

    report = pd.DataFrame(rows).sort_values("symbol")
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    report.to_csv(OUT_CSV, index=False)
    print(report.to_string(index=False))
    print(f"\nwritten -> {OUT_CSV}")


if __name__ == "__main__":
    main()
