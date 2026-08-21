"""回測引擎整合測試（合成資料）。"""
import numpy as np
import pandas as pd
import pytest

from tradeteams.backtest.engine import BacktestEngine
from tradeteams.backtest.types import BacktestConfig, Target
from tradeteams.risk.manager import RiskConfig, RiskManager
from tradeteams.strategy.base import Strategy, StrategyContext
from tradeteams.strategy.examples import BuyAndHold


def make_data(prices: list[float], start="2025-01-01") -> pd.DataFrame:
    idx = pd.date_range(start, periods=len(prices), freq="1h", tz="UTC")
    p = np.array(prices, dtype=float)
    return pd.DataFrame(
        {"open": p, "high": p * 1.001, "low": p * 0.999, "close": p,
         "volume": 1.0, "turnover": p},
        index=idx,
    )


def no_cost_config(**kwargs) -> BacktestConfig:
    return BacktestConfig(taker_fee=0.0, slippage=0.0, apply_funding=False, **kwargs)


def loose_risk() -> RiskManager:
    return RiskManager(RiskConfig(max_exposure=1.0, max_drawdown=0.99, stop_loss_pct=None))


def test_buy_and_hold_tracks_price():
    """無成本下，滿倉做多的報酬應貼近價格報酬。"""
    prices = list(np.linspace(100, 120, 50))
    data = make_data(prices)
    engine = BacktestEngine(no_cost_config(), loose_risk())
    result = engine.run(BuyAndHold(), data)

    # 第 1 根收盤決策、第 2 根開盤進場（價位 = prices[2]）
    expected = 10_000 * (prices[-1] / prices[2])
    assert result.equity_curve.iloc[-1] == pytest.approx(expected, rel=1e-3)
    assert not result.liquidated


def test_funding_reduces_long_pnl():
    """持多倉且費率為正時，權益應少掉資金費。"""
    prices = [100.0] * 30
    data = make_data(prices)
    funding = pd.DataFrame(
        {"funding_rate": [0.001]},
        index=[data.index[10]],
    )
    cfg = BacktestConfig(taker_fee=0.0, slippage=0.0, apply_funding=True)
    result = BacktestEngine(cfg, loose_risk()).run(BuyAndHold(), data, funding)

    assert result.total_funding == pytest.approx(-10.0, rel=1e-6)  # 10000 * 0.001
    assert result.equity_curve.iloc[-1] == pytest.approx(9_990.0, rel=1e-6)


def test_stop_loss_triggers():
    """價格急跌穿過停損價時應以停損出場，而非跌到底。"""
    prices = [100.0] * 5 + [80.0] * 10  # 第 6 根跳空暴跌 20%
    data = make_data(prices)
    risk = RiskManager(RiskConfig(max_exposure=1.0, max_drawdown=0.99, stop_loss_pct=0.05))
    result = BacktestEngine(no_cost_config(), risk).run(BuyAndHold(), data)

    reasons = [t.reason for t in result.trades]
    assert "stop_loss" in reasons


def test_liquidation_on_crash():
    """高槓桿遇暴跌應觸發強平且權益趨近於零。"""

    class MaxLong(Strategy):
        name = "max_long"

        def on_bar(self, ctx: StrategyContext) -> float:
            return 10.0  # 10 倍槓桿

    prices = [100.0] * 3 + [80.0] * 5
    data = make_data(prices)
    risk = RiskManager(RiskConfig(max_exposure=10.0, max_drawdown=0.99, stop_loss_pct=None))
    result = BacktestEngine(no_cost_config(max_leverage=10.0), risk).run(MaxLong(), data)

    assert result.liquidated
    assert result.equity_curve.iloc[-1] < 10_000 * 0.05


def test_drawdown_halt_flattens():
    """回撤超過上限後應平倉停機，之後不再交易。"""
    prices = list(np.linspace(100, 60, 40)) + [60.0] * 20
    data = make_data(prices)
    risk = RiskManager(RiskConfig(max_exposure=1.0, max_drawdown=0.15, stop_loss_pct=None))
    result = BacktestEngine(no_cost_config(), risk).run(BuyAndHold(), data)

    assert result.halted
    reasons = [t.reason for t in result.trades]
    assert "risk_halt" in reasons
    # 停機後倉位為 0 → 權益不再變動
    tail = result.equity_curve.iloc[-10:]
    assert tail.nunique() == 1


class BracketOnce(Strategy):
    """第一根 bar 進場並掛 TP/SL，之後維持倉位。"""

    name = "bracket_once"

    def __init__(self, side=1.0, tp=None, sl=None):
        self.side, self.tp, self.sl = side, tp, sl
        self._fired = False

    def on_bar(self, ctx: StrategyContext):
        if not self._fired:
            self._fired = True
            return Target(exposure=self.side, tp=self.tp, sl=self.sl)
        return Target(exposure=self.side if ctx.position != 0 else 0.0)


def test_take_profit_exits_at_tp_price():
    prices = [100.0] * 5 + [106.0] + [100.0] * 10  # 第 6 根衝過 tp=105
    data = make_data(prices)
    result = BacktestEngine(no_cost_config(), loose_risk()).run(
        BracketOnce(side=1.0, tp=105.0, sl=90.0), data
    )
    tp_trades = [t for t in result.trades if t.reason == "take_profit"]
    assert len(tp_trades) == 1
    assert tp_trades[0].price == pytest.approx(105.0)
    # 出場後不再持倉 → 後面跌回 100 不影響權益
    assert result.equity_curve.iloc[-1] == pytest.approx(
        result.equity_curve.loc[tp_trades[0].ts:].iloc[0], rel=1e-6
    )


def test_bracket_sl_exits_short():
    prices = [100.0] * 5 + [104.0] + [100.0] * 10  # 空單 sl=103 被突破
    data = make_data(prices)
    result = BacktestEngine(no_cost_config(), loose_risk()).run(
        BracketOnce(side=-1.0, tp=90.0, sl=103.0), data
    )
    sl_trades = [t for t in result.trades if t.reason == "stop_loss"]
    assert len(sl_trades) == 1
    assert sl_trades[0].price == pytest.approx(103.0)


def test_bracket_same_bar_sl_wins():
    # 同一根 bar 上下軌都觸及 → 保守判停損先
    prices = [100.0] * 5 + [100.0] + [100.0] * 10
    data = make_data(prices)
    data.iloc[6, data.columns.get_loc("high")] = 110.0
    data.iloc[6, data.columns.get_loc("low")] = 95.0
    result = BacktestEngine(no_cost_config(), loose_risk()).run(
        BracketOnce(side=1.0, tp=105.0, sl=97.0), data
    )
    reasons = [t.reason for t in result.trades]
    assert "stop_loss" in reasons and "take_profit" not in reasons


def test_exposure_clamped_by_risk():
    """策略要求超過 max_exposure 的曝險應被夾住。"""

    class Greedy(Strategy):
        name = "greedy"

        def on_bar(self, ctx: StrategyContext) -> float:
            return 5.0

    prices = [100.0] * 20
    data = make_data(prices)
    risk = RiskManager(RiskConfig(max_exposure=2.0, max_drawdown=0.99, stop_loss_pct=None))
    result = BacktestEngine(no_cost_config(), risk).run(Greedy(), data)

    first = next(t for t in result.trades if t.reason == "signal")
    notional = abs(first.position_after) * first.price
    assert notional == pytest.approx(2.0 * 10_000, rel=0.01)
