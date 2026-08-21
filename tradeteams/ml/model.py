"""LightGBM 基線模型包裝。

輸出統一為「有號訊號」= P(label=+1) - P(label=-1)，範圍 [-1, 1]，
下游策略以門檻映射成目標曝險。
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from lightgbm import LGBMClassifier


def default_model() -> LGBMClassifier:
    """保守的基線超參數：偏正則化，先求不過擬合再求準。"""
    return LGBMClassifier(
        n_estimators=300,
        learning_rate=0.03,
        num_leaves=15,
        max_depth=4,
        min_child_samples=100,
        subsample=0.8,
        subsample_freq=1,
        colsample_bytree=0.8,
        reg_lambda=1.0,
        class_weight="balanced",
        verbose=-1,
    )


def small_event_model() -> LGBMClassifier:
    """事件級小樣本專用（幾百筆訓練樣本）：更淺、更少葉、更小的葉節點門檻。

    預設的 min_child_samples=100 在 ~200 筆樣本上根本無法分裂，
    會退化成輸出常數的模型。
    """
    return LGBMClassifier(
        n_estimators=150,
        learning_rate=0.05,
        num_leaves=7,
        max_depth=3,
        min_child_samples=20,
        subsample=0.8,
        subsample_freq=1,
        colsample_bytree=0.6,
        reg_lambda=1.0,
        class_weight="balanced",
        verbose=-1,
    )


class SignalModel:
    """fit 三分類 {-1,0,1}，predict 輸出有號訊號 Series。"""

    def __init__(self, model: LGBMClassifier | None = None):
        self.model = model or default_model()

    def fit(self, X: pd.DataFrame, y: pd.Series) -> "SignalModel":
        self.model.fit(X, y)
        return self

    def predict_signal(self, X: pd.DataFrame) -> pd.Series:
        proba = self.model.predict_proba(X)
        classes = list(self.model.classes_)
        p_up = proba[:, classes.index(1)] if 1 in classes else np.zeros(len(X))
        p_down = proba[:, classes.index(-1)] if -1 in classes else np.zeros(len(X))
        return pd.Series(p_up - p_down, index=X.index, name="ml_signal")

    def feature_importance(self) -> pd.Series:
        return pd.Series(
            self.model.feature_importances_,
            index=self.model.feature_name_,
        ).sort_values(ascending=False)
