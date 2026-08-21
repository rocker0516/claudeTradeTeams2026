"""事件驅動回測引擎（Bybit USDT 本位永續、單一標的）。

每根 bar 的處理順序：
  1. 以本根開盤價（含滑價）執行上一根收盤時決定的調倉
  2. 結算落在本根的資金費率事件
  3. 盤中檢查停損與強平（用 high/low 模擬觸價）
  4. 收盤：更新權益、檢查回撤熔斷，呼叫策略取得下一根的目標曝險

決策在收盤、執行在下一根開盤——避免用到當根未來資訊。
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..risk.manager import RiskManager
from ..strategy.base import Strategy, StrategyContext
from .account import PerpAccount
from .types import BacktestConfig, BacktestResult, Target, Trade


class BacktestEngine:
    def __init__(
        self,
        config: BacktestConfig | None = None,
        risk: RiskManager | None = None,
    ):
        self.config = config or BacktestConfig()
        self.risk = risk or RiskManager()

    def run(
        self,
        strategy: Strategy,
        data: pd.DataFrame,
        funding: pd.DataFrame | None = None,
    ) -> BacktestResult:
        """data: OHLCV(+特徵) DataFrame；funding: funding_rate 事件表（可選）。"""
        cfg = self.config
        account = PerpAccount(cfg.initial_equity)
        self.risk.peak_equity = cfg.initial_equity

        funding_by_bar = self._map_funding_to_bars(data.index, funding)

        trades: list[Trade] = []
        equity_points: list[float] = []
        total_fees = 0.0
        total_funding = 0.0
        liquidated = False
        pending_target: Target | None = None
        active_tp: float | None = None
        active_sl: float | None = None

        opens = data["open"].to_numpy()
        highs = data["high"].to_numpy()
        lows = data["low"].to_numpy()
        closes = data["close"].to_numpy()
        index = data.index

        start = max(strategy.warmup_bars(), 1)
        equity_points = [np.nan] * start

        for i in range(start, len(data)):
            ts = index[i]
            open_p, high_p, low_p, close_p = opens[i], highs[i], lows[i], closes[i]

            # 1. 執行上一根收盤決定的調倉（成交時更新 TP/SL 掛單）
            if pending_target is not None:
                prev_position = account.position
                fee = self._rebalance(
                    account, pending_target.exposure, open_p, ts, trades, reason="signal"
                )
                total_fees += fee
                executed = account.position != prev_position
                if executed:
                    if account.position == 0:
                        active_tp = active_sl = None
                    elif pending_target.tp is not None or pending_target.sl is not None:
                        active_tp, active_sl = pending_target.tp, pending_target.sl
                    elif prev_position * account.position < 0:
                        active_tp = active_sl = None  # 反手但沒給新掛單 → 舊掛單作廢
                pending_target = None

            # 2. 資金費結算（以開盤價近似結算時標記價格）
            if cfg.apply_funding:
                for rate in funding_by_bar.get(i, ()):  # 一根 bar 可能含多次結算
                    total_funding += account.apply_funding(open_p, rate)

            # 3a-0. 盤中 TP/SL 掛單（同根雙觸時保守視為先觸停損）
            if account.position != 0 and (active_tp is not None or active_sl is not None):
                exit_price, exit_reason = None, None
                if active_sl is not None and self._price_hit(
                    account.position, active_sl, high_p, low_p
                ):
                    exit_price, exit_reason = active_sl, "stop_loss"
                elif active_tp is not None and self._tp_hit(
                    account.position, active_tp, high_p, low_p
                ):
                    exit_price, exit_reason = active_tp, "take_profit"
                if exit_price is not None:
                    fee = self._rebalance(
                        account, 0.0, exit_price, ts, trades, reason=exit_reason
                    )
                    total_fees += fee
                    active_tp = active_sl = None

            # 3a. 盤中停損
            stop = self.risk.stop_price(account.entry_price, account.position)
            if stop is not None and self._price_hit(account.position, stop, high_p, low_p):
                fee = self._rebalance(account, 0.0, stop, ts, trades, reason="stop_loss")
                total_fees += fee
                active_tp = active_sl = None

            # 3b. 強平檢查
            liq_price = account.liquidation_price(cfg.maintenance_margin_rate)
            if liq_price is not None and self._price_hit(
                account.position, liq_price, high_p, low_p
            ):
                fee = self._liquidate(account, liq_price, ts, trades)
                total_fees += fee
                liquidated = True
                active_tp = active_sl = None
                equity_points.append(account.equity(close_p))
                break

            # 4. 收盤：權益、熔斷、策略決策
            equity = account.equity(close_p)
            was_halted = self.risk.halted
            self.risk.update_equity(equity)
            equity_points.append(equity)

            if self.risk.halted:
                if not was_halted and account.position != 0:
                    pending_target = None
                    fee = self._rebalance(
                        account, 0.0, close_p, ts, trades, reason="risk_halt"
                    )
                    total_fees += fee
                    active_tp = active_sl = None
                continue

            ctx = StrategyContext(
                ts=ts,
                bar=data.iloc[i],
                history=data.iloc[: i + 1],
                position=account.position,
                equity=equity,
            )
            raw = strategy.on_bar(ctx)
            target = raw if isinstance(raw, Target) else Target(exposure=float(raw))
            adjusted = self.risk.adjust_target(target.exposure)
            pending_target = Target(exposure=adjusted, tp=target.tp, sl=target.sl)

        n = len(equity_points)
        curve = pd.Series(equity_points, index=index[:n], name="equity")
        return BacktestResult(
            equity_curve=curve.dropna(),
            trades=trades,
            total_fees=total_fees,
            total_funding=total_funding,
            liquidated=liquidated,
            halted=self.risk.halted,
            config=cfg,
        )

    # ---- 內部工具 ----

    def _rebalance(
        self,
        account: PerpAccount,
        target_exposure: float,
        ref_price: float,
        ts: pd.Timestamp,
        trades: list[Trade],
        reason: str,
    ) -> float:
        """把倉位調整到目標曝險，回傳手續費。"""
        cfg = self.config
        equity = account.equity(ref_price)
        if equity <= 0:
            return 0.0
        target_qty = target_exposure * equity / ref_price
        delta = target_qty - account.position
        if abs(delta) < 1e-12:
            return 0.0
        # 再平衡帶：小幅偏離不調整（完全平倉不受限，必須執行）
        closing_out = target_exposure == 0.0 and account.position != 0.0
        if not closing_out and abs(delta) * ref_price < equity * cfg.rebalance_band:
            return 0.0

        # 買入用較高價、賣出用較低價（滑價永遠不利）
        exec_price = ref_price * (1 + cfg.slippage) if delta > 0 else ref_price * (1 - cfg.slippage)
        fee = account.execute(delta, exec_price, cfg.taker_fee)
        trades.append(
            Trade(
                ts=ts, price=exec_price, qty=delta, fee=fee, reason=reason,
                position_after=account.position,
                equity_after=account.equity(exec_price),
            )
        )
        return fee

    def _liquidate(
        self,
        account: PerpAccount,
        liq_price: float,
        ts: pd.Timestamp,
        trades: list[Trade],
    ) -> float:
        """在強平價全平，另扣強平罰金。"""
        cfg = self.config
        qty = -account.position
        penalty = abs(qty) * liq_price * cfg.liquidation_penalty
        fee = account.execute(qty, liq_price, cfg.taker_fee)
        account.balance = max(account.balance - penalty, 0.0)
        trades.append(
            Trade(
                ts=ts, price=liq_price, qty=qty, fee=fee + penalty,
                reason="liquidation", position_after=0.0,
                equity_after=account.balance,
            )
        )
        return fee + penalty

    @staticmethod
    def _tp_hit(position: float, trigger: float, high: float, low: float) -> bool:
        """持倉方向的有利觸價：多倉看 high 觸及、空倉看 low 觸及。"""
        if position > 0:
            return high >= trigger
        if position < 0:
            return low <= trigger
        return False

    @staticmethod
    def _price_hit(position: float, trigger: float, high: float, low: float) -> bool:
        """持倉方向的不利觸價：多倉看 low 跌破、空倉看 high 突破。"""
        if position > 0:
            return low <= trigger
        if position < 0:
            return high >= trigger
        return False

    @staticmethod
    def _map_funding_to_bars(
        bar_index: pd.DatetimeIndex, funding: pd.DataFrame | None
    ) -> dict[int, list[float]]:
        """把每筆資金費事件對應到「事件發生後第一根」bar 的序號。"""
        if funding is None or funding.empty:
            return {}
        result: dict[int, list[float]] = {}
        positions = bar_index.searchsorted(funding.index, side="left")
        for pos, rate in zip(positions, funding["funding_rate"].to_numpy()):
            if pos >= len(bar_index):
                continue
            result.setdefault(int(pos), []).append(float(rate))
        return result
