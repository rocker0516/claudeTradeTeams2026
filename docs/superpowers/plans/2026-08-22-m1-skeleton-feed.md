# M1: 機器骨架＋Feed（影子模式雛形）Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 建立新程式碼庫 `autotrader`，跑起一個 24/7 影子程序：接 Bybit 公開 WS（kline/BBO/trades/爆倉）、產生多時間框架 bar-confirm 事件（含 3h 聚合）、監控新鮮度、全量落地 jsonl、每 5 分鐘產出心跳、Telegram 告警。不下單。

**Architecture:** 單一 asyncio 程序。純函式解析/聚合邏輯與 IO 薄殼分離（測試只測純邏輯，WS 連線用手動煙霧測試驗證）。所有路徑從 config 讀且絕對化。

**Tech Stack:** Python 3.10（Windows、pip + .venv）、`websockets`、`aiohttp`（REST 補洞與 Telegram）、`PyYAML`、`pytest`。

## Global Constraints

- 專案根: `C:\Users\User\Desktop\python\autotrader`（新 git repo，與舊 claudeTradeTeams 無關）
- Python 3.10；Windows；檔案路徑一律絕對（由 config 的 `root` 推導，禁止 `Path("data")` 式相對路徑）
- 交易所: Bybit v5 公開 WS `wss://stream.bybit.com/v5/public/linear`
- 幣種: BTCUSDT / ETHUSDT / SOLUSDT（config 可擴）
- K 線: 訂閱 5/15/30/60 分鐘原生頻道；3h 由 1h 聚合（UTC 對齊 0/3/6...點）
- 時間戳一律 UTC 毫秒整數（Bybit 原生格式），變數命名 `*_ms`
- jsonl 每日檔 append、UTF-8、每行一個 JSON object；日期以 UTC 切檔
- .ps1 檔一律 UTF-8 with BOM（PS 5.1 相容）
- commit 訊息英文、結尾帶 Co-Authored-By: Claude Fable 5 <noreply@anthropic.com>

---

### Task 1: 專案腳手架與 Config

**Files:**
- Create: `pyproject.toml`, `.gitignore`, `config/config.yaml`, `autotrader/__init__.py`, `autotrader/config.py`
- Test: `tests/test_config.py`

**Interfaces:**
- Produces: `load_config(path: str | None = None) -> Config`；`Config` 為 dataclass：`root: Path`（絕對）、`symbols: list[str]`、`kline_intervals: list[str]`（["5","15","30","60"]）、`data_dir: Path`、`journal_dir: Path`（皆絕對，由 root 推導）、`telegram_token: str`、`telegram_chat_id: str`、`staleness_kline_sec: int`(90)、`staleness_bbo_sec: int`(30)

- [ ] **Step 1: 建 repo 與虛擬環境**

```powershell
mkdir C:\Users\User\Desktop\python\autotrader; cd C:\Users\User\Desktop\python\autotrader
git init -b main
python -m venv .venv
.venv\Scripts\pip install websockets aiohttp PyYAML pytest
```

- [ ] **Step 2: 寫 pyproject.toml 與 .gitignore**

```toml
[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[project]
name = "autotrader"
version = "0.1.0"
requires-python = ">=3.10"
dependencies = ["websockets>=12", "aiohttp>=3.9", "PyYAML>=6.0"]

[project.optional-dependencies]
dev = ["pytest>=7.0"]

[tool.setuptools.packages.find]
include = ["autotrader*"]
```

`.gitignore`: `.venv/`、`data/`、`__pycache__/`、`*.pyc`、`secrets.yaml`

- [ ] **Step 3: 寫失敗測試 `tests/test_config.py`**

```python
from pathlib import Path
from autotrader.config import load_config

def test_load_config_paths_absolute(tmp_path):
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text(
        "root: " + str(tmp_path) + "\n"
        "symbols: [BTCUSDT]\n"
        "telegram_token: ''\n"
        "telegram_chat_id: ''\n",
        encoding="utf-8")
    cfg = load_config(str(cfg_file))
    assert cfg.root.is_absolute()
    assert cfg.data_dir == cfg.root / "data"
    assert cfg.journal_dir == cfg.root / "data" / "journal"
    assert cfg.kline_intervals == ["5", "15", "30", "60"]
    assert cfg.staleness_kline_sec == 90
```

- [ ] **Step 4: 跑測試確認失敗**：`pytest tests/test_config.py -v` → FAIL (ModuleNotFoundError)

