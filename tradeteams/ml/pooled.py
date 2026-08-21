"""Pooled 橫斷面模型：12 幣樣本合併訓練，預測「未來相對報酬」。

資料形狀：每 sample_every 根 bar 取一個時點，每時點每幣一筆樣本，
目標 = 該幣未來 horizon 報酬減去當時點幣池平均（demeaned）。
walk-forward 以「時點」為單位切窗，train/test 之間 purge 掉
horizon 對應的時點數，避免標籤重疊洩漏。
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd
from lightgbm import LGBMRegressor

POOLED_FEATURES = [
    "mom_24h", "mom_72h", "retail_ratio_z", "whale_retail_div",
    "taker_z", "funding_z", "oi_flush_z", "top_ratio_z",
]


def pooled_model() -> LGBMRegressor:
    return LGBMRegressor(
        n_estimators=300,
        learning_rate=0.05,
        num_leaves=31,
        max_depth=6,
        min_child_samples=200,
        subsample=0.8,
        subsample_freq=1,
        colsample_bytree=0.8,
        reg_lambda=1.0,
        verbose=-1,
    )


def make_pooled_dataset(
    frames: dict[str, pd.DataFrame],
    features: list[str] | None = None,
    horizon: int = 96,
    sample_every: int = 16,
) -> pd.DataFrame:
    """回傳 long 格式：MultiIndex(ts, symbol)，欄位 = 特徵 + y（demeaned 未來報酬）。"""
    features = features or POOLED_FEATURES
    common = None
    for f in frames.values():
        common = f.index if common is None else common.union(f.index)
    sampled = common[::sample_every]

    fwd_wide = pd.DataFrame({
        s: np.log(f["close"].shift(-horizon) / f["close"]).reindex(common)
        for s, f in frames.items()
    }).loc[sampled]
    y_wide = fwd_wide.sub(fwd_wide.mean(axis=1), axis=0)

    parts = []
    for s, f in frames.items():
        cols = [c for c in features if c in f.columns]
        x = f[cols].reindex(common).loc[sampled]
        x["y"] = y_wide[s]
        x["symbol"] = s
        parts.append(x)

    df = pd.concat(parts).set_index("symbol", append=True)
    df.index.names = ["ts", "symbol"]
    return df.dropna()


@dataclass
class PooledFoldStats:
    fold: int
    test_start: pd.Timestamp
    test_end: pd.Timestamp
    cs_ic: float          # 該 fold OOS 的平均橫斷面 IC


@dataclass
class PooledResult:
    oos_scores: pd.DataFrame        # wide: ts × symbol，OOS 預測分數
    folds: list[PooledFoldStats]
    feature_importance: pd.Series


def _cs_ic(pred_wide: pd.DataFrame, y_wide: pd.DataFrame, min_coins: int = 6) -> float:
    ics = []
    for ts in pred_wide.index:
        x, y = pred_wide.loc[ts], y_wide.loc[ts]
        valid = x.notna() & y.notna()
        if valid.sum() >= min_coins:
            ic = x[valid].corr(y[valid], method="spearman")
            if not np.isnan(ic):
                ics.append(ic)
    return float(np.mean(ics)) if ics else np.nan


def run_pooled_walkforward(
    dataset: pd.DataFrame,
    train_periods: int = 1200,     # 4h 取樣 × 1200 ≈ 200 天
    test_periods: int = 300,       # ≈ 50 天
    horizon: int = 96,
    sample_every: int = 16,
) -> PooledResult:
    feature_cols = [c for c in dataset.columns if c != "y"]
    all_ts = dataset.index.get_level_values("ts").unique().sort_values()
    purge = math.ceil(horizon / sample_every)

    folds, scores, importances = [], [], []
    start = 0
    k = 0
    while True:
        train_end = start + train_periods
        test_start = train_end + purge
        test_end = min(test_start + test_periods, len(all_ts))
        if test_start >= len(all_ts):
            break

        train_ts = all_ts[start:train_end]
        test_ts = all_ts[test_start:test_end]
        train = dataset.loc[dataset.index.get_level_values("ts").isin(train_ts)]
        test = dataset.loc[dataset.index.get_level_values("ts").isin(test_ts)]

        model = pooled_model()
        model.fit(train[feature_cols], train["y"])
        pred = pd.Series(model.predict(test[feature_cols]), index=test.index)

        pred_wide = pred.unstack("symbol")
        y_wide = test["y"].unstack("symbol")
        folds.append(PooledFoldStats(
            fold=k, test_start=test_ts[0], test_end=test_ts[-1],
            cs_ic=round(_cs_ic(pred_wide, y_wide), 4),
        ))
        scores.append(pred_wide)
        importances.append(pd.Series(model.feature_importances_, index=feature_cols))

        if test_end >= len(all_ts):
            break
        start += test_periods
        k += 1

    if not scores:
        raise ValueError("資料量不足以切出任何 pooled walk-forward 窗口")
    return PooledResult(
        oos_scores=pd.concat(scores).sort_index(),
        folds=folds,
        feature_importance=(
            pd.concat(importances, axis=1).mean(axis=1).sort_values(ascending=False)
        ),
    )
