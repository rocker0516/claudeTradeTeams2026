"""市場狀態（regime）分類介面。

實作者輸入市場資料 DataFrame，輸出對齊索引的標籤 Series。
標籤語意由 Regime enum 統一，下游策略/ML 特徵據此消費。

LLM 版分類器之後實作同一介面即可直接替換（見 llm_regime.py 的 stub）。
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from enum import Enum

import pandas as pd


class Regime(str, Enum):
    TREND_UP = "trend_up"
    TREND_DOWN = "trend_down"
    RANGE = "range"
    HIGH_RISK = "high_risk"


class RegimeClassifier(ABC):
    """市場狀態分類器介面。"""

    name: str = "regime"

    @abstractmethod
    def classify(self, df: pd.DataFrame, known: pd.Series | None = None) -> pd.Series:
        """回傳與 df.index 對齊的 Regime 字串值 Series。

        known: 已快取的標籤（索引為 df.index 的子集）。計算成本高的實作
        （如 LLM）應利用它跳過已標記的時段；便宜的實作可以忽略直接重算。

        實作必須只使用每個時間點當下與之前的資料（不可前視）。
        """
        raise NotImplementedError