- [ ] **Step 5: 實作 `autotrader/config.py`**

```python
from dataclasses import dataclass, field
from pathlib import Path
import yaml

@dataclass
class Config:
    root: Path
    symbols: list[str]
    telegram_token: str
    telegram_chat_id: str
    kline_intervals: list[str] = field(default_factory=lambda: ["5", "15", "30", "60"])
    staleness_kline_sec: int = 90
    staleness_bbo_sec: int = 30

    @property
    def data_dir(self) -> Path: return self.root / "data"
    @property
    def journal_dir(self) -> Path: return self.root / "data" / "journal"

def load_config(path: str | None = None) -> Config:
    p = Path(path) if path else Path(__file__).resolve().parents[1] / "config" / "config.yaml"
    raw = yaml.safe_load(p.read_text(encoding="utf-8"))
    raw["root"] = Path(raw["root"]).resolve()
    return Config(**raw)
```

`config/config.yaml` 實際內容：`root: C:\Users\User\Desktop\python\autotrader`、三幣、telegram 欄位留空字串（M1 Task 3 填）。

- [ ] **Step 6: 跑測試通過後 commit**

```bash
git add -A && git commit -m "feat: project scaffold with absolute-path config"
```

---

### Task 2: Journal（每日 jsonl 追加寫）

**Files:**
- Create: `autotrader/journal.py`
- Test: `tests/test_journal.py`

**Interfaces:**
- Produces: `Journal(dir: Path)`；`journal.write(stream: str, record: dict) -> None`——自動補 `ts_ms`（若無）與 `stream` 欄位，寫入 `dir/{stream}/{YYYY-MM-DD}.jsonl`（UTC 切檔、每次 write 後 flush）。`stream` 取值：`decision`/`risk`/`order`/`system`/`feed_raw.{topic}`。

- [ ] **Step 1: 寫失敗測試**

```python
import json
from autotrader.journal import Journal

def test_journal_appends_daily_jsonl(tmp_path):
    j = Journal(tmp_path)
    j.write("system", {"ts_ms": 1755820800000, "event": "boot"})  # 2025-08-22 UTC
    j.write("system", {"ts_ms": 1755820801000, "event": "tick"})
    f = tmp_path / "system" / "2025-08-22.jsonl"
    lines = f.read_text(encoding="utf-8").strip().split("\n")
    assert len(lines) == 2
    assert json.loads(lines[0])["event"] == "boot"
    assert json.loads(lines[1])["stream"] == "system"

def test_journal_stamps_ts_when_missing(tmp_path):
    j = Journal(tmp_path)
    j.write("system", {"event": "x"})
    day_files = list((tmp_path / "system").glob("*.jsonl"))
    assert len(day_files) == 1
    assert json.loads(day_files[0].read_text(encoding="utf-8"))["ts_ms"] > 0
```

- [ ] **Step 2: 跑測試確認失敗** → FAIL

- [ ] **Step 3: 實作 `autotrader/journal.py`**

```python
import json, time
from datetime import datetime, timezone
from pathlib import Path

class Journal:
    def __init__(self, dir: Path):
        self.dir = Path(dir)

    def write(self, stream: str, record: dict) -> None:
        rec = dict(record)
        rec.setdefault("ts_ms", int(time.time() * 1000))
        rec["stream"] = stream
        day = datetime.fromtimestamp(rec["ts_ms"] / 1000, tz=timezone.utc).strftime("%Y-%m-%d")
        path = self.dir / stream / f"{day}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False, separators=(",", ":")) + "\n")
            f.flush()
```

- [ ] **Step 4: 跑測試通過** → PASS
- [ ] **Step 5: Commit** `feat: daily jsonl journal writer`

---

### Task 3: Telegram 告警器

**Files:**
- Create: `autotrader/alerts.py`, `config/secrets.yaml`（gitignored，放 token/chat_id）
- Test: `tests/test_alerts.py`

**Interfaces:**
- Produces: `Alerter(token, chat_id, journal: Journal)`；`await alerter.send(text: str, dedup_key: str | None = None) -> bool`。同 `dedup_key` 30 分鐘內只發一次（防告警洪水）；發送失敗不 raise、寫 `system` journal。`token` 為空字串時走 no-op（測試/無網環境）。

