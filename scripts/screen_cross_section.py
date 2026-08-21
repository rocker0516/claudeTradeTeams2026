"""橫斷面 IC 快篩：階段 1 閘門。

對 12 幣池的每個候選特徵，檢定「特徵的跨幣排名」對「未來相對報酬排名」
的預測力。閘門：沒有任何特徵 |mean_ic| >= 0.02 → 橫斷面路線砍掉。

用法:
    python scripts/screen_cross_section.py
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd

from tradeteams.ml.cross_section import build_symbol_frame, cs_ic_report

UNIVERSE = [
    "BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT", "DOGEUSDT", "BNBUSDT",
    "ADAUSDT", "LINKUSDT", "AVAXUSDT", "LTCUSDT", "BCHUSDT", "SUIUSDT",
]

FEATURES = [
    "top_ratio_z", "whale_retail_div", "retail_ratio_z", "taker_z",
    "oi_flush_z", "long_flush", "short_flush",
    "funding_z", "mom_24h", "mom_72h",
]

HORIZONS = {"4h": 16, "24h": 96}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", default="data")
    args = parser.parse_args()

    frames = {}
    for s in UNIVERSE:
        f = build_symbol_frame(s, args.data_dir)
        if f is None:
            print(f"[{s}] 資料不全，跳過")
        else:
            frames[s] = f
    print(f"幣池: {len(frames)} 個幣\n")

    rows = []
    for feat in FEATURES:
        for h_name, h in HORIZONS.items():
            r = cs_ic_report(frames, feat, h)
            if "error" in r:
                print(f"  {feat}@{h_name}: {r['error']}")
                continue
            rows.append({"feature": feat, "horizon": h_name, **{
                k: r[k] for k in ("mean_ic", "ic_ir", "pct_positive", "n_periods")
            }})

    table = pd.DataFrame(rows).sort_values("mean_ic", key=abs, ascending=False)
    print("===== 橫斷面 IC（12 幣池, 每 4h 取樣）=====")
    print(table.to_string(index=False))

    passing = table[table["mean_ic"].abs() >= 0.02]
    print(f"\n閘門（|mean_ic| >= 0.02）: {len(passing)} 個特徵通過")
    if len(passing):
        print(passing.to_string(index=False))
        print("\n→ 階段 1 通過，值得進 pooled 模型與引擎多幣化")
    else:
        print("→ 階段 1 未通過，橫斷面路線按紀律砍掉")


if __name__ == "__main__":
    main()
