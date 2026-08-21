"""Regime 標籤的 Parquet 快取。

目的：標籤算一次就落地，之後回測直接讀檔——對 LLM 分類器尤其重要，
歷史資料只付一次 API 成本。

路徑: data/regime/{SYMBOL}_{INTERVAL}_{classifier.name}.parquet
（bar 級標籤，索引 = K 線時間戳，欄位 regime）
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from .base import RegimeClassifier


class RegimeStore:
    def __init__(self, data_dir: Path | str = "data"):
        self.data_dir = Path(data_dir)

    def path(self, symbol: str, interval: str, name: str) -> Path:
        return self.data_dir / "regime" / f"{symbol}_{interval}_{name}.parquet"

    def load(self, symbol: str, interval: str, name: str) -> pd.Series | None:
        p = self.path(symbol, interval, name)
        if not p.exists():
            return None
        return pd.read_parquet(p)["regime"]

    def save(self, symbol: str, interval: str, name: str, labels: pd.Series) -> None:
        p = self.path(symbol, interval, name)
        p.parent.mkdir(parents=True, exist_ok=True)
        labels.rename("regime").to_frame().to_parquet(p)

    def get_or_compute(
        self,
        classifier: RegimeClassifier,
        df: pd.DataFrame,
        symbol: str,
        interval: str,
    ) -> pd.Series:
        """回傳與 df.index 對齊的標籤；只對快取缺漏的時段呼叫分類器。"""
        cached = self.load(symbol, interval, classifier.name)
        known = cached.reindex(df.index).dropna() if cached is not None else None

        if known is not None and len(known) == len(df):
            return known  # 全部命中快取，不需計算

        labels = classifier.classify(df, known=known)
        # 合併舊快取（保留 df 範圍外的歷史標籤）後寫回
        if cached is not None:
            merged = pd.concat([cached, labels.dropna()])
            merged = merged[~merged.index.duplicated(keep="last")].sort_index()
        else:
            merged = labels.dropna()
        self.save(symbol, interval, classifier.name, merged)
        return labels
