"""maker 成交率與逆選擇校準 — 用真實 tick 資料量測,產出 HF 回測用的成交假設。

方法:每隔 sample_s 秒模擬掛一張買單(參考價 = 當時最後成交價,
offset 往下移 N 個 tick),用悲觀規則(價格穿越才算成交)量:
  1. 各時間視窗的成交率
  2. 成交組 vs 未成交組的事後價格漂移(逆選擇成本,bp)

用法:
    .\\.venv\\Scripts\\python.exe scripts\\analyze_maker_fills.py --symbol BTCUSDT --day 2026-07-03
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np
import pandas as pd

from tradeteams.hf.fills import adverse_selection, fill_curve
from tradeteams.hf.ticks import load_ticks

TICK_SIZE = {"BTCUSDT": 0.1, "ETHUSDT": 0.01, "SOLUSDT": 0.001}
HORIZONS = [1.0, 5.0, 15.0, 60.0]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="BTCUSDT")
    ap.add_argument("--day", required=True)
    ap.add_argument("--sample-s", type=float, default=30.0)
    ap.add_argument("--offsets", default="0,1,2,5", help="掛單離最後成交價幾個 tick")
    args = ap.parse_args()

    trades = load_ticks(args.symbol, args.day, args.day)
    if trades.empty:
        sys.exit(f"沒有 {args.symbol} {args.day} 的 tick,先跑 download_ticks.py")
    tick = TICK_SIZE.get(args.symbol, 0.1)
    t = trades["timestamp"].to_numpy()
    px = trades["price"].to_numpy()
    print(f"{args.symbol} {args.day}: {len(trades):,} ticks, "
          f"價格 {px.min():.1f}~{px.max():.1f}")

    place_ts = np.arange(t[0] + 60, t[-1] - max(HORIZONS) - 60, args.sample_s)
    ref_idx = np.searchsorted(t, place_ts, side="right") - 1
    ref_px = px[ref_idx]

    for off in [int(x) for x in args.offsets.split(",")]:
        prices = np.round((ref_px - off * tick) / tick) * tick
        curve = fill_curve(trades, place_ts, prices, "buy", HORIZONS)
        orders = curve.attrs["orders"]
        adv = adverse_selection(trades, orders, "buy", eval_after_s=30.0)
        rates = "  ".join(
            f"{h:.0f}s={curve.loc[h, 'fill_rate']:.1%}" for h in HORIZONS
        )
        print(f"\noffset={off} tick(掛 {off*tick:.1f} 下方, n={len(orders)})")
        print(f"  成交率(悲觀): {rates}")
        print(f"  成交後 30s 漂移: {adv['filled_drift_bp']:+.2f}bp (n={adv['n_filled']})"
              f"   未成交組對照: {adv['missed_drift_bp']:+.2f}bp (n={adv['n_missed']})")


if __name__ == "__main__":
    main()
