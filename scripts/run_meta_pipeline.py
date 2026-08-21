"""Meta-labeling 管線端到端（15m 決策頻率）：

多時間框架特徵 → 資金費率反轉一次策略 → 事件標籤 → 事件級 walk-forward
→ 兩組回測對照（純一次策略 vs meta 過濾）→ 上線體檢。

用法:
    python scripts/run_meta_pipeline.py --symbol BTCUSDT
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np

from tradeteams.backtest.engine import BacktestEngine
from tradeteams.backtest.types import BacktestConfig
from tradeteams.data.storage import ParquetStore
from tradeteams.features.multi_tf import build_mtf_features, mtf_feature_columns
from tradeteams.meta.dataset import MetaLabelConfig, label_events, make_event_dataset
from tradeteams.meta.primary import FundingReversalConfig, primary_signal
from tradeteams.ml.screen import format_ic_report, ic_report
from tradeteams.ml.model import SignalModel, small_event_model
from tradeteams.ml.walkforward import WalkForwardConfig, run_walkforward
from tradeteams.report.gate import run_gate
from tradeteams.report.metrics import compute_metrics, format_metrics
from tradeteams.report.plots import plot_equity
from tradeteams.risk.manager import RiskConfig, RiskManager
from tradeteams.strategy.meta_event import MetaEventStrategy

INTERVAL = "15"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--symbol", default="BTCUSDT")
    parser.add_argument("--data-dir", default="data")
    parser.add_argument("--out-dir", default="reports")
    parser.add_argument("--z-entry", type=float, default=1.5)
    parser.add_argument("--cooldown", type=int, default=48, help="事件冷卻（bar 數）")
    parser.add_argument("--horizon", type=int, default=96, help="最長持有（bar 數）")
    parser.add_argument("--prob-threshold", type=float, default=0.55)
    args = parser.parse_args()

    # 1. 資料與多時間框架特徵
    store = ParquetStore(args.data_dir)
    klines = store.load_klines(args.symbol, INTERVAL)
    if klines is None or klines.empty:
        sys.exit("找不到 15m K 線，請先跑 download_data.py --interval 15")
    funding = store.load_funding(args.symbol)
    oi = store.load_open_interest(args.symbol, INTERVAL)
    data = build_mtf_features(klines, funding, oi)
    print(f"資料: {data.index[0]} ~ {data.index[-1]}（{len(data)} bars, 15m）")

    # 2. 一次策略事件
    side = primary_signal(
        data, FundingReversalConfig(z_entry=args.z_entry, cooldown_bars=args.cooldown)
    )
    n_long, n_short = int((side > 0).sum()), int((side < 0).sum())
    print(f"一次策略事件: {n_long + n_short}（多 {n_long} / 空 {n_short}）")

    # 順手快篩：funding_z 本身對未來報酬有沒有資訊
    print(format_ic_report(
        ic_report(-data["funding_z"], data["close"], args.horizon), "-funding_z(反向)"
    ))

    # 3. 事件標籤
    events = label_events(data, side, MetaLabelConfig(horizon=args.horizon))
    if len(events) < 60:
        sys.exit(f"事件數太少（{len(events)}），把 --z-entry 調低再試")
    base_rate = events["label"].mean()
    print(f"事件標籤: {len(events)} 筆, 一次策略原始勝率 = {base_rate:.1%}")
    for s in (1, -1):
        sub = events[events["side"] == s]
        if len(sub):
            print(f"  side={s:+d}: {len(sub)} 筆, 勝率 {sub['label'].mean():.1%}")

    # 4. 事件級 walk-forward
    feature_cols = mtf_feature_columns(data)
    X, y = make_event_dataset(data, events, feature_cols)
    n_events = len(X)
    train_n = max(int(n_events * 0.4), 40)
    test_n = max(int(n_events * 0.1), 10)
    wf = run_walkforward(
        X, y,
        WalkForwardConfig(train_bars=train_n, test_bars=test_n, purge_bars=3),
        model_factory=lambda: SignalModel(small_event_model()),
    )
    print(f"\nWalk-forward: {len(wf.folds)} folds（事件級, train={train_n}, test={test_n}）")
    for f in wf.folds:
        print(f"  fold {f.fold}: {f.test_start.date()}~{f.test_end.date()} corr={f.signal_label_corr:+.3f}")
    print("特徵重要性 (top 8):")
    print(wf.feature_importance.head(8).to_string())

    # OOS P(win) 與其標籤的關係
    oos = wf.oos_signal  # 二元模型下 = P(win)
    oos_y = y.loc[oos.index]
    hi = oos_y[oos >= args.prob_threshold]
    lo = oos_y[oos < args.prob_threshold]
    print(f"\nOOS 檢驗: P>= {args.prob_threshold} 的事件 {len(hi)} 筆勝率 {hi.mean():.1%} | "
          f"P< 門檻 {len(lo)} 筆勝率 {lo.mean():.1%} | 全體 {oos_y.mean():.1%}")

    # 5. 回測對照
    bt_data = data.copy()
    bt_data["primary_side"] = side
    bt_data["meta_prob"] = np.nan
    bt_data.loc[oos.index, "meta_prob"] = oos

    # SL 由策略的 ATR 掛單處理（與標籤一致），風控層不再疊加固定 % 停損
    risk_config = RiskConfig(max_exposure=1.0, max_drawdown=0.25, stop_loss_pct=None)

    def run_bt(threshold: float, tag: str):
        engine = BacktestEngine(
            config=BacktestConfig(),
            risk=RiskManager(risk_config),
        )
        strategy = MetaEventStrategy(prob_threshold=threshold, hold_bars=args.horizon)
        result = engine.run(strategy, bt_data, funding)
        print(f"\n===== {tag} =====")
        print(format_metrics(compute_metrics(result)))
        return result

    run_bt(threshold=0.0, tag="基準：一次策略全收（OOS 事件, 不過濾）")
    result = run_bt(threshold=args.prob_threshold,
                    tag=f"Meta 過濾：P(win) >= {args.prob_threshold}")

    out = Path(args.out_dir) / f"{args.symbol}_15_meta_event.png"
    plot_equity(result, out, title=f"{args.symbol} 15m meta-labeling (OOS)")
    print(f"權益曲線圖: {out}")

    # 6. 上線體檢（對 meta 版）
    print()
    print(run_gate(
        lambda: MetaEventStrategy(prob_threshold=args.prob_threshold, hold_bars=args.horizon),
        bt_data, funding, risk_config=risk_config,
    ).format())


if __name__ == "__main__":
    main()