- [ ] **Step 1: 使用者動作（人工）**：用 @BotFather 建 bot 拿 token、對 bot 發訊後從 `getUpdates` 拿 chat_id，填入 `config/secrets.yaml`（格式 `telegram_token: "..."`、`telegram_chat_id: "..."`）。`load_config` 在此步擴充：若 `config/secrets.yaml` 存在則覆蓋同名欄位。

- [ ] **Step 2: 寫失敗測試（dedup 純邏輯，不打網路）**

```python
from autotrader.alerts import Alerter

class FakeClock:
    t = 1000.0
    def __call__(self): return self.t

def test_dedup_suppresses_within_window(tmp_path):
    from autotrader.journal import Journal
    clock = FakeClock()
    a = Alerter("", "", Journal(tmp_path), clock=clock)
    assert a._should_send("k1") is True
    assert a._should_send("k1") is False          # 同 key 立即重發 → 壓掉
    clock.t += 1801
    assert a._should_send("k1") is True           # 30 分鐘後 → 放行
    assert a._should_send(None) is True           # 無 key → 永遠放行
```

- [ ] **Step 3: 確認失敗** → FAIL

- [ ] **Step 4: 實作 `autotrader/alerts.py`**

```python
import time
import aiohttp

class Alerter:
    DEDUP_SEC = 1800

    def __init__(self, token: str, chat_id: str, journal, clock=time.time):
        self.token, self.chat_id, self.journal, self.clock = token, chat_id, journal, clock
        self._last: dict[str, float] = {}

    def _should_send(self, dedup_key: str | None) -> bool:
        if dedup_key is None:
            return True
        now = self.clock()
        if now - self._last.get(dedup_key, -1e18) < self.DEDUP_SEC:
            return False
        self._last[dedup_key] = now
        return True

    async def send(self, text: str, dedup_key: str | None = None) -> bool:
        if not self._should_send(dedup_key):
            return False
        self.journal.write("system", {"event": "alert", "text": text})
        if not self.token:
            return True
        url = f"https://api.telegram.org/bot{self.token}/sendMessage"
        try:
            async with aiohttp.ClientSession() as s:
                async with s.post(url, json={"chat_id": self.chat_id, "text": text},
                                  timeout=aiohttp.ClientTimeout(total=10)) as r:
                    return r.status == 200
        except Exception as e:
            self.journal.write("system", {"event": "alert_send_failed", "error": str(e)})
            return False
```

- [ ] **Step 5: 測試通過 → Commit** `feat: telegram alerter with dedup`
- [ ] **Step 6: 煙霧測試（人工）**：`python -c "...send('autotrader alive')"` 手機收到訊息。

---

### Task 4: Bybit WS 訊息解析（純函式層）

**Files:**
- Create: `autotrader/bybit_ws.py`（本 task 只寫解析；連線在 Task 6）
- Test: `tests/test_bybit_parse.py`

**Interfaces:**
- Produces: `parse_message(raw: dict) -> list[Event]`。`Event` dataclass 家族（同檔定義）：
  - `Kline(symbol, interval: str, start_ms, open, high, low, close, volume, confirm: bool)`
  - `BBO(symbol, bid, bid_qty, ask, ask_qty, ts_ms)`（orderbook.1 snapshot/delta 皆維護後輸出；delta 缺邊時沿用前值——parser 內部持 per-symbol 狀態，故為 `BybitParser` class 的方法）
  - `Trade(symbol, price, qty, side, ts_ms)`
  - `Liquidation(symbol, price, qty, side, ts_ms)`（side 正規化：Bybit `S`=持倉方向，`Buy`→`long`）
  - 非資料訊息（sub 確認、pong）→ 空 list

- [ ] **Step 1: 寫失敗測試（用 Bybit v5 文件的真實訊息格式）**

