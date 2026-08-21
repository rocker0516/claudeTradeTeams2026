"""IC 快篩：在跑完整回測之前，用 30 秒判斷一個訊號值不值得繼續。

指標：
  ic            訊號與未來報酬的 Spearman 相關（整段）
  ic_by_fold    切成 n 段各算一次，看穩定性
  positive_folds 為正的段數比例
  sign_consistency 與整段 IC「同號」的段數比例（負 IC 特徵的穩定性要看這個，
                   不是 positive_folds——那對負 IC 是反向指標）
  quantile_spread 訊號最高 20% 與最低 20% 的平均未來報酬差（年化前的原始值）

經驗門檻：|IC| < 0.02 或 sign_consistency < 0.6 的想法，連回測都不用跑。
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def forward_return(close: pd.Series, horizon: int) -> pd.Series:
    """未來 horizon 根的對數報酬（有前視——只能用於評估，不可當特徵）。"""
    return np.log(close.shift(-horizon) / close)


def ic_report(
    signal: pd.Series,
    close: pd.Series,
    horizon: int,
    n_folds: int = 8,
    quantile: float = 0.2,
) -> dict:
    """訊號 vs 未來報酬的預測力快篩。signal 與 close 需同索引。"""
    fwd = forward_return(close, horizon)
    df = pd.DataFrame({"signal": signal, "fwd": fwd}).dropna()
    if len(df) < n_folds * 10:
        return {"error": f"有效樣本太少 ({len(df)})"}

    ic = df["signal"].corr(df["fwd"], method="spearman")

    fold_ics = []
    for idx_chunk in np.array_split(np.arange(len(df)), n_folds):
        chunk = df.iloc[idx_chunk]
        if chunk["signal"].std() > 0 and chunk["fwd"].std() > 0:
            fold_ics.append(chunk["signal"].corr(chunk["fwd"], method="spearman"))
    fold_ics = [x for x in fold_ics if not np.isnan(x)]

    hi_cut = df["signal"].quantile(1 - quantile)
    lo_cut = df["signal"].quantile(quantile)
    spread = df.loc[df["signal"] >= hi_cut, "fwd"].mean() - df.loc[
        df["signal"] <= lo_cut, "fwd"
    ].mean()

    sign = 1.0 if ic >= 0 else -1.0
    return {
        "n": len(df),
        "horizon": horizon,
        "ic": round(float(ic), 4),
        "ic_by_fold": [round(float(x), 4) for x in fold_ics],
        "positive_folds": round(sum(x > 0 for x in fold_ics) / len(fold_ics), 2)
        if fold_ics else 0.0,
        "sign_consistency": round(sum(x * sign > 0 for x in fold_ics) / len(fold_ics), 2)
        if fold_ics else 0.0,
        "quantile_spread": round(float(spread), 5),
    }


def format_ic_report(report: dict, name: str = "") -> str:
    if "error" in report:
        return f"[{name}] {report['error']}"
    consistency = report.get("sign_consistency", report["positive_folds"])
    verdict = (
        "PASS 值得回測"
        if abs(report["ic"]) >= 0.02 and consistency >= 0.6
        else "WEAK 不建議繼續"
    )
    return (
        f"[{name}] IC={report['ic']:+.4f}  同號folds={consistency:.0%}  "
        f"spread={report['quantile_spread']:+.5f}  n={report['n']}  → {verdict}"
    )
