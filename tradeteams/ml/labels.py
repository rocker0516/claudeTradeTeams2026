"""Triple-barrier 標籤生成。

對每根 bar 以收盤價進場，往前看最多 horizon 根：
  上軌（獲利）先觸 → +1
  下軌（停損）先觸 → -1
  兩軌都沒觸（時間到期）→ 0
  同一根 bar 內上下軌都觸及（無法判定先後）→ 0（保守處理）

軌距用 ATR 比例定義，隨波動自適應：
  up   = close * (1 + tp_atr_mult * atr_pct)
  down = close * (1 - sl_atr_mult * atr_pct)

注意：標籤本來就會用到未來資料（它是訓練目標），
但也因此最後 horizon 根 bar 的標籤是 NaN，且 walk-forward
的 train/test 之間必須 purge 至少 horizon 根（見 walkforward.py）。
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass
class LabelConfig:
    horizon: int = 24           # 最多往前看幾根 bar
    tp_atr_mult: float = 2.0    # 獲利軌 = ATR% 的幾倍
    sl_atr_mult: float = 2.0    # 停損軌 = ATR% 的幾倍


def triple_barrier_labels(
    df: pd.DataFrame, config: LabelConfig | None = None
) -> pd.Series:
    """輸入含 close/high/low/atr_pct 的 DataFrame，回傳 {-1, 0, 1, NaN} 標籤。"""
    cfg = config or LabelConfig()
    close = df["close"].to_numpy()
    high = df["high"].to_numpy()
    low = df["low"].to_numpy()
    atr_pct = df["atr_pct"].to_numpy()
    n = len(df)

    labels = np.full(n, np.nan)
    for i in range(n - cfg.horizon):
        if np.isnan(atr_pct[i]) or atr_pct[i] <= 0:
            continue
        upper = close[i] * (1 + cfg.tp_atr_mult * atr_pct[i])
        lower = close[i] * (1 - cfg.sl_atr_mult * atr_pct[i])

        label = 0.0
        for j in range(i + 1, i + 1 + cfg.horizon):
            hit_up = high[j] >= upper
            hit_down = low[j] <= lower
            if hit_up and hit_down:
                label = 0.0  # 同根 bar 觸雙軌，順序不可知
                break
            if hit_up:
                label = 1.0
                break
            if hit_down:
                label = -1.0
                break
        labels[i] = label

    return pd.Series(labels, index=df.index, name="label")
