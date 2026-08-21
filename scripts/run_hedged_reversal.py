"""對沖式 funding 反轉回測 — 開發窗(2024-01 ~ 2025-12),2026 不看。

結構:事件幣出現極端負 funding(z<=-2.5 穿越)→ 做多該幣 + 做空等額 BTC,
TP/SL/timeout 與單腿版凍結參數一致,但作用在相對價格上。
參數全部沿用凍結值,不掃參數;唯一的新自由度是「對沖」這個結構本身。

用法:
    .\\.venv\\Scripts\\python.exe scripts\\run_hedged_reversal.py
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np
import pandas as pd

from tradeteams.data.storage import ParquetStore
from tradeteams.features.multi_tf import build_mtf_features
from tradeteams.meta.hedged import (
    HedgedEventConfig,
    portfolio_equity,
    simulate_symbol_events,
)
from tradeteams.meta.primary import FundingReversalConfig, primary_signal

DEV_START = pd.Timestamp("2024-01-01", tz="UTC")
DEV_END = pd.Timestamp("2025-12-31 23:59", tz="UTC")  # 2026 是聖域

# 事件池:31 幣扣掉 BTC(對沖腿)
UNIVERSE = [
    "ETHUSDT", "SOLUSDT", "XRPUSDT", "DOGEUSDT", "BNBUSDT",
    "ADAUSDT", "LINKUSDT", "AVAXUSDT", "LTCUSDT", "BCHUSDT", "SUIUSDT",
    "TRXUSDT", "TONUSDT", "NEARUSDT", "APTUSDT", "ARBUSDT", "OPUSDT",
    "FILUSDT", "ATOMUSDT", "UNIUSDT", "AAVEUSDT", "ETCUSDT", "HBARUSDT",
    "ICPUSDT", "INJUSDT", "TIAUSDT", "SEIUSDT", "DOTUSDT", "WLDUSDT", "ENAUSDT",
]

Z_ENTRY = 2.5  # 凍結(sweep_primary.py)


def _clip_tz(df: pd.DataFrame | None) -> pd.DataFrame | None:
    if df is None:
        return None
    if df.index.tz is None:
        df = df.copy()
        df.index = df.index.tz_localize("UTC")
    return df.loc[DEV_START:DEV_END]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default="data")
    ap.add_argument("--cost-mult", type=float, default=1.0,
                    help="成本壓力測試:費用與滑價乘數")
    args = ap.parse_args()

    store = ParquetStore(args.data_dir)
    cfg = HedgedEventConfig()
    cfg.taker_fee *= args.cost_mult
    cfg.slippage_coin *= args.cost_mult
    cfg.slippage_btc *= args.cost_mult

    btc_k = _clip_tz(store.load_klines("BTCUSDT", "15"))
    btc_funding = _clip_tz(store.load_funding("BTCUSDT"))

    all_events = []
    for sym in UNIVERSE:
        k = _clip_tz(store.load_klines(sym, "15"))
        if k is None or k.empty:
            continue
        funding = _clip_tz(store.load_funding(sym))
        data = build_mtf_features(k, funding, None)
        side = primary_signal(
            data, FundingReversalConfig(z_entry=Z_ENTRY, cooldown_bars=48)
        ).clip(lower=0)  # long-only
        evs = simulate_symbol_events(
            sym, side, data, btc_k, funding, btc_funding, cfg
        )
        all_events.extend(evs)
        if evs:
            wr = np.mean([e.net_return > 0 for e in evs])
            print(f"{sym}: events={len(evs)} win={wr:.0%} "
                  f"avg_rel={np.mean([e.rel_return for e in evs])*1e4:+.0f}bp")

    curve, taken = portfolio_equity(all_events, cfg)
    if curve.empty:
        print("無事件")
        return

    ret = curve.iloc[-1] / 10_000.0 - 1
    daily = curve.resample("1D").last().ffill()
    dret = daily.pct_change().dropna()
    sharpe = dret.mean() / (dret.std() + 1e-12) * np.sqrt(365)
    dd = (daily / daily.cummax() - 1).min()
    wins = np.mean([e.net_return > 0 for e in taken])
    total_cost = sum(e.cost * cfg.exposure for e in taken) * 10_000
    total_fund = sum(e.funding_pnl * cfg.exposure for e in taken) * 10_000
    reasons = pd.Series([e.exit_reason for e in taken]).value_counts().to_dict()

    print(f"\n===== 對沖式 funding 反轉(開發窗,成本×{args.cost_mult})=====")
    print(f"事件: 觸發 {len(all_events)}、執行 {len(taken)}(併發帽 {cfg.max_concurrent})")
    print(f"總報酬: {ret*100:+.2f}%   Sharpe(日): {sharpe:.2f}   maxdd: {dd*100:.2f}%")
    print(f"勝率: {wins:.1%}   出場: {reasons}")
    print(f"成本合計(名目對權益): {total_cost:.0f} USDT   funding 淨額: {total_fund:+.0f} USDT")

    # 簡化 gate:最後 30% 時段
    cut = curve.index[0] + (curve.index[-1] - curve.index[0]) * 0.7
    hold = curve[curve.index >= cut]
    if len(hold) > 1:
        hret = hold.iloc[-1] / hold.iloc[0] - 1
        print(f"holdout(最後30%時段 {cut.date()}~): {hret*100:+.2f}%")


if __name__ == "__main__":
    main()
