"""慢因子橫斷面 IC 快篩 — 只用開發窗（2024-01 ~ 2025-12），2026 不看。

候選因子（文獻有據）：
  mom_7d/14d/21d/30d   橫斷面動能（加密中期動能通常為正 IC）
  funding_avg_7d/30d   funding carry（做多低費率/做空高費率 → 預期負 IC）
  vol_30d              低波動因子
對照組：既有短反轉 mom_72h（在慢 horizon 下應該失效——驗證因子不是同一個東西）

用法:
    python scripts/screen_slow_factors.py
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd

from tradeteams.ml.cross_section import build_symbol_frame, cs_ic_report

DEV_END = pd.Timestamp("2025-12-31 23:59", tz="UTC")   # 開發窗截止，2026 是聖域

UNIVERSE = [
    "BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT", "DOGEUSDT", "BNBUSDT",
    "ADAUSDT", "LINKUSDT", "AVAXUSDT", "LTCUSDT", "BCHUSDT", "SUIUSDT",
    "TRXUSDT", "TONUSDT", "NEARUSDT", "APTUSDT", "ARBUSDT", "OPUSDT",
    "FILUSDT", "ATOMUSDT", "UNIUSDT", "AAVEUSDT", "ETCUSDT", "HBARUSDT",
    "ICPUSDT", "INJUSDT", "TIAUSDT", "SEIUSDT", "DOTUSDT", "WLDUSDT", "ENAUSDT",
]

FEATURES = [
    "mom_7d", "mom_14d", "mom_21d", "mom_30d",
    "funding_avg_7d", "funding_avg_30d", "vol_30d",
    "mom_72h",  # 對照：短反轉在慢 horizon 應失效
]

HORIZONS = {"3d": 96 * 3, "7d": 96 * 7}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", default="data")
    args = parser.parse_args()

    frames = {}
    for s in UNIVERSE:
        f = build_symbol_frame(s, args.data_dir)
        if f is not None:
            frames[s] = f.loc[:DEV_END]   # 硬切開發窗
    print(f"幣池: {len(frames)} 個幣（開發窗: ~{DEV_END.date()}）\n")

    rows = []
    for feat in FEATURES:
        for h_name, h in HORIZONS.items():
            r = cs_ic_report(frames, feat, h, sample_every=96)  # 日取樣
            if "error" in r:
                print(f"  {feat}@{h_name}: {r['error']}")
                continue
            rows.append({"feature": feat, "horizon": h_name, **{
                k: r[k] for k in ("mean_ic", "ic_ir", "pct_positive", "n_periods")
            }})

    table = pd.DataFrame(rows).sort_values("mean_ic", key=abs, ascending=False)
    print("===== 慢因子橫斷面 IC（開發窗 2024-01~2025-12, 日取樣）=====")
    print(table.to_string(index=False))

    passing = table[table["mean_ic"].abs() >= 0.02]
    print(f"\n閘門（|mean_ic| >= 0.02）: {len(passing)} 個通過")


if __name__ == "__main__":
    main()
