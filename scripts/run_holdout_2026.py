"""慢因子策略的 2026 holdout 驗證 — 一次性，跑完即燒毀。

構型凍結（與開發窗完全相同，零改動）：
  分數 = (-z(vol_30d) - z(funding_avg_7d) + z(mom_30d)) / 3
  週再平衡、top 25% / exit 45%、BTC beta 對沖、maker_mix 執行
策略自 2024 連續運行（hysteresis 與 rolling 特徵自然延續），
評估只看 2026-01-01 之後的段落。

用法（只准跑一次）:
    python scripts/run_holdout_2026.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np
import pandas as pd

from tradeteams.backtest.portfolio import PortfolioConfig, run_portfolio
from tradeteams.data.storage import ParquetStore
from tradeteams.ml.cross_section import build_symbol_frame
from tradeteams.portfolio.construct import hysteresis_weights

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_slow_portfolio import SLIPPAGE, UNIVERSE, beta_hedge, cs_z  # noqa: E402

HOLDOUT_START = pd.Timestamp("2026-01-01", tz="UTC")
BARS_PER_YEAR = 365 * 24 * 4


def stats(equity: pd.Series, tag: str) -> dict:
    ret = equity.pct_change(fill_method=None).dropna()
    total = equity.iloc[-1] / equity.iloc[0] - 1
    sharpe = ret.mean() / ret.std() * np.sqrt(BARS_PER_YEAR) if ret.std() > 0 else np.nan
    dd = (equity / equity.cummax() - 1).min()
    print(f"  [{tag}] return={total*100:+.2f}%  sharpe={sharpe:.2f}  maxdd={dd*100:.1f}%")
    return {"return": total, "sharpe": sharpe, "maxdd": dd}


def main() -> None:
    frames = {}
    for s in UNIVERSE:
        f = build_symbol_frame(s, "data")
        if f is not None:
            frames[s] = f   # 全範圍：策略連續運行
    print(f"幣池: {len(frames)} 個幣")

    daily_idx = None
    def wide(col):
        nonlocal daily_idx
        w = pd.DataFrame({s: f[col] for s, f in frames.items() if col in f.columns})
        w = w.iloc[::96]
        if daily_idx is None:
            daily_idx = w.index
        return w.reindex(daily_idx)

    composite = (-cs_z(wide("vol_30d")) - cs_z(wide("funding_avg_7d"))
                 + cs_z(wide("mom_30d"))) / 3

    store = ParquetStore("data")
    closes = pd.DataFrame({
        s: store.load_klines(s, "15")["close"] for s in frames
    }).sort_index()
    funding = {s: store.load_funding(s) for s in frames}

    weights = beta_hedge(hysteresis_weights(composite.iloc[::7],
                                            top_q=0.25, exit_q=0.45), closes)

    config = PortfolioConfig(slippage=SLIPPAGE, execution="maker_mix")
    result = run_portfolio(closes, weights, funding, config)
    holdout_eq = result.equity_curve.loc[HOLDOUT_START:]

    print(f"\n===== 2026 HOLDOUT（{holdout_eq.index[0].date()} ~ "
          f"{holdout_eq.index[-1].date()}，一次性）=====")
    s_full = stats(holdout_eq, "full_cost(maker)")

    port_ret = holdout_eq.pct_change(fill_method=None)
    btc_ret = closes["BTCUSDT"].loc[HOLDOUT_START:].pct_change(fill_method=None)
    print(f"  對 BTC 報酬相關 = {port_ret.corr(btc_ret):+.3f}")

    stress = PortfolioConfig(
        taker_fee=0.00055 * 1.5,
        slippage={s: SLIPPAGE.get(s, 0.0004) * 1.5 for s in closes.columns},
        execution="maker_mix", maker_fee=0.0003,
        maker_fill_ratio=0.5, adverse_selection=0.00015,
    )
    stress_eq = run_portfolio(closes, weights, funding, stress).equity_curve.loc[HOLDOUT_START:]
    s_stress = stats(stress_eq, "cost_stress")

    print("\n===== 判定 =====")
    checks = {
        "holdout_positive": s_full["return"] > 0,
        "stress_positive": s_stress["return"] > 0,
        "btc_neutral": abs(port_ret.corr(btc_ret)) < 0.2,
    }
    for k, ok in checks.items():
        print(f"  [{'PASS' if ok else 'FAIL'}] {k}")
    print("\n結果:", "PASS — 進入 paper trading" if all(checks.values())
          else "FAIL — 策略死於 holdout，按紀律不得回頭調參")


if __name__ == "__main__":
    main()
