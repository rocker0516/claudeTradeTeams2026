"""鏈上活動量擇時 overlay(BTC/ETH 日頻)。

規則(單一規格,定死不掃參數):最新已發布的 flow_intensity_z > 0 → 做多 1.0,
否則空手。訊號欄位 `onchain_sig` 由腳本預先算好、以發布時間 merge_asof 進
bar 資料(見 scripts/run_onchain_overlay.py),策略本身零狀態。

依據:screen_onchain.py 開發窗篩查,flow_intensity_z@3d/7d 跨 BTC/ETH
穩健正 IC(0.03~0.06)——交易所鏈上活動升溫 → 未來 3~7 天偏漲。
"""
from __future__ import annotations

import pandas as pd

from .base import Strategy, StrategyContext


class OnchainActivityOverlay(Strategy):
    name = "onchain_overlay"

    def on_bar(self, ctx: StrategyContext) -> float:
        sig = ctx.bar.get("onchain_sig")
        if sig is None or pd.isna(sig):
            return 0.0
        return 1.0 if sig > 0 else 0.0
