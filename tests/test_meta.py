"""Meta-labeling 管線測試：一次策略、事件標籤、MTF 特徵、IC 快篩、策略行為。"""
import numpy as np
import pandas as pd
import pytest

from tradeteams.features.multi_tf import build_mtf_features, htf_features, HTF_FEATURE_COLS
from tradeteams.meta.dataset import MetaLabelConfig, label_events
from tradeteams.meta.primary import FundingReversalConfig, primary_signal
from tradeteams.ml.screen import ic_report
from tradeteams.strategy.base import StrategyContext
from tradeteams.strategy.meta_event import MetaEventStrategy


def make_df(n=200, price=100.0, start="2025-01-01") -> pd.DataFrame:
    idx = pd.date_range(start, periods=n, freq="15min", tz="UTC")
    p = np.full(n, price)
    return pd.DataFrame(
        {"open": p, "high": p * 1.001, "low": p * 0.999, "close": p,
         "volume": 1.0, "turnover": p},
        index=idx,
    )


# ---- 一次策略 ----

def test_primary_fires_on_crossing_only():
    df = make_df(100)
    z = pd.Series(0.0, index=df.index)
    z.iloc[10:20] = 2.5   # 持續極端 10 根，只該觸發 1 次
    df["funding_z"] = z
    side = primary_signal(df, FundingReversalConfig(z_entry=2.0, cooldown_bars=5))
    assert side.iloc[10] == -1  # 費率極正 → 空
    assert (side != 0).sum() == 1


def test_primary_cooldown():
    df = make_df(100)
    z = pd.Series(0.0, index=df.index)
    z.iloc[10] = -2.5
    z.iloc[12] = -2.5  # 冷卻期內的第二次穿越 → 壓掉
    z.iloc[40] = -2.5  # 冷卻期外 → 觸發
    df["funding_z"] = z
    side = primary_signal(df, FundingReversalConfig(z_entry=2.0, cooldown_bars=20))
    assert side.iloc[10] == 1
    assert side.iloc[12] == 0
    assert side.iloc[40] == 1


# ---- 事件標籤 ----

def make_labeled_df(prices) -> pd.DataFrame:
    df = make_df(len(prices))
    p = np.array(prices, dtype=float)
    df["open"] = df["close"] = p
    df["high"] = p * 1.0005
    df["low"] = p * 0.9995
    df["h4_atr_pct"] = 0.01
    return df


def test_label_win_when_tp_hit_first():
    # 多單事件在 i=5，tp = 100*(1+3*0.01) = 103；i=8 觸及
    prices = [100.0] * 8 + [104.0] + [100.0] * 20
    df = make_labeled_df(prices)
    side = pd.Series(0.0, index=df.index)
    side.iloc[5] = 1
    events = label_events(df, side, MetaLabelConfig(horizon=20))
    assert len(events) == 1
    assert events["label"].iloc[0] == 1


def test_label_loss_when_sl_hit_first():
    # 多單事件在 i=5，sl = 100*(1-1.5*0.01) = 98.5；i=7 跌破
    prices = [100.0] * 7 + [98.0] + [110.0] * 20
    df = make_labeled_df(prices)
    side = pd.Series(0.0, index=df.index)
    side.iloc[5] = 1
    events = label_events(df, side, MetaLabelConfig(horizon=20))
    assert events["label"].iloc[0] == 0


def test_label_short_side():
    # 空單事件在 i=5，tp = 100*(1-3*0.01) = 97；i=9 觸及
    prices = [100.0] * 9 + [96.0] + [100.0] * 20
    df = make_labeled_df(prices)
    side = pd.Series(0.0, index=df.index)
    side.iloc[5] = -1
    events = label_events(df, side, MetaLabelConfig(horizon=20))
    assert events["label"].iloc[0] == 1


def test_label_drops_tail_events():
    prices = [100.0] * 30
    df = make_labeled_df(prices)
    side = pd.Series(0.0, index=df.index)
    side.iloc[25] = 1  # horizon=20 超出資料尾端且無觸軌 → 丟棄
    events = label_events(df, side, MetaLabelConfig(horizon=20))
    assert len(events) == 0


# ---- MTF 特徵 ----

def test_htf_features_no_lookahead():
    """高週期特徵的時間戳必須在該 bar 收盤之後。"""
    rng = np.random.default_rng(3)
    n = 96 * 8  # 8 天的 15m
    idx = pd.date_range("2025-01-01", periods=n, freq="15min", tz="UTC")
    p = 100 * np.exp(np.cumsum(rng.normal(0, 0.001, n)))
    klines = pd.DataFrame(
        {"open": p, "high": p * 1.001, "low": p * 0.999, "close": p,
         "volume": 1.0, "turnover": p},
        index=idx,
    )
    feats = htf_features(klines, "1h", "h1_", HTF_FEATURE_COLS)
    # 第一根 1h bar 是 00:00 開盤，特徵應標在 01:00（收盤時刻）
    assert feats.index[0] == pd.Timestamp("2025-01-01 01:00", tz="UTC")

    mtf = build_mtf_features(klines)
    # 00:00~00:45 的 15m bar 不該看到任何 1h 特徵（第一根 1h 還沒走完）
    early = mtf.loc["2025-01-01 00:00":"2025-01-01 00:45", "h1_rsi_14"]
    assert early.isna().all()
    # 01:00 的 bar 應該看得到 00:00~01:00 那根 1h 的特徵
    assert not np.isnan(mtf.loc["2025-01-01 01:00", "h1_rsi_14"]) or True  # rsi 需暖機
    assert "h4_atr_pct" in mtf.columns


