"""下載 Binance Vision metrics（大戶多空倉位比、taker 流向、5min OI）→ 15m Parquet。

用法:
    python scripts/download_binance_metrics.py --symbols BTCUSDT,ETHUSDT,SOLUSDT --start 2025-01-01
    python scripts/download_binance_metrics.py --all-klines-symbols --start 2024-01-01

--all-klines-symbols：從 data/klines/*.parquet 檔名推導 symbol 清單（去除 _5/_15/_60 週期
後綴、去重），涵蓋所有已下載 K 線的幣種。update_metrics() 本身是增量/可續傳的——已存在的
parquet 只會從其最後一筆時間往後補，重複執行安全。
"""
from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tradeteams.data.binance_vision import BinanceVisionStore


def _klines_symbols(data_dir: str) -> list[str]:
    klines_dir = Path(data_dir) / "klines"
    symbols = set()
    for p in klines_dir.glob("*.parquet"):
        stem = p.stem  # e.g. BTCUSDT_15
        base = stem.rsplit("_", 1)[0] if "_" in stem else stem
        symbols.add(base)
    return sorted(symbols)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--symbols", default=None,
                         help="逗號分隔的 symbol 清單。省略且未指定 --all-klines-symbols 時預設 BTCUSDT,ETHUSDT,SOLUSDT")
    parser.add_argument("--all-klines-symbols", action="store_true",
                         help="改從 data/klines/ 底下現有的 K 線檔名自動推導 symbol 清單")
    parser.add_argument("--start", default="2025-01-01")
    parser.add_argument("--data-dir", default="data")
    args = parser.parse_args()

    store = BinanceVisionStore(args.data_dir)
    start = date.fromisoformat(args.start)

    if args.all_klines_symbols:
        symbols = _klines_symbols(args.data_dir)
        if not symbols:
            print(f"[metrics] no klines files found under {args.data_dir}/klines", file=sys.stderr)
            sys.exit(1)
    elif args.symbols:
        symbols = [s.strip() for s in args.symbols.split(",") if s.strip()]
    else:
        symbols = ["BTCUSDT", "ETHUSDT", "SOLUSDT"]

    print(f"[metrics] {len(symbols)} symbol(s): {','.join(symbols)}")
    for symbol in symbols:
        print(f"[metrics] {symbol} from {start} ...")
        df = store.update_metrics(symbol, start)
        print(f"[metrics] {symbol}: {len(df)} rows "
              f"({df.index[0]} ~ {df.index[-1]})" if len(df) else "(no data)")
    print("done.")


if __name__ == "__main__":
    main()
