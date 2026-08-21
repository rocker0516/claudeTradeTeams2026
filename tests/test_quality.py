"""品質監控與自錄資料讀取測試(合成檔案,不碰網路)。"""
import json
import time

import pandas as pd

from tradeteams.data.quality import check_stream
from tradeteams.hf.bbo import load_recorded_bbo, load_recorded_trades
from tradeteams.hf.fills import queue_snapshot

NOW_MS = int(time.time() * 1000)


def _write_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r) + "\n")


def _today():
    return pd.Timestamp.now(tz="UTC").strftime("%Y-%m-%d")


class TestCheckStream:
    def test_missing_dir_warns(self, tmp_path):
        h = check_stream(tmp_path / "nope", "x")
        assert not h.ok

    def test_healthy_stream(self, tmp_path):
        rows = [{"ts": NOW_MS - i * 1000, "price": 1.0, "qty": 1.0} for i in range(60, 0, -1)]
        _write_jsonl(tmp_path / f"{_today()}.jsonl", rows)
        h = check_stream(tmp_path, "x", gap_warn_s=300)
        assert h.ok, h.issues
        assert h.last_event_age_s < 10

    def test_stale_stream_warns(self, tmp_path):
        rows = [{"ts": NOW_MS - 7200_000, "price": 1.0, "qty": 1.0}]
        _write_jsonl(tmp_path / f"{_today()}.jsonl", rows)
        h = check_stream(tmp_path, "x", stale_after_s=600, gap_warn_s=None)
        assert not h.ok
        assert any("斷流" in i for i in h.issues)

    def test_gap_detected(self, tmp_path):
        rows = [{"ts": NOW_MS - 900_000, "price": 1.0, "qty": 1.0},
                {"ts": NOW_MS - 1000, "price": 1.0, "qty": 1.0}]
        _write_jsonl(tmp_path / f"{_today()}.jsonl", rows)
        h = check_stream(tmp_path, "x", gap_warn_s=300)
        assert not h.ok

    def test_crossed_book_warns(self, tmp_path):
        rows = [{"ts": NOW_MS - 1000, "bid": 101.0, "bid_sz": 1.0,
                 "ask": 100.0, "ask_sz": 1.0}]
        _write_jsonl(tmp_path / f"{_today()}.jsonl", rows)
        h = check_stream(tmp_path, "x", check_bbo=True, gap_warn_s=None)
        assert not h.ok
        assert any("交叉盤" in i for i in h.issues)


class TestRecordedLoaders:
    def test_bbo_loader_units_and_columns(self, tmp_path):
        _write_jsonl(
            tmp_path / "bbo" / "BTCUSDT" / "2025-06-15.jsonl",
            [{"ts": 1749988800000, "bid": 100.0, "bid_sz": 2.0,
              "ask": 100.1, "ask_sz": 3.0}],
        )
        df = load_recorded_bbo("BTCUSDT", data_dir=tmp_path)
        assert list(df.columns) == ["timestamp", "bid", "bid_sz", "ask", "ask_sz"]
        assert df["timestamp"].iloc[0] == 1749988800.0  # ms → 秒

    def test_trades_loader_matches_tick_schema(self, tmp_path):
        _write_jsonl(
            tmp_path / "trades" / "BTCUSDT" / "2025-06-15.jsonl",
            [{"ts": 1749988800000, "side": "buy", "price": 100.0, "qty": 0.5}],
        )
        df = load_recorded_trades("BTCUSDT", data_dir=tmp_path)
        assert list(df.columns) == ["timestamp", "side", "price", "size"]
        assert df["size"].iloc[0] == 0.5

    def test_empty_loaders(self, tmp_path):
        assert load_recorded_bbo("X", data_dir=tmp_path).empty
        assert load_recorded_trades("X", data_dir=tmp_path).empty


class TestQueueSnapshot:
    BBO = pd.DataFrame({
        "timestamp": [10.0, 20.0],
        "bid": [100.0, 100.5], "bid_sz": [2.0, 3.0],
        "ask": [100.1, 100.6], "ask_sz": [1.0, 4.0],
    })

    def test_buy_takes_bid(self):
        price, q = queue_snapshot(self.BBO, 25.0, "buy")
        assert price == 100.5 and q == 3.0

    def test_sell_takes_ask(self):
        price, q = queue_snapshot(self.BBO, 15.0, "sell")
        assert price == 100.1 and q == 1.0

    def test_before_first_returns_none(self):
        assert queue_snapshot(self.BBO, 5.0, "buy") is None

    def test_stale_bbo_returns_none(self):
        assert queue_snapshot(self.BBO, 200.0, "buy") is None  # >60s 舊
