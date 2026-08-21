"""指標計算的基本正確性與無前視檢查。"""
import numpy as np
import pandas as pd

from tradeteams.features import indicators as ind
from tradeteams.features.pipeline import build_features


def make_close(n=300, seed=7) -> pd.Series:
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2025-01-01", periods=n, freq="1h", tz="UTC")
    return pd.Series(100 * np.exp(np.cumsum(rng.normal(0, 0.01, n))), index=idx)


def test_sma_matches_manual():
    close = make_close()
    assert ind.sma(close, 5).iloc[10] == close.iloc[6:11].mean()


def test_rsi_bounds():
    close = make_close()
    rsi = ind.rsi(close).dropna()
    assert rsi.between(0, 100).all()


def test_indicators_no_lookahead():
    """截斷未來資料後，過去的指標值必須完全相同。"""
    close = make_close()
    full = ind.ema(close, 20)
    truncated = ind.ema(close.iloc[:200], 20)
    pd.testing.assert_series_equal(full.iloc[:200], truncated)


def test_build_features_no_lookahead():
    close = make_close()
    df = pd.DataFrame(
        {"open": close, "high": close * 1.001, "low": close * 0.999,
         "close": close, "volume": 1.0, "turnover": close}
    )
    full = build_features(df)
    truncated = build_features(df.iloc[:200])
    pd.testing.assert_frame_equal(full.iloc[:200], truncated)


def test_atr_positive():
    close = make_close()
    atr = ind.atr(close * 1.001, close * 0.999, close).dropna()
    assert (atr > 0).all()
