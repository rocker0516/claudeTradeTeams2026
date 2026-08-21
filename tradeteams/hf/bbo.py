"""自錄 HF 資料(BBO/成交)的讀取,統一成 fills.py 吃的格式。

自錄流的 ts 是毫秒;fills/ticks 體系用 epoch 秒(float)——
這裡統一轉成秒,欄位對齊 download_ticks 的歷史 tick。
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from ..data.liquidation_stream import load_events as _load_dir

DEFAULT_HF_DIR = Path("data") / "hf"


def _load_days(root: Path, start: str | None, end: str | None) -> pd.DataFrame:
    """讀某目錄下的每日 parquet+jsonl(沿用爆倉流的通用讀取)。"""
    df = _load_dir(root, start=start, end=end)
    return df


def load_recorded_bbo(
    symbol: str,
    start: str | None = None,
    end: str | None = None,
    data_dir: Path | str = DEFAULT_HF_DIR,
) -> pd.DataFrame:
    """自錄 BBO → columns=[timestamp(秒), bid, bid_sz, ask, ask_sz],依時間排序。"""
    df = _load_days(Path(data_dir) / "bbo" / symbol, start, end)
    if df.empty:
        return pd.DataFrame(columns=["timestamp", "bid", "bid_sz", "ask", "ask_sz"])
    out = df.reset_index(drop=True)[["ts", "bid", "bid_sz", "ask", "ask_sz"]].copy()
    out["timestamp"] = out.pop("ts") / 1000.0
    return out[["timestamp", "bid", "bid_sz", "ask", "ask_sz"]]


def load_recorded_trades(
    symbol: str,
    start: str | None = None,
    end: str | None = None,
    data_dir: Path | str = DEFAULT_HF_DIR,
) -> pd.DataFrame:
    """自錄成交 → columns=[timestamp(秒), side, price, size],與歷史 tick 同構。"""
    df = _load_days(Path(data_dir) / "trades" / symbol, start, end)
    if df.empty:
        return pd.DataFrame(columns=["timestamp", "side", "price", "size"])
    out = df.reset_index(drop=True)[["ts", "side", "price", "qty"]].copy()
    out["timestamp"] = out.pop("ts") / 1000.0
    out = out.rename(columns={"qty": "size"})
    return out[["timestamp", "side", "price", "size"]]


def bbo_at(bbo: pd.DataFrame, ts: float) -> pd.Series | None:
    """ts 時刻的最新 BBO(<= ts 的最後一筆);沒有就回 None。"""
    t = bbo["timestamp"].to_numpy()
    import numpy as np

    i = np.searchsorted(t, ts, side="right") - 1
    if i < 0:
        return None
    return bbo.iloc[i]
