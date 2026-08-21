"""策略介面。

策略只做一件事：看到新的一根 bar（含特徵），輸出「目標倉位」——
以權益的倍數表示的有號曝險（+1.0 = 用 100% 權益做多、-0.5 = 用 50% 權益做空、
0 = 空手）。實際下單量、槓桿與風控限制由 RiskManager 與回測引擎決定。

之後的 ML 策略、規則策略、LLM 輔助策略都實作這個介面。
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

import pandas as pd


@dataclass
class StrategyContext:
    """引擎在每根 bar 收盤後傳給策略的資訊。"""

    ts: pd.Timestamp
    bar: pd.Series               # 當根 bar 的 OHLCV + 特徵
    history: pd.DataFrame        # 到當根為止的完整歷史（含特徵，不含未來）
    position: float              # 目前持倉數量（正=多、負=空、0=空手）
    equity: float                # 目前帳戶權益 (USDT)


class Strategy(ABC):
    """所有策略的基底類別。"""

    name: str = "strategy"

    def warmup_bars(self) -> int:
        """需要多少根 bar 暖機（指標穩定前引擎不會呼叫 on_bar）。"""
        return 0

    @abstractmethod
    def on_bar(self, ctx: StrategyContext) -> float:
        """回傳目標曝險（權益倍數，有號）。引擎會在下一根 bar 開盤價執行調倉。"""
        raise NotImplementedError
