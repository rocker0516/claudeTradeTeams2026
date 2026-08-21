"""Meta-labeling 事件策略。

消費兩個預先算好的欄位：
    primary_side  一次策略事件（+1/-1/0，純規則）
    meta_prob     ML 給的 P(這筆會賺)（只在 walk-forward test 窗的事件上有值）

出場邏輯與事件標籤定義完全一致（同一組 ATR 上下軌 + 時間到期）：
    進場時掛 tp = entry*(1 + side*tp_atr_mult*atr)
           sl = entry*(1 - side*sl_atr_mult*atr)
    由回測引擎盤中觸價執行；horizon 根 bar 內沒觸軌就時間出場。
"""
from __future__ import annotations

import numpy as np

from ..backtest.types import Target
from .base import Strategy, StrategyContext


class MetaEventStrategy(Strategy):
    name = "meta_event"

    def __init__(
        self,
        prob_threshold: float = 0.55,
        hold_bars: int = 96,
        exposure: float = 1.0,
        tp_atr_mult: float = 3.0,
        sl_atr_mult: float = 1.5,
        atr_col: str = "h4_atr_pct",
    ):
        self.prob_threshold = prob_threshold
        self.hold_bars = hold_bars
        self.exposure = exposure
        self.tp_atr_mult = tp_atr_mult
        self.sl_atr_mult = sl_atr_mult
        self.atr_col = atr_col
        self._target = 0.0
        self._bars_left = 0

    def on_bar(self, ctx: StrategyContext) -> Target:
        side = ctx.bar.get("primary_side", 0.0)
        prob = ctx.bar.get("meta_prob", np.nan)
        atr = ctx.bar.get(self.atr_col, np.nan)

        if (
            side != 0
            and not np.isnan(prob)
            and prob >= self.prob_threshold
            and not np.isnan(atr)
            and atr > 0
        ):
            self._target = float(side) * self.exposure
            self._bars_left = self.hold_bars
            entry = float(ctx.bar["close"])
            return Target(
                exposure=self._target,
                tp=entry * (1 + side * self.tp_atr_mult * atr),
                sl=entry * (1 - side * self.sl_atr_mult * atr),
            )

        if self._target != 0.0:
            # 被引擎 TP/SL 或風控踢出（進場執行後 position 應為非 0）→ 保持空手
            if self._bars_left < self.hold_bars - 1 and ctx.position == 0:
                self._target = 0.0
                return Target(0.0)
            self._bars_left -= 1
            if self._bars_left <= 0:
                self._target = 0.0
        return Target(self._target)
