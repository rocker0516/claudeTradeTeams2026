"""maker 掛單成交模擬:用 tick 成交流判斷被動限價單有沒有成交。

HF 回測的靈魂。兩種嚴謹度(都只用成交資料,不需要 L2 歷史):

  pessimistic(悲觀,預設)
      只有「價格嚴格穿過掛價」才算成交:
        買單掛 p → 出現成交價 < p 才算(有人用更差的價成交,
        表示 p 檔位已被吃穿,你的單一定成交了)
      同價位成交一律不算——因為不知道你排在隊列哪裡。
      這是文獻標準的保守法,回測過得了它的策略,實盤只會更好。

  queue(隊列模型)
      掛單時給定 queue_ahead(排在前面的量,自錄 BBO 的 bid_sz/ask_sz
      可以直接當這個值);同價位的對向成交量會先消化隊列,
      消化完之後你的單才開始成交。價格穿越仍然立即算成交。
      queue_ahead=0 時等同「掛單瞬間排到隊頭」,是樂觀上界。

限制:成交資料看不到撤單——實際隊列消化比純成交量快,所以
queue 模式仍偏保守(方向安全)。
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass
class FillResult:
    filled: bool
    fill_ts: float | None = None    # epoch 秒
    fill_price: float | None = None


def simulate_maker_fill(
    trades: pd.DataFrame,
    place_ts: float,
    side: str,                      # "buy" = 掛買單(在 bid 側)
    price: float,
    size: float,
    horizon_s: float = 60.0,
    queue_ahead: float | None = None,   # None = pessimistic 模式
) -> FillResult:
    """單一掛單的成交模擬。trades 需含 timestamp/side/price/size。"""
    t = trades["timestamp"].to_numpy()
    lo = np.searchsorted(t, place_ts, side="right")
    hi = np.searchsorted(t, place_ts + horizon_s, side="right")
    if lo >= hi:
        return FillResult(False)
    win_ts = t[lo:hi]
    win_px = trades["price"].to_numpy()[lo:hi]
    win_sz = trades["size"].to_numpy()[lo:hi]
    win_side = trades["side"].to_numpy()[lo:hi]

    if side == "buy":
        crossed = win_px < price
        at_price = (win_px == price) & (win_side == "sell")  # 對向 taker 打進 bid
    else:
        crossed = win_px > price
        at_price = (win_px == price) & (win_side == "buy")

    cross_idx = np.flatnonzero(crossed)
    first_cross = cross_idx[0] if len(cross_idx) else None

    if queue_ahead is None:
        if first_cross is None:
            return FillResult(False)
        return FillResult(True, float(win_ts[first_cross]), price)

    # queue 模式:同價位對向量累積消化隊列
    cum = np.cumsum(np.where(at_price, win_sz, 0.0))
    need = queue_ahead + size
    fill_idx = np.flatnonzero(cum >= need)
    first_queue = fill_idx[0] if len(fill_idx) else None

    candidates = [i for i in (first_cross, first_queue) if i is not None]
    if not candidates:
        return FillResult(False)
    i = min(candidates)
    return FillResult(True, float(win_ts[i]), price)


def queue_snapshot(bbo: pd.DataFrame, place_ts: float, side: str) -> tuple[float, float] | None:
    """掛單瞬間的 (掛價, 排前面的量)——at-touch 掛單用實錄 BBO 直接取。

    買單掛在當時 bid → queue_ahead = bid_sz(保守:假設整檔都排你前面)。
    回傳 None 表示該時刻沒有 BBO(資料缺口)。
    """
    t = bbo["timestamp"].to_numpy()
    i = int(np.searchsorted(t, place_ts, side="right")) - 1
    if i < 0:
        return None
    row = bbo.iloc[i]
    if place_ts - float(row["timestamp"]) > 60:
        return None  # BBO 太舊(斷流窗),不可信
    if side == "buy":
        return float(row["bid"]), float(row["bid_sz"])
    return float(row["ask"]), float(row["ask_sz"])


def fill_curve(
    trades: pd.DataFrame,
    place_ts: np.ndarray,
    prices: np.ndarray,
    side: str,
    horizons_s: list[float],
    queue_ahead: float | None = None,
    size: float = 0.0,
) -> pd.DataFrame:
    """一批掛單在多個時間視窗內的成交率(向量化外圈迴圈)。

    回傳 index=horizon、columns=[fill_rate, n]。
    另附 fill_ts 供逆選擇分析(取最長 horizon 的結果)。
    """
    max_h = max(horizons_s)
    results = []
    for ts0, px in zip(place_ts, prices):
        r = simulate_maker_fill(
            trades, ts0, side, px, size, horizon_s=max_h, queue_ahead=queue_ahead
        )
        results.append((ts0, px, r.fill_ts))
    res = pd.DataFrame(results, columns=["place_ts", "price", "fill_ts"])
    rows = []
    for h in horizons_s:
        ok = res["fill_ts"].notna() & (res["fill_ts"] <= res["place_ts"] + h)
        rows.append({"horizon_s": h, "fill_rate": float(ok.mean()), "n": len(res)})
    curve = pd.DataFrame(rows).set_index("horizon_s")
    curve.attrs["orders"] = res
    return curve


def adverse_selection(
    trades: pd.DataFrame,
    orders: pd.DataFrame,           # fill_curve 附的 orders(place_ts/price/fill_ts)
    side: str,
    eval_after_s: float = 30.0,
) -> dict:
    """成交後 eval_after_s 秒的價格漂移(bp,對掛單方向有號)。

    買單成交後價格續跌 → 負值 = 逆選擇成本。同時回報未成交組的
    對照漂移(錯過的行情)。
    """
    t = trades["timestamp"].to_numpy()
    px = trades["price"].to_numpy()

    def _px_at(ts: float) -> float | None:
        i = np.searchsorted(t, ts, side="right") - 1
        return float(px[i]) if i >= 0 else None

    sign = 1.0 if side == "buy" else -1.0
    filled_drift, missed_drift = [], []
    for r in orders.itertuples():
        if pd.notna(r.fill_ts):
            p1 = _px_at(r.fill_ts + eval_after_s)
            if p1 is not None:
                filled_drift.append(sign * (p1 / r.price - 1) * 1e4)
        else:
            p0 = _px_at(r.place_ts)
            p1 = _px_at(r.place_ts + eval_after_s)
            if p0 and p1:
                missed_drift.append(sign * (p1 / p0 - 1) * 1e4)
    return {
        "filled_drift_bp": float(np.mean(filled_drift)) if filled_drift else float("nan"),
        "missed_drift_bp": float(np.mean(missed_drift)) if missed_drift else float("nan"),
        "n_filled": len(filled_drift),
        "n_missed": len(missed_drift),
    }
