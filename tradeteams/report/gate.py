"""策略上線體檢（launch gate）。

驗收標準（與使用者確認過的簡化版）：
  1. full_cost   全成本回測總報酬 > 0
  2. cost_stress 手續費與滑價 ×1.5 後總報酬仍 > 0
  3. holdout     只跑最後 30% 未見資料，總報酬 > 0
     （前提：策略開發與調參只能用前 70%，這由研究紀律保證，程式無法代勞）

第 4 條「模擬盤對得上回測」屬於 paper trading 階段，不在此模組範圍。
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Callable

import pandas as pd

from ..backtest.engine import BacktestEngine
from ..backtest.types import BacktestConfig
from ..risk.manager import RiskConfig, RiskManager
from ..strategy.base import Strategy

COST_STRESS_MULTIPLIER = 1.5
HOLDOUT_FRACTION = 0.3


@dataclass
class GateCheck:
    name: str
    passed: bool
    total_return_pct: float
    detail: str


@dataclass
class GateReport:
    checks: list[GateCheck]

    @property
    def passed(self) -> bool:
        return all(c.passed for c in self.checks)

    def format(self) -> str:
        lines = ["=" * 56, "上線體檢 Launch Gate", "-" * 56]
        for c in self.checks:
            mark = "PASS" if c.passed else "FAIL"
            lines.append(f"[{mark}] {c.name:<12} return={c.total_return_pct:+.2f}%  {c.detail}")
        lines.append("-" * 56)
        lines.append(f"結果: {'PASS — 可進入模擬盤階段' if self.passed else 'FAIL — 未達上線標準'}")
        lines.append("=" * 56)
        return "\n".join(lines)


def _run_once(
    strategy_factory: Callable[[], Strategy],
    data: pd.DataFrame,
    funding: pd.DataFrame | None,
    config: BacktestConfig,
    risk_config: RiskConfig,
) -> float:
    """跑一次回測，回傳總報酬（%）。策略與風控每次都用新實例，避免狀態殘留。"""
    engine = BacktestEngine(config=config, risk=RiskManager(risk_config))
    result = engine.run(strategy_factory(), data, funding)
    curve = result.equity_curve
    if len(curve) < 2:
        return 0.0
    return (curve.iloc[-1] / curve.iloc[0] - 1) * 100


def run_gate(
    strategy_factory: Callable[[], Strategy],
    data: pd.DataFrame,
    funding: pd.DataFrame | None = None,
    config: BacktestConfig | None = None,
    risk_config: RiskConfig | None = None,
) -> GateReport:
    config = config or BacktestConfig()
    risk_config = risk_config or RiskConfig()
    checks: list[GateCheck] = []

    # 1. 全成本
    ret = _run_once(strategy_factory, data, funding, config, risk_config)
    checks.append(
        GateCheck(
            name="full_cost",
            passed=ret > 0,
            total_return_pct=ret,
            detail="全成本（手續費+滑價+資金費）",
        )
    )

    # 2. 成本壓力 ×1.5
    stressed = replace(
        config,
        taker_fee=config.taker_fee * COST_STRESS_MULTIPLIER,
        slippage=config.slippage * COST_STRESS_MULTIPLIER,
    )
    ret = _run_once(strategy_factory, data, funding, stressed, risk_config)
    checks.append(
        GateCheck(
            name="cost_stress",
            passed=ret > 0,
            total_return_pct=ret,
            detail=f"成本 x{COST_STRESS_MULTIPLIER}",
        )
    )

    # 3. 末段 holdout
    split = int(len(data) * (1 - HOLDOUT_FRACTION))
    holdout = data.iloc[split:]
    holdout_funding = (
        funding.loc[funding.index >= holdout.index[0]] if funding is not None else None
    )
    ret = _run_once(strategy_factory, holdout, holdout_funding, config, risk_config)
    checks.append(
        GateCheck(
            name="holdout",
            passed=ret > 0,
            total_return_pct=ret,
            detail=f"最後 {int(HOLDOUT_FRACTION * 100)}% 未見資料 "
                   f"({holdout.index[0].date()} ~ {holdout.index[-1].date()})",
        )
    )

    return GateReport(checks=checks)
