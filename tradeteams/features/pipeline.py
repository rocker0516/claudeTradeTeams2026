"""特徵管線：合併 K 線 / 資金費率 / 未平倉量，產出特徵 DataFrame。

合併時一律用 merge_asof 向後對齊（backward），確保每根 bar 只看得到
當下已發生的資料，避免前視偏差。
"""
from __future__ import annotations

import pandas as pd

from . import indicators as ind


def merge_market_data(
    klines: pd.DataFrame,
    funding: pd.DataFrame | None = None,
    open_interest: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """以 K 線為主表，把資金費率與 OI 對齊到每根 bar 上。"""
    df = klines.copy()
    if funding is not None and not funding.empty:
        df = pd.merge_asof(
            df, funding, left_index=True, right_index=True, direction="backward"
        )
    if open_interest is not None and not open_interest.empty:
        df = pd.merge_asof(
            df, open_interest, left_index=True, right_index=True, direction="backward"
        )
    return df


def build_features(df: pd.DataFrame) -> pd.DataFrame:
    """從合併後的市場資料產出基礎特徵集。

    這裡是通用基礎特徵；ML 策略之後可以在自己的模組再疊加。
    """
    out = df.copy()
    close, high, low = out["close"], out["high"], out["low"]

    # 趨勢
    for w in (20, 50, 200):
        out[f"sma_{w}"] = ind.sma(close, w)
        out[f"close_vs_sma_{w}"] = close / out[f"sma_{w}"] - 1
    out = pd.concat([out, ind.macd(close)], axis=1)

    # 動能 / 震盪
    out["rsi_14"] = ind.rsi(close, 14)
    for p in (1, 4, 24):
        out[f"ret_{p}"] = ind.log_returns(close, p)

    # 波動
    out["atr_14"] = ind.atr(high, low, close, 14)
    out["atr_pct"] = out["atr_14"] / close
    out["rv_24"] = ind.realized_volatility(close, 24)
    out = pd.concat([out, ind.bollinger(close)], axis=1)

    # 資金費率特徵
    if "funding_rate" in out.columns:
        out["funding_z"] = ind.zscore(out["funding_rate"], 90)
        out["funding_cum_3d"] = out["funding_rate"].rolling(9).sum()

    # 未平倉量特徵
    if "open_interest" in out.columns:
        out["oi_chg_24"] = out["open_interest"].pct_change(24)
        out["oi_z"] = ind.zscore(out["open_interest"], 96)

    return out
