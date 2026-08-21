"""對沖式事件回測:做多事件幣 + 做空等額 BTC,收割相對超額。

背景:funding 極端反轉訊號的「相對擇時價值」已跨幣驗證(相對超額全為正),
但絕對報酬打不過趨勢重力(熊市 -17%~-22%)。本模組把 beta 對沖掉,
P&L 路徑改為相對價格 rel = P_coin / P_btc。

模型假設(保守方向):
  - 進場:事件次一根 bar 的開盤(兩腿同時成交)
  - 障礙:TP/SL 以 15m「收盤」判定(不假裝知道價差的盤中高低——
    單腿引擎的盤中觸價在價差上無法可信重建),同根先看 SL
  - 軌距:事件幣的 h4_atr_pct(與單腿版/標籤器一致)
  - 成本:兩腿各付 taker 費 + 各自滑價,進出共 4 次
  - funding:多腿付事件幣費率、空 BTC 腿收 BTC 費率(逐 8h 結算近似)
  - 併發上限:同時最多 max_concurrent 個事件,超過的直接跳過(風控帽)
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass
class HedgedEventConfig:
    tp_atr_mult: float = 4.0        # 凍結參數(sweep_primary.py, BTC 前 70%)
    sl_atr_mult: float = 1.5
    hold_bars: int = 96             # 15m × 96 = 24h
    exposure: float = 0.5           # 單事件曝險(權益倍數,每腿名目 = exposure×權益)
    max_concurrent: int = 2         # 總曝險帽 = exposure × max_concurrent
    taker_fee: float = 0.00055
    slippage_coin: float = 0.0004
    slippage_btc: float = 0.0002


@dataclass
class HedgedEvent:
    symbol: str
    entry_ts: pd.Timestamp
    exit_ts: pd.Timestamp
    exit_reason: str                # tp / sl / timeout / eod
    rel_return: float               # 相對報酬(未計成本)
    funding_pnl: float              # funding 淨額(權益比例,+為收)
    cost: float                     # 兩腿費用+滑價(權益比例)
    net_return: float               # exposure 加權後對權益的貢獻


def simulate_symbol_events(
    symbol: str,
    events: pd.Series,              # 有號事件序列(index 對齊 coin bars;只取 +1 多)
    coin: pd.DataFrame,             # 15m bars,需含 open/close/h4_atr_pct
    btc: pd.DataFrame,              # 15m bars,需含 open/close(同 index 對齊後使用)
    coin_funding: pd.DataFrame | None,
    btc_funding: pd.DataFrame | None,
    cfg: HedgedEventConfig,
) -> list[HedgedEvent]:
    """單一幣的事件模擬(不管併發;組合層再套併發帽)。"""
    idx = coin.index.intersection(btc.index)
    coin = coin.loc[idx]
    btc = btc.loc[idx]
    events = events.reindex(idx).fillna(0.0)

    co, cc = coin["open"].to_numpy(), coin["close"].to_numpy()
    bo, bc = btc["open"].to_numpy(), btc["close"].to_numpy()
    atr = coin["h4_atr_pct"].to_numpy()
    ev = events.to_numpy()
    n = len(idx)

    cost_per_event = 2 * (cfg.taker_fee + cfg.slippage_coin) + 2 * (
        cfg.taker_fee + cfg.slippage_btc
    )

    def _funding_sum(fdf: pd.DataFrame | None, t0, t1) -> float:
        if fdf is None or fdf.empty:
            return 0.0
        col = "funding_rate" if "funding_rate" in fdf.columns else fdf.columns[0]
        m = (fdf.index > t0) & (fdf.index <= t1)
        return float(fdf.loc[m, col].sum())

    out: list[HedgedEvent] = []
    for i in np.flatnonzero(ev > 0):          # long-only
        if i + 1 >= n or not np.isfinite(atr[i]) or atr[i] <= 0:
            continue
        e = i + 1                              # 次根開盤進場
        rel_entry = co[e] / bo[e]
        tp = rel_entry * (1 + cfg.tp_atr_mult * atr[i])
        sl = rel_entry * (1 - cfg.sl_atr_mult * atr[i])
        last = min(e + cfg.hold_bars, n - 1)
        exit_j, reason = last, "timeout" if e + cfg.hold_bars <= n - 1 else "eod"
        for j in range(e, last + 1):
            rel = cc[j] / bc[j]
            if rel <= sl:                      # 同根雙觸保守判 SL 先
                exit_j, reason = j, "sl"
                break
            if rel >= tp:
                exit_j, reason = j, "tp"
                break
        rel_exit = cc[exit_j] / bc[exit_j]
        rel_ret = rel_exit / rel_entry - 1
        t0, t1 = idx[e], idx[exit_j]
        # 多幣腿:付 coin funding(正=多付);空 BTC 腿:收 BTC funding
        fpnl = -_funding_sum(coin_funding, t0, t1) + _funding_sum(btc_funding, t0, t1)
        net = cfg.exposure * (rel_ret + fpnl - cost_per_event)
        out.append(HedgedEvent(
            symbol=symbol, entry_ts=t0, exit_ts=t1, exit_reason=reason,
            rel_return=rel_ret, funding_pnl=fpnl,
            cost=cost_per_event, net_return=net,
        ))
    return out


def portfolio_equity(
    events: list[HedgedEvent],
    cfg: HedgedEventConfig,
    initial_equity: float = 10_000.0,
) -> tuple[pd.Series, list[HedgedEvent]]:
    """按時間排序套併發帽,複利計算權益曲線(事件結束時入帳)。

    回傳 (以 exit_ts 為索引的權益序列, 實際被執行的事件)。
    """
    events = sorted(events, key=lambda x: x.entry_ts)
    open_until: list[pd.Timestamp] = []
    equity = initial_equity
    taken: list[HedgedEvent] = []
    curve: list[tuple[pd.Timestamp, float]] = []
    for ev in events:
        open_until = [t for t in open_until if t > ev.entry_ts]
        if len(open_until) >= cfg.max_concurrent:
            continue
        open_until.append(ev.exit_ts)
        equity *= 1 + ev.net_return
        taken.append(ev)
        curve.append((ev.exit_ts, equity))
    if not curve:
        return pd.Series(dtype=float), []
    s = pd.Series([e for _, e in curve], index=[t for t, _ in curve])
    return s[~s.index.duplicated(keep="last")].sort_index(), taken
