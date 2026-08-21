"""橫斷面市場中性管線端到端（階段 2+3）：

12 幣特徵框 → pooled LightGBM walk-forward → OOS 分數
→ 遲滯多空組合 → 全成本回測 → 體檢（全成本/成本×1.5/holdout）+ BTC beta 檢查
並附單特徵基準（-mom_72h）對照，看模型有沒有比最強單特徵好。

用法:
    python scripts/run_cross_section.py
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np
import pandas as pd

from tradeteams.backtest.portfolio import PortfolioConfig, run_portfolio
from tradeteams.data.storage import ParquetStore
from tradeteams.ml.cross_section import build_symbol_frame
from tradeteams.ml.pooled import make_pooled_dataset, run_pooled_walkforward
from tradeteams.portfolio.construct import hysteresis_weights

UNIVERSE = [
    "BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT", "DOGEUSDT", "BNBUSDT",
    "ADAUSDT", "LINKUSDT", "AVAXUSDT", "LTCUSDT", "BCHUSDT", "SUIUSDT",
    "TRXUSDT", "TONUSDT", "NEARUSDT", "APTUSDT", "ARBUSDT", "OPUSDT",
    "FILUSDT", "ATOMUSDT", "UNIUSDT", "AAVEUSDT", "ETCUSDT", "HBARUSDT",
    "ICPUSDT", "INJUSDT", "TIAUSDT", "SEIUSDT", "DOTUSDT", "FETUSDT",
    "WLDUSDT", "ENAUSDT",
]
SLIPPAGE = {"BTCUSDT": 0.0002, "ETHUSDT": 0.0003}  # 其餘幣用預設 0.0004
BARS_PER_YEAR = 365 * 24 * 4  # 15m


def equity_stats(equity: pd.Series, tag: str) -> dict:
    ret = equity.pct_change().dropna()
    total = equity.iloc[-1] / equity.iloc[0] - 1
    sharpe = ret.mean() / ret.std() * np.sqrt(BARS_PER_YEAR) if ret.std() > 0 else np.nan
    dd = (equity / equity.cummax() - 1).min()
    print(f"  [{tag}] return={total*100:+.2f}%  sharpe={sharpe:.2f}  maxdd={dd*100:.1f}%")
    return {"return": total, "sharpe": sharpe, "maxdd": dd}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", default="data")
    parser.add_argument("--top-q", type=float, default=0.25)
    parser.add_argument("--exit-q", type=float, default=0.45)
    parser.add_argument("--smooth", type=int, default=1,
                        help="分數 EMA 平滑窗（取樣期數，1=不平滑）")
    parser.add_argument("--rebalance-every", type=int, default=1,
                        help="每幾個取樣期再平衡一次（取樣為 4h，6=每日）")
    parser.add_argument("--execution", choices=["taker", "maker_mix"], default="taker",
                        help="maker_mix: 七成調倉量以掛單成交（maker費+逆選擇），其餘 taker")
    args = parser.parse_args()

    # 1. 特徵框
    frames = {}
    for s in UNIVERSE:
        f = build_symbol_frame(s, args.data_dir)
        if f is not None:
            frames[s] = f
    print(f"幣池: {len(frames)} 個幣")

    # 2. Pooled 模型 walk-forward
    dataset = make_pooled_dataset(frames)
    print(f"pooled 樣本: {len(dataset)} 筆, 特徵 {len(dataset.columns) - 1} 個")
    wf = run_pooled_walkforward(dataset)
    print(f"\nPooled walk-forward: {len(wf.folds)} folds")
    for f in wf.folds:
        print(f"  fold {f.fold}: {f.test_start.date()}~{f.test_end.date()} CS-IC={f.cs_ic:+.4f}")
    oos_ics = [f.cs_ic for f in wf.folds]
    print(f"  平均 OOS CS-IC = {np.mean(oos_ics):+.4f}（單特徵最強 mom_72h 約 0.042）")
    print("特徵重要性:")
    print(wf.feature_importance.to_string())

    # 3. 價格與資金費率
    store = ParquetStore(args.data_dir)
    closes = pd.DataFrame({
        s: store.load_klines(s, "15")["close"] for s in frames
    }).sort_index()
    funding = {s: store.load_funding(s) for s in frames}

    # 4. 組合構建與回測（模型分數；EMA 平滑 + 降頻皆為因果操作，無前視）
    scores = wf.oos_scores
    if args.smooth > 1:
        scores = scores.ewm(span=args.smooth).mean()
    if args.rebalance_every > 1:
        scores = scores.iloc[::args.rebalance_every]
    weights = hysteresis_weights(scores, top_q=args.top_q, exit_q=args.exit_q)
    config = PortfolioConfig(slippage=SLIPPAGE, execution=args.execution)
    result = run_portfolio(closes, weights, funding, config)

    print(f"\n===== 模型組合（OOS, top {args.top_q:.0%} / exit {args.exit_q:.0%}）=====")
    stats = equity_stats(result.equity_curve, "full_cost")
    print(f"  年換手 {result.annual_turnover:.0f}x, 平均 gross {result.avg_gross:.2f}, "
          f"fees~{result.total_fees:.0f}, funding~{result.total_funding:+.0f}")

    # 無成本對照（診斷用）：分辨「沒 alpha」還是「alpha 被成本吃掉」
    free = run_portfolio(closes, weights, funding,
                         PortfolioConfig(taker_fee=0.0, slippage=0.0))
    equity_stats(free.equity_curve, "zero_cost（診斷）")

    # BTC beta 檢查（市場中性驗證）
    port_ret = result.equity_curve.pct_change()
    btc_ret = closes["BTCUSDT"].pct_change()
    beta = port_ret.corr(btc_ret)
    print(f"  對 BTC 報酬相關 = {beta:+.3f}（|值| < 0.2 視為中性）")

    # 5. 單特徵基準對照：-mom_72h 直接當分數
    base_scores = -pd.DataFrame({
        s: f["mom_72h"] for s, f in frames.items()
    }).reindex(scores.index)
    base_weights = hysteresis_weights(base_scores, top_q=args.top_q, exit_q=args.exit_q)
    base_result = run_portfolio(closes, base_weights, funding, config)
    print("\n===== 基準：單特徵 -mom_72h（同構建規則）=====")
    equity_stats(base_result.equity_curve, "full_cost")

    # 6. 體檢
    print("\n===== 上線體檢（模型組合）=====")
    # 壓力：費用 ×1.5；maker 模式下 fill ratio 同時劣化到 0.5
    stress = PortfolioConfig(
        taker_fee=config.taker_fee * 1.5,
        slippage={s: SLIPPAGE.get(s, 0.0004) * 1.5 for s in frames},
        execution=args.execution,
        maker_fee=config.maker_fee * 1.5,
        maker_fill_ratio=0.5 if args.execution == "maker_mix" else config.maker_fill_ratio,
        adverse_selection=config.adverse_selection * 1.5,
    )
    stress_result = run_portfolio(closes, weights, funding, stress)
    s_stress = equity_stats(stress_result.equity_curve, "cost_x1.5")

    split_ts = result.equity_curve.index[int(len(result.equity_curve) * 0.7)]
    hold_eq = result.equity_curve.loc[split_ts:]
    hold_ret = hold_eq.iloc[-1] / hold_eq.iloc[0] - 1
    print(f"  [holdout 30%] return={hold_ret*100:+.2f}%  ({split_ts.date()} ~)")

    checks = {
        "full_cost": stats["return"] > 0,
        "cost_stress": s_stress["return"] > 0,
        "holdout": hold_ret > 0,
        "btc_neutral": abs(beta) < 0.2,
    }
    for name, ok in checks.items():
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}")
    print(f"\n結果: {'PASS — 可進入模擬盤階段' if all(checks.values()) else 'FAIL — 未達上線標準'}")


if __name__ == "__main__":
    main()
