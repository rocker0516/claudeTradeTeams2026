"""hf_stream 單元測試(不碰網路)。"""
import pandas as pd

from tradeteams.data.hf_stream import normalize_bbo, normalize_trades
from tradeteams.data.liquidation_stream import JsonlEventWriter, compact_day

TS = 1749988800000


def _book_msg(bids=None, asks=None, mtype="delta"):
    return {
        "topic": "orderbook.1.BTCUSDT",
        "type": mtype,
        "ts": TS,
        "cts": TS - 5,
        "data": {"s": "BTCUSDT", "b": bids or [], "a": asks or [], "u": 1, "seq": 1},
    }


class TestNormalizeBBO:
    def test_snapshot_emits_full_bbo(self):
        state = {}
        rows = normalize_bbo(
            _book_msg([["100000", "1.5"]], [["100001", "2.0"]], "snapshot"), state
        )
        assert rows == [{"ts": TS - 5, "bid": 100000.0, "bid_sz": 1.5,
                         "ask": 100001.0, "ask_sz": 2.0}]

    def test_delta_updates_one_side_keeps_other(self):
        state = {}
        normalize_bbo(_book_msg([["100000", "1.5"]], [["100001", "2.0"]]), state)
        rows = normalize_bbo(_book_msg([["99999", "3.0"]], []), state)
        assert rows[0]["bid"] == 99999.0
        assert rows[0]["ask"] == 100001.0  # 另一邊保留

    def test_no_change_no_row(self):
        state = {}
        m = _book_msg([["100000", "1.5"]], [["100001", "2.0"]])
        normalize_bbo(m, state)
        assert normalize_bbo(m, state) == []

    def test_size_zero_ignored(self):
        state = {}
        normalize_bbo(_book_msg([["100000", "1.5"]], [["100001", "2.0"]]), state)
        assert normalize_bbo(_book_msg([["100000", "0"]], []), state) == []

    def test_incomplete_state_no_row(self):
        # 只有 bid 沒有 ask 時不出列(等 snapshot 補齊)
        assert normalize_bbo(_book_msg([["100000", "1"]], []), {}) == []


class TestNormalizeTrades:
    def test_groups_by_symbol_and_maps_side(self):
        msg = {
            "topic": "publicTrade.BTCUSDT",
            "data": [
                {"T": TS, "s": "BTCUSDT", "S": "Buy", "v": "0.1", "p": "100000"},
                {"T": TS + 1, "s": "BTCUSDT", "S": "Sell", "v": "0.2", "p": "99999"},
            ],
        }
        out = normalize_trades(msg)
        assert list(out) == ["BTCUSDT"]
        assert out["BTCUSDT"][0] == {"ts": TS, "side": "buy", "price": 100000.0, "qty": 0.1}
        assert out["BTCUSDT"][1]["side"] == "sell"

    def test_ignores_other_topics(self):
        assert normalize_trades({"topic": "kline.1.BTCUSDT", "data": []}) == {}


class TestCompactGenericSchema:
    def test_compact_bbo_schema(self, tmp_path):
        w = JsonlEventWriter(tmp_path)
        state = {}
        w.write(normalize_bbo(
            _book_msg([["100", "1"]], [["101", "2"]], "snapshot"), state))
        w.close()
        dst = compact_day(tmp_path, "2025-06-15")
        df = pd.read_parquet(dst)
        assert set(df.columns) == {"ts", "bid", "bid_sz", "ask", "ask_sz"}
        assert len(df) == 1
