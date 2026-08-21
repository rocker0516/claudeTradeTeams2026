"""maker 成交模擬器單元測試(合成 tick 流,不碰網路)。"""
import numpy as np
import pandas as pd
import pytest

from tradeteams.hf.fills import simulate_maker_fill


def _trades(rows):
    return pd.DataFrame(rows, columns=["timestamp", "side", "price", "size"])


BASE = _trades([
    (10.0, "sell", 100.0, 1.0),
    (11.0, "sell", 99.9, 2.0),    # 穿過 100 以下
    (12.0, "buy", 100.1, 1.0),
])


class TestPessimistic:
    def test_cross_fills_buy(self):
        r = simulate_maker_fill(BASE, 9.0, "buy", 100.0, 0.1)
        assert r.filled and r.fill_ts == 11.0 and r.fill_price == 100.0

    def test_at_price_does_not_fill(self):
        # 只有同價位成交(100.0),沒有更低價 → 悲觀不算成交
        t = _trades([(10.0, "sell", 100.0, 5.0)])
        assert not simulate_maker_fill(t, 9.0, "buy", 100.0, 0.1).filled

    def test_horizon_respected(self):
        r = simulate_maker_fill(BASE, 9.0, "buy", 100.0, 0.1, horizon_s=1.5)
        assert not r.filled  # 穿越發生在 11.0 > 9.0+1.5

    def test_sell_side_symmetric(self):
        t = _trades([(10.0, "buy", 100.2, 1.0)])
        r = simulate_maker_fill(t, 9.0, "sell", 100.1, 0.1)
        assert r.filled and r.fill_price == 100.1

    def test_trades_before_placement_ignored(self):
        t = _trades([(8.0, "sell", 99.0, 1.0)])  # 掛單前的穿越不算
        assert not simulate_maker_fill(t, 9.0, "buy", 100.0, 0.1).filled


class TestQueue:
    def test_queue_consumed_then_fill(self):
        t = _trades([
            (10.0, "sell", 100.0, 3.0),
            (11.0, "sell", 100.0, 3.0),   # 累積 6 >= queue 5 + size 0.5
        ])
        r = simulate_maker_fill(t, 9.0, "buy", 100.0, 0.5, queue_ahead=5.0)
        assert r.filled and r.fill_ts == 11.0

    def test_queue_not_consumed_no_fill(self):
        t = _trades([(10.0, "sell", 100.0, 3.0)])
        assert not simulate_maker_fill(
            t, 9.0, "buy", 100.0, 0.5, queue_ahead=5.0
        ).filled

    def test_same_side_trades_do_not_consume_queue(self):
        # taker buy 打在 ask,不會消化 bid 隊列
        t = _trades([(10.0, "buy", 100.0, 10.0)])
        assert not simulate_maker_fill(
            t, 9.0, "buy", 100.0, 0.5, queue_ahead=5.0
        ).filled

    def test_cross_beats_queue(self):
        t = _trades([(10.0, "sell", 99.9, 0.1)])  # 直接穿越,隊列無關
        r = simulate_maker_fill(t, 9.0, "buy", 100.0, 0.5, queue_ahead=999.0)
        assert r.filled and r.fill_ts == 10.0

    def test_zero_queue_fills_on_first_at_price(self):
        t = _trades([(10.0, "sell", 100.0, 1.0)])
        r = simulate_maker_fill(t, 9.0, "buy", 100.0, 0.5, queue_ahead=0.0)
        assert r.filled
