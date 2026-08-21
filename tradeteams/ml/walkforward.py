"""Purged walk-forward 訓練與 out-of-sample 訊號生成。

時間軸切法（滾動前進，訓練窗固定長度）:

    [── train ──][ purge ][── test ──]
                          [── train ──][ purge ][── test ──] ...

purge 的作用：triple-barrier 標籤會往前看 horizon 根 bar，
訓練窗最後幾根的「標籤」其實包含 test 窗的價格資訊；
在 train 與 test 之間空出 >= horizon 根，切斷這條洩漏路徑。

所有 test 窗的預測串起來，就是整段資料的 OOS 訊號序列——
之後直接餵給回測引擎，模擬「每隔一段時間用過去資料重訓」的實盤流程。
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .model import SignalModel


@dataclass
class WalkForwardConfig:
    train_bars: int = 4000
    test_bars: int = 1000
    purge_bars: int = 24     # 必須 >= LabelConfig.horizon


@dataclass
class FoldStats:
    fold: int
    train_start: pd.Timestamp
    test_start: pd.Timestamp
    test_end: pd.Timestamp
    accuracy: float
    signal_label_corr: float   # OOS 訊號與實際標籤的相關係數


@dataclass
class WalkForwardResult:
    oos_signal: pd.Series               # 串接所有 test 窗的 OOS 訊號
    folds: list[FoldStats]
    feature_importance: pd.Series       # 各 fold 平均
    positive_fold_ratio: float = field(init=False)

    def __post_init__(self):
        corrs = [f.signal_label_corr for f in self.folds if not np.isnan(f.signal_label_corr)]
        self.positive_fold_ratio = (
            sum(c > 0 for c in corrs) / len(corrs) if corrs else 0.0
        )


def make_splits(
    n: int, cfg: WalkForwardConfig
) -> list[tuple[slice, slice]]:
    """回傳 (train_slice, test_slice) 清單，test 窗彼此不重疊。"""
    splits = []
    start = 0
    while True:
        train_end = start + cfg.train_bars
        test_start = train_end + cfg.purge_bars
        test_end = min(test_start + cfg.test_bars, n)
        if test_start >= n:
            break
        splits.append((slice(start, train_end), slice(test_start, test_end)))
        if test_end >= n:
            break
        start += cfg.test_bars
    return splits


def run_walkforward(
    X: pd.DataFrame,
    y: pd.Series,
    cfg: WalkForwardConfig | None = None,
    model_factory=SignalModel,
) -> WalkForwardResult:
    cfg = cfg or WalkForwardConfig()
    splits = make_splits(len(X), cfg)
    if not splits:
        raise ValueError(
            f"資料量 {len(X)} 不足以切出任何 walk-forward 窗口"
            f"（需要 > train {cfg.train_bars} + purge {cfg.purge_bars}）"
        )

    signals: list[pd.Series] = []
    folds: list[FoldStats] = []
    importances: list[pd.Series] = []

    for k, (tr, te) in enumerate(splits):
        model = model_factory()
        model.fit(X.iloc[tr], y.iloc[tr])
        signal = model.predict_signal(X.iloc[te])
        signals.append(signal)
        importances.append(model.feature_importance())

        y_test = y.iloc[te]
        pred_class = np.sign(signal).astype(int)
        acc = float((pred_class == y_test).mean())
        corr = (
            float(np.corrcoef(signal, y_test)[0, 1])
            if signal.std() > 0 and y_test.std() > 0
            else np.nan
        )
        folds.append(
            FoldStats(
                fold=k,
                train_start=X.index[tr.start],
                test_start=X.index[te.start],
                test_end=X.index[te.stop - 1],
                accuracy=acc,
                signal_label_corr=corr,
            )
        )

    return WalkForwardResult(
        oos_signal=pd.concat(signals),
        folds=folds,
        feature_importance=(
            pd.concat(importances, axis=1).mean(axis=1).sort_values(ascending=False)
        ),
    )
