"""微結構訊號 IC 篩查 — tick 級,day-fold 穩定性,經濟量級用 bp 直接報。

判讀:HF 的成本地板是 maker 雙邊 ~4bp(進出各 2bp)+ 逆選擇 ~0.4bp。
top-decile 減 bottom-decile 的未來報酬差(spread)若壓不過 ~5bp,
IC 再顯著都不可交易。

用法:
    .\\.venv\\Scripts\\python.exe scripts\\screen_micro.py --symbol BTCUSDT --start 2026-06-04 --end 2026-07-03
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np
import pandas as pd

from tradeteams.hf.micro import build_micro_features, build_second_bars, fwd_return_bp
from tradeteams.hf.ticks import DEFAULT_TICKS_DIR, load_ticks

HORIZONS_S = [5, 30, 60, 300]


def day_fold_ic(sig: pd.Series, fwd: pd.Series) -> tuple[float, float, int, float]:
    """整段 IC、與整段同號的日 fold 比例、日數、top-bottom decile spread(bp)。"""
    df = pd.DataFrame({"s": sig, "f": fwd}).dropna()
    if len(df) < 1000:
        return np.nan, np.nan, 0, np.nan
    ic = df["s"].corr(df["f"], method="spearman")
    days = df.groupby(df.index.date)
    fold_ics = [
        g["s"].corr(g["f"], method="spearman")
        for _, g in days if len(g) > 500 and g["s"].std() > 0
    ]
    fold_ics = [x for x in fold_ics if np.isfinite(x)]
    sign = 1 if ic >= 0 else -1
    consist = np.mean([x * sign > 0 for x in fold_ics]) if fold_ics else np.nan
    hi = df["f"][df["s"] >= df["s"].quantile(0.9)].mean()
    lo = df["f"][df["s"] <= df["s"].quantile(0.1)].mean()
    return float(ic), float(consist), len(fold_ics), float(hi - lo)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="BTCUSDT")
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    args = ap.parse_args()

    days = sorted(
        f.stem for f in (Path(DEFAULT_TICKS_DIR) / args.symbol).glob("*.parquet")
        if args.start <= f.stem <= args.end
    )
    print(f"{args.symbol}: {len(days)} 天 ({days[0]} ~ {days[-1]})")

    # 逐日建 bar/特徵(日界不跨——rolling 窗在日初自然暖機)
    feats_list, fwds_list = [], {h: [] for h in HORIZONS_S}
    for d in days:
        ticks = load_ticks(args.symbol, d, d)
        bars = build_second_bars(ticks)
        feats_list.append(build_micro_features(bars))
        for h in HORIZONS_S:
            fwds_list[h].append(fwd_return_bp(bars, h))
    feats = pd.concat(feats_list)
    fwds = {h: pd.concat(v) for h, v in fwds_list.items()}

    rows = []
    for col in feats.columns:
        for h in HORIZONS_S:
            ic, consist, n_days, spread = day_fold_ic(feats[col], fwds[h])
            rows.append({
                "feature": col, "h": f"{h}s", "ic": round(ic, 4),
                "day_consist": round(consist, 2) if np.isfinite(consist) else None,
                "days": n_days, "decile_spread_bp": round(spread, 2),
            })
    t = pd.DataFrame(rows).sort_values("decile_spread_bp", key=abs, ascending=False)
    print(t.to_string(index=False))

    print("\n===== 可交易性(|spread|>=5bp 且 day_consist>=0.7)=====")
    ok = t[(t["decile_spread_bp"].abs() >= 5) & (t["day_consist"] >= 0.7)]
    print(ok.to_string(index=False) if len(ok) else "  (無——訊號壓不過成本地板)")


if __name__ == "__main__":
    main()
