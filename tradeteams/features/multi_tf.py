"""多時間框架特徵：15m 主表 + 1h/4h 高階脈絡特徵。

防前視的關鍵：高週期特徵的時間戳從「bar 開盤時間」移到「bar 收盤時間」
再做 merge_asof 向後對齊——15m 的每根 bar 只看得到已經走完的高週期 bar。
"""
from __future__ import annotations

import pandas as pd

from .pipeline import build_features, merge_market_data

RESAMPLE_AGG = {
    "open": "first", "high": "max", "low": "min",
    "close": "last", "volume": "sum", "turnover": "sum",
}


def resample_klines(klines: pd.DataFrame, rule: str) -> pd.DataFrame:
    """把低週期 K 線聚合成高週期（如 15min → 1h/4h）。"""
    out = klines.resample(rule).agg(RESAMPLE_AGG).dropna(subset=["open"])
    return out


def htf_features(
    klines: pd.DataFrame, rule: str, prefix: str,
    feature_cols: list[str],
) -> pd.DataFrame:
    """在高週期上算特徵，時間戳移到 bar 收盤，回傳帶前綴的特徵表。"""
    htf = resample_klines(klines, rule)
    feats = build_features(htf)[feature_cols]
    # bar 開盤時間 → 收盤時間：這根 bar 的特徵要等它走完才「已知」
    feats = feats.copy()
    feats.index = feats.index + pd.tseries.frequencies.to_offset(rule)
    return feats.add_prefix(prefix)


# 高週期只取「脈絡型」特徵（趨勢位置、波動、動能），不重複微觀特徵
HTF_FEATURE_COLS = [
    "close_vs_sma_20", "close_vs_sma_50", "close_vs_sma_200",
    "rsi_14", "ret_24", "atr_pct", "rv_24", "bb_width", "bb_pct_b",
]


def build_mtf_features(
    klines_15m: pd.DataFrame,
    funding: pd.DataFrame | None = None,
    open_interest: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """15m 主表特徵 + 1h/4h 脈絡特徵 + 資金費率/OI，全部向後對齊。"""
    base = build_features(merge_market_data(klines_15m, funding, open_interest))

    for rule, prefix in (("1h", "h1_"), ("4h", "h4_")):
        feats = htf_features(klines_15m, rule, prefix, HTF_FEATURE_COLS)
        base = pd.merge_asof(
            base, feats, left_index=True, right_index=True, direction="backward"
        )
    return base


def mtf_feature_columns(df: pd.DataFrame) -> list[str]:
    """meta 模型使用的特徵欄位：15m 平穩特徵 + 高週期脈絡特徵。"""
    from ..ml.dataset import BASE_FEATURES, OPTIONAL_FEATURES

    cols = list(BASE_FEATURES)
    cols += [c for c in OPTIONAL_FEATURES if c in df.columns]
    cols += [c for c in df.columns if c.startswith(("h1_", "h4_"))]
    return cols
