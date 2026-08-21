"""倉位/巨鯨/去槓桿特徵（資料源：Binance Vision metrics，15m）。

特徵設計：
  大戶（巨鯨 proxy）
    top_ratio_z        大戶多空倉位比的滾動 z-score（極端 = 大戶單邊擁擠）
    top_ratio_chg      大戶倉位比 24h 變化（大戶在加多還是加空）
    whale_retail_div   大戶 z 減散戶 z ——「聰明錢與散戶對做」的程度
  散戶
    retail_ratio_z     全體帳戶多空比 z-score（散戶情緒極端）
  訂單流
    taker_z            taker 主動買賣量比（log 後平滑）z-score
  去槓桿 / 爆倉串聯 proxy（歷史爆倉明細已不可得，用簽名偵測代替）
    oi_flush_z         1h OI 減幅的 z-score（正值 = 正在強制去槓桿）
    long_flush         OI 驟降 × 價格下跌 → 多單被清洗（恐慌拋售簽名）
    short_flush        OI 驟降 × 價格上漲 → 空單被軋（軋空簽名）

所有滾動統計只用過去資料，無前視。metrics 用 merge_asof 向後對齊。
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .indicators import zscore

Z_WINDOW = 672  # 15m bar × 672 = 7 天


def merge_metrics(klines: pd.DataFrame, metrics: pd.DataFrame) -> pd.DataFrame:
    """把 Binance metrics（15m）向後對齊到 K 線主表。"""
    cols = ["oi", "top_position_ratio", "global_account_ratio", "taker_ratio"]
    m = metrics[[c for c in cols if c in metrics.columns]].add_prefix("bn_")
    return pd.merge_asof(
        klines, m, left_index=True, right_index=True, direction="backward"
    )


def build_positioning_features(df: pd.DataFrame) -> pd.DataFrame:
    """輸入已含 bn_* 欄位的主表，疊加倉位特徵。"""
    out = df.copy()

    # 大戶（巨鯨 proxy）
    out["top_ratio_z"] = zscore(out["bn_top_position_ratio"], Z_WINDOW)
    out["top_ratio_chg"] = out["bn_top_position_ratio"].pct_change(96, fill_method=None)  # 24h

    # 散戶
    out["retail_ratio_z"] = zscore(out["bn_global_account_ratio"], Z_WINDOW)

    # 大戶 vs 散戶分歧
    out["whale_retail_div"] = out["top_ratio_z"] - out["retail_ratio_z"]

    # taker 訂單流（log 對稱化 + 4 根平滑）
    taker_log = np.log(out["bn_taker_ratio"].replace(0, np.nan)).rolling(4).mean()
    out["taker_z"] = zscore(taker_log, Z_WINDOW)

    # 去槓桿 proxy：1h OI 減幅（只取下降方向）
    oi_chg_1h = out["bn_oi"].pct_change(4)
    oi_drop = (-oi_chg_1h).clip(lower=0)
    out["oi_flush_z"] = zscore(oi_drop, Z_WINDOW).clip(lower=0)

    ret_1h = np.log(out["close"] / out["close"].shift(4))
    out["long_flush"] = out["oi_flush_z"].where(ret_1h < 0, 0.0)   # 多殺多
    out["short_flush"] = out["oi_flush_z"].where(ret_1h > 0, 0.0)  # 軋空

    return out


POSITIONING_FEATURES = [
    "top_ratio_z", "top_ratio_chg", "retail_ratio_z", "whale_retail_div",
    "taker_z", "oi_flush_z", "long_flush", "short_flush",
]
