"""新資料源特徵的 IC 快篩：大戶倉位、散戶情緒、taker 流向、去槓桿 proxy。

對每個幣 × 每個特徵 × 兩個 horizon（4h / 24h）算 IC，
輸出總表——先知道哪些新特徵有資訊，再決定進哪條策略線。

用法:
    python scripts/screen_new_features.py --symbols BTCUSDT,ETHUSDT,SOLUSDT
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd

from tradeteams.data.binance_vision import BinanceVisionStore
from tradeteams.data.storage import ParquetStore
from tradeteams.features.positioning import (
    POSITIONING_FEATURES, build_positioning_features, merge_metrics,
)
from tradeteams.ml.screen import ic_report

HORIZONS = {"4h": 16, "24h": 96}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--symbols", default="BTCUSDT,ETHUSDT,SOLUSDT")
    parser.add_argument("--data-dir", default="data")
    args = parser.parse_args()

    store = ParquetStore(args.data_dir)
    bn_store = BinanceVisionStore(args.data_dir)

    rows = []
    for symbol in args.symbols.split(","):
        symbol = symbol.strip()
        klines = store.load_klines(symbol, "15")
        metrics = bn_store.load("metrics", symbol)
        if klines is None or metrics is None or metrics.empty:
            print(f"[{symbol}] 缺 K 線或 metrics，跳過")
            continue
        df = build_positioning_features(merge_metrics(klines, metrics))

        for feat in POSITIONING_FEATURES:
            for h_name, h in HORIZONS.items():
                r = ic_report(df[feat], df["close"], h)
                if "error" in r:
                    continue
                rows.append({
                    "symbol": symbol, "feature": feat, "horizon": h_name,
                    "ic": r["ic"], "folds+": r["positive_folds"],
                    "spread": r["quantile_spread"], "n": r["n"],
                })
        print(f"[{symbol}] 完成")

    table = pd.DataFrame(rows)
    print("\n===== 新特徵 IC 快篩 =====")
    for h_name in HORIZONS:
        sub = table[table["horizon"] == h_name].pivot_table(
            index="feature", columns="symbol", values="ic"
        ).round(4)
        sub["avg_|ic|"] = sub.abs().mean(axis=1).round(4)
        print(f"\n--- horizon {h_name}（IC，正 = 特徵高看漲）---")
        print(sub.sort_values("avg_|ic|", ascending=False).to_string())

    # 跨幣穩定的候選：三幣 IC 同號且平均 |IC| >= 0.02
    print("\n===== 跨幣一致的候選特徵 =====")
    found = False
    for (feat, h_name), g in table.groupby(["feature", "horizon"]):
        ics = g["ic"].values
        same_sign = (ics > 0).all() or (ics < 0).all()
        if len(ics) >= 2 and same_sign and abs(ics).mean() >= 0.02:
            print(f"  {feat} @{h_name}: IC = {[round(float(x), 4) for x in ics]}")
            found = True
    if not found:
        print("  （無：沒有特徵同時滿足跨幣同號 + 平均 |IC| >= 0.02）")


if __name__ == "__main__":
    main()
