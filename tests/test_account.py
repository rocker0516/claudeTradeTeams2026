"""PerpAccount 損益數學的單元測試。"""
import pytest

from tradeteams.backtest.account import PerpAccount


def test_open_and_close_long_profit():
    acc = PerpAccount(10_000)
    acc.execute(1.0, 100.0, fee_rate=0.0)
    assert acc.position == 1.0
    assert acc.entry_price == 100.0
    assert acc.equity(110.0) == pytest.approx(10_010.0)

    acc.execute(-1.0, 110.0, fee_rate=0.0)
    assert acc.position == 0.0
    assert acc.balance == pytest.approx(10_010.0)


def test_short_profit_on_drop():
    acc = PerpAccount(10_000)
    acc.execute(-2.0, 100.0, fee_rate=0.0)
    assert acc.equity(90.0) == pytest.approx(10_020.0)
    acc.execute(2.0, 90.0, fee_rate=0.0)
    assert acc.balance == pytest.approx(10_020.0)


def test_partial_close_realizes_pnl():
    acc = PerpAccount(10_000)
    acc.execute(2.0, 100.0, fee_rate=0.0)
    acc.execute(-1.0, 120.0, fee_rate=0.0)  # 平掉一半
    assert acc.position == 1.0
    assert acc.balance == pytest.approx(10_020.0)
    assert acc.entry_price == 100.0


def test_add_position_updates_average_entry():
    acc = PerpAccount(10_000)
    acc.execute(1.0, 100.0, fee_rate=0.0)
    acc.execute(1.0, 110.0, fee_rate=0.0)
    assert acc.entry_price == pytest.approx(105.0)


def test_flip_long_to_short():
    acc = PerpAccount(10_000)
    acc.execute(1.0, 100.0, fee_rate=0.0)
    acc.execute(-2.0, 110.0, fee_rate=0.0)  # 反手
    assert acc.position == -1.0
    assert acc.balance == pytest.approx(10_010.0)  # 多單獲利已實現
    assert acc.entry_price == 110.0


def test_fee_deducted():
    acc = PerpAccount(10_000)
    fee = acc.execute(1.0, 100.0, fee_rate=0.001)
    assert fee == pytest.approx(0.1)
    assert acc.balance == pytest.approx(9_999.9)


def test_funding_long_pays_positive_rate():
    acc = PerpAccount(10_000)
    acc.execute(1.0, 100.0, fee_rate=0.0)
    flow = acc.apply_funding(100.0, 0.0001)
    assert flow == pytest.approx(-0.01)
    assert acc.balance == pytest.approx(9_999.99)


def test_funding_short_receives_positive_rate():
    acc = PerpAccount(10_000)
    acc.execute(-1.0, 100.0, fee_rate=0.0)
    flow = acc.apply_funding(100.0, 0.0001)
    assert flow == pytest.approx(0.01)


def test_liquidation_price_long():
    acc = PerpAccount(1_000)
    # 10 倍槓桿做多: entry=100, qty=100（名目 10,000）
    acc.execute(100.0, 100.0, fee_rate=0.0)
    liq = acc.liquidation_price(0.005)
    assert liq is not None
    # 強平價應在進場價下方、且高於保證金完全歸零的價格
    assert 90.0 < liq < 100.0
    # 驗證：在強平價上 equity ≈ 維持保證金
    assert acc.equity(liq) == pytest.approx(0.005 * 100 * liq, rel=1e-6)


def test_no_liquidation_price_when_flat():
    acc = PerpAccount(1_000)
    assert acc.liquidation_price(0.005) is None
