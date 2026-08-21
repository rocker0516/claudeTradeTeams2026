"""慢因子市場中性組合 — 開發窗（2024-01~2025-12）驗證，2026 不碰。

設計（先驗定死，不掃參數）：
  分數 = -z(vol_30d) - z(funding_avg_7d) + z(mom_30d)   〔橫斷面 z，等權合成〕
  方向由 IC 篩查給定；週再平衡；top 25% / exit 45%；maker 執行。
另跑單因子 vol_30d 版對照（它一枝獨秀，看合成有沒有加值）。

用法:
    python scripts/run_slow_portfolio.py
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
from tradeteams.portfolio.construct import hysteresis_weights

DEV_END = pd.Timestamp("2025-12-31 23:59", tz="UTC")

UNIVERSE = [
    "BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT", "DOGEUSDT", "BNBUSDT",
    "ADAUSDT", "LINKUSDT", "AVAXUSDT", "LTCUSDT", "BCHUSDT", "SUIUSDT",
    "TRXUSDT", "TONUSDT", "NEARUSDT", "APTUSDT", "ARBUSDT", "OPUSDT",
    "FILUSDT", "ATOMUSDT", "UNIUSDT", "AAVEUSDT", "ETCUSDT", "HBARUSDT",
    "ICPUSDT", "INJUSDT", "TIAUSDT", "SEIUSDT", "DOTUSDT", "WLDUSDT", "ENAUSDT",
]
SLIPPAGE = {"BTCUSDT": 0.0002, "ETHUSDT": 0.0003}
BARS_PER_YEAR = 365 * 24 * 4


def cs_z(wide: pd.DataFrame) -> pd.DataFrame:
    """逐時點橫斷面 z-score。"""
    return wide.sub(wide.mean(axis=1), axis=0).div(wide.std(axis=1), axis=0)


def equity_stats(equity: pd.Series, tag: str) -> dict:
    ret = equity.pct_change(fill_method=None).dropna()
    total = equity.iloc[-1] / equity.iloc[0] - 1
    sharpe = ret.mean() / ret.std() * np.sqrt(BARS_PER_YEAR) if ret.std() > 0 else np.nan
    dd = (equity / equity.cummax() - 1).min()
    print(f"  [{tag}] return={total*100:+.2f}%  sharpe={sharpe:.2f}  maxdd={dd*100:.1f}%")
    return {"return": total, "sharpe": sharpe, "maxdd": dd}


def beta_hedge(weights: pd.DataFrame, closes: pd.DataFrame) -> pd.DataFrame:
    """用 BTC 腿把組合 beta 歸零：w_btc -= Σ(w_i × beta_i)。

    beta_i = 該幣日報酬對 BTC 日報酬的 30 天滾動 beta（只用過去資料）。"""
    daily = closes.resample("1D").last()
    rets = daily.pct_change(fill_method=None)
    btc = rets["BTCUSDT"]
    cov = rets.rolling(30).cov(btc)
    var = btc.rolling(30).var()
    betas = cov.div(var, axis=0).clip(-3, 3)

    hedged = weights.copy()
    for ts in weights.index:
        b_row = betas.loc[:ts].iloc[-1] if len(betas.loc[:ts]) else None
        if b_row is None or b_row.isna().all():
            continue
        port_beta = (weights.loc[ts] * b_row.reindex(weights.columns).fillna(1.0)).sum()
        hedged.loc[ts, "BTCUSDT"] = hedged.loc[ts, "BTCUSDT"] - port_beta
    return hedged


def backtest(scores_daily: pd.DataFrame, closes, funding, tag: str, hedge: bool = True) -> None:
    weekly_scores = scores_daily.iloc[::7]           # 週再平衡
    weights = hysteresis_weights(weekly_scores, top_q=0.25, exit_q=0.45)
    if hedge:
        weights = beta_hedge(weights, closes)

    config = PortfolioConfig(slippage=SLIPPAGE, execution="maker_mix")
    result = run_portfolio(closes, weights, funding, config)
    print(f"\n===== {tag} =====")
    stats = equity_stats(result.equity_curve, "full_cost(maker)")
    print(f"  年換手 {result.annual_turnover:.0f}x, 平均 gross {result.avg_gross:.2f}, "
          f"funding~{result.total_funding:+.0f}")

    port_ret = result.equity_curve.pct_change(fill_method=None)
    btc_ret = closes["BTCUSDT"].pct_change(fill_method=None)
    print(f"  對 BTC 報酬相關 = {port_ret.corr(btc_ret):+.3f}")

    # 年度切片（開發窗內的穩定性）
    for year, eq in result.equity_curve.groupby(result.equity_curve.index.year):
        yr_ret = eq.iloc[-1] / eq.iloc[0] - 1
        r = eq.pct_change(fill_method=None).dropna()
        yr_sharpe = r.mean() / r.std() * np.sqrt(BARS_PER_YEAR) if r.std() > 0 else np.nan
        print(f"    {year}: return={yr_ret*100:+.1f}%  sharpe={yr_sharpe:.2f}")

    stress = PortfolioConfig(
        taker_fee=0.00055 * 1.5,
        slippage={s: SLIPPAGE.get(s, 0.0004) * 1.5 for s in closes.columns},
        execution="maker_mix", maker_fee=0.0002 * 1.5,
        maker_fill_ratio=0.5, adverse_selection=0.00015,
    )
    equity_stats(run_portfolio(closes, weights, funding, stress).equity_curve, "cost_stress")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", default="data")
    args = parser.parse_args()

    frames = {}
    for s in UNIVERSE:
        f = build_symbol_frame(s, args.data_dir)
        if f is not None:
            frames[s] = f.loc[:DEV_END]
    print(f"幣池: {len(frames)} 個幣（開發窗，2026 未觸碰）")

    daily_idx = None
    def wide(col):
        nonlocal daily_idx
        w = pd.DataFrame({s: f[col] for s, f in frames.items() if col in f.columns})
        w = w.iloc[::96]  # 日取樣
        if daily_idx is None:
            daily_idx = w.index
        return w.reindex(daily_idx)

    z_vol = cs_z(wide("vol_30d"))
    z_fund = cs_z(wide("funding_avg_7d"))
    z_mom = cs_z(wide("mom_30d"))

    store = ParquetStore(args.data_dir)
    closes = pd.DataFrame({
        s: store.load_klines(s, "15")["close"] for s in frames
    }).sort_index().loc[:DEV_END]
    funding = {s: store.load_funding(s) for s in frames}
    funding = {s: (f.loc[:DEV_END] if f is not None else None) for s, f in funding.items()}

    composite = (-z_vol - z_fund + z_mom) / 3
    backtest(composite, closes, funding, "三因子合成（無對沖, 對照）", hedge=False)
    backtest(composite, closes, funding, "三因子合成 + BTC beta 對沖")


if __name__ == "__main__":
    main()
