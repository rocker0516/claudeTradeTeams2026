"""ML 訊號策略：消費 walk-forward 產出的 OOS 訊號欄位。

訊號（[-1,1] 的有號值）已在資料 DataFrame 中（欄位 ml_signal），
策略只做門檻映射：
    signal >= long_threshold  → 做多 exposure
    signal <= short_threshold → 做空 exposure
    其餘（含 NaN，即該 bar 不在任何 test 窗）→ 空手

訊號在 bar 收盤時已知、下一根開盤執行——時序與訓練時的標籤定義一致。

Regime 過濾（可選）：資料中若有 regime 欄位，
  - regime 在 block_regimes 中 → 一律空手
  - long_regimes / short_regimes 若有指定，只在名單內的狀態允許該方向
  - regime 為 NaN（未知）→ 不做限制
"""
from __future__ import annotations

from collections.abc import Collection

import numpy as np
import pandas as pd

from .base import Strategy, StrategyContext


class MLSignalStrategy(Strategy):
    name = "ml_signal"

    def __init__(
        self,
        signal_col: str = "ml_signal",
        long_threshold: float = 0.2,
        short_threshold: float = -0.2,
        exposure: float = 1.0,
        regime_col: str = "regime",
        block_regimes: Collection[str] = ("high_risk",),
        long_regimes: Collection[str] | None = None,
        short_regimes: Collection[str] | None = None,
    ):
        self.signal_col = signal_col
        self.long_threshold = long_threshold
        self.short_threshold = short_threshold
        self.exposure = exposure
        self.regime_col = regime_col
        self.block_regimes = frozenset(block_regimes)
        self.long_regimes = frozenset(long_regimes) if long_regimes is not None else None
        self.short_regimes = frozenset(short_regimes) if short_regimes is not None else None

    def _regime(self, ctx: StrategyContext) -> str | None:
        value = ctx.bar.get(self.regime_col)
        if value is None or (isinstance(value, float) and np.isnan(value)) or pd.isna(value):
            return None
        return str(value)

    def on_bar(self, ctx: StrategyContext) -> float:
        regime = self._regime(ctx)
        if regime is not None and regime in self.block_regimes:
            return 0.0

        signal = ctx.bar.get(self.signal_col, np.nan)
        if signal is None or np.isnan(signal):
            return 0.0
        if signal >= self.long_threshold:
            if self.long_regimes is not None and regime is not None and regime not in self.long_regimes:
                return 0.0
            return self.exposure
        if signal <= self.short_threshold:
            if self.short_regimes is not None and regime is not None and regime not in self.short_regimes:
                return 0.0
            return -self.exposure
        return 0.0
