"""引擎驗證用的簡單範例策略。

這些不是正式交易策略，只用來確認回測引擎、風控與報告端到端可以跑通。
"""
from __future__ import annotations

from .base import Strategy, StrategyContext


class BuyAndHold(Strategy):
    """永遠滿倉做多，用來核對引擎損益是否貼近現貨報酬減去成本。"""

    name = "buy_and_hold"

    def on_bar(self, ctx: StrategyContext) -> float:
        return 1.0


class MACross(Strategy):
    """雙均線交叉：快線在慢線上方做多、下方做空。"""

    name = "ma_cross"

    def __init__(self, fast: int = 20, slow: int = 50, exposure: float = 1.0):
        self.fast = fast
        self.slow = slow
        self.exposure = exposure

    def warmup_bars(self) -> int:
        return self.slow

    def on_bar(self, ctx: StrategyContext) -> float:
        closes = ctx.history["close"]
        fast_ma = closes.iloc[-self.fast:].mean()
        slow_ma = closes.iloc[-self.slow:].mean()
        if fast_ma > slow_ma:
            return self.exposure
        if fast_ma < slow_ma:
            return -self.exposure
        return 0.0
