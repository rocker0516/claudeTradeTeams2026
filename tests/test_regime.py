"""Regime 層測試：proxy 分類器、快取、LLM 分類器（fake client）、策略過濾。"""
import json

import numpy as np
import pandas as pd
import pytest

from tradeteams.regime.base import Regime, RegimeClassifier
from tradeteams.regime.llm_regime import LLMRegimeClassifier
from tradeteams.regime.proxy import ProxyRegimeClassifier
from tradeteams.regime.store import RegimeStore
from tradeteams.strategy.base import StrategyContext
from tradeteams.strategy.ml_signal import MLSignalStrategy


def make_df(prices, start="2025-01-01") -> pd.DataFrame:
    idx = pd.date_range(start, periods=len(prices), freq="1h", tz="UTC")
    p = np.array(prices, dtype=float)
    return pd.DataFrame(
        {"open": p, "high": p * 1.001, "low": p * 0.999, "close": p, "volume": 1.0},
        index=idx,
    )


# ---- Proxy 分類器 ----

def test_proxy_uptrend_detected():
    prices = np.linspace(100, 200, 500)
    clf = ProxyRegimeClassifier(trend_window=50, vol_rank_window=100, high_risk_pctl=0.999)
    labels = clf.classify(make_df(prices))
    assert labels.iloc[-1] == Regime.TREND_UP.value


def test_proxy_downtrend_detected():
    # 等比下跌（對數報酬固定），避免等差下跌造成波動率遞增被判成 high_risk
    prices = 200 * np.exp(np.linspace(0, -0.7, 500))
    clf = ProxyRegimeClassifier(trend_window=50, vol_rank_window=100, high_risk_pctl=0.999)
    labels = clf.classify(make_df(prices))
    assert labels.iloc[-1] == Regime.TREND_DOWN.value


def test_proxy_high_risk_on_vol_spike():
    rng = np.random.default_rng(1)
    calm = 100 + np.cumsum(rng.normal(0, 0.05, 400))
    wild = calm[-1] + np.cumsum(rng.normal(0, 5.0, 50))
    clf = ProxyRegimeClassifier(trend_window=50, vol_window=12, vol_rank_window=200)
    labels = clf.classify(make_df(np.concatenate([calm, wild])))
    assert (labels.iloc[-20:] == Regime.HIGH_RISK.value).any()


def test_proxy_no_lookahead():
    rng = np.random.default_rng(2)
    prices = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, 500)))
    df = make_df(prices)
    clf = ProxyRegimeClassifier(trend_window=50, vol_rank_window=100)
    full = clf.classify(df)
    truncated = clf.classify(df.iloc[:300])
    pd.testing.assert_series_equal(full.iloc[:300], truncated)


# ---- 快取 ----

class CountingClassifier(RegimeClassifier):
    """記錄呼叫次數與拿到的 known，驗證快取行為。"""
    name = "counting"

    def __init__(self):
        self.calls = 0
        self.last_known = None

    def classify(self, df, known=None):
        self.calls += 1
        self.last_known = known
        return pd.Series("range", index=df.index, name="regime")


def test_store_caches_and_skips_recompute(tmp_path):
    df = make_df(np.linspace(100, 110, 50))
    store = RegimeStore(tmp_path)
    clf = CountingClassifier()

    first = store.get_or_compute(clf, df, "BTCUSDT", "60")
    assert clf.calls == 1
    assert len(first) == len(df)

    # 第二次：全部命中快取，分類器不應被呼叫
    second = store.get_or_compute(clf, df, "BTCUSDT", "60")
    assert clf.calls == 1
    pd.testing.assert_series_equal(
        first, second, check_names=False, check_freq=False
    )


