"""tick 級微結構特徵:秒 bar 聚合 + 訂單流訊號。

前視紀律:特徵在秒 bar t 收盤時算完(只用 <= t 的成交),
未來報酬從 t+1 的第一筆價格起算(fwd_return 內建 shift)。
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def build_second_bars(ticks: pd.DataFrame, freq: str = "1s") -> pd.DataFrame:
    """tick 成交 → 秒 bar:close、taker 買/賣量、筆數、大單量。

    ticks 欄位:timestamp(epoch 秒)、side、price、size。
    空秒 forward-fill close、量補 0(不能刪——時間軸要等距,
    否則 rolling 視窗的「秒數」會失真)。
    """
    df = ticks.copy()
    df.index = pd.to_datetime(df["timestamp"], unit="s", utc=True)
    buy = df["side"].eq("buy")
    big_cut = df["size"].quantile(0.99)  # 大單門檻:當段 99 分位
    agg = pd.DataFrame({
        "close": df["price"].resample(freq).last(),
        "buy_vol": df["size"].where(buy, 0.0).resample(freq).sum(),
        "sell_vol": df["size"].where(~buy, 0.0).resample(freq).sum(),
        "n_trades": df["price"].resample(freq).count(),
        "big_buy": df["size"].where(buy & (df["size"] >= big_cut), 0.0)
                            .resample(freq).sum(),
        "big_sell": df["size"].where((~buy) & (df["size"] >= big_cut), 0.0)
                             .resample(freq).sum(),
    })
    agg["close"] = agg["close"].ffill()
    for c in ("buy_vol", "sell_vol", "n_trades", "big_buy", "big_sell"):
        agg[c] = agg[c].fillna(0.0)
    return agg.dropna(subset=["close"])


def _roll_z(s: pd.Series, window: int) -> pd.Series:
    m = s.rolling(window, min_periods=window // 2).mean()
    sd = s.rolling(window, min_periods=window // 2).std()
    return (s - m) / (sd + 1e-12)


def build_micro_features(bars: pd.DataFrame) -> pd.DataFrame:
    """秒 bar → 候選微結構特徵(全部只用當下與過去)。"""
    f = pd.DataFrame(index=bars.index)
    total = bars["buy_vol"] + bars["sell_vol"]
    flow = bars["buy_vol"] - bars["sell_vol"]
    for w in (5, 30, 120):
        # 訂單流不平衡:近 w 秒 taker 淨流向 / 總量(有界),再取長窗 z
        ofi = flow.rolling(w).sum() / (total.rolling(w).sum() + 1e-9)
        f[f"ofi_{w}s"] = ofi
        f[f"ofi_{w}s_z"] = _roll_z(ofi, 1800)
    # 大單淨流向(巨鯨 taker)
    big_flow = (bars["big_buy"] - bars["big_sell"]).rolling(30).sum()
    f["bigflow_30s_z"] = _roll_z(big_flow, 1800)
    # 成交強度(活動量,方向未知——對照組)
    f["intensity_z"] = _roll_z(bars["n_trades"].rolling(30).sum(), 1800)
    # 短動能(秒級價格趨勢——反轉 or 延續的判別)
    for w in (5, 30, 120):
        f[f"mom_{w}s"] = bars["close"].pct_change(w)
    # 量能衝擊:單邊爆量(爆倉簽名 proxy)
    f["burst_sell_z"] = _roll_z(bars["sell_vol"].rolling(5).sum(), 1800)
    f["burst_buy_z"] = _roll_z(bars["buy_vol"].rolling(5).sum(), 1800)
    return f


def fwd_return_bp(bars: pd.DataFrame, horizon_s: int) -> pd.Series:
    """未來 horizon 秒報酬(bp)。有前視,只能當標籤。"""
    c = bars["close"]
    return (c.shift(-horizon_s) / c - 1) * 1e4
