"""微結構特徵單元測試(合成 tick,不碰網路)。"""
import numpy as np
import pandas as pd

from tradeteams.hf.micro import build_micro_features, build_second_bars, fwd_return_bp


def _ticks(n=600, start=1_700_000_000.0):
    rng = np.random.default_rng(7)
    ts = start + np.sort(rng.uniform(0, n // 2, n))  # ~2 筆/秒
    return pd.DataFrame({
        "timestamp": ts,
        "side": rng.choice(["buy", "sell"], n),
        "price": 100 + np.cumsum(rng.normal(0, 0.01, n)),
        "size": rng.exponential(0.1, n),
    })


class TestSecondBars:
    def test_equidistant_and_filled(self):
        bars = build_second_bars(_ticks())
        assert (bars.index.to_series().diff().dropna() == pd.Timedelta("1s")).all()
        assert bars["close"].notna().all()
        assert (bars["buy_vol"] >= 0).all()

    def test_volume_conservation(self):
        t = _ticks()
        bars = build_second_bars(t)
        assert np.isclose(
            bars["buy_vol"].sum() + bars["sell_vol"].sum(), t["size"].sum()
        )

    def test_empty_seconds_zero_volume(self):
        t = pd.DataFrame({
            "timestamp": [100.0, 105.0],
            "side": ["buy", "sell"],
            "price": [100.0, 101.0],
            "size": [1.0, 2.0],
        })
        bars = build_second_bars(t)
        assert len(bars) == 6
        assert bars["n_trades"].iloc[1:5].sum() == 0
        assert bars["close"].iloc[2] == 100.0  # ffill


class TestFeaturesNoLookahead:
    def test_features_only_use_past(self):
        # 把未來一半的成交全部改成極端買方,特徵在前半不得改變
        t = _ticks()
        bars = build_second_bars(t)
        f1 = build_micro_features(bars)
        cut = len(bars) // 2
        bars2 = bars.copy()
        bars2.iloc[cut:, bars2.columns.get_loc("buy_vol")] = 99.0
        f2 = build_micro_features(bars2)
        pd.testing.assert_frame_equal(f1.iloc[: cut - 1], f2.iloc[: cut - 1])

    def test_fwd_return_is_forward(self):
        bars = build_second_bars(_ticks())
        fwd = fwd_return_bp(bars, 5)
        c = bars["close"]
        expected = (c.iloc[10 + 5] / c.iloc[10] - 1) * 1e4
        assert np.isclose(fwd.iloc[10], expected)
        assert fwd.iloc[-5:].isna().all()  # 尾端沒有未來 → NaN