def test_store_passes_known_for_incremental(tmp_path):
    df = make_df(np.linspace(100, 110, 50))
    store = RegimeStore(tmp_path)
    clf = CountingClassifier()
    store.get_or_compute(clf, df, "BTCUSDT", "60")

    # 加長資料 → 應再呼叫一次，且把舊標籤透過 known 傳入
    df2 = make_df(np.linspace(100, 120, 80))
    store.get_or_compute(clf, df2, "BTCUSDT", "60")
    assert clf.calls == 2
    assert clf.last_known is not None
    assert len(clf.last_known) == 50


# ---- LLM 分類器（fake client） ----

class FakeContent:
    type = "text"

    def __init__(self, text):
        self.text = text


class FakeResponse:
    stop_reason = "end_turn"

    def __init__(self, text):
        self.content = [FakeContent(text)]


class FakeMessages:
    def __init__(self):
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        # 從 prompt 表格中抓出所有日期，全部回 trend_up
        prompt = kwargs["messages"][0]["content"]
        dates = sorted(set(
            word for word in prompt.split() if word.startswith("2025-")
        ))
        labels = [{"date": d[:10], "regime": "trend_up"} for d in dates]
        return FakeResponse(json.dumps({"labels": labels}))


class FakeClient:
    def __init__(self):
        self.messages = FakeMessages()


def test_llm_classifier_labels_apply_next_day():
    df = make_df([100.0] * 96)  # 4 天（UTC），每天 24 根
    fake = FakeClient()
    clf = LLMRegimeClassifier(client=fake, batch_days=30)
    labels = clf.classify(df)

    # 第 1 天的 bar 沒有前一天的決策 → NaN；第 2 天起套用前一天的標籤
    day1 = labels.loc["2025-01-01"]
    day2 = labels.loc["2025-01-02"]
    assert day1.isna().all()
    assert (day2 == "trend_up").all()
    assert len(fake.messages.calls) == 1


def test_llm_classifier_skips_known_days():
    df = make_df([100.0] * 96)
    fake = FakeClient()
    clf = LLMRegimeClassifier(client=fake, batch_days=30)
    first = clf.classify(df)

    # 把第一次的結果當快取傳回去：只有「最後一天」的決策需要補算
    # （它套用在資料範圍之後的 bar 上，快取裡沒有對應 bar），其餘日期跳過
    clf2 = LLMRegimeClassifier(client=fake, batch_days=30)
    second = clf2.classify(df, known=first.dropna())
    assert len(fake.messages.calls) == 2
    pd.testing.assert_series_equal(
        first.dropna(), second.dropna(), check_freq=False
    )


# ---- 策略 regime 過濾 ----

def _ctx(bar_dict) -> StrategyContext:
    return StrategyContext(
        ts=pd.Timestamp("2025-01-01", tz="UTC"),
        bar=pd.Series(bar_dict), history=pd.DataFrame(),
        position=0.0, equity=10_000.0,
    )


def test_strategy_blocks_high_risk():
    strat = MLSignalStrategy()
    assert strat.on_bar(_ctx({"ml_signal": 0.9, "regime": "high_risk"})) == 0.0
    assert strat.on_bar(_ctx({"ml_signal": 0.9, "regime": "trend_up"})) == 1.0


def test_strategy_directional_gating():
    strat = MLSignalStrategy(long_regimes=["trend_up"], short_regimes=["trend_down"])
    assert strat.on_bar(_ctx({"ml_signal": 0.9, "regime": "trend_up"})) == 1.0
    assert strat.on_bar(_ctx({"ml_signal": 0.9, "regime": "range"})) == 0.0
    assert strat.on_bar(_ctx({"ml_signal": -0.9, "regime": "trend_down"})) == -1.0
    assert strat.on_bar(_ctx({"ml_signal": -0.9, "regime": "trend_up"})) == 0.0


def test_strategy_nan_regime_unrestricted():
    strat = MLSignalStrategy(long_regimes=["trend_up"])
    assert strat.on_bar(_ctx({"ml_signal": 0.9, "regime": np.nan})) == 1.0
    assert strat.on_bar(_ctx({"ml_signal": 0.9})) == 1.0  # 欄位不存在
