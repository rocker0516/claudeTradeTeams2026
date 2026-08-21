"""多幣種驗證：BTC 上選定的參數原封不動套用到其他幣種（純 out-of-sample）。

方法論：
  - 參數凍結（long-only, z=2.5, tp=4×ATR, sl=1.5×ATR, hold 96, 曝險 0.5），
    不為任何幣種重新調參——那會把驗證變成更大的過擬合
  - alt 幣滑價調高（流動性差於 BTC）
  - 判準：方向一致性。三幣同號 → 邏輯成立；只有 BTC 為正 → 撿到的是 beta

用法:
    python scripts/validate_multi_symbol.py
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np
import pandas as pd

from tradeteams.backtest.engine import BacktestEngine
from tradeteams.backtest.types import BacktestConfig
from tradeteams.data.storage import ParquetStore
from tradeteams.features.multi_tf import build_mtf_features
from tradeteams.meta.primary import FundingReversalConfig, primary_signal
from tradeteams.regime.proxy import ProxyRegimeClassifier
from tradeteams.report.gate import run_gate
from tradeteams.report.metrics import compute_metrics
from tradeteams.risk.manager import RiskConfig, RiskManager
from tradeteams.strategy.meta_event import MetaEventStrategy

INTERVAL = "15"

# ---- 凍結參數（BTC 前 70% 資料選出，見 sweep_primary.py）----
Z_ENTRY = 2.5
TP_MULT = 4.0
SL_MULT = 1.5
HOLD_BARS = 96
EXPOSURE = 0.5

# 滑價假設：BTC 流動性最好，alt 調高一倍
SLIPPAGE = {"BTCUSDT": 0.0002, "ETHUSDT": 0.0003, "SOLUSDT": 0.0004}

RISK = RiskConfig(max_exposure=1.0, max_drawdown=0.25, stop_loss_pct=None)


def make_strategy() -> MetaEventStrategy:
    return MetaEventStrategy(
        prob_threshold=0.0, hold_bars=HOLD_BARS, exposure=EXPOSURE,
        tp_atr_mult=TP_MULT, sl_atr_mult=SL_MULT,
    )


# Regime 閘門用的 proxy 參數（15m bar）：趨勢窗 672 根 = 7 天
def regime_labels_15m(data) -> "pd.Series":
    clf = ProxyRegimeClassifier(
        trend_window=672, band=0.02, vol_window=96, vol_rank_window=2880
    )
    return clf.classify(data)


def validate(symbol: str, data_dir: str, regime_gate: bool = False) -> dict | None:
    store = ParquetStore(data_dir)
    klines = store.load_klines(symbol, INTERVAL)
    if klines is None or klines.empty:
        print(f"[{symbol}] 沒有本地 15m 資料，跳過")
        return None
    funding = store.load_funding(symbol)
    oi = store.load_open_interest(symbol, INTERVAL)
    data = build_mtf_features(klines, funding, oi)

    side = primary_signal(
        data, FundingReversalConfig(z_entry=Z_ENTRY, cooldown_bars=48)
    ).clip(lower=0)  # long-only
    n_raw = int((side != 0).sum())
    if regime_gate:
        regime = regime_labels_15m(data)
        side[regime == "trend_down"] = 0  # 明確下跌趨勢中禁止做多事件
        print(f"[{symbol}] regime 閘門: 事件 {n_raw} → {int((side != 0).sum())}")
    bt = data.copy()
    bt["primary_side"] = side
    bt["meta_prob"] = np.where(side != 0, 1.0, np.nan)

    config = BacktestConfig(slippage=SLIPPAGE.get(symbol, 0.0004))
    engine = BacktestEngine(config=config, risk=RiskManager(RISK))
    result = engine.run(make_strategy(), bt, funding)
    m = compute_metrics(result)

    gate = run_gate(make_strategy, bt, funding, config=config, risk_config=RISK)

    return {
        "symbol": symbol,
        "events": int((side != 0).sum()),
        "return%": m["total_return_pct"],
        "sharpe": m["sharpe"],
        "maxdd%": m["max_drawdown_pct"],
        "trades": m["num_trades"],
        "fees": m["total_fees"],
        "gate": "PASS" if gate.passed else "FAIL",
        "gate_detail": " ".join(
            f"{c.name}={'P' if c.passed else 'F'}({c.total_return_pct:+.1f}%)"
            for c in gate.checks
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--symbols", default="BTCUSDT,ETHUSDT,SOLUSDT")
    parser.add_argument("--data-dir", default="data")
    parser.add_argument("--regime-gate", action="store_true",
                        help="趨勢向下（proxy trend_down）時禁止做多事件")
    args = parser.parse_args()

    rows = []
    for symbol in args.symbols.split(","):
        print(f"[{symbol}] 驗證中...")
        row = validate(symbol.strip(), args.data_dir, regime_gate=args.regime_gate)
        if row:
            rows.append(row)
            print(f"[{symbol}] ret={row['return%']:+.1f}% sharpe={row['sharpe']:.2f} "
                  f"dd={row['maxdd%']:.1f}% gate={row['gate']} | {row['gate_detail']}")

    print("\n===== 多幣種驗證（凍結參數: long-only z=2.5 tp=4×ATR）=====")
    print(pd.DataFrame(rows).drop(columns="gate_detail").to_string(index=False))

    positives = sum(r["return%"] > 0 for r in rows)
    print(f"\n方向一致性: {positives}/{len(rows)} 幣種為正")
    if positives == len(rows):
        print("→ 邏輯跨幣種成立：極端負資金費率的均值回歸不是單幣現象")
    elif positives <= 1:
        print("→ 警訊：edge 可能只是 BTC beta，不建議繼續推進此策略")
    else:
        print("→ 部分成立：檢查為負幣種的事件品質與成本假設再判斷")


if __name__ == "__main__":
    main()
