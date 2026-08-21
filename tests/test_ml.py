"""ML 管線單元測試：標籤正確性、walk-forward 切窗、訊號策略。"""
import numpy as np
import pandas as pd
import pytest

from tradeteams.ml.labels import LabelConfig, triple_barrier_labels
from tradeteams.ml.walkforward import WalkForwardConfig, make_splits
from tradeteams.strategy.base import StrategyContext
from tradeteams.strategy.ml_signal import MLSignalStrategy


def make_df(close, high=None, low=None, atr_pct=0.01) -> pd.DataFrame:
    n = len(close)
    idx = pd.date_range("2025-01-01", periods=n, freq="1h", tz="UTC")
    close = np.array(close, dtype=float)
    return pd.DataFrame(
        {
            "close": close,
            "high": np.array(high, dtype=float) if high is not None else close,
            "low": np.array(low, dtype=float) if low is not None else close,
            "atr_pct": atr_pct,
        },
        index=idx,
    )


# ---- triple-barrier ----

def test_label_up_barrier():
    # atr_pct=0.01, tp=2 → 上軌 102；第 3 根 high 觸及
    df = make_df([100, 100, 100, 103, 100, 100], atr_pct=0.01)
    labels = triple_barrier_labels(df, LabelConfig(horizon=3, tp_atr_mult=2, sl_atr_mult=2))
    assert labels.iloc[0] == 1.0


def test_label_down_barrier():
    df = make_df([100, 100, 97, 100, 100, 100], atr_pct=0.01)
    labels = triple_barrier_labels(df, LabelConfig(horizon=3, tp_atr_mult=2, sl_atr_mult=2))
    assert labels.iloc[0] == -1.0


def test_label_timeout_is_zero():
    df = make_df([100.0] * 10, atr_pct=0.01)
    labels = triple_barrier_labels(df, LabelConfig(horizon=3))
    assert labels.iloc[0] == 0.0


def test_label_ambiguous_same_bar_is_zero():
    # 同一根 bar high 觸上軌、low 觸下軌
    df = make_df(
        close=[100, 100, 100, 100, 100],
        high=[100, 105, 100, 100, 100],
        low=[100, 95, 100, 100, 100],
        atr_pct=0.01,
    )
    labels = triple_barrier_labels(df, LabelConfig(horizon=3, tp_atr_mult=2, sl_atr_mult=2))
    assert labels.iloc[0] == 0.0


def test_label_tail_is_nan():
    df = make_df([100.0] * 10)
    labels = triple_barrier_labels(df, LabelConfig(horizon=4))
    assert labels.iloc[-4:].isna().all()
    assert labels.iloc[:-4].notna().all()


def test_label_first_hit_wins():
    # 先觸下軌再觸上軌 → 應標 -1
    df = make_df([100, 100, 97, 103, 100, 100], atr_pct=0.01)
    labels = triple_barrier_labels(df, LabelConfig(horizon=4, tp_atr_mult=2, sl_atr_mult=2))
    assert labels.iloc[0] == -1.0


# ---- walk-forward 切窗 ----

def test_splits_respect_purge():
    cfg = WalkForwardConfig(train_bars=100, test_bars=50, purge_bars=10)
    splits = make_splits(500, cfg)
    assert splits
    for tr, te in splits:
        assert te.start - tr.stop == 10  # purge 間隔
        assert te.stop <= 500


def test_splits_test_windows_do_not_overlap():
    cfg = WalkForwardConfig(train_bars=100, test_bars=50, purge_bars=10)
    splits = make_splits(500, cfg)
    covered = []
    for _, te in splits:
        covered.extend(range(te.start, te.stop))
    assert len(covered) == len(set(covered))


def test_splits_insufficient_data():
    cfg = WalkForwardConfig(train_bars=1000, test_bars=100, purge_bars=10)
    assert make_splits(500, cfg) == []


# ---- 訊號策略 ----

def _ctx(bar: pd.Series) -> StrategyContext:
    return StrategyContext(
        ts=pd.Timestamp("2025-01-01", tz="UTC"),
        bar=bar, history=pd.DataFrame(), position=0.0, equity=10_000.0,
    )


def test_ml_strategy_threshold_mapping():
    strat = MLSignalStrategy(long_threshold=0.2, short_threshold=-0.2, exposure=1.0)
    assert strat.on_bar(_ctx(pd.Series({"ml_signal": 0.5}))) == 1.0
    assert strat.on_bar(_ctx(pd.Series({"ml_signal": -0.5}))) == -1.0
    assert strat.on_bar(_ctx(pd.Series({"ml_signal": 0.1}))) == 0.0


def test_ml_strategy_nan_signal_is_flat():
    strat = MLSignalStrategy()
    assert strat.on_bar(_ctx(pd.Series({"ml_signal": np.nan}))) == 0.0
    assert strat.on_bar(_ctx(pd.Series({"close": 100.0}))) == 0.0  # 欄位不存在
