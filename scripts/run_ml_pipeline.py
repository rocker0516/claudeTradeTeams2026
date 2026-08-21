"""ML 管線端到端：特徵 → triple-barrier 標籤 → purged walk-forward
→ OOS 訊號回測 → 績效 + 上線體檢。

用法:
    python scripts/run_ml_pipeline.py --symbol BTCUSDT --interval 60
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
from tradeteams.ml.dataset import make_dataset
from tradeteams.ml.labels import LabelConfig, triple_barrier_labels
from tradeteams.ml.walkforward import WalkForwardConfig, run_walkforward
from tradeteams.regime.llm_regime import LLMRegimeClassifier
from tradeteams.regime.proxy import ProxyRegimeClassifier
from tradeteams.regime.store import RegimeStore
from tradeteams.report.gate import run_gate
from tradeteams.report.metrics import compute_metrics, format_metrics
from tradeteams.report.plots import plot_equity
from tradeteams.risk.manager import RiskConfig, RiskManager
from tradeteams.strategy.ml_signal import MLSignalStrategy


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--symbol", default="BTCUSDT")
    parser.add_argument("--interval", default="60")
    parser.add_argument("--data-dir", default="data")
    parser.add_argument("--out-dir", default="reports")
    parser.add_argument("--horizon", type=int, default=24)
    parser.add_argument("--train-bars", type=int, default=4000)
    parser.add_argument("--test-bars", type=int, default=1000)
    parser.add_argument("--threshold", type=float, default=0.2, help="訊號進場門檻")
    parser.add_argument(
        "--regime", choices=["none", "proxy", "llm"], default="none",
        help="regime 過濾：proxy=量化規則、llm=Claude 分類（標籤有快取，只算缺漏時段）",
    )
    parser.add_argument(
        "--long-regimes", default=None,
        help="逗號分隔的允許做多狀態（如 trend_up,range），預設不限制",
    )
    parser.add_argument(
        "--short-regimes", default=None,
        help="逗號分隔的允許做空狀態（如 trend_down），預設不限制",
    )
    args = parser.parse_args()

    # 1. 資料與特徵
    store = ParquetStore(args.data_dir)
    klines = store.load_klines(args.symbol, args.interval)
    if klines is None or klines.empty:
        sys.exit("找不到本地 K 線，請先跑 scripts/download_data.py")
    funding = store.load_funding(args.symbol)
    oi = store.load_open_interest(args.symbol, args.interval)
    data = build_features(merge_market_data(klines, funding, oi))
    print(f"資料: {data.index[0]} ~ {data.index[-1]}（{len(data)} bars）")

    # 2. 標籤
    label_cfg = LabelConfig(horizon=args.horizon)
    labels = triple_barrier_labels(data, label_cfg)
    dist = labels.value_counts(normalize=True).sort_index()
    print(f"標籤分佈: {dict((int(k), round(v, 3)) for k, v in dist.items())}")

    # 3. Walk-forward
    X, y = make_dataset(data, labels)
    wf_cfg = WalkForwardConfig(
        train_bars=args.train_bars,
        test_bars=args.test_bars,
        purge_bars=max(args.horizon, 24),
    )
    wf = run_walkforward(X, y, wf_cfg)

    print(f"\nWalk-forward: {len(wf.folds)} folds, "
          f"訊號-標籤相關為正的比例 = {wf.positive_fold_ratio:.0%}")
    for f in wf.folds:
        print(f"  fold {f.fold}: test {f.test_start.date()}~{f.test_end.date()} "
              f"acc={f.accuracy:.3f} corr={f.signal_label_corr:+.3f}")
    print("\n特徵重要性 (top 10):")
    print(wf.feature_importance.head(10).to_string())

    # 4. Regime 標籤（有快取：只對缺漏時段計算，LLM 不會重複呼叫）
    bt_data = data.copy()
    bt_data["ml_signal"] = wf.oos_signal
    if args.regime != "none":
        classifier = (
            ProxyRegimeClassifier() if args.regime == "proxy" else LLMRegimeClassifier()
        )
        regime_labels = RegimeStore(args.data_dir).get_or_compute(
            classifier, data, args.symbol, args.interval
        )
        bt_data["regime"] = regime_labels
        dist = regime_labels.value_counts(normalize=True)
        print(f"\nRegime 分佈 ({args.regime}): "
              f"{ {k: round(v, 3) for k, v in dist.items()} }")

    long_regimes = args.long_regimes.split(",") if args.long_regimes else None
    short_regimes = args.short_regimes.split(",") if args.short_regimes else None

    # 5. OOS 訊號回測（只在有 OOS 訊號的 bar 交易）
    strategy_factory = lambda: MLSignalStrategy(
        long_threshold=args.threshold, short_threshold=-args.threshold,
        long_regimes=long_regimes, short_regimes=short_regimes,
    )
    engine = BacktestEngine(
        config=BacktestConfig(),
        risk=RiskManager(RiskConfig(max_exposure=1.0, max_drawdown=0.25, stop_loss_pct=0.05)),
    )
    result = engine.run(strategy_factory(), bt_data, funding)
    print()
    print(format_metrics(compute_metrics(result)))

    out = Path(args.out_dir) / f"{args.symbol}_{args.interval}_ml_signal.png"
    plot_equity(result, out, title=f"{args.symbol} ML signal (OOS)")
    print(f"權益曲線圖: {out}")

    # 6. 上線體檢
    print()
    print(run_gate(strategy_factory, bt_data, funding).format())


if __name__ == "__main__":
    main()