```python
from autotrader.bybit_ws import BybitParser

def test_parse_kline_confirm():
    p = BybitParser()
    raw = {"topic": "kline.15.BTCUSDT", "data": [{
        "start": 1672324800000, "end": 1672325700000, "interval": "15",
        "open": "16649.5", "close": "16677", "high": "16677", "low": "16608",
        "volume": "2.081", "confirm": True, "timestamp": 1672325699999}]}
    evs = p.parse(raw)
    assert len(evs) == 1
    k = evs[0]
    assert (k.symbol, k.interval, k.confirm) == ("BTCUSDT", "15", True)
    assert k.close == 16677.0 and k.start_ms == 1672324800000

def test_parse_orderbook_delta_keeps_missing_side():
    p = BybitParser()
    snap = {"topic": "orderbook.1.BTCUSDT", "type": "snapshot", "ts": 1000,
            "data": {"s": "BTCUSDT", "b": [["16600", "1.5"]], "a": [["16601", "2.0"]]}}
    delta = {"topic": "orderbook.1.BTCUSDT", "type": "delta", "ts": 2000,
             "data": {"s": "BTCUSDT", "b": [["16599", "0.7"]], "a": []}}
    p.parse(snap)
    bbo = p.parse(delta)[0]
    assert bbo.bid == 16599.0 and bbo.ask == 16601.0   # ask 沿用 snapshot
    assert bbo.ts_ms == 2000

def test_parse_liquidation_side_normalized():
    p = BybitParser()
    raw = {"topic": "allLiquidation.BTCUSDT", "ts": 3000,
           "data": [{"T": 3000, "s": "BTCUSDT", "S": "Buy", "v": "0.5", "p": "16000"}]}
    ev = p.parse(raw)[0]
    assert ev.side == "long" and ev.qty == 0.5

def test_parse_non_data_returns_empty():
    p = BybitParser()
    assert p.parse({"op": "subscribe", "success": True}) == []
```

- [ ] **Step 2: 確認失敗** → FAIL

- [ ] **Step 3: 實作 `BybitParser`**

```python
from dataclasses import dataclass

@dataclass
class Kline:
    symbol: str; interval: str; start_ms: int
    open: float; high: float; low: float; close: float; volume: float
    confirm: bool

@dataclass
class BBO:
    symbol: str; bid: float; bid_qty: float; ask: float; ask_qty: float; ts_ms: int

@dataclass
class Trade:
    symbol: str; price: float; qty: float; side: str; ts_ms: int

@dataclass
class Liquidation:
    symbol: str; price: float; qty: float; side: str; ts_ms: int

class BybitParser:
    def __init__(self):
        self._book: dict[str, dict] = {}   # symbol -> {bid,bid_qty,ask,ask_qty}

    def parse(self, raw: dict) -> list:
        topic = raw.get("topic", "")
        if topic.startswith("kline."):
            _, interval, symbol = topic.split(".")
            return [Kline(symbol, interval, int(d["start"]),
                          float(d["open"]), float(d["high"]), float(d["low"]),
                          float(d["close"]), float(d["volume"]), bool(d["confirm"]))
                    for d in raw["data"]]
        if topic.startswith("orderbook.1."):
            symbol = topic.split(".")[-1]
            st = self._book.setdefault(symbol, {})
            d = raw["data"]
            if d.get("b"): st["bid"], st["bid_qty"] = float(d["b"][0][0]), float(d["b"][0][1])
            if d.get("a"): st["ask"], st["ask_qty"] = float(d["a"][0][0]), float(d["a"][0][1])
            if {"bid", "ask"} <= st.keys():
                return [BBO(symbol, st["bid"], st["bid_qty"], st["ask"], st["ask_qty"], int(raw["ts"]))]
            return []
        if topic.startswith("publicTrade."):
            return [Trade(d["s"], float(d["p"]), float(d["v"]),
                          "buy" if d["S"] == "Buy" else "sell", int(d["T"]))
                    for d in raw["data"]]
        if topic.startswith("allLiquidation."):
            return [Liquidation(d["s"], float(d["p"]), float(d["v"]),
                                "long" if d["S"] == "Buy" else "short", int(d["T"]))
                    for d in raw["data"]]
        return []
```

- [ ] **Step 4: 測試通過 → Commit** `feat: bybit v5 ws message parser`

---

### Task 5: K 線狀態機＋3h 聚合器＋新鮮度

**Files:**
- Create: `autotrader/market_state.py`
- Test: `tests/test_market_state.py`

**Interfaces:**
- Consumes: Task 4 的 `Kline/BBO/Trade/Liquidation` 事件
- Produces: `MarketState(symbols, intervals)`：
  - `ms.on_event(ev) -> list[BarConfirm]`——收到 `confirm=True` 的 Kline 記入歷史並發 `BarConfirm(symbol, interval, kline)`；1h confirm 且該 3h 桶三根到齊（或跨桶）時額外發 `interval="180"` 的聚合 BarConfirm
  - `ms.bars(symbol, interval, n) -> list[Kline]`（最近 n 根已確認）
  - `ms.staleness(clock_ms) -> dict[str, float]`——每流（`kline`/`bbo`/`trade`）距最後更新的秒數
  - 內部歷史每 symbol×interval 保留最近 2000 根（deque）

