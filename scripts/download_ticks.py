"""下載 Bybit 官方歷史 tick 成交(public.bybit.com,免費,2020-03 起)。

每日一檔 csv.gz → 轉存 data/ticks/{SYMBOL}/{YYYY-MM-DD}.parquet。
增量:已存在的日期自動跳過。

用法:
    .\\.venv\\Scripts\\python.exe scripts\\download_ticks.py --symbol BTCUSDT --start 2026-06-01 --end 2026-06-30
"""
from __future__ import annotations

import argparse
import gzip
import io
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd

BASE = "https://public.bybit.com/trading"
OUT_DIR = Path("data") / "ticks"
COLS = ["timestamp", "side", "size", "price", "tickDirection"]


def download_day(symbol: str, day: str, out_dir: Path) -> Path | None:
    dst = out_dir / symbol / f"{day}.parquet"
    if dst.exists():
        return None
    url = f"{BASE}/{symbol}/{symbol}{day}.csv.gz"
    try:
        raw = urllib.request.urlopen(url, timeout=60).read()
    except Exception as e:
        print(f"  {day}: 下載失敗 {e}")
        return None
    df = pd.read_csv(io.BytesIO(gzip.decompress(raw)), usecols=COLS)
    df["side"] = df["side"].str.lower()
    df = df.sort_values("timestamp").reset_index(drop=True)
    dst.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(dst, index=False)
    return dst


def main() -> None:
    ap = argparse.ArgumentParser(description="下載 Bybit 歷史 tick 成交")
    ap.add_argument("--symbol", default="BTCUSDT")
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--out-dir", default=str(OUT_DIR))
    args = ap.parse_args()

    days = pd.date_range(args.start, args.end, freq="1D").strftime("%Y-%m-%d")
    out_dir = Path(args.out_dir)
    done = 0
    for day in days:
        p = download_day(args.symbol, day, out_dir)
        if p is not None:
            done += 1
            if done % 5 == 0:
                print(f"  …{day} 完成(累計 {done} 天)")
            time.sleep(0.4)  # 對公開伺服器禮貌
    n_local = len(list((out_dir / args.symbol).glob("*.parquet")))
    print(f"{args.symbol}: 本次新增 {done} 天,本地共 {n_local} 天")


if __name__ == "__main__":
    main()
