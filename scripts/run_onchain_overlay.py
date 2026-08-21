"""鏈上活動量 overlay 回測 — 開發窗(2024-01 ~ 2025-12),含上線體檢。

規格(預先定死,不掃參數):
  訊號   flow_intensity_z(30 日滾動 z,篩查最強且跨幣穩健的特徵)
  發布   日值 D 於 D+1 02:00 UTC 起才可用(Coin Metrics 發布延遲的保守值)
  規則   z > 0 → 多 1.0;否則空手(long-only)
  執行   15m bar 引擎,訊號 merge_asof 對齊,無前視

用法:
    .\\.venv\\Scripts\\python.exe scripts\\run_onchain_overlay.py
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd

from tradeteams.backtest.engine import BacktestEngine
from tradeteams.backtest.types import BacktestConfig
from tradeteams.data.coinmetrics_client import load_onchain
from tradeteams.data.storage import ParquetStore
from tradeteams.features.pipeline import build_features, merge_market_data
from tradeteams.report.gate import run_gate
from tradeteams.report.metrics import compute_metrics, format_metrics
from tradeteams.risk.manager import RiskConfig, RiskManager
from tradeteams.strategy.examples import BuyAndHold
from tradeteams.strategy.onchain_overlay import OnchainActivityOverlay

DEV_START = pd.Timestamp("2024-01-01", tz="UTC")
DEV_END = pd.Timestamp("2025-12-31 23:59", tz="UTC")  # 2026 是聖域
PUBLICATION_LAG = pd.Timedelta("26h")  # 日值 D → D+1 02:00 UTC 可用

ASSETS = {"btc": "BTCUSDT", "eth": "ETHUSDT"}


def build_signal(oc: pd.DataFrame) -> pd.Series:
    """flow_intensity_z,索引改成「可用時間」(發布延遲後)。"""
    intensity = (oc["FlowInExNtv"] + oc["FlowOutExNtv"]) / oc["SplyExNtv"]
    z = (intensity - intensity.rolling(30).mean()) / (
        intensity.rolling(30).std() + 1e-12
    )
    z.index = z.index + PUBLICATION_LAG
    return z.rename("onchain_sig")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default="data")
    args = ap.parse_args()

    store = ParquetStore(args.data_dir)
    for asset, symbol in ASSETS.items():
        klines = store.load_klines(symbol, "15")
        funding = store.load_funding(symbol)
        oc = load_onchain(asset, Path(args.data_dir) / "onchain")
        if klines is None or oc is None:
            print(f"{symbol}: 缺資料,跳過")
            continue

        data = build_features(merge_market_data(klines, funding, None))
        if data.index.tz is None:
            data.index = data.index.tz_localize("UTC")
        sig = build_signal(oc)
        data["onchain_sig"] = sig.reindex(data.index, method="ffill")
        data = data.loc[DEV_START:DEV_END]

        print(f"\n===== {symbol} overlay(開發窗 {data.index[0]:%Y-%m-%d} ~ {data.index[-1]:%Y-%m-%d})=====")
        def make_engine() -> BacktestEngine:
            # 每次跑都要全新引擎:RiskManager 的熔斷狀態不可跨回測沿用
            return BacktestEngine(
                config=BacktestConfig(),
                risk=RiskManager(RiskConfig(max_exposure=1.0, max_drawdown=0.25, stop_loss_pct=0.05)),
            )

        result = make_engine().run(OnchainActivityOverlay(), data, funding)
        print(format_metrics(compute_metrics(result)))

        bh = make_engine().run(BuyAndHold(), data, funding)
        bh_ret = compute_metrics(bh)["total_return_pct"]
        print(f"(對照 buy&hold: {bh_ret:+.2f}%)")

        print(run_gate(OnchainActivityOverlay, data, funding).format())


if __name__ == "__main__":
    main()
