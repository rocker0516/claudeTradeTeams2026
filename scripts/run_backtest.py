"""端到端回測示範：讀本地資料 → 建特徵 → 跑範例策略 → 輸出報告。

用法:
    python scripts/run_backtest.py --symbol BTCUSDT --interval 60 --strategy ma_cross
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tradeteams.backtest.engine import BacktestEngine
from tradeteams.backtest.types import BacktestConfig
from tradeteams.data.storage import ParquetStore
from tradeteams.features.pipeline import build_features, merge_market_data
from tradeteams.report.gate import run_gate
from tradeteams.report.metrics import compute_metrics, format_metrics
from tradeteams.report.plots import plot_equity
from tradeteams.risk.manager import RiskConfig, RiskManager
from tradeteams.strategy.examples import BuyAndHold, MACross

STRATEGIES = {
    "buy_and_hold": BuyAndHold,
    "ma_cross": MACross,
}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--symbol", default="BTCUSDT")
    parser.add_argument("--interval", default="60")
    parser.add_argument("--strategy", default="ma_cross", choices=STRATEGIES)
    parser.add_argument("--data-dir", default="data")
    parser.add_argument("--out-dir", default="reports")
    parser.add_argument("--gate", action="store_true", help="跑上線體檢（全成本/成本壓力/holdout）")
    args = parser.parse_args()

    store = ParquetStore(args.data_dir)
    klines = store.load_klines(args.symbol, args.interval)
    if klines is None or klines.empty:
        sys.exit(f"找不到 {args.symbol} {args.interval} 的本地 K 線，請先跑 scripts/download_data.py")
    funding = store.load_funding(args.symbol)
    oi = store.load_open_interest(args.symbol, args.interval)

    data = build_features(merge_market_data(klines, funding, oi))
    print(f"資料範圍: {data.index[0]} ~ {data.index[-1]}（{len(data)} bars）")

    strategy = STRATEGIES[args.strategy]()
    engine = BacktestEngine(
        config=BacktestConfig(),
        risk=RiskManager(RiskConfig(max_exposure=1.0, max_drawdown=0.25, stop_loss_pct=0.05)),
    )
    result = engine.run(strategy, data, funding)

    metrics = compute_metrics(result)
    print(format_metrics(metrics))

    out = Path(args.out_dir) / f"{args.symbol}_{args.interval}_{strategy.name}.png"
    plot_equity(result, out, title=f"{args.symbol} {args.interval}m {strategy.name}")
    print(f"權益曲線圖: {out}")

    if args.gate:
        report = run_gate(STRATEGIES[args.strategy], data, funding)
        print(report.format())


if __name__ == "__main__":
    main()
