"""風控模組：確定性硬規則，位在策略與引擎之間。

策略輸出的目標曝險一律先經過 RiskManager 才會被執行。
規則不交給 ML/LLM——這一層必須可預期、可驗證。
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class RiskConfig:
    max_exposure: float = 1.0        # 曝險上限（權益倍數，雙向適用）
    max_drawdown: float = 0.25       # 權益自高點回撤超過此值 → 熔斷停機
    stop_loss_pct: float | None = 0.05   # 單筆停損：價格對進場價不利變動比例，None 停用


class RiskManager:
    def __init__(self, config: RiskConfig | None = None):
        self.config = config or RiskConfig()
        self.peak_equity = 0.0
        self.halted = False

    def update_equity(self, equity: float) -> None:
        """每根 bar 收盤呼叫，更新高點並檢查回撤熔斷。"""
        self.peak_equity = max(self.peak_equity, equity)
        if self.peak_equity > 0:
            drawdown = 1 - equity / self.peak_equity
            if drawdown >= self.config.max_drawdown:
                self.halted = True

    def adjust_target(self, target: float) -> float:
        """夾住策略的目標曝險；熔斷後一律回傳 0（空手停機）。"""
        if self.halted:
            return 0.0
        cap = self.config.max_exposure
        return max(-cap, min(cap, target))

    def stop_price(self, entry_price: float, position: float) -> float | None:
        """回傳目前持倉的停損觸發價，未啟用或空手回傳 None。"""
        pct = self.config.stop_loss_pct
        if pct is None or position == 0:
            return None
        if position > 0:
            return entry_price * (1 - pct)
        return entry_price * (1 + pct)
