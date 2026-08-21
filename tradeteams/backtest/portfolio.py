"""多幣組合回測器（權重/報酬制，與單幣事件引擎互補）。

模型假設（適用市場中性、低槓桿組合；文件化以便誠實解讀）：
  - 決策時點 t 給出目標權重，從 t+1 根 bar 開始生效（無前視）
  - 再平衡之間權重視為固定（忽略持倉期間的權重漂移，中性組合影響小）
  - 交易成本 = 權重變動量（turnover）×（taker 費 + 滑價），逐幣計
  - 資金費率按持倉權重逐幣結算（多倉在正費率時支付）
  - 不模擬強平（gross 1.0、雙向對沖下保證金風險極低）
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd


@dataclass
class PortfolioConfig:
    initial_equity: float = 10_000.0
    taker_fee: float = 0.00055
    slippage: dict[str, float] | float = 0.0003   # 可逐幣指定（taker 部位）
    apply_funding: bool = True
    # ---- maker 執行模型（統計近似）----
    # execution="maker_mix"：假設 maker_fill_ratio 的調倉量以掛單成交
    #（付 maker 費 + 逆選擇成本、無滑價），其餘追價用 taker。
    # 逆選擇成本：掛單成交常發生在價格穿越你的價位時（對你不利的時刻），
    # 不是免費的零滑價——用固定 bps 近似。
    execution: str = "taker"          # "taker" | "maker_mix"
    maker_fee: float = 0.0002         # Bybit 一般等級 maker 0.02%
    maker_fill_ratio: float = 0.7     # 保守假設：七成掛單量在窗內成交
    adverse_selection: float = 0.0001 # maker 成交的逆選擇成本 1bp


@dataclass
class PortfolioResult:
    equity_curve: pd.Series
    total_fees: float
    total_funding: float
    avg_gross: float
    annual_turnover: float
    weights_held: pd.DataFrame = field(repr=False, default=None)


def run_portfolio(
    closes: pd.DataFrame,
    weights: pd.DataFrame,
    funding: dict[str, pd.DataFrame] | None = None,
    config: PortfolioConfig | None = None,
) -> PortfolioResult:
    """closes: bar 級收盤價（ts × symbol）；weights: 決策時點的目標權重。"""
    cfg = config or PortfolioConfig()
    closes = closes.sort_index()
    rets = closes.pct_change(fill_method=None)

    # 權重展開到每根 bar：t 決策 → t+1 生效
    w_held = weights.reindex(closes.index).ffill().shift(1).fillna(0.0)

    # 組合毛報酬
    gross_ret = (w_held * rets).sum(axis=1, min_count=1).fillna(0.0)

    # 交易成本：權重變動量 × 逐幣成本率
    dw = w_held.diff().abs().fillna(w_held.abs())
    if isinstance(cfg.slippage, dict):
        taker_rate = pd.Series(
            {s: cfg.taker_fee + cfg.slippage.get(s, 0.0004) for s in closes.columns}
        )
    else:
        taker_rate = pd.Series(cfg.taker_fee + cfg.slippage, index=closes.columns)

    if cfg.execution == "maker_mix":
        maker_rate = cfg.maker_fee + cfg.adverse_selection
        cost_rate = (
            cfg.maker_fill_ratio * maker_rate
            + (1 - cfg.maker_fill_ratio) * taker_rate
        )
    else:
        cost_rate = taker_rate
    cost = (dw * cost_rate).sum(axis=1)

    # 資金費率：事件對齊到其後第一根 bar，flow = -w × rate
    funding_pnl = pd.Series(0.0, index=closes.index)
    if cfg.apply_funding and funding:
        for s, f in funding.items():
            if s not in w_held.columns or f is None or f.empty:
                continue
            pos = closes.index.searchsorted(f.index, side="left")
            ok = pos < len(closes.index)
            aligned = pd.Series(
                f["funding_rate"].to_numpy()[ok], index=closes.index[pos[ok]]
            ).groupby(level=0).sum()
            funding_pnl = funding_pnl.add(
                -w_held[s].reindex(aligned.index) * aligned, fill_value=0.0
            ).reindex(closes.index).fillna(0.0)

    net_ret = gross_ret - cost + funding_pnl
    equity = cfg.initial_equity * (1 + net_ret).cumprod()

    n_years = max((closes.index[-1] - closes.index[0]).days / 365, 1e-9)
    return PortfolioResult(
        equity_curve=equity.rename("equity"),
        total_fees=float((cost * cfg.initial_equity).sum()),   # 近似（未複利）
        total_funding=float((funding_pnl * cfg.initial_equity).sum()),
        avg_gross=float(w_held.abs().sum(axis=1).mean()),
        annual_turnover=float(dw.sum(axis=1).sum() / n_years),
        weights_held=w_held,
    )
