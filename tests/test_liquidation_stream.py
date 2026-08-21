"""liquidation_stream 單元測試(不碰網路)。"""
import json

import pandas as pd

from tradeteams.data.liquidation_stream import (
    COLUMNS,
    JsonlEventWriter,
    compact_day,
    compact_finished_days,
    load_liquidations,
    normalize_binance,
    normalize_bybit,
)

# 2025-06-15 12:00:00 UTC
TS1 = 1749988800000
# 2025-06-16 00:00:30 UTC(跨日)
TS2 = 1750032030000


def _bybit_msg(side="Buy", ts=TS1):
    return {
        "topic": "allLiquidation.BTCUSDT",
        "type": "snapshot",
        "ts": ts,
        "data": [{"T": ts, "s": "BTCUSDT", "S": side, "v": "0.5", "p": "100000"}],
    }


def _binance_msg(side="SELL", ts=TS1):
    return {
        "e": "forceOrder",
        "E": ts,
        "o": {
            "s": "ETHUSDT", "S": side, "o": "LIMIT", "q": "2",
            "p": "2500", "ap": "2490", "X": "FILLED", "T": ts,
        },
    }


class TestNormalize:
    def test_bybit_buy_means_long_liquidated(self):
        # Bybit S 是持倉方向:Buy = 多單被爆(官方文件語義)
        (ev,) = normalize_bybit(_bybit_msg("Buy"))
        assert ev["side"] == "long"
        assert ev["symbol"] == "BTCUSDT"
        assert ev["price"] == 100000.0
        assert ev["qty"] == 0.5
        assert ev["notional"] == 50000.0
        assert ev["ts"] == TS1

    def test_bybit_sell_means_short_liquidated(self):
        (ev,) = normalize_bybit(_bybit_msg("Sell"))
        assert ev["side"] == "short"

    def test_bybit_ignores_non_liquidation(self):
        assert normalize_bybit({"op": "subscribe", "success": True}) == []

    def test_binance_sell_order_means_long_liquidated(self):
        # Binance S 是「強平訂單」方向:SELL = 平多單 = 多單被爆(與 Bybit 相反)
        (ev,) = normalize_binance(_binance_msg("SELL"))
        assert ev["side"] == "long"
        assert ev["symbol"] == "ETHUSDT"
        assert ev["price"] == 2490.0  # 優先用平均成交價 ap
        assert ev["notional"] == 4980.0

    def test_binance_buy_order_means_short_liquidated(self):
        (ev,) = normalize_binance(_binance_msg("BUY"))
        assert ev["side"] == "short"

    def test_binance_ignores_other_events(self):
        assert normalize_binance({"e": "aggTrade"}) == []


class TestWriterAndCompact:
    def test_writes_daily_jsonl_and_rotates(self, tmp_path):
        w = JsonlEventWriter(tmp_path)
        w.write(normalize_bybit(_bybit_msg(ts=TS1)))
        w.write(normalize_bybit(_bybit_msg(ts=TS2)))  # 跨 UTC 日
        w.close()
        assert (tmp_path / "2025-06-15.jsonl").exists()
        assert (tmp_path / "2025-06-16.jsonl").exists()
        line = (tmp_path / "2025-06-15.jsonl").read_text().strip()
        assert json.loads(line)["symbol"] == "BTCUSDT"
        assert w.count == 2

    def test_compact_day_converts_and_deletes(self, tmp_path):
        w = JsonlEventWriter(tmp_path)
        w.write(normalize_bybit(_bybit_msg(ts=TS1)))
        w.write(normalize_binance(_binance_msg(ts=TS1)))
        w.close()
        dst = compact_day(tmp_path, "2025-06-15")
        assert dst is not None and dst.exists()
        assert not (tmp_path / "2025-06-15.jsonl").exists()
        df = pd.read_parquet(dst)
        assert list(df.columns) == COLUMNS
        assert len(df) == 2

    def test_compact_finished_days_keeps_today(self, tmp_path):
        w = JsonlEventWriter(tmp_path)
        w.write(normalize_bybit(_bybit_msg(ts=TS1)))  # 過去日
        w.close()
        today = pd.Timestamp.now(tz="UTC").strftime("%Y-%m-%d")
        (tmp_path / f"{today}.jsonl").write_text(
            json.dumps(normalize_bybit(_bybit_msg(ts=int(pd.Timestamp.now(tz='UTC').timestamp()*1000)))[0]) + "\n"
        )
        done = compact_finished_days(tmp_path)
        assert [p.stem for p in done] == ["2025-06-15"]
        assert (tmp_path / f"{today}.jsonl").exists()  # 今天的不動

    def test_load_merges_parquet_and_jsonl(self, tmp_path):
        w = JsonlEventWriter(tmp_path)
        w.write(normalize_bybit(_bybit_msg(ts=TS1)))
        w.close()
        compact_day(tmp_path, "2025-06-15")
        w2 = JsonlEventWriter(tmp_path)
        w2.write(normalize_bybit(_bybit_msg(ts=TS2)))
        w2.close()
        df = load_liquidations(tmp_path)
        assert len(df) == 2
        assert df.index.tz is not None
        assert df.index.is_monotonic_increasing
        # 時間過濾
        assert len(load_liquidations(tmp_path, start="2025-06-16")) == 1

    def test_load_empty_dir(self, tmp_path):
        df = load_liquidations(tmp_path / "nope")
        assert df.empty
