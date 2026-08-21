"""Meta-labeling 事件資料集。

對每個一次策略事件，往前模擬這筆交易的結果（方向感知的 triple-barrier）：
    獲利軌先觸 → label 1（該做）
    停損軌先觸 → label 0（該跳過）
    時間到期   → 以到期時損益的正負決定

模型的訓練目標是「這筆一次策略訊號會不會賺錢」——二元、聚焦在
有事發生的時刻，樣本數少但訊噪比遠高於逐 bar 三分類。
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass
class MetaLabelConfig:
    horizon: int = 96            # 最長持有（15m bar × 96 = 24 小時）
    tp_atr_mult: float = 3.0
    sl_atr_mult: float = 1.5
    # 軌距用高週期 ATR：持有 24 小時的交易，用 15m ATR 定軌會窄到被成本輾過
    atr_col: str = "h4_atr_pct"


def label_events(
    df: pd.DataFrame,
    side: pd.Series,
    config: MetaLabelConfig | None = None,
) -> pd.DataFrame:
    """回傳事件表：index=事件時間，欄位 side, label, exit_bars。

    進場價 = 事件 bar 的收盤價（決策當下），與回測引擎「收盤決策、
    次根開盤執行」僅差一根 bar 的滑移，對標籤而言可接受。
    """
    cfg = config or MetaLabelConfig()
    close = df["close"].to_numpy()
    high = df["high"].to_numpy()
    low = df["low"].to_numpy()
    atr_pct = df[cfg.atr_col].to_numpy()
    side_arr = side.to_numpy()
    n = len(df)

    records = []
    for i in np.nonzero(side_arr)[0]:
        s = side_arr[i]
        if i + 1 >= n or np.isnan(atr_pct[i]) or atr_pct[i] <= 0:
            continue
        entry = close[i]
        tp = entry * (1 + s * cfg.tp_atr_mult * atr_pct[i])
        sl = entry * (1 - s * cfg.sl_atr_mult * atr_pct[i])

        label = None
        exit_bars = min(cfg.horizon, n - 1 - i)
        for j in range(i + 1, min(i + 1 + cfg.horizon, n)):
            hit_tp = high[j] >= tp if s > 0 else low[j] <= tp
            hit_sl = low[j] <= sl if s > 0 else high[j] >= sl
            if hit_tp and hit_sl:
                label = 0  # 同根雙觸，保守視為失敗
            elif hit_tp:
                label = 1
            elif hit_sl:
                label = 0
            if label is not None:
                exit_bars = j - i
                break
        if label is None:
            if i + cfg.horizon >= n:
                continue  # 事件太靠近資料尾端，結果未知 → 丟棄
            pnl = s * (close[i + cfg.horizon] - entry)
            label = int(pnl > 0)

        records.append(
            {"ts": df.index[i], "side": int(s), "label": label, "exit_bars": exit_bars}
        )

    if not records:
        return pd.DataFrame(columns=["side", "label", "exit_bars"])
    return pd.DataFrame(records).set_index("ts")


def make_event_dataset(
    df: pd.DataFrame,
    events: pd.DataFrame,
    feature_cols: list[str],
) -> tuple[pd.DataFrame, pd.Series]:
    """組出事件級 (X, y)：事件當下的特徵 + side 本身也作為特徵。"""
    X = df.loc[events.index, feature_cols].copy()
    X["side"] = events["side"]
    y = events["label"]
    valid = X.notna().all(axis=1)
    return X.loc[valid], y.loc[valid].astype(int)
