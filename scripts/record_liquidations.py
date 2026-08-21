"""即時爆倉流錄製器:長時間跑著,自建真爆倉資料庫。

用法:
    # 錄 Bybit 幣池爆倉流,Ctrl+C 停止
    .\\.venv\\Scripts\\python.exe scripts\\record_liquidations.py

    # 換到不擋 Binance 期貨 WS 的網路(如 VPS)時可加錄 Binance 全市場
    .\\.venv\\Scripts\\python.exe scripts\\record_liquidations.py --exchange both

注意:本機網路環境實測(2026-07-04)Binance 期貨 WebSocket(fstream/dstream)
握手成功但資料幀被上游過濾(現貨 WS 與期貨 REST 都正常),故預設只錄 Bybit。
Bybit allLiquidation 為全量推送,資料品質本就優於 Binance 的每秒取樣。

    # 只 compact 舊日檔後退出(平常不用,錄製中每日會自動 compact)
    .\\.venv\\Scripts\\python.exe scripts\\record_liquidations.py --compact-only

資料落在 data/liquidations/{bybit,binance}/,schema 見
tradeteams/data/liquidation_stream.py。
"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tradeteams.data.liquidation_stream import (
    DEFAULT_LIQ_DIR,
    DEFAULT_SYMBOLS,
    BinanceLiquidationRecorder,
    BybitLiquidationRecorder,
    JsonlEventWriter,
    compact_finished_days,
)

STATUS_INTERVAL = 300  # 秒


def main() -> None:
    ap = argparse.ArgumentParser(description="錄製 Bybit/Binance 即時爆倉流")
    ap.add_argument("--data-dir", default=str(DEFAULT_LIQ_DIR))
    ap.add_argument(
        "--exchange", choices=["bybit", "binance", "both"], default="bybit"
    )
    ap.add_argument(
        "--compact-only", action="store_true",
        help="只把已過去日期的 jsonl 轉 parquet,不錄製",
    )
    args = ap.parse_args()

    root = Path(args.data_dir)
    dirs = {"bybit": root / "bybit", "binance": root / "binance"}

    # 先清掉上次錄製留下的舊日 jsonl
    for name, d in dirs.items():
        done = compact_finished_days(d)
        for p in done:
            print(f"[compact] {name}: {p.name}")
    if args.compact_only:
        return

    writers: dict[str, JsonlEventWriter] = {}
    recorders = []
    if args.exchange in ("bybit", "both"):
        writers["bybit"] = JsonlEventWriter(dirs["bybit"])
        recorders.append(
            ("bybit", BybitLiquidationRecorder(writers["bybit"], DEFAULT_SYMBOLS))
        )
    if args.exchange in ("binance", "both"):
        writers["binance"] = JsonlEventWriter(dirs["binance"])
        recorders.append(
            ("binance", BinanceLiquidationRecorder(writers["binance"], symbols=None))
        )

    for name, rec in recorders:
        rec.start()
        print(f"[start] {name} 爆倉流已連線")
    print(f"寫入 {root.resolve()},每 {STATUS_INTERVAL}s 回報一次,Ctrl+C 停止")

    last_day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    try:
        while True:
            time.sleep(STATUS_INTERVAL)
            now = datetime.now(timezone.utc)
            counts = ", ".join(
                f"{name}={w.count}" for name, w in writers.items()
            )
            print(f"[{now:%Y-%m-%d %H:%M} UTC] 累計事件: {counts}", flush=True)
            # UTC 跨日:把昨天的 jsonl compact 成 parquet
            day = now.strftime("%Y-%m-%d")
            if day != last_day:
                for name, d in dirs.items():
                    for p in compact_finished_days(d):
                        print(f"[compact] {name}: {p.name}", flush=True)
                last_day = day
    except KeyboardInterrupt:
        print("\n停止中…")
    finally:
        for name, rec in recorders:
            rec.stop()
        for w in writers.values():
            w.close()
        counts = ", ".join(f"{name}={w.count}" for name, w in writers.items())
        print(f"已停止。本次錄得: {counts}")


if __name__ == "__main__":
    main()