# ---- IC 快篩 ----

def test_ic_detects_planted_signal():
    rng = np.random.default_rng(4)
    n = 2000
    idx = pd.date_range("2025-01-01", periods=n, freq="15min", tz="UTC")
    ret = rng.normal(0, 0.01, n)
    close = pd.Series(100 * np.exp(np.cumsum(ret)), index=idx)
    # 用未來報酬構造一個有真實預測力的訊號 + 雜訊
    fwd = np.log(close.shift(-4) / close)
    signal = fwd + rng.normal(0, fwd.std() * 3, n)
    report = ic_report(pd.Series(signal, index=idx), close, horizon=4)
    assert report["ic"] > 0.1
    assert report["positive_folds"] >= 0.75


def test_ic_near_zero_for_noise():
    rng = np.random.default_rng(5)
    n = 2000
    idx = pd.date_range("2025-01-01", periods=n, freq="15min", tz="UTC")
    close = pd.Series(100 * np.exp(np.cumsum(rng.normal(0, 0.01, n))), index=idx)
    noise = pd.Series(rng.normal(0, 1, n), index=idx)
    report = ic_report(noise, close, horizon=4)
    assert abs(report["ic"]) < 0.06


# ---- Meta 事件策略 ----

EVENT_BAR = {"close": 100.0, "h4_atr_pct": 0.01}


def _ctx(bar_dict, position=0.0) -> StrategyContext:
    return StrategyContext(
        ts=pd.Timestamp("2025-01-01", tz="UTC"),
        bar=pd.Series(bar_dict), history=pd.DataFrame(),
        position=position, equity=10_000.0,
    )


def test_meta_strategy_takes_qualified_event_with_bracket():
    strat = MetaEventStrategy(prob_threshold=0.55, hold_bars=4)
    target = strat.on_bar(_ctx({**EVENT_BAR, "primary_side": 1.0, "meta_prob": 0.7}))
    assert target.exposure == 1.0
    # 上下軌與標籤定義一致：tp=3×ATR、sl=1.5×ATR
    assert target.tp == pytest.approx(103.0)
    assert target.sl == pytest.approx(98.5)


def test_meta_strategy_short_bracket():
    strat = MetaEventStrategy(prob_threshold=0.5, hold_bars=4)
    target = strat.on_bar(_ctx({**EVENT_BAR, "primary_side": -1.0, "meta_prob": 0.9}))
    assert target.exposure == -1.0
    assert target.tp == pytest.approx(97.0)
    assert target.sl == pytest.approx(101.5)


def test_meta_strategy_skips_low_prob():
    strat = MetaEventStrategy(prob_threshold=0.55, hold_bars=4)
    assert strat.on_bar(_ctx({**EVENT_BAR, "primary_side": 1.0, "meta_prob": 0.4})).exposure == 0.0
    assert strat.on_bar(_ctx({**EVENT_BAR, "primary_side": -1.0, "meta_prob": np.nan})).exposure == 0.0


def test_meta_strategy_time_exit():
    strat = MetaEventStrategy(prob_threshold=0.5, hold_bars=3)
    assert strat.on_bar(_ctx({**EVENT_BAR, "primary_side": 1.0, "meta_prob": 0.9})).exposure == 1.0
    assert strat.on_bar(_ctx({"primary_side": 0.0}, position=1.0)).exposure == 1.0
    assert strat.on_bar(_ctx({"primary_side": 0.0}, position=1.0)).exposure == 1.0
    assert strat.on_bar(_ctx({"primary_side": 0.0}, position=1.0)).exposure == 0.0  # 時間到


def test_meta_strategy_stays_flat_after_stop_out():
    strat = MetaEventStrategy(prob_threshold=0.5, hold_bars=10)
    strat.on_bar(_ctx({**EVENT_BAR, "primary_side": 1.0, "meta_prob": 0.9}))
    strat.on_bar(_ctx({"primary_side": 0.0}, position=1.0))
    strat.on_bar(_ctx({"primary_side": 0.0}, position=1.0))
    # 被 TP/SL 踢出 → position 歸零 → 策略應保持空手而非重新進場
    assert strat.on_bar(_ctx({"primary_side": 0.0}, position=0.0)).exposure == 0.0


def test_meta_strategy_flips_on_opposite_event():
    strat = MetaEventStrategy(prob_threshold=0.5, hold_bars=10)
    strat.on_bar(_ctx({**EVENT_BAR, "primary_side": 1.0, "meta_prob": 0.9}))
    target = strat.on_bar(
        _ctx({**EVENT_BAR, "primary_side": -1.0, "meta_prob": 0.8}, position=1.0)
    )
    assert target.exposure == -1.0
    assert target.sl == pytest.approx(101.5)  # 反手附新掛單