- [ ] **Step 1: 寫失敗測試**

```python
from autotrader.bybit_ws import Kline
from autotrader.market_state import MarketState

def k(interval, start_ms, close=100.0, confirm=True):
    return Kline("BTCUSDT", interval, start_ms, close, close + 1, close - 1, close, 1.0, confirm)

H = 3_600_000

def test_confirm_bar_recorded_and_event_emitted():
    ms = MarketState(["BTCUSDT"], ["15", "60"])
    out = ms.on_event(k("15", 0))
    assert [(e.symbol, e.interval) for e in out] == [("BTCUSDT", "15")]
    assert ms.bars("BTCUSDT", "15", 10)[-1].start_ms == 0
    assert ms.on_event(k("15", 900_000, confirm=False)) == []   # 未確認不入歷史

def test_3h_aggregation_from_three_1h_bars():
    ms = MarketState(["BTCUSDT"], ["60"])
    ms.on_event(k("60", 0 * H, close=10))
    ms.on_event(k("60", 1 * H, close=20))
    out = ms.on_event(k("60", 2 * H, close=30))
    agg = [e for e in out if e.interval == "180"]
    assert len(agg) == 1
    bar = ms.bars("BTCUSDT", "180", 1)[0]
    assert bar.start_ms == 0 and bar.close == 30 and bar.high == 31 and bar.volume == 3.0

def test_3h_aggregation_partial_bucket_no_emit():
    ms = MarketState(["BTCUSDT"], ["60"])
    ms.on_event(k("60", 1 * H))          # 桶 0 缺第一根(斷線場景)
    out = ms.on_event(k("60", 2 * H))
    assert [e for e in out if e.interval == "180"] == []  # 不齊不發,標 gap

def test_staleness():
    ms = MarketState(["BTCUSDT"], ["15"])
    ms.on_event(k("15", 0))              # kline ts 記錄於 on_event 時的 wall clock
    s = ms.staleness(clock_ms=ms._last_ms["kline"] + 5000)
    assert 4.9 < s["kline"] < 5.1
```

- [ ] **Step 2: 確認失敗** → FAIL

- [ ] **Step 3: 實作 `autotrader/market_state.py`**

```python
import time
from collections import deque
from dataclasses import dataclass
from autotrader.bybit_ws import Kline, BBO, Trade, Liquidation

@dataclass
class BarConfirm:
    symbol: str; interval: str; kline: Kline

MAXBARS = 2000
H_MS = 3_600_000

class MarketState:
    def __init__(self, symbols, intervals):
        self.symbols, self.intervals = list(symbols), list(intervals)
        keys = self.intervals + (["180"] if "60" in self.intervals else [])
        self._hist = {(s, i): deque(maxlen=MAXBARS) for s in symbols for i in keys}
        self._h1buf: dict[str, list[Kline]] = {s: [] for s in symbols}
        self._last_ms = {"kline": 0, "bbo": 0, "trade": 0}

    def on_event(self, ev) -> list[BarConfirm]:
        now = int(time.time() * 1000)
        if isinstance(ev, BBO):
            self._last_ms["bbo"] = now; return []
        if isinstance(ev, Trade):
            self._last_ms["trade"] = now; return []
        if not isinstance(ev, Kline):
            return []
        self._last_ms["kline"] = now
        if not ev.confirm:
            return []
        self._hist[(ev.symbol, ev.interval)].append(ev)
        out = [BarConfirm(ev.symbol, ev.interval, ev)]
        if ev.interval == "60":
            out += self._agg_3h(ev)
        return out

    def _agg_3h(self, bar: Kline) -> list[BarConfirm]:
        buf = self._h1buf[bar.symbol]
        bucket = (bar.start_ms // (3 * H_MS)) * 3 * H_MS
        if buf and (buf[0].start_ms // (3 * H_MS)) * 3 * H_MS != bucket:
            buf.clear()                                    # 跨桶且前桶不齊 → 丟棄(gap)
        buf.append(bar)
        expected = (bar.start_ms - bucket) // H_MS + 1
        if len(buf) != expected:                           # 桶內缺根 → gap,整桶作廢
            buf.clear(); return []
        if len(buf) < 3:
            return []
        agg = Kline(bar.symbol, "180", bucket,
                    buf[0].open, max(b.high for b in buf), min(b.low for b in buf),
                    buf[-1].close, sum(b.volume for b in buf), True)
        buf.clear()
        self._hist[(bar.symbol, "180")].append(agg)
        return [BarConfirm(bar.symbol, "180", agg)]

    def bars(self, symbol, interval, n) -> list[Kline]:
        return list(self._hist[(symbol, interval)])[-n:]

    def staleness(self, clock_ms=None) -> dict[str, float]:
        now = clock_ms if clock_ms is not None else int(time.time() * 1000)
        return {k: (now - v) / 1000 if v else float("inf") for k, v in self._last_ms.items()}
```

