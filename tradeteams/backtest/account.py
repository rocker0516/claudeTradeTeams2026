"""永續合約模擬帳戶（USDT 本位線性合約、單一標的、全倉）。

balance   = 已實現的保證金餘額（含已實現損益、手續費、資金費）
equity    = balance + 未實現損益
"""
from __future__ import annotations


class PerpAccount:
    def __init__(self, initial_equity: float):
        self.balance = initial_equity
        self.position = 0.0      # 有號持倉數量（幣本位數量，正=多）
        self.entry_price = 0.0   # 平均進場價（position != 0 時有效）

    def unrealized_pnl(self, price: float) -> float:
        if self.position == 0:
            return 0.0
        return self.position * (price - self.entry_price)

    def equity(self, price: float) -> float:
        return self.balance + self.unrealized_pnl(price)

    def notional(self, price: float) -> float:
        return abs(self.position) * price

    def apply_funding(self, price: float, funding_rate: float) -> float:
        """結算資金費。多頭在費率為正時支付。回傳本次現金流（正=收到）。"""
        if self.position == 0:
            return 0.0
        flow = -self.position * price * funding_rate
        self.balance += flow
        return flow

    def execute(self, qty: float, price: float, fee_rate: float) -> float:
        """以 price 成交有號數量 qty，回傳本次手續費。

        減倉/平倉部分即時實現損益；加倉/反手部分更新平均進場價。
        """
        if qty == 0:
            return 0.0
        fee = abs(qty) * price * fee_rate
        self.balance -= fee

        old = self.position
        new = old + qty

        if old != 0 and (new == 0 or old * new < 0):
            # 全平（可能反手）：實現舊倉全部損益
            self.balance += old * (price - self.entry_price)
            self.entry_price = price if new != 0 else 0.0
        elif old != 0 and abs(new) < abs(old):
            # 減倉：實現被平掉部分的損益
            closed = -qty  # 與 old 同號
            self.balance += closed * (price - self.entry_price)
        elif old != 0:
            # 加倉：更新加權平均進場價
            self.entry_price = (old * self.entry_price + qty * price) / new
        else:
            # 新開倉
            self.entry_price = price

        self.position = new
        return fee

    def liquidation_price(self, maintenance_margin_rate: float) -> float | None:
        """估算強平價：equity <= 維持保證金 的臨界價格。無持倉回傳 None。"""
        if self.position == 0:
            return None
        q = self.position
        # balance + q*(p - entry) = mmr * |q| * p  →  解 p
        mmr = maintenance_margin_rate
        denom = q - mmr * abs(q)
        if denom == 0:
            return None
        p = (q * self.entry_price - self.balance) / denom
        return p if p > 0 else None
