"""LLM 市場狀態分類器（Claude API + structured outputs）。

設計重點：
- 低頻運作：把 bar 資料彙總成「每日摘要」（報酬、振幅、波動、資金費率、OI 變化），
  一次 API 呼叫批次分類多天，控制成本。
- 無前視：第 D 天的標籤由第 D 天（含）之前的資料決定，套用到第 D+1 天的 bar。
- 快取友善：搭配 RegimeStore 使用時，只對 `known` 未涵蓋的日期呼叫 API——
  同一段歷史資料只付一次 API 成本。

需要 `pip install anthropic` 與環境變數 ANTHROPIC_API_KEY。
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from .base import Regime, RegimeClassifier

_MODEL = "claude-opus-4-8"
_BATCH_DAYS = 30

_SYSTEM = """你是加密貨幣永續合約的市場狀態分類器。
根據每日市場統計摘要，把每一天分類為以下四種狀態之一：
- trend_up: 明確上升趨勢，適合順勢做多
- trend_down: 明確下降趨勢，適合順勢做空
- range: 震盪盤整，沒有明確方向
- high_risk: 波動異常放大、資金費率極端或市場結構脆弱，應降低或停止交易

判斷時綜合考慮連續多天的脈絡（前面的天可以作為後面判斷的背景），
但每一天的標籤只能基於該天（含）之前的資訊。"""

_OUTPUT_SCHEMA = {
    "type": "json_schema",
    "schema": {
        "type": "object",
        "properties": {
            "labels": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "date": {"type": "string"},
                        "regime": {
                            "type": "string",
                            "enum": [r.value for r in Regime],
                        },
                    },
                    "required": ["date", "regime"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["labels"],
        "additionalProperties": False,
    },
}


class LLMRegimeClassifier(RegimeClassifier):
    name = "llm"

    def __init__(self, model: str = _MODEL, batch_days: int = _BATCH_DAYS, client=None):
        self.model = model
        self.batch_days = batch_days
        self._client = client  # 測試時可注入 fake client

    # ---- Claude API ----

    @property
    def client(self):
        if self._client is None:
            try:
                import anthropic
            except ImportError as e:
                raise ImportError(
                    "LLM regime 分類器需要 anthropic 套件：pip install anthropic"
                ) from e
            self._client = anthropic.Anthropic()
        return self._client

    def _classify_batch(self, summary: pd.DataFrame) -> dict[pd.Timestamp, str]:
        """對一批每日摘要呼叫 Claude，回傳 {日期: regime}。"""
        table = summary.to_string(
            float_format=lambda x: f"{x:.4f}", index_names=False
        )
        response = self.client.messages.create(
            model=self.model,
            max_tokens=16000,
            system=_SYSTEM,
            output_config={"format": _OUTPUT_SCHEMA},
            messages=[
                {
                    "role": "user",
                    "content": (
                        "以下是每日市場統計（日期由舊到新，數值為當日資料）。\n"
                        "請為每一天輸出 regime 標籤。\n\n" + table
                    ),
                }
            ],
        )
        if response.stop_reason == "refusal":
            raise RuntimeError("Claude 拒絕了此請求（stop_reason=refusal）")
        text = next(b.text for b in response.content if b.type == "text")
        data = json.loads(text)
        out: dict[pd.Timestamp, str] = {}
        for item in data["labels"]:
            out[pd.Timestamp(item["date"], tz="UTC")] = item["regime"]
        return out

    # ---- 資料整備 ----

    @staticmethod
    def _daily_summary(df: pd.DataFrame) -> pd.DataFrame:
        """把 bar 資料彙總成每日統計摘要（LLM 的輸入）。"""
        g = df.groupby(df.index.floor("D"))
        out = pd.DataFrame(
            {
                "ret_pct": (g["close"].last() / g["open"].first() - 1) * 100,
                "range_pct": (g["high"].max() - g["low"].min()) / g["open"].first() * 100,
                "volume": g["volume"].sum(),
            }
        )
        rv = np.log(df["close"] / df["close"].shift(1))
        out["intraday_vol_pct"] = rv.groupby(df.index.floor("D")).std() * 100
        if "funding_rate" in df.columns:
            out["funding_rate_avg"] = df["funding_rate"].groupby(df.index.floor("D")).mean()
        if "open_interest" in df.columns:
            oi = g["open_interest"].last()
            out["oi_chg_pct"] = oi.pct_change() * 100
        out.index.name = "date"
        out.index = pd.to_datetime(out.index)
        return out

    @staticmethod
    def _known_decision_days(known: pd.Series | None) -> dict[pd.Timestamp, str]:
        """從已快取的 bar 級標籤還原「決策日 → 標籤」。

        bar 級標籤的套用規則是：第 D 天決定的標籤套用在第 D+1 天的 bar 上，
        所以第 X 天的 bar 標籤對應的決策日是 X-1。
        """
        if known is None or known.empty:
            return {}
        first_per_day = known.groupby(known.index.floor("D")).first()
        return {
            day - pd.Timedelta(days=1): label
            for day, label in first_per_day.items()
        }

    # ---- 主流程 ----

    def classify(self, df: pd.DataFrame, known: pd.Series | None = None) -> pd.Series:
        summary = self._daily_summary(df)
        decided = self._known_decision_days(known)

        missing_days = [d for d in summary.index if d not in decided]
        # 逐批呼叫 API，只處理缺漏的日期（含前 7 天已知資料作為脈絡）
        for i in range(0, len(missing_days), self.batch_days):
            batch_days = missing_days[i : i + self.batch_days]
            start = batch_days[0] - pd.Timedelta(days=7)
            batch = summary.loc[start : batch_days[-1]]
            labels = self._classify_batch(batch)
            for d in batch_days:
                if d in labels:
                    decided[d] = labels[d]

        # 決策日 D 的標籤 → 套用到 D+1 起的 bar（ffill 到下一個決策日）
        daily = pd.Series(decided).sort_index()
        daily.index = daily.index + pd.Timedelta(days=1)
        return daily.reindex(df.index, method="ffill").rename("regime")