- [ ] **Step 4: 測試通過 → Commit** `feat: market state with 3h aggregation and staleness`

---

### Task 6: WS 連線迴圈＋重連＋落地

**Files:**
- Create: `autotrader/feed.py`
- Test: `tests/test_feed_helpers.py`（純函式部分）＋人工煙霧測試

**Interfaces:**
- Consumes: `BybitParser`、`MarketState`、`Journal`、`Alerter`、`Config`
- Produces: `Feed(cfg, journal, alerter)`：
  - `await feed.run(on_bar: Callable[[BarConfirm], None])`——主迴圈：連線→訂閱→逐訊息 parse→更新 MarketState→confirm 事件呼叫 `on_bar`→原始訊息寫 `feed_raw.{類別}` journal
  - 斷線指數退避重連（1s 起、上限 60s），重連寫 system journal＋Telegram 告警（dedup_key="ws_reconnect"）
  - `subscribe_topics(cfg) -> list[str]` 純函式：由 config 產生 topic 清單
  - 每 300s 寫產出心跳：`{"event":"heartbeat", "counts": {"kline":n,...}}` 到 system journal；**任一流計數為 0 → Telegram 告警**（這是七週沉默事故的疫苗）

- [ ] **Step 1: 寫失敗測試（topic 產生器）**

```python
from autotrader.feed import subscribe_topics
from autotrader.config import Config
from pathlib import Path

def test_subscribe_topics():
    cfg = Config(root=Path("C:/x"), symbols=["BTCUSDT", "ETHUSDT"],
                 telegram_token="", telegram_chat_id="")
    t = subscribe_topics(cfg)
    assert "kline.15.BTCUSDT" in t and "kline.60.ETHUSDT" in t
    assert "orderbook.1.BTCUSDT" in t and "publicTrade.ETHUSDT" in t
    assert "allLiquidation.BTCUSDT" in t
    assert len(t) == 2 * (4 + 3)     # 每幣 4 個 kline + bbo/trade/liq
```

- [ ] **Step 2: 確認失敗 → 實作 `autotrader/feed.py`**

```python
import asyncio, json, time
import websockets
from autotrader.bybit_ws import BybitParser, Kline, BBO, Trade, Liquidation
from autotrader.market_state import MarketState, BarConfirm

WS_URL = "wss://stream.bybit.com/v5/public/linear"
RAW_STREAM = {Kline: "feed_raw.kline", BBO: "feed_raw.bbo",
              Trade: "feed_raw.trade", Liquidation: "feed_raw.liq"}

def subscribe_topics(cfg) -> list[str]:
    t = []
    for s in cfg.symbols:
        t += [f"kline.{i}.{s}" for i in cfg.kline_intervals]
        t += [f"orderbook.1.{s}", f"publicTrade.{s}", f"allLiquidation.{s}"]
    return t

class Feed:
    def __init__(self, cfg, journal, alerter):
        self.cfg, self.journal, self.alerter = cfg, journal, alerter
        self.parser = BybitParser()
        self.state = MarketState(cfg.symbols, cfg.kline_intervals)
        self.counts = {"kline": 0, "bbo": 0, "trade": 0, "liq": 0}

    async def run(self, on_bar):
        backoff = 1
        asyncio.ensure_future(self._heartbeat_loop())
        while True:
            try:
                async with websockets.connect(WS_URL, ping_interval=20) as ws:
                    await ws.send(json.dumps({"op": "subscribe",
                                              "args": subscribe_topics(self.cfg)}))
                    self.journal.write("system", {"event": "ws_connected"})
                    backoff = 1
                    async for msg in ws:
                        self._handle(json.loads(msg), on_bar)
            except Exception as e:
                self.journal.write("system", {"event": "ws_disconnected", "error": str(e)})
                await self.alerter.send(f"WS 斷線重連中: {e}", dedup_key="ws_reconnect")
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 60)

    def _handle(self, raw, on_bar):
        for ev in self.parser.parse(raw):
            key = {Kline: "kline", BBO: "bbo", Trade: "trade", Liquidation: "liq"}[type(ev)]
            self.counts[key] += 1
            self.journal.write(RAW_STREAM[type(ev)], ev.__dict__)
            for bc in self.state.on_event(ev):
                on_bar(bc)

    async def _heartbeat_loop(self):
        while True:
            await asyncio.sleep(300)
            self.journal.write("system", {"event": "heartbeat", "counts": dict(self.counts)})
            dead = [k for k, v in self.counts.items() if v == 0]
            if dead:
                await self.alerter.send(f"資料流無產出: {dead}", dedup_key="feed_dead")
            self.counts = {k: 0 for k in self.counts}
```

