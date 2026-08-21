"""下載 Binance Vision metrics（大戶多空倉位比、taker 流向、5min OI）→ 15m Parquet。

用法:
    python scripts/download_binance_metrics.py --symbols BTCUSDT,ETHUSDT,SOLUSDT --start 2025-01-01
"""
from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tradeteams.data.binance_vision import BinanceVisionStore


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--symbols", default="BTCUSDT,ETHUSDT,SOLUSDT")
    parser.add_argument("--start", default="2025-01-01")
    parser.add_argument("--data-dir", default="data")
    args = parser.parse_args()

    store = BinanceVisionStore(args.data_dir)
    start = date.fromisoformat(args.start)
    for symbol in args.symbols.split(","):
        symbol = symbol.strip()
        print(f"[metrics] {symbol} from {start} ...")
        df = store.update_metrics(symbol, start)
        print(f"[metrics] {symbol}: {len(df)} rows "
              f"({df.index[0]} ~ {df.index[-1]})" if len(df) else "(no data)")
    print("done.")


if __name__ == "__main__":
    main()
