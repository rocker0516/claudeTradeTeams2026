"""coinmetrics_client 單元測試(不碰網路)。"""
import pandas as pd

from tradeteams.data.coinmetrics_client import parse_rows

METRICS = ["FlowInExUSD", "FlowOutExUSD"]


def _row(day, inflow, outflow=None):
    r = {
        "asset": "btc",
        "time": f"{day}T00:00:00.000000000Z",
        "FlowInExUSD": str(inflow),
        "FlowInExUSD-status": "flash",
    }
    if outflow is not None:
        r["FlowOutExUSD"] = str(outflow)
    return r


class TestParseRows:
    def test_parses_values_and_index(self):
        df = parse_rows([_row("2024-01-01", 1e9, 2e9)], METRICS)
        assert df.index[0] == pd.Timestamp("2024-01-01", tz="UTC")
        assert df.loc[df.index[0], "FlowInExUSD"] == 1e9
        assert df.loc[df.index[0], "FlowOutExUSD"] == 2e9
        # 不含 -status 附帶欄位
        assert list(df.columns) == METRICS

    def test_missing_metric_is_nan(self):
        df = parse_rows([_row("2024-01-01", 5.0)], METRICS)
        assert pd.isna(df["FlowOutExUSD"].iloc[0])

    def test_empty_rows(self):
        df = parse_rows([], METRICS)
        assert df.empty
        assert list(df.columns) == METRICS

    def test_sorted_by_time(self):
        df = parse_rows(
            [_row("2024-01-02", 2, 2), _row("2024-01-01", 1, 1)], METRICS
        )
        assert df.index.is_monotonic_increasing
