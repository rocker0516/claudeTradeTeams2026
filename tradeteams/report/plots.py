"""回測圖表：權益曲線與回撤。"""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # 無視窗環境輸出圖檔
import matplotlib.pyplot as plt
import pandas as pd

from ..backtest.types import BacktestResult


def plot_equity(result: BacktestResult, out_path: Path | str, title: str = "") -> Path:
    curve = result.equity_curve
    peak = curve.cummax()
    drawdown = curve / peak - 1

    fig, (ax1, ax2) = plt.subplots(
        2, 1, figsize=(12, 7), sharex=True,
        gridspec_kw={"height_ratios": [3, 1]},
    )
    ax1.plot(curve.index, curve.values, linewidth=1.2, label="Equity")
    ax1.set_ylabel("Equity (USDT)")
    ax1.set_title(title or "Backtest Equity Curve")
    ax1.legend()
    ax1.grid(alpha=0.3)

    ax2.fill_between(drawdown.index, drawdown.values * 100, 0, alpha=0.5, color="red")
    ax2.set_ylabel("Drawdown (%)")
    ax2.grid(alpha=0.3)

    fig.tight_layout()
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=120)
    plt.close(fig)
    return out_path
