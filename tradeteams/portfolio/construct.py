"""市場中性組合構建：分數排名 → 多空權重，帶遲滯控換手。

規則（dollar-neutral，總曝險 gross 固定）：
  進場：排名百分位 >= 1-top_q → 多頭名單；<= top_q → 空頭名單
  遲滯：已在多頭名單的幣，百分位跌破 1-exit_q 才踢出（exit_q > top_q）
        空頭鏡像。這讓名單邊緣的幣不會因排名微幅波動而反覆進出。
  權重：兩邊各 gross/2，名單內等權。任一邊空了 → 全部歸零（保持中性）。
"""
from __future__ import annotations

import pandas as pd


def hysteresis_weights(
    scores: pd.DataFrame,
    top_q: float = 0.25,
    exit_q: float = 0.45,
    gross: float = 1.0,
    min_coins: int = 6,
) -> pd.DataFrame:
    """scores: ts × symbol 的 OOS 分數（高 = 預期相對強）。回傳同形權重。"""
    assert exit_q > top_q, "exit_q 必須大於 top_q 才有遲滯效果"
    weights = pd.DataFrame(0.0, index=scores.index, columns=scores.columns)
    longs: set[str] = set()
    shorts: set[str] = set()

    for ts, row in scores.iterrows():
        valid = row.dropna()
        if len(valid) < min_coins:
            longs, shorts = set(), set()
            continue
        pct = valid.rank(pct=True)

        # 遲滯：留任判定用寬門檻，新進用窄門檻
        longs = {s for s in longs if s in pct.index and pct[s] >= 1 - exit_q}
        shorts = {s for s in shorts if s in pct.index and pct[s] <= exit_q}
        longs |= set(pct.index[pct >= 1 - top_q])
        shorts |= set(pct.index[pct <= top_q])
        shorts -= longs  # 防重疊（理論上不會，防呆）

        if not longs or not shorts:
            continue  # 單邊空了 → 該時點空手（權重已是 0）
        weights.loc[ts, list(longs)] = gross / 2 / len(longs)
        weights.loc[ts, list(shorts)] = -gross / 2 / len(shorts)

    return weights
