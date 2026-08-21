"""一次策略（資金費率反轉）參數掃描 — 不含 meta ML 層。

防過擬合紀律：
  1. 掃描只用前 70% 資料選參數
  2. 選出的組合才在全段資料跑一次，接受上線體檢
     （體檢的 holdout = 最後 30%，對參數選擇是乾淨的）

用法:
    python scripts/sweep_primary.py --symbol BTCUSDT
"""
from __future__ import annotations

import argparse
import sys
from itertools import product
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np
import pandas as pd

from tradeteams.backtest.engine import BacktestEngine
from tradeteams.backtest.types import BacktestConfig
from tradeteams.data.storage import ParquetStore
from tradeteams.features.multi_tf import build_mtf_features
from tradeteams.meta.primary import FundingReversalConfig, primary_signal
from tradeteams.report.gate import run_gate
from tradeteams.report.metrics import compute_metrics, format_metrics
from tradeteams.report.plots import plot_equity
from tradeteams.risk.manager import RiskConfig, RiskManager
from tradeteams.strategy.meta_event import MetaEventStrategy

INTERVAL = "15"
HOLD_BARS = 96
SL_MULT = 1.5

# 掃描網格（刻意小：12 組，避免多重比較把運氣掃成策略）
GRID = {
    "side_mode": ["both", "long_only"],
    "z_entry": [1.5, 2.0, 2.5],
    "tp_mult": [3.0, 4.0],
}
EXPOSURE = 0.5   # 曝險減半控回撤（上一輪滿倉 -25% 觸熔斷）


def prepare_bt_data(data: pd.DataFrame, z_entry: float, side_mode: str) -> pd.DataFrame:
    side = primary_signal(data, FundingReversalConfig(z_entry=z_entry, cooldown_bars=48))
    if side_mode == "long_only":
        side = side.clip(lower=0)
    bt = data.copy()
    bt["primary_side"] = side
    bt["meta_prob"] = np.where(side != 0, 1.0, np.nan)  # 全收，不過 ML
    return bt


def make_strategy(tp_mult: float) -> MetaEventStrategy:
    return MetaEventStrategy(
        prob_threshold=0.0, hold_bars=HOLD_BARS, exposure=EXPOSURE,
        tp_atr_mult=tp_mult, sl_atr_mult=SL_MULT,
    )


def run_bt(bt_data: pd.DataFrame, funding, tp_mult: float):
    engine = BacktestEngine(
        config=BacktestConfig(),
        risk=RiskManager(RiskConfig(max_exposure=1.0, max_drawdown=0.25, stop_loss_pct=None)),
    )
    return engine.run(make_strategy(tp_mult), bt_data, funding)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--symbol", default="BTCUSDT")
    parser.add_argument("--data-dir", default="data")
    parser.add_argument("--out-dir", default="reports")
    args = parser.parse_args()

    store = ParquetStore(args.data_dir)
    klines = store.load_klines(args.symbol, INTERVAL)
    funding = store.load_funding(args.symbol)
    oi = store.load_open_interest(args.symbol, INTERVAL)
    data = build_mtf_features(klines, funding, oi)

    split = int(len(data) * 0.7)
    train_data = data.iloc[:split]
    train_funding = funding.loc[funding.index <= train_data.index[-1]] if funding is not None else None
    print(f"掃描區間（前 70%）: {train_data.index[0]} ~ {train_data.index[-1]}")

    # ---- 掃描 ----
    rows = []
    for side_mode, z, tp in product(GRID["side_mode"], GRID["z_entry"], GRID["tp_mult"]):
        bt_data = prepare_bt_data(train_data, z, side_mode)
        n_events = int((bt_data["primary_side"] != 0).sum())
        result = run_bt(bt_data, train_funding, tp)
        m = compute_metrics(result)
        rows.append({
            "side": side_mode, "z": z, "tp": tp, "events": n_events,
            "return%": m["total_return_pct"], "sharpe": m["sharpe"],
            "maxdd%": m["max_drawdown_pct"], "trades": m["num_trades"],
            "fees": m["total_fees"], "halted": m["halted_by_drawdown"],
        })
        print(f"  {side_mode:<10} z={z} tp={tp}: ret={m['total_return_pct']:+.1f}% "
              f"sharpe={m['sharpe']:.2f} dd={m['max_drawdown_pct']:.1f}% "
              f"events={n_events} halted={m['halted_by_drawdown']}")

    table = pd.DataFrame(rows).sort_values("sharpe", ascending=False)
    print("\n===== 掃描結果（依 Sharpe 排序, 前 70% 資料）=====")
    print(table.to_string(index=False))

    # ---- 用最佳組合跑全段 + 體檢 ----
    best = table.iloc[0]
    print(f"\n選定: side={best['side']} z={best['z']} tp={best['tp']}（依前 70% Sharpe）")

    bt_full = prepare_bt_data(data, best["z"], best["side"])
    result = run_bt(bt_full, funding, best["tp"])
    print("\n===== 全段回測（選定參數）=====")
    print(format_metrics(compute_metrics(result)))

    out = Path(args.out_dir) / f"{args.symbol}_15_primary_best.png"
    plot_equity(result, out, title=f"{args.symbol} funding-reversal "
                f"{best['side']} z={best['z']} tp={best['tp']}")
    print(f"權益曲線圖: {out}")

    print()
    print(run_gate(
        lambda: make_strategy(best["tp"]),
        bt_full, funding,
        risk_config=RiskConfig(max_exposure=1.0, max_drawdown=0.25, stop_loss_pct=None),
    ).format())


if __name__ == "__main__":
    main()