- [ ] **Step 3: 純函式測試通過 → Commit** `feat: feed loop with reconnect and output heartbeat`
- [ ] **Step 4: 煙霧測試（人工）**：跑 60 秒，確認 journal 出現四類 raw 檔且行數 >0、Ctrl+C 後檔案完整。

---

### Task 7: 新鮮度監控併入主迴圈＋影子 runner

**Files:**
- Create: `autotrader/main.py`, `scripts/run_shadow.ps1`（UTF-8 BOM）
- Test: `tests/test_staleness_check.py`＋人工煙霧測試

**Interfaces:**
- Consumes: 全部前置 task
- Produces: `python -m autotrader.main` 起動影子模式：Feed 跑滿三幣、bar-confirm 事件寫 `decision` journal（`{"event":"bar_confirm","symbol":...,"interval":...}`，M2 的策略掛載點）、每 60s 檢查 `staleness()` 超閾值發 STALE 告警＋system journal。`check_staleness(stal: dict, cfg) -> list[str]` 為純函式（回傳超閾流名單）。

- [ ] **Step 1: 寫失敗測試**

```python
from autotrader.main import check_staleness
from autotrader.config import Config
from pathlib import Path

def test_check_staleness_flags_only_exceeded():
    cfg = Config(root=Path("C:/x"), symbols=["BTCUSDT"],
                 telegram_token="", telegram_chat_id="")
    stal = {"kline": 91.0, "bbo": 5.0, "trade": 999.0}
    assert check_staleness(stal, cfg) == ["kline"]   # trade 無閾值,bbo 未超
```

- [ ] **Step 2: 確認失敗 → 實作 `autotrader/main.py`**

```python
import asyncio
from autotrader.config import load_config
from autotrader.journal import Journal
from autotrader.alerts import Alerter
from autotrader.feed import Feed

def check_staleness(stal: dict, cfg) -> list[str]:
    limits = {"kline": cfg.staleness_kline_sec, "bbo": cfg.staleness_bbo_sec}
    return [k for k, lim in limits.items() if stal.get(k, 0) > lim]

async def amain():
    cfg = load_config()
    journal = Journal(cfg.journal_dir)
    alerter = Alerter(cfg.telegram_token, cfg.telegram_chat_id, journal)
    feed = Feed(cfg, journal, alerter)
    journal.write("system", {"event": "boot", "mode": "shadow"})
    await alerter.send("autotrader shadow 啟動")

    def on_bar(bc):
        journal.write("decision", {"event": "bar_confirm",
                                   "symbol": bc.symbol, "interval": bc.interval,
                                   "close": bc.kline.close, "start_ms": bc.kline.start_ms})

    async def staleness_loop():
        while True:
            await asyncio.sleep(60)
            bad = check_staleness(feed.state.staleness(), cfg)
            if bad:
                journal.write("system", {"event": "stale", "streams": bad})
                await alerter.send(f"資料 STALE: {bad}", dedup_key="stale")

    await asyncio.gather(feed.run(on_bar), staleness_loop())

if __name__ == "__main__":
    asyncio.run(amain())
```

`scripts/run_shadow.ps1`（BOM）：`Set-Location` 到專案根 → `.venv\Scripts\python.exe -u -m autotrader.main`，崩潰 15s 重啟迴圈（複製舊 daemon 的迴圈骨架但路徑全絕對）。

