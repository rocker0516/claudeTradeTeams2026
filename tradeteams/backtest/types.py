"""回測引擎的設定與紀錄資料結構。"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd


@dataclass
class BacktestConfig:
    initial_equity: float = 10_000.0     # USDT
    taker_fee: float = 0.00055           # Bybit 一般 taker 費率 0.055%
    slippage: float = 0.0002             # 單邊滑價 0.02%
    max_leverage: float = 3.0            # 曝險上限（權益倍數）
    maintenance_margin_rate: float = 0.005  # 維持保證金率 0.5%
    liquidation_penalty: float = 0.005   # 強平額外損失（吃掉維持保證金）
    apply_funding: bool = True
    # 再平衡帶：調倉量名目值小於權益的此比例就不動作，
    # 避免持倉期間因權益微變而每根 bar 付手續費微調（目標歸零時不受限）
    rebalance_band: float = 0.02


@dataclass
class Target:
    """策略的目標倉位，可附帶 TP/SL 掛單價（絕對價格）。

    策略回傳純 float 時等同 Target(exposure=f)（不帶掛單）。
    tp/sl 只在「該次調倉實際成交」時生效並取代舊掛單；
    持倉期間回傳不帶 tp/sl 的 Target 不會清掉現有掛單。
    """

    exposure: float
    tp: float | None = None
    sl: float | None = None


@dataclass
class Trade:
    """一次倉位調整（開/加/減/平/反手/強平/停損）。"""

    ts: pd.Timestamp
    price: float
    qty: float          # 有號成交量（正=買、負=賣）
    fee: float
    reason: str         # "signal" / "stop_loss" / "liquidation" / "risk_halt"
    position_after: float
    equity_after: float


@dataclass
class BacktestResult:
    equity_curve: pd.Series
    trades: list[Trade]
    total_fees: float
    total_funding: float    # 正=累計收到的資金費、負=累計支付
    liquidated: bool
    halted: bool            # 是否觸發回撤熔斷停機
    config: BacktestConfig = field(repr=False, default_factory=BacktestConfig)

    @property
    def trades_frame(self) -> pd.DataFrame:
        return pd.DataFrame([t.__dict__ for t in self.trades])
