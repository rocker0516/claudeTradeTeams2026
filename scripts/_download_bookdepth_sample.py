"""One-off downloader for M5-R batch-3 task R3-0 step 3: 3 months of BTCUSDT
bookDepth daily zips from Binance Vision, for inspection only (not wired into
any loader/store). Not part of the regular tooling surface.

Usage:
    python scripts/_download_bookdepth_sample.py
"""
from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

import requests

BASE = "https://data.binance.vision/data/futures/um/daily/bookDepth/BTCUSDT"
OUT = Path(__file__).resolve().parents[1] / "data" / "binance" / "bookdepth_sample"


def daterange(start: date, end: date):
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    start = date(2024, 1, 1)
    end = date(2024, 3, 31)
    ok, missing = 0, 0
    for d in daterange(start, end):
        fname = f"BTCUSDT-bookDepth-{d.isoformat()}.zip"
        dest = OUT / fname
        if dest.exists() and dest.stat().st_size > 0:
            ok += 1
            continue
        url = f"{BASE}/{fname}"
        resp = requests.get(url, timeout=60)
        if resp.status_code == 404:
            print(f"[bookdepth] MISSING {fname}")
            missing += 1
            continue
        resp.raise_for_status()
        dest.write_bytes(resp.content)
        ok += 1
        if d.day == 1:
            print(f"[bookdepth] {d:%Y-%m} ...")
    print(f"done. ok={ok} missing={missing} -> {OUT}")


if __name__ == "__main__":
    main()
