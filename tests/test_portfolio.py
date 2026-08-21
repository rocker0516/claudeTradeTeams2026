"""組合層測試：遲滯權重構建、組合回測數學、pooled 資料集。"""
import numpy as np
import pandas as pd
import pytest

from tradeteams.backtest.portfolio import PortfolioConfig, run_portfolio
from tradeteams.ml.pooled import make_pooled_dataset
from tradeteams.portfolio.construct import hysteresis_weights


def ts_index(n, freq="4h"):
    return pd.date_range("2025-01-01", periods=n, freq=freq, tz="UTC")


# ---- 遲滯權重 ----

def make_scores(rows, symbols):
    return pd.DataFrame(rows, index=ts_index(len(rows)), columns=symbols)


def test_weights_dollar_neutral():
    syms = list("ABCDEFGH")
    scores = make_scores([[8, 7, 6, 5, 4, 3, 2, 1]], syms)
    w = hysteresis_weights(scores, top_q=0.25, exit_q=0.45, gross=1.0, min_coins=4)
    row = w.iloc[0]
    assert row.sum() == pytest.approx(0.0)          # dollar-neutral
    assert row.abs().sum() == pytest.approx(1.0)    # gross = 1
    assert row["A"] > 0 and row["H"] < 0


def test_weights_hysteresis_keeps_member():
    syms = list("ABCDEFGH")
    # t0: A 最強進多頭；t1: A 排名滑到中上（pct≈0.71，仍 > 1-exit_q=0.55）→ 應留任
    scores = make_scores(
        [[8, 7, 6, 5, 4, 3, 2, 1],
         [6, 8, 7, 5, 4, 3, 2, 1]],
        syms,
    )
    w = hysteresis_weights(scores, top_q=0.25, exit_q=0.45, min_coins=4)
    assert w.iloc[1]["A"] > 0  # 沒被踢出


def test_weights_exit_when_below_band():
    syms = list("ABCDEFGH")
    # t1: A 掉到最弱 → 跌破 exit band，且進了空頭名單
    scores = make_scores(
        [[8, 7, 6, 5, 4, 3, 2, 1],
         [0, 8, 7, 6, 5, 4, 3, 2]],
        syms,
    )
    w = hysteresis_weights(scores, top_q=0.25, exit_q=0.45, min_coins=4)
    assert w.iloc[1]["A"] < 0


def test_weights_zero_when_too_few_coins():
    syms = list("ABCD")
    scores = make_scores([[4, 3, np.nan, np.nan]], syms)
    w = hysteresis_weights(scores, min_coins=6)
    assert (w.iloc[0] == 0).all()


# ---- 組合回測 ----

def test_portfolio_return_math():
    idx = ts_index(4, freq="15min")
    closes = pd.DataFrame(
        {"A": [100, 100, 110, 110], "B": [100, 100, 95, 95]}, index=idx, dtype=float
    )
    # t1 決策：多 A 空 B（各 0.5）→ t2 生效；之後無新決策（持倉不動）
    weights = pd.DataFrame([[0.5, -0.5]], index=[idx[1]], columns=["A", "B"])
    cfg = PortfolioConfig(taker_fee=0.0, slippage=0.0, apply_funding=False)
    result = run_portfolio(closes, weights, None, cfg)
    # t2: A +10%、B -5% → 組合 = 0.5*0.10 + (-0.5)*(-0.05) = +7.5%
    assert result.equity_curve.iloc[-1] == pytest.approx(10_000 * 1.075)


def test_portfolio_costs_on_turnover():
    idx = ts_index(3, freq="15min")
    closes = pd.DataFrame({"A": [100.0] * 3, "B": [100.0] * 3}, index=idx)
    weights = pd.DataFrame([[0.5, -0.5]], index=[idx[0]], columns=["A", "B"])
    cfg = PortfolioConfig(taker_fee=0.001, slippage=0.0, apply_funding=False)
    result = run_portfolio(closes, weights, None, cfg)
    # 建倉 turnover = 1.0 → 成本 0.1%
    assert result.equity_curve.iloc[-1] == pytest.approx(10_000 * (1 - 0.001), rel=1e-6)


def test_portfolio_funding_direction():
    idx = ts_index(6, freq="15min")
    closes = pd.DataFrame({"A": [100.0] * 6}, index=idx)
    weights = pd.DataFrame([[1.0]], index=[idx[0]], columns=["A"])
    funding = {"A": pd.DataFrame({"funding_rate": [0.001]}, index=[idx[3]])}
    cfg = PortfolioConfig(taker_fee=0.0, slippage=0.0, apply_funding=True)
    result = run_portfolio(closes, weights, funding, cfg)
    # 滿倉多 + 正費率 → 支付 0.1%
    assert result.equity_curve.iloc[-1] == pytest.approx(10_000 * (1 - 0.001), rel=1e-6)


def test_portfolio_maker_mix_cheaper_than_taker():
    idx = ts_index(3, freq="15min")
    closes = pd.DataFrame({"A": [100.0] * 3, "B": [100.0] * 3}, index=idx)
    weights = pd.DataFrame([[0.5, -0.5]], index=[idx[0]], columns=["A", "B"])

    taker = run_portfolio(closes, weights, None, PortfolioConfig(
        taker_fee=0.00055, slippage=0.0003, apply_funding=False))
    maker = run_portfolio(closes, weights, None, PortfolioConfig(
        taker_fee=0.00055, slippage=0.0003, apply_funding=False,
        execution="maker_mix", maker_fee=0.0002,
        maker_fill_ratio=0.7, adverse_selection=0.0001))

    # maker_mix 成本率 = 0.7*(0.0002+0.0001) + 0.3*(0.00055+0.0003) = 0.000465
    expected = 10_000 * (1 - 1.0 * 0.000465)
    assert maker.equity_curve.iloc[-1] == pytest.approx(expected, rel=1e-6)
    assert maker.equity_curve.iloc[-1] > taker.equity_curve.iloc[-1]


# ---- pooled 資料集 ----

def test_pooled_dataset_demeaned():
    idx = pd.date_range("2025-01-01", periods=400, freq="15min", tz="UTC")
    rng = np.random.default_rng(7)
    frames = {}
    for s in ["A", "B", "C", "D", "E", "F"]:
        close = pd.Series(100 * np.exp(np.cumsum(rng.normal(0, 0.01, 400))), index=idx)
        frames[s] = pd.DataFrame({
            "close": close,
            "mom_24h": rng.normal(0, 1, 400),
            "funding_z": rng.normal(0, 1, 400),
        }, index=idx)
    ds = make_pooled_dataset(frames, features=["mom_24h", "funding_z"],
                             horizon=8, sample_every=4)
    # 每個時點的 y 橫斷面平均應為 0（demeaned）
    by_ts = ds["y"].groupby(level="ts").mean()
    assert by_ts.abs().max() < 1e-10
