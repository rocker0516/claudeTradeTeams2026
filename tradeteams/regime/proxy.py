"""量化 proxy regime 分類器 — 不需要 LLM 的基準實作。

規則（全部使用滾動視窗，無前視）：
  1. 波動率在過去 vol_rank_window 根中的百分位 > high_risk_pctl → HIGH_RISK
  2. 收盤價高於 SMA(trend_window) * (1 + band) → TREND_UP
  3. 收盤價低於 SMA(trend_window) * (1 - band) → TREND_DOWN
  4. 其餘 → RANGE
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .base import Regime, RegimeClassifier


class ProxyRegimeClassifier(RegimeClassifier):
    name = "proxy"

    def __init__(
        self,
        trend_window: int = 200,
        band: float = 0.02,
        vol_window: int = 24,
        vol_rank_window: int = 720,   # 1h bar 約 30 天
        high_risk_pctl: float = 0.90,
    ):
        self.trend_window = trend_window
        self.band = band
        self.vol_window = vol_window
        self.vol_rank_window = vol_rank_window
        self.high_risk_pctl = high_risk_pctl

    def classify(self, df: pd.DataFrame, known: pd.Series | None = None) -> pd.Series:
        close = df["close"]
        sma = close.rolling(self.trend_window).mean()
        rv = np.log(close / close.shift(1)).rolling(self.vol_window).std()
        # 當前波動率在過去視窗中的百分位（rolling rank 只看過去，無前視）
        vol_rank = rv.rolling(self.vol_rank_window).rank(pct=True)

        regime = pd.Series(Regime.RANGE.value, index=df.index, name="regime", dtype=object)
        regime[close > sma * (1 + self.band)] = Regime.TREND_UP.value
        regime[close < sma * (1 - self.band)] = Regime.TREND_DOWN.value
        regime[vol_rank > self.high_risk_pctl] = Regime.HIGH_RISK.value
        # 指標未暖機的前段標為 NaN（下游視為「未知、不交易限制」）
        regime[sma.isna()] = np.nan
        return regime
