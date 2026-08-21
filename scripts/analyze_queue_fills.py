"""queue 模式成交模擬 × 實錄 BBO 驗證:悲觀 vs 隊列的成交率差距。

用自錄的 BBO(檔位量=queue_ahead)+ 成交流,對「掛在當時 bid」的
買單量測兩種規則的成交率。差距 = 悲觀規則低估了多少;真實成交率
落在兩者之間(偏 queue,因為看不到撤單所以 queue 也偏保守)。

用法:
    .\\.venv\\Scripts\\python.exe scripts\\analyze_queue_fills.py --symbol BTCUSDT
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np
import pandas as pd

from tradeteams.hf.bbo import load_recorded_bbo, load_recorded_trades
from tradeteams.hf.fills import queue_snapshot, simulate_maker_fill

HORIZONS = [1.0, 5.0, 15.0, 60.0]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="BTCUSDT")
    ap.add_argument("--sample-s", type=float, default=15.0)
    args = ap.parse_args()

    bbo = load_recorded_bbo(args.symbol)
    trades = load_recorded_trades(args.symbol)
    if bbo.empty or trades.empty:
        sys.exit("還沒有自錄資料(record_hf.py 要先跑一段時間)")
    t0, t1 = bbo["timestamp"].iloc[0], bbo["timestamp"].iloc[-1]
    hours = (t1 - t0) / 3600
    print(f"{args.symbol}: BBO {len(bbo):,} 筆 / 成交 {len(trades):,} 筆,"
          f"覆蓋 {hours:.1f} 小時")

    place_ts = np.arange(t0 + 60, t1 - max(HORIZONS), args.sample_s)
    rows = []
    skipped = 0
    for ts in place_ts:
        snap = queue_snapshot(bbo, ts, "buy")
        if snap is None:
            skipped += 1
            continue
        price, q = snap
        pess = simulate_maker_fill(trades, ts, "buy", price, 0.001,
                                   horizon_s=max(HORIZONS))
        queue = simulate_maker_fill(trades, ts, "buy", price, 0.001,
                                    horizon_s=max(HORIZONS), queue_ahead=q)
        rows.append({
            "ts": ts, "queue_ahead": q,
            "pess_fill_ts": pess.fill_ts, "queue_fill_ts": queue.fill_ts,
        })
    df = pd.DataFrame(rows)
    print(f"掛單樣本 {len(df)}(BBO 缺口跳過 {skipped}),"
          f"隊列量中位數 {df['queue_ahead'].median():.3f}")

    print(f"\n{'視窗':>6} {'悲觀':>8} {'queue':>8} {'差距':>8}")
    for h in HORIZONS:
        p = (df["pess_fill_ts"].notna() & (df["pess_fill_ts"] <= df["ts"] + h)).mean()
        q = (df["queue_fill_ts"].notna() & (df["queue_fill_ts"] <= df["ts"] + h)).mean()
        print(f"{h:>5.0f}s {p:>8.1%} {q:>8.1%} {q - p:>+8.1%}")


if __name__ == "__main__":
    main()
