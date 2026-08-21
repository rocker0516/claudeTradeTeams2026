"""下載 Bybit 歷史資料到本地 Parquet 資料庫（支援增量更新）。

用法:
    python scripts/download_data.py --symbol BTCUSDT --interval 60 --start 2024-01-01
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tradeteams.data.bybit_client import BybitDataClient
from tradeteams.data.storage import ParquetStore


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--symbol", default="BTCUSDT")
    parser.add_argument("--interval", default="60", help="K 線週期: 1/5/15/60/240/D")
    parser.add_argument("--start", default="2024-01-01", help="起始日期 (ISO)")
    parser.add_argument("--data-dir", default="data")
    parser.add_argument("--skip-oi", action="store_true", help="跳過未平倉量")
    args = parser.parse_args()

    client = BybitDataClient()
    store = ParquetStore(args.data_dir)

    # K 線（若已有資料則從最後一根接續）
    last = store.last_kline_time(args.symbol, args.interval)
    start = last.isoformat() if last is not None else args.start
    print(f"[klines] {args.symbol} {args.interval} from {start} ...")
    klines = client.fetch_klines(args.symbol, args.interval, start)
    merged = store.save_klines(args.symbol, args.interval, klines)
    print(f"[klines] fetched {len(klines)}, total {len(merged)}")

    # 資金費率
    print(f"[funding] {args.symbol} from {args.start} ...")
    funding = client.fetch_funding_history(args.symbol, args.start)
    merged_f = store.save_funding(args.symbol, funding)
    print(f"[funding] fetched {len(funding)}, total {len(merged_f)}")

    # 未平倉量
    if not args.skip_oi:
        print(f"[open_interest] {args.symbol} {args.interval} from {args.start} ...")
        try:
            oi = client.fetch_open_interest(args.symbol, args.interval, args.start)
            merged_oi = store.save_open_interest(args.symbol, args.interval, oi)
            print(f"[open_interest] fetched {len(oi)}, total {len(merged_oi)}")
        except KeyError:
            print("[open_interest] 此 interval 不支援 OI，略過（支援: 5/15/30/60/240/D）")

    print("done.")


if __name__ == "__main__":
    main()
