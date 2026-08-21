"""趨勢跟蹤一次策略 — 開發窗(2024-01 ~ 2025-12),2026 不看。

預註冊規格(經典海龜,寫程式前定死,不掃參數):
  進場   日收盤突破前 20 日高點 → 多;跌破前 20 日低點 → 空
  出場   反向突破前 10 日通道(多單:跌破 10 日低;空單:破 10 日高)
  倉位   每個部位權重 1/10,組合 gross 上限 1.0(超過等比例縮)
  頻率   日決策、次日生效(組合回測器內建 shift,無前視)
  成本   taker + 逐幣滑價 + 資金費(趨勢持有天~週級,換手低)

變體 B(巨鯨閘門,同參數):進場時要求大戶倉位比 z 同向
  (top_ratio_z > 0 才准做多、< 0 才准做空;z 用 30 日滾動窗)
  ——top_ratio_z 是唯一跨幣同號過門檻的倉位特徵(順勢方向)。

用法:
    .\\.venv\\Scripts\\python.exe scripts\\run_trend_following.py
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

DEV_START = pd.Timestamp("2024-01-01", tz="UTC")
DEV_END = pd.Timestamp("2025-12-31 23:59", tz="UTC")  # 2026 是聖域

UNIVERSE = [
    "BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT", "DOGEUSDT", "BNBUSDT",
    "ADAUSDT", "LINKUSDT", "AVAXUSDT", "LTCUSDT", "BCHUSDT", "SUIUSDT",
    "TRXUSDT", "TONUSDT", "NEARUSDT", "APTUSDT", "ARBUSDT", "OPUSDT",
    "FILUSDT", "ATOMUSDT", "UNIUSDT", "AAVEUSDT", "ETCUSDT", "HBARUSDT",
    "ICPUSDT", "INJUSDT", "TIAUSDT", "SEIUSDT", "DOTUSDT", "WLDUSDT", "ENAUSDT",
]

ENTRY_D, EXIT_D = 20, 10      # 海龜經典
POS_W, GROSS_CAP = 0.10, 1.0
SLIPPAGE = {"BTCUSDT": 0.0002, "ETHUSDT": 0.0003}


def trend_positions(close: pd.Series) -> pd.Series:
    """單幣趨勢狀態機:+1/-1/0(用截至當日收盤的通道,決策次日生效由回測器 shift)。"""
    hi_entry = close.rolling(ENTRY_D).max().shift(1)
    lo_entry = close.rolling(ENTRY_D).min().shift(1)
    hi_exit = close.rolling(EXIT_D).max().shift(1)
    lo_exit = close.rolling(EXIT_D).min().shift(1)
    pos = np.zeros(len(close))
    p = 0
    c = close.to_numpy()
    for i in range(len(c)):
        if np.isnan(hi_entry.iloc[i]):
            pos[i] = 0
            continue
        if p == 0:
            if c[i] > hi_entry.iloc[i]:
                p = 1
            elif c[i] < lo_entry.iloc[i]:
                p = -1
        elif p == 1 and c[i] < lo_exit.iloc[i]:
            p = 0
            if c[i] < lo_entry.iloc[i]:
                p = -1
        elif p == -1 and c[i] > hi_exit.iloc[i]:
            p = 0
            if c[i] > hi_entry.iloc[i]:
                p = 1
        pos[i] = p
    return pd.Series(pos, index=close.index)


def metrics_summary(curve: pd.Series, label: str, extra: str = "") -> None:
    ret = curve.iloc[-1] / curve.iloc[0] - 1
    dret = curve.pct_change().dropna()
    sharpe = dret.mean() / (dret.std() + 1e-12) * np.sqrt(365)
    dd = (curve / curve.cummax() - 1).min()
    yearly = curve.resample("1YE").last().pct_change()
    y0 = curve.resample("1YE").last().iloc[0] / curve.iloc[0] - 1
    print(f"  [{label}] ret={ret*100:+.1f}%  Sharpe={sharpe:.2f}  maxdd={dd*100:.1f}%  "
          f"2024={y0*100:+.1f}%  2025={yearly.iloc[-1]*100:+.1f}%  {extra}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default="data")
    ap.add_argument("--cost-mult", type=float, default=1.0)
    args = ap.parse_args()

    store = ParquetStore(args.data_dir)
    closes, gates = {}, {}
    for sym in UNIVERSE:
        k = store.load_klines(sym, "15")
        if k is None or k.empty:
            continue
        c = k["close"].resample("1D").last()
        if c.index.tz is None:
            c.index = c.index.tz_localize("UTC")
        closes[sym] = c
        # 巨鯨閘門:大戶倉位比 30 日 z(metrics 為 15m,取日終值)
        mp = Path(args.data_dir) / "binance" / "metrics" / f"{sym}.parquet"
        if mp.exists():
            m = pd.read_parquet(mp)["top_position_ratio"].resample("1D").last()
            z = (m - m.rolling(30).mean()) / (m.rolling(30).std() + 1e-12)
            gates[sym] = z
    closes = pd.DataFrame(closes).loc[:DEV_END]
    print(f"幣池 {closes.shape[1]} 幣,{closes.index[0]:%Y-%m-%d} ~ {closes.index[-1]:%Y-%m-%d}")

    # 部位訊號
    pos = pd.DataFrame({s: trend_positions(closes[s].dropna()) for s in closes})
    pos = pos.reindex(closes.index).fillna(0.0)

    gate_df = pd.DataFrame(gates).reindex(closes.index)

    def to_weights(p: pd.DataFrame) -> pd.DataFrame:
        w = p * POS_W
        gross = w.abs().sum(axis=1)
        scale = (GROSS_CAP / gross).clip(upper=1.0).fillna(1.0)
        return w.mul(scale, axis=0)

    # 變體 B:進場需巨鯨同向(既有持倉不強平——閘門只管進場)
    pos_gated = pos.copy()
    for s in pos.columns:
        if s not in gate_df.columns:
            continue
        g = gate_df[s]
        p = pos[s].to_numpy().copy()
        prev = 0.0
        for i in range(len(p)):
            if p[i] != 0 and prev == 0:  # 新進場
                z = g.iloc[i]
                if np.isnan(z) or z * p[i] <= 0:  # 巨鯨不同向 → 不進
                    p[i] = 0
            prev = p[i]
        pos_gated[s] = p

    funding = {s: store.load_funding(s) for s in closes.columns}
    cfg = PortfolioConfig(slippage=SLIPPAGE | {})
    cfg.taker_fee *= args.cost_mult
    if isinstance(cfg.slippage, dict):
        cfg.slippage = {k: v * args.cost_mult for k, v in cfg.slippage.items()}

    print(f"\n===== 趨勢跟蹤(開發窗,成本×{args.cost_mult})=====")
    for label, p in (("A 純趨勢", pos), ("B 巨鯨閘門", pos_gated)):
        w = to_weights(p)
        r = run_portfolio(closes, w, funding=funding, config=cfg)
        n_pos = (p != 0).sum(axis=1).mean()
        metrics_summary(
            r.equity_curve, label,
            f"換手={r.annual_turnover:.0f}x/年  費用={r.total_fees:.0f}  "
            f"資金費={r.total_funding:+.0f}  平均部位數={n_pos:.1f}",
        )
        # holdout:最後 30% 時段
        cut = r.equity_curve.index[0] + (r.equity_curve.index[-1] - r.equity_curve.index[0]) * 0.7
        h = r.equity_curve[r.equity_curve.index >= cut]
        print(f"      holdout(最後30% {cut.date()}~): {(h.iloc[-1]/h.iloc[0]-1)*100:+.2f}%")


if __name__ == "__main__":
    main()
