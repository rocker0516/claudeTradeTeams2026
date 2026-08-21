"""回測績效指標計算。"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..backtest.types import BacktestResult

HOURS_PER_YEAR = 24 * 365


def _bars_per_year(index: pd.DatetimeIndex) -> float:
    if len(index) < 2:
        return HOURS_PER_YEAR
    median_sec = index.to_series().diff().dt.total_seconds().median()
    return 365 * 86400 / median_sec


def compute_metrics(result: BacktestResult) -> dict:
    curve = result.equity_curve
    if len(curve) < 2:
        return {"error": "equity curve too short"}

    returns = curve.pct_change().dropna()
    bars_year = _bars_per_year(curve.index)
    n_years = len(curve) / bars_year

    total_return = curve.iloc[-1] / curve.iloc[0] - 1
    cagr = (curve.iloc[-1] / curve.iloc[0]) ** (1 / n_years) - 1 if n_years > 0 else np.nan

    vol = returns.std() * np.sqrt(bars_year)
    sharpe = returns.mean() / returns.std() * np.sqrt(bars_year) if returns.std() > 0 else np.nan
    downside = returns[returns < 0].std()
    sortino = returns.mean() / downside * np.sqrt(bars_year) if downside and downside > 0 else np.nan

    peak = curve.cummax()
    drawdown = curve / peak - 1
    max_dd = drawdown.min()

    trades_df = result.trades_frame
    signal_trades = (
        trades_df[trades_df["reason"] == "signal"] if not trades_df.empty else trades_df
    )

    return {
        "start": curve.index[0],
        "end": curve.index[-1],
        "initial_equity": round(curve.iloc[0], 2),
        "final_equity": round(curve.iloc[-1], 2),
        "total_return_pct": round(total_return * 100, 2),
        "cagr_pct": round(cagr * 100, 2),
        "annual_vol_pct": round(vol * 100, 2),
        "sharpe": round(sharpe, 2),
        "sortino": round(sortino, 2) if not np.isnan(sortino) else np.nan,
        "max_drawdown_pct": round(max_dd * 100, 2),
        "num_trades": len(trades_df),
        "num_signal_trades": len(signal_trades),
        "num_stop_loss": int((trades_df["reason"] == "stop_loss").sum()) if not trades_df.empty else 0,
        "total_fees": round(result.total_fees, 2),
        "total_funding": round(result.total_funding, 2),
        "liquidated": result.liquidated,
        "halted_by_drawdown": result.halted,
    }


def format_metrics(metrics: dict) -> str:
    lines = ["=" * 44]
    for k, v in metrics.items():
        lines.append(f"{k:<24}{v}")
    lines.append("=" * 44)
    return "\n".join(lines)