- [ ] **Step 3: 測試通過 → Commit** `feat: shadow runner with staleness watchdog`
- [ ] **Step 4: 驗收煙霧測試（人工，M1 完成標準)**：影子程序連續跑 24 小時後檢查——①decision journal 有 5/15/30/60/180 五層 bar_confirm ②heartbeat 每 5 分鐘一筆且無 dead 告警 ③手動斷網 2 分鐘：收到 STALE 告警、恢復後自動重連 ④kill 程序：daemon 15s 內拉起、journal 無損。

---

### Task 8: REST K 線補洞（重連後）

**Files:**
- Create: `autotrader/backfill.py`；Modify: `autotrader/feed.py`（重連成功後呼叫）
- Test: `tests/test_backfill.py`

**Interfaces:**
- Consumes: `MarketState.bars()`／Bybit REST `GET /v5/market/kline`
- Produces: `find_gap(bars: list[Kline], interval_ms: int, now_ms: int) -> tuple[int, int] | None` 純函式（最後已確認 bar 之後到現在缺幾根，回傳 [start_ms, end_ms) 或 None）；`await backfill(state, symbol, interval, session)`——拉缺漏區間、逐根餵回 `state.on_event`（REST 回傳含未收盤 bar，最後一根不餵）。

- [ ] **Step 1: 寫失敗測試（find_gap 純函式）**

```python
from autotrader.backfill import find_gap
from tests.test_market_state import k   # 重用 kline factory

M15 = 900_000

def test_find_gap_none_when_current():
    bars = [k("15", 0), k("15", M15)]
    assert find_gap(bars, M15, now_ms=2 * M15 + 1000) is None   # 下一根尚未收盤

def test_find_gap_detects_missing():
    bars = [k("15", 0)]
    gap = find_gap(bars, M15, now_ms=3 * M15 + 1000)
    assert gap == (M15, 3 * M15)     # 缺第 2、3 根

def test_find_gap_empty_history():
    assert find_gap([], M15, now_ms=10 * M15) is None   # 冷啟動不算 gap,由暖機處理
```

- [ ] **Step 2: 確認失敗 → 實作 `autotrader/backfill.py`**

```python
import aiohttp
from autotrader.bybit_ws import Kline

REST = "https://api.bybit.com/v5/market/kline"

def find_gap(bars, interval_ms, now_ms):
    if not bars:
        return None
    next_start = bars[-1].start_ms + interval_ms
    last_closed_start = (now_ms // interval_ms) * interval_ms - interval_ms
    if next_start > last_closed_start:
        return None
    return (next_start, last_closed_start + interval_ms)

async def backfill(state, symbol, interval, session: aiohttp.ClientSession):
    import time
    interval_ms = int(interval) * 60_000
    bars = state.bars(symbol, interval, 1)
    gap = find_gap(bars, interval_ms, int(time.time() * 1000))
    if gap is None:
        return 0
    params = {"category": "linear", "symbol": symbol, "interval": interval,
              "start": gap[0], "end": gap[1] - 1, "limit": 1000}
    async with session.get(REST, params=params) as r:
        rows = (await r.json())["result"]["list"]
    filled = 0
    for row in sorted(rows, key=lambda x: int(x[0])):        # REST 回傳新→舊,反轉
        start = int(row[0])
        if start >= gap[1]:
            continue
        state.on_event(Kline(symbol, interval, start, float(row[1]), float(row[2]),
                             float(row[3]), float(row[4]), float(row[5]), True))
        filled += 1
    return filled
```

`feed.py` 修改：`ws_connected` 之後對每 symbol×interval 呼叫 `backfill`，結果寫 system journal `{"event":"backfill","filled":n}`。

- [ ] **Step 3: 測試通過 → Commit** `feat: rest kline gap backfill after reconnect`

---

## Self-Review 紀錄

- Spec 覆蓋：M1 對應 spec 第 2 節全部（訂閱/時鐘/3h 聚合/新鮮度/重連補洞/落地/心跳/幣種）＋第 6 節的告警與 daemon 部署雛形。第 3/4/5 節（Strategy/Risk/OMS）與日報屬 M2/M3，spec 第 2 節「策略宣告訂閱層」的路由在 M2 掛策略時實作（M1 的 on_bar 廣播所有層）。
- 暖機：冷啟動時 `bars()` 為空，`find_gap` 回 None——M2 的策略需要歷史暖機，屆時在 backfill 加 `warmup(n_bars)`；M1 影子模式不需要。
- 型別一致性：`Kline.start_ms`/`interval: str`/`BarConfirm` 在 Task 4/5/6/8 間已核對一致。
