"""向後回填歷史資料到 2024-01-01（K 線 15m / 資金費率 / Binance metrics）。

目的：既有 2025-01 起的資料已被多輪研究反覆檢視，統計純潔性耗盡；
補回 2024 年，讓之後的新假設有一段「沒被看過」的歷史可做乾淨驗證。

上市較晚的幣（如 ENA 2024-04）自動從上市日開始，抓不到的日期直接跳過。

用法:
    python scripts/backfill_2024.py
"""
from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd

from tradeteams.data.binance_vision import (
    BinanceVisionStore, aggregate_metrics, fetch_metrics_day,
)
from tradeteams.data.bybit_client import BybitDataClient
from tradeteams.data.storage import ParquetStore

BACKFILL_START = "2024-01-01"

UNIVERSE = [
    "BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT", "DOGEUSDT", "BNBUSDT",
    "ADAUSDT", "LINKUSDT", "AVAXUSDT", "LTCUSDT", "BCHUSDT", "SUIUSDT",
    "TRXUSDT", "TONUSDT", "NEARUSDT", "APTUSDT", "ARBUSDT", "OPUSDT",
    "FILUSDT", "ATOMUSDT", "UNIUSDT", "AAVEUSDT", "ETCUSDT", "HBARUSDT",
    "ICPUSDT", "INJUSDT", "TIAUSDT", "SEIUSDT", "DOTUSDT",
    "WLDUSDT", "ENAUSDT",
]


def backfill_symbol(symbol: str, client: BybitDataClient,
                    store: ParquetStore, bn: BinanceVisionStore) -> None:
    # --- K 線（抓 2024-01-01 到既有資料起點）---
    k = store.load_klines(symbol, "15")
    if k is None or k.empty:
        print(f"  [{symbol}] 無既有 K 線，整段抓")
        first_k = None
    else:
        first_k = k.index[0]
    if first_k is None or first_k.date() > date(2024, 1, 2):
        end = first_k.isoformat() if first_k is not None else None
        new = client.fetch_klines(symbol, "15", BACKFILL_START, end=end)
        if not new.empty:
            merged = store.save_klines(symbol, "15", new)
            print(f"  [{symbol}] klines +{len(new)} → {len(merged)}"
                  f"（起點 {merged.index[0].date()}）")
        else:
            print(f"  [{symbol}] klines: 2024 無資料（上市較晚）")

    # --- 資金費率 ---
    f = store.load_funding(symbol)
    first_f = f.index[0] if f is not None and not f.empty else None
    if first_f is None or first_f.date() > date(2024, 1, 2):
        end = first_f.isoformat() if first_f is not None else None
        new = client.fetch_funding_history(symbol, BACKFILL_START, end=end)
        if not new.empty:
            merged = store.save_funding(symbol, new)
            print(f"  [{symbol}] funding +{len(new)} → {len(merged)}")

    # --- Binance metrics（日檔逐日回填）---
    m = bn.load("metrics", symbol)
    first_m = m.index[0].date() if m is not None and not m.empty else date(2025, 1, 1)
    if first_m > date(2024, 1, 2):
        frames, d = [], date(2024, 1, 1)
        while d < first_m:
            raw = fetch_metrics_day(symbol, d)
            if raw is not None and len(raw):
                frames.append(aggregate_metrics(raw))
            d += timedelta(days=1)
        if frames:
            merged = bn._save("metrics", symbol, pd.concat(frames))
            print(f"  [{symbol}] metrics 回填 {len(frames)} 天 → {len(merged)} rows"
                  f"（起點 {merged.index[0].date()}）")
        else:
            print(f"  [{symbol}] metrics: 2024 無資料")


def main() -> None:
    client = BybitDataClient()
    store = ParquetStore("data")
    bn = BinanceVisionStore("data")
    for symbol in UNIVERSE:
        print(f"[{symbol}] 回填中...")
        try:
            backfill_symbol(symbol, client, store, bn)
        except Exception as e:  # 單幣失敗不中斷整批
            print(f"  [{symbol}] ERROR: {e}")
    print("backfill done.")


if __name__ == "__main__":
    main()
