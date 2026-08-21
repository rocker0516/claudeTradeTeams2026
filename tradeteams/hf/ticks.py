"""tick 成交資料存取(scripts/download_ticks.py 下載的每日 parquet)。"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

DEFAULT_TICKS_DIR = Path("data") / "ticks"


def load_ticks(
    symbol: str,
    start: str | None = None,
    end: str | None = None,
    data_dir: Path | str = DEFAULT_TICKS_DIR,
) -> pd.DataFrame:
    """讀取 [start, end](含)日期範圍的 tick 成交,依時間排序。

    欄位:timestamp(epoch 秒, float)、side("buy"/"sell" = taker 方向)、
    size、price、tickDirection。
    """
    root = Path(data_dir) / symbol
    if not root.exists():
        return pd.DataFrame()
    files = sorted(root.glob("*.parquet"))
    if start:
        files = [f for f in files if f.stem >= start]
    if end:
        files = [f for f in files if f.stem <= end]
    if not files:
        return pd.DataFrame()
    df = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
    return df.sort_values("timestamp").reset_index(drop=True)
