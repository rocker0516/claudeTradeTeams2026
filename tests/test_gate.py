"""上線體檢的單元測試。"""
import numpy as np
import pandas as pd

from tradeteams.backtest.types import BacktestConfig
from tradeteams.report.gate import run_gate
from tradeteams.risk.manager import RiskConfig
from tradeteams.strategy.examples import BuyAndHold


def make_data(prices, start="2025-01-01") -> pd.DataFrame:
    idx = pd.date_range(start, periods=len(prices), freq="1h", tz="UTC")
    p = np.array(prices, dtype=float)
    return pd.DataFrame(
        {"open": p, "high": p * 1.001, "low": p * 0.999, "close": p,
         "volume": 1.0, "turnover": p},
        index=idx,
    )


def loose_risk() -> RiskConfig:
    return RiskConfig(max_exposure=1.0, max_drawdown=0.99, stop_loss_pct=None)


def test_gate_passes_on_uptrend():
    """持續上漲 + 滿倉做多：三關都應該 PASS。"""
    data = make_data(np.linspace(100, 200, 300))
    report = run_gate(BuyAndHold, data, risk_config=loose_risk())
    assert report.passed
    assert len(report.checks) == 3
    assert all(c.passed for c in report.checks)


def test_gate_fails_on_downtrend():
    """持續下跌 + 做多：應該 FAIL。"""
    data = make_data(np.linspace(200, 100, 300))
    report = run_gate(BuyAndHold, data, risk_config=loose_risk())
    assert not report.passed
    assert not report.checks[0].passed  # full_cost


def test_gate_holdout_catches_late_failure():
    """前段大漲、末段下跌：full_cost 過但 holdout 要擋下來。"""
    prices = list(np.linspace(100, 300, 300)) + list(np.linspace(300, 250, 130))
    data = make_data(prices)
    report = run_gate(BuyAndHold, data, risk_config=loose_risk())
    by_name = {c.name: c for c in report.checks}
    assert by_name["full_cost"].passed
    assert not by_name["holdout"].passed
    assert not report.passed


def test_gate_cost_stress_kills_marginal_strategy():
    """獲利小於成本壓力增幅的策略：full_cost 過、cost_stress 擋。"""
    # 微幅上漲，讓報酬勉強蓋過 1 倍成本（~0.15%）但蓋不過 1.5 倍（~0.225%）
    data = make_data(np.linspace(100, 100.2, 300))
    config = BacktestConfig(taker_fee=0.001, slippage=0.0005, apply_funding=False)
    report = run_gate(BuyAndHold, data, config=config, risk_config=loose_risk())
    by_name = {c.name: c for c in report.checks}
    assert by_name["full_cost"].passed
    assert not by_name["cost_stress"].passed


def test_gate_report_format():
    data = make_data(np.linspace(100, 200, 300))
    report = run_gate(BuyAndHold, data, risk_config=loose_risk())
    text = report.format()
    assert "PASS" in text
    assert "full_cost" in text and "cost_stress" in text and "holdout" in text
