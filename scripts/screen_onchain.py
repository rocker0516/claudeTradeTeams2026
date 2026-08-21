"""鏈上特徵 IC 快篩 — 只用開發窗(2024-01 ~ 2025-12),2026 不看。

資料:Coin Metrics Community(BTC/ETH 日頻,見 data/coinmetrics_client.py)。
特徵全部 shift(1):日值次日才發布,隔天才能用。

判讀慣例:除 ml/screen.py 的門檻(|IC|>=0.02 且 sign_consistency>=0.6)外,
還要求 BTC/ETH 同號才算穩健(單幣過門檻視為脆弱結果)。

用法:
    .\\.venv\\Scripts\\python.exe scripts\\screen_onchain.py
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np
import pandas as pd

from tradeteams.data.coinmetrics_client import load_onchain
from tradeteams.data.storage import ParquetStore
from tradeteams.ml.screen import format_ic_report, ic_report

DEV_END = pd.Timestamp("2025-12-31 23:59", tz="UTC")  # 開發窗截止,2026 是聖域

ASSETS = {"btc": "BTCUSDT", "eth": "ETHUSDT"}
HORIZONS = {"1d": 1, "3d": 3, "7d": 7}


def _roll_z(s: pd.Series, window: int = 30) -> pd.Series:
    return (s - s.rolling(window).mean()) / (s.rolling(window).std() + 1e-12)


def build_features(oc: pd.DataFrame) -> pd.DataFrame:
    """鏈上原始指標 → 候選特徵。輸出已 shift(1)(發布延遲)。"""
    inflow, outflow = oc["FlowInExNtv"], oc["FlowOutExNtv"]
    reserve = oc["SplyExNtv"]
    f = pd.DataFrame(index=oc.index)
    # 淨流向(比例式,對量級不敏感)
    f["netflow_ratio_z"] = _roll_z((inflow - outflow) / (inflow + outflow))
    # 儲備變化(粗篩最強的候選)
    f["reserve_chg_7d"] = reserve.pct_change(7)
    f["reserve_chg_30d"] = reserve.pct_change(30)
    # 流量強度(周轉的代理)
    f["flow_intensity_z"] = _roll_z((inflow + outflow) / reserve)
    # 單邊流量
    f["inflow_z"] = _roll_z(inflow)
    f["outflow_z"] = _roll_z(outflow)
    # 鏈上活動
    f["txcnt_z"] = _roll_z(oc["TxTfrCnt"])
    return f.shift(1)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default="data")
    args = ap.parse_args()

    store = ParquetStore(args.data_dir)
    rows = []
    for asset, symbol in ASSETS.items():
        oc = load_onchain(asset, Path(args.data_dir) / "onchain")
        k = store.load_klines(symbol, "15")
        if oc is None or k is None:
            print(f"{asset}: 缺資料,跳過")
            continue
        close = k["close"].resample("1D").last()
        if close.index.tz is None:
            close.index = close.index.tz_localize("UTC")
        feats = build_features(oc).loc[:DEV_END]
        close = close.loc[:DEV_END]

        print(f"\n===== {asset.upper()} (開發窗 ~{DEV_END.date()}, n_days={len(feats)}) =====")
        for col in feats.columns:
            sig = feats[col].reindex(close.index)
            for h_name, h in HORIZONS.items():
                r = ic_report(sig, close, h)
                if "error" in r:
                    continue
                print(format_ic_report(r, f"{col}@{h_name}"))
                rows.append({
                    "asset": asset, "feature": col, "horizon": h_name,
                    "ic": r["ic"], "sign_consistency": r["sign_consistency"],
                })

    if not rows:
        return
    t = pd.DataFrame(rows)
    # 穩健判定:兩幣皆過門檻且同號
    print("\n===== 跨幣穩健(BTC/ETH 皆 |IC|>=0.02、folds>=0.6、同號)=====")
    for (feat, h), g in t.groupby(["feature", "horizon"]):
        if len(g) == 2:
            ok = (g["ic"].abs() >= 0.02).all() and (g["sign_consistency"] >= 0.6).all() \
                 and len(set(np.sign(g["ic"]))) == 1
            if ok:
                ics = ", ".join(f"{r.asset}={r.ic:+.4f}" for r in g.itertuples())
                print(f"  ROBUST {feat}@{h}: {ics}")


if __name__ == "__main__":
    main()
