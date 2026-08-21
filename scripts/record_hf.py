"""高頻資料錄製器:Bybit BBO + 逐筆成交,長期掛著跑。

用法:
    .\\.venv\\Scripts\\python.exe scripts\\record_hf.py
    .\\.venv\\Scripts\\python.exe scripts\\record_hf.py --symbols BTCUSDT
    .\\.venv\\Scripts\\python.exe scripts\\record_hf.py --compact-only

資料落在 data/hf/{bbo,trades}/{SYMBOL}/,每日 jsonl、跨日自動 compact。
"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tradeteams.data.hf_stream import DEFAULT_HF_DIR, DEFAULT_HF_SYMBOLS, HFRecorder
from tradeteams.data.liquidation_stream import compact_finished_days

STATUS_INTERVAL = 300  # 秒


def compact_all(root: Path) -> None:
    for sub in ("bbo", "trades"):
        base = root / sub
        if not base.exists():
            continue
        for d in sorted(base.iterdir()):
            if d.is_dir():
                for p in compact_finished_days(d):
                    print(f"[compact] {sub}/{d.name}: {p.name}", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser(description="錄製 Bybit BBO/成交高頻流")
    ap.add_argument("--symbols", default=",".join(DEFAULT_HF_SYMBOLS))
    ap.add_argument("--data-dir", default=str(DEFAULT_HF_DIR))
    ap.add_argument("--compact-only", action="store_true")
    args = ap.parse_args()

    root = Path(args.data_dir)
    compact_all(root)
    if args.compact_only:
        return

    rec = HFRecorder(root, [s.strip() for s in args.symbols.split(",")])
    rec.start()
    print(f"[start] HF 錄製已連線: {rec.symbols}")
    print(f"寫入 {root.resolve()},每 {STATUS_INTERVAL}s 回報一次,Ctrl+C 停止", flush=True)

    last_day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    try:
        while True:
            time.sleep(STATUS_INTERVAL)
            now = datetime.now(timezone.utc)
            counts = rec.counts()
            top = ", ".join(f"{k}={v}" for k, v in counts.items())
            print(f"[{now:%Y-%m-%d %H:%M} UTC] {top}", flush=True)
            day = now.strftime("%Y-%m-%d")
            if day != last_day:
                compact_all(root)
                last_day = day
    except KeyboardInterrupt:
        print("\n停止中…")
    finally:
        rec.stop()
        print(f"已停止。累計: {rec.counts()}")


if __name__ == "__main__":
    main()
