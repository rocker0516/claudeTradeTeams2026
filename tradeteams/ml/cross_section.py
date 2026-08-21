"""橫斷面（cross-sectional）IC 檢定。

與單幣時間序列 IC 的差別：這裡每個時點對「所有幣」做一次排名相關——
「特徵排名高的幣，未來報酬是否也排名高」。這是市場中性組合的
預測力來源，市場整體漲跌被排名結構自動抵消。

註：對未來報酬做不做 demean 不影響 Spearman（同時點減同一個均值，
排名不變），所以直接用原始未來報酬。
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..data.binance_vision import BinanceVisionStore
from ..data.storage import ParquetStore
from ..features.indicators import zscore
from ..features.positioning import build_positioning_features, merge_metrics

Z_WINDOW = 672  # 7 天（15m bar）


def build_symbol_frame(
    symbol: str, data_dir: str = "data"
) -> pd.DataFrame | None:
    """單一幣的特徵框（15m）：價格 + funding + 倉位特徵。"""
    store = ParquetStore(data_dir)
    bn = BinanceVisionStore(data_dir)
    klines = store.load_klines(symbol, "15")
    metrics = bn.load("metrics", symbol)
    if klines is None or klines.empty or metrics is None or metrics.empty:
        return None

    df = merge_metrics(klines, metrics)
    funding = store.load_funding(symbol)
    if funding is not None and not funding.empty:
        df = pd.merge_asof(
            df, funding, left_index=True, right_index=True, direction="backward"
        )
        df["funding_z"] = zscore(df["funding_rate"], Z_WINDOW)

    df = build_positioning_features(df)
    df["mom_24h"] = np.log(df["close"] / df["close"].shift(96))
    df["mom_72h"] = np.log(df["close"] / df["close"].shift(288))

    # ---- 慢因子（週頻線用）----
    for days in (7, 14, 21, 30):
        df[f"mom_{days}d"] = np.log(df["close"] / df["close"].shift(96 * days))
    if "funding_rate" in df.columns:
        df["funding_avg_7d"] = df["funding_rate"].rolling(96 * 7).mean()
        df["funding_avg_30d"] = df["funding_rate"].rolling(96 * 30).mean()
    ret_15m = np.log(df["close"] / df["close"].shift(1))
    df["vol_30d"] = ret_15m.rolling(96 * 30).std()
    return df


def cs_ic_report(
    frames: dict[str, pd.DataFrame],
    feature: str,
    horizon: int,
    sample_every: int = 16,
    min_coins: int = 6,
) -> dict:
    """橫斷面 IC：每 sample_every 根 bar 取一個時點，算該時點
    「特徵值 vs 未來 horizon 報酬」跨幣的 Spearman，再統計整段分佈。"""
    feat_wide = pd.DataFrame({
        s: f[feature] for s, f in frames.items() if feature in f.columns
    })
    fwd_wide = pd.DataFrame({
        s: np.log(f["close"].shift(-horizon) / f["close"]) for s, f in frames.items()
    })
    idx = feat_wide.index[::sample_every]

    ics = []
    for ts in idx:
        if ts not in fwd_wide.index:
            continue
        x = feat_wide.loc[ts]
        y = fwd_wide.loc[ts]
        valid = x.notna() & y.notna()
        if valid.sum() < min_coins:
            continue
        ic = x[valid].corr(y[valid], method="spearman")
        if not np.isnan(ic):
            ics.append(ic)

    if len(ics) < 30:
        return {"error": f"有效時點太少 ({len(ics)})"}
    arr = np.array(ics)
    return {
        "feature": feature,
        "horizon": horizon,
        "mean_ic": round(float(arr.mean()), 4),
        "ic_ir": round(float(arr.mean() / arr.std()), 3),   # 資訊比率（未年化）
        "pct_positive": round(float((arr > 0).mean()), 2),
        "n_periods": len(arr),
    }
