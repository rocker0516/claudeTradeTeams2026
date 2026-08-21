"""下載/增量更新鏈上資料(Coin Metrics Community,免費,BTC/ETH 日頻)。

用法:
    .\\.venv\\Scripts\\python.exe scripts\\download_onchain.py
    .\\.venv\\Scripts\\python.exe scripts\\download_onchain.py --assets btc --start 2020-01-01
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tradeteams.data.coinmetrics_client import (
    DEFAULT_ASSETS,
    DEFAULT_ONCHAIN_DIR,
    update_onchain,
)


def main() -> None:
    ap = argparse.ArgumentParser(description="下載 Coin Metrics 免費鏈上資料")
    ap.add_argument("--assets", default=",".join(DEFAULT_ASSETS))
    ap.add_argument("--start", default="2024-01-01")
    ap.add_argument("--data-dir", default=str(DEFAULT_ONCHAIN_DIR))
    args = ap.parse_args()

    for asset in args.assets.split(","):
        asset = asset.strip().lower()
        df = update_onchain(asset, start=args.start, data_dir=args.data_dir)
        nn = df.notna().sum()
        print(
            f"{asset}: {len(df)} 天 ({df.index[0]:%Y-%m-%d} ~ {df.index[-1]:%Y-%m-%d}), "
            f"欄位非空數 min={int(nn.min())} max={int(nn.max())}"
        )


if __name__ == "__main__":
    main()
