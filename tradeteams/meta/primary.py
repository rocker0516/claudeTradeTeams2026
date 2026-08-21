"""一次策略（primary strategy）：資金費率極端反轉。

經濟邏輯：資金費率極端代表單邊倉位擁擠（正極端 = 多頭擠、付費踩多），
統計上有均值回歸傾向。訊號方向與費率相反：
    funding_z >= +z_entry → 做空候選（side = -1）
    funding_z <= -z_entry → 做多候選（side = +1）

事件定義在「z-score 穿越門檻的那根 bar」（狀態轉變），而不是整段
維持極端的區間——避免同一次擁擠產生幾十個重複事件。
冷卻期 cooldown_bars 內不重複觸發。
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass
class FundingReversalConfig:
    z_entry: float = 2.0
    cooldown_bars: int = 96      # 15m bar × 96 = 24 小時
    funding_z_col: str = "funding_z"


def primary_signal(
    df: pd.DataFrame, config: FundingReversalConfig | None = None
) -> pd.Series:
    """回傳與 df.index 對齊的有號事件序列（+1 做多事件、-1 做空事件、0 無）。"""
    cfg = config or FundingReversalConfig()
    z = df[cfg.funding_z_col]

    extreme = pd.Series(0, index=df.index)
    extreme[z >= cfg.z_entry] = -1   # 費率極正 → 空
    extreme[z <= -cfg.z_entry] = 1   # 費率極負 → 多

    # 只取「進入極端狀態」的穿越點
    crossing = extreme.where(extreme != extreme.shift(1), 0)

    # 冷卻期：觸發後 cooldown_bars 內的同向事件壓掉
    side = np.zeros(len(df))
    last_fire = -10**9
    values = crossing.to_numpy()
    for i in range(len(values)):
        if values[i] != 0 and i - last_fire >= cfg.cooldown_bars:
            side[i] = values[i]
            last_fire = i
    return pd.Series(side, index=df.index, name="primary_side")
