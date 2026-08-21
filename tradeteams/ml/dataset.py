"""特徵矩陣組裝：從特徵管線輸出中挑選「平穩」特徵欄位。

只挑比例/標準化後的特徵，不用價格量級的原始欄位
（如 close、sma_20、macd），避免模型記住價格水位。
"""
from __future__ import annotations

import pandas as pd

# 基礎特徵（build_features 一定會產出）
BASE_FEATURES = [
    "close_vs_sma_20", "close_vs_sma_50", "close_vs_sma_200",
    "rsi_14",
    "ret_1", "ret_4", "ret_24",
    "atr_pct", "rv_24",
    "bb_width", "bb_pct_b",
]

# 有資金費率 / OI 資料時才會存在的特徵
OPTIONAL_FEATURES = [
    "funding_rate", "funding_z", "funding_cum_3d",
    "oi_chg_24", "oi_z",
]


def feature_columns(df: pd.DataFrame) -> list[str]:
    cols = list(BASE_FEATURES)
    cols += [c for c in OPTIONAL_FEATURES if c in df.columns]
    missing = [c for c in BASE_FEATURES if c not in df.columns]
    if missing:
        raise ValueError(f"特徵欄位缺失（要先跑 build_features）: {missing}")
    return cols


def make_dataset(
    df: pd.DataFrame, labels: pd.Series
) -> tuple[pd.DataFrame, pd.Series]:
    """回傳對齊且去除 NaN 的 (X, y)。macd_hist 以價格正規化後加入。"""
    X = df[feature_columns(df)].copy()
    if "macd_hist" in df.columns:
        X["macd_hist_norm"] = df["macd_hist"] / df["close"]

    valid = X.notna().all(axis=1) & labels.notna()
    return X.loc[valid], labels.loc[valid].astype(int)
