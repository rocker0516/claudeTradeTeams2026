# M2: Strategy＋Risk＋紙上帳戶＋回測掛具 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在 M1 影子機器上掛上決策鏈：Strategy（live/回測共用介面）→ StrategyEngine（多策略插槽+淨額）→ RiskManager（四層確定性規則）→ PaperAccount（紙上成交與權益）。附一條基準策略與歷史回測 runner。M2 結束時影子程序升級為「紙上交易程序」——決策、風控裁決、模擬損益全部落 journal，仍不碰真錢。

**Architecture:** 決策鏈全部是純同步物件（無 IO），由 main.py 的 on_bar 回呼驅動（live）或回測 runner 的迴圈驅動（backtest）——兩邊餵同一批類別。帳戶以決策 bar 收盤價紙上成交、計 taker 費。Risk 是 Strategy 與 Account 之間唯一通道。

**Tech Stack:** 同 M1（Python 3.10、pytest；回測 runner 用 aiohttp 抓歷史 K 線）。

## Global Constraints

- 專案根: `C:\Users\User\Desktop\python\autotrader`（M1 已建，branch main）
- 沿用 M1 介面：`Kline(symbol, interval, start_ms, open, high, low, close, volume, confirm)`、`BarConfirm(symbol, interval, kline)`、`MarketState.bars(symbol, interval, n)`、`Journal.write(stream, record)`、`Alerter.send(text, dedup_key)`
- interval 代碼沿用字串 `"5"/"15"/"30"/"60"/"180"`
- 決策鏈（Strategy/Engine/Risk/Account）不得做任何 IO——journal 寫入由呼叫端（main.py / 回測 runner）負責
- 風控參數（spec 第 4 節，寫入 config.yaml 的 `risk:` 區塊）：`leverage_cap: 3.0`、`symbol_cap: 1.5`、`daily_loss_pct: 0.08`、`dd_halve: 0.15`、`dd_stop_directional: 0.25`、`dd_halt: 0.40`
- 紙上帳戶：起始資金 `paper_capital: 1000.0`（USD）、taker 費 `taker_fee: 0.00055`（雙邊各收）；M2 不計資金費率（M3 再加）
- exposure 語義：策略輸出 -1.0~+1.0，乘上策略 allocation 與帳戶權益得到目標名目（USD）；正=多、負=空
- KILL 檔案：`<root>/KILL` 存在 → 所有目標歸零；HALT 狀態檔：`<root>/data/HALT`（風控寫入後需人工刪除才能恢復交易）——這兩處是決策鏈唯一允許的檔案檢查，由 main.py 讀後以 bool 傳入，決策鏈本身仍不碰檔案
- 測試不得跨測試檔 import（factory 本地複製）
- commit 訊息英文、結尾 `Co-Authored-By: Claude Fable 5 <noreply@anthropic.com>`

---

### Task 1: 心跳併發看門狗（M1 parked 缺陷修復）

**Files:**
- Modify: `autotrader/feed.py`
- Test: `tests/test_feed_helpers.py`（追加）

**Interfaces:**
- Consumes: M1 的 `Feed.run()` / `_hb_task`
- Produces: 行為保證——心跳 task 死亡時，即使 WS 連線健康，`run()` 也在 ≤35 秒內結束並 raise（程序退出→daemon 重啟→告警路徑觸發）

M1 final review parked 的缺陷：`_hb_task.done()` 只在重連邊界檢查，連線健康時心跳死了沒人發現。修法：把 `async for msg in ws` 改成「訊息迭代與心跳監看並行」——用一個 watcher coroutine 每 30 秒檢查 `_hb_task.done()`，死了就 raise；watcher 與訊息迴圈用 `asyncio.gather` 綁在一起，任一邊 raise 都會離開連線區塊。

- [ ] **Step 1: 寫失敗測試（watcher 純邏輯）**

```python
import asyncio
import pytest

def test_hb_watcher_raises_when_task_dies():
    from autotrader.feed import _watch_task

    async def scenario():
        async def dying(): raise ValueError("boom")
        t = asyncio.ensure_future(dying())
        await asyncio.sleep(0)          # 讓它死
        with pytest.raises(RuntimeError, match="heartbeat task died"):
            await _watch_task(t, "heartbeat", interval=0.01)

    asyncio.run(scenario())

def test_hb_watcher_keeps_waiting_while_alive():
    from autotrader.feed import _watch_task

    async def scenario():
        async def alive(): await asyncio.sleep(999)
        t = asyncio.ensure_future(alive())
        watcher = asyncio.ensure_future(_watch_task(t, "heartbeat", interval=0.01))
        await asyncio.sleep(0.05)
        assert not watcher.done()       # 活著就不 raise
        watcher.cancel(); t.cancel()

    asyncio.run(scenario())
```

- [ ] **Step 2: 確認失敗 → 實作**

`feed.py` 新增模組級函式與改寫連線區塊：

```python
async def _watch_task(task, name: str, interval: float = 30.0):
    while True:
        await asyncio.sleep(interval)
        if task.done():
            raise RuntimeError(f"{name} task died") from task.exception()
```

連線區塊內（原 `async for` 段）改為：

```python
async def _consume(self, ws, on_bar):
    async for msg in ws:
        try:
            self._handle(json.loads(msg), on_bar)
        except Exception as e:
            self.journal.write("system", {"event": "handle_error", "error": str(e),
                                          "raw_topic": str(msg)[:100]})

# run() 內:
ping_task = asyncio.ensure_future(self._ping_loop(ws))
try:
    await asyncio.gather(self._consume(ws, on_bar),
                         _watch_task(self._hb_task, "heartbeat"))
finally:
    ping_task.cancel()
```

外層 `while True` 開頭原本的 `if self._hb_task.done()` 檢查保留（重連邊界仍是第一道）。

- [ ] **Step 3: 全測試通過（24+2）→ Commit** `fix: heartbeat watchdog runs concurrently with message loop`

---

### Task 2: 決策鏈核心型別（Target / Strategy / MarketView）

**Files:**
- Create: `autotrader/strategy.py`
- Test: `tests/test_strategy_types.py`

**Interfaces:**
- Produces（後續所有 task 依賴，名稱不可改）:
  - `Target(exposure: float, tp: float | None = None, sl: float | None = None)`（dataclass；exposure 會被 Engine/Risk 裁剪）
  - `MarketView(state, positions, equity, staleness)`：唯讀視窗。`view.bars(symbol, interval, n) -> list[Kline]`（委派給 MarketState）、`view.position(symbol) -> float`（目前名目 USD，正多負空，無倉為 0.0）、`view.equity -> float`、`view.staleness -> dict[str, float]`
  - `Strategy` 基底類別：屬性 `name: str`、`family: str`（"directional" 或 "micro"）、`decision_interval: str`（如 "15"）、`timeframes: list[str]`（需要的所有層）；方法 `on_bar(self, view: MarketView, bc: BarConfirm) -> dict[str, Target]`（預設回 `{}`）

- [ ] **Step 1: 寫失敗測試**

```python
from autotrader.strategy import Target, MarketView, Strategy
from autotrader.market_state import MarketState
from autotrader.bybit_ws import Kline

def k(interval, start_ms, close=100.0, confirm=True):
    return Kline("BTCUSDT", interval, start_ms, close, close + 1, close - 1, close, 1.0, confirm)

def test_target_defaults():
    t = Target(0.5)
    assert (t.exposure, t.tp, t.sl) == (0.5, None, None)

def test_market_view_delegates_and_reads():
    ms = MarketState(["BTCUSDT"], ["15"])
    ms.on_event(k("15", 0))
    v = MarketView(ms, positions={"BTCUSDT": 250.0}, equity=1000.0,
                   staleness={"kline": 1.0})
    assert v.bars("BTCUSDT", "15", 5)[-1].close == 100.0
    assert v.position("BTCUSDT") == 250.0
    assert v.position("ETHUSDT") == 0.0
    assert v.equity == 1000.0

def test_strategy_base_defaults():
    s = Strategy()
    assert s.on_bar(None, None) == {}
    assert s.family == "directional"
```

- [ ] **Step 2: 確認失敗 → 實作 `autotrader/strategy.py`**

```python
from dataclasses import dataclass, field

@dataclass
class Target:
    exposure: float
    tp: float | None = None
    sl: float | None = None

class MarketView:
    def __init__(self, state, positions: dict, equity: float, staleness: dict):
        self._state = state
        self._positions = dict(positions)
        self.equity = equity
        self.staleness = dict(staleness)

    def bars(self, symbol, interval, n):
        return self._state.bars(symbol, interval, n)

    def position(self, symbol) -> float:
        return self._positions.get(symbol, 0.0)

class Strategy:
    name: str = "base"
    family: str = "directional"
    decision_interval: str = "15"
    timeframes: list = ["15"]

    def on_bar(self, view: MarketView, bc) -> dict:
        return {}
```

- [ ] **Step 3: 測試通過 → Commit** `feat: strategy core types (Target, MarketView, Strategy base)`

---

### Task 3: PaperAccount（紙上帳戶）

**Files:**
- Create: `autotrader/account.py`
- Test: `tests/test_account.py`

**Interfaces:**
- Produces: `PaperAccount(capital: float, taker_fee: float)`：
  - `acct.positions -> dict[str, float]`（名目 USD，正多負空）；`acct.equity -> float`；`acct.peak_equity`；`acct.day_pnl`（當日已實現+未實現）
  - `acct.mark(prices: dict[str, float]) -> None`——用最新收盤價 mark-to-market（名目倉位模型：pnl = 名目 × 價格變動率）
  - `acct.rebalance(symbol: str, target_notional: float, price: float) -> dict`——把該幣倉位調到目標名目：計費（|Δ名目|×taker_fee）、實現損益，回傳 `{"symbol","delta","fee"}`；Δ<1 USD 忽略（回 None）
  - `acct.roll_day() -> None`——UTC 換日時呼叫，day_pnl 歸零
  - `acct.drawdown -> float`（0~1，距 peak）
- 內部模型：每幣記 `notional`（USD）與 `entry_price`；未實現 = notional × (price/entry −1)；rebalance 時先實現既有部位在成交價的損益再改名目。equity = capital + 累計已實現 − 累計費用 + 未實現。

- [ ] **Step 1: 寫失敗測試**

```python
from autotrader.account import PaperAccount

def test_open_and_mark_long():
    a = PaperAccount(1000.0, taker_fee=0.001)
    a.rebalance("BTCUSDT", 500.0, price=100.0)      # 開多 500 名目,費 0.5
    assert abs(a.equity - 999.5) < 1e-9
    a.mark({"BTCUSDT": 110.0})                       # +10% → +50
    assert abs(a.equity - 1049.5) < 1e-9
    assert abs(a.day_pnl - 49.5) < 1e-9

def test_flip_realizes_pnl_and_fees():
    a = PaperAccount(1000.0, taker_fee=0.0)
    a.rebalance("BTCUSDT", 500.0, price=100.0)
    r = a.rebalance("BTCUSDT", -500.0, price=110.0)  # 平多開空,Δ名目 1050
    assert abs(a.equity - 1050.0) < 1e-9             # 實現 +50
    assert abs(r["delta"] + 1050.0) < 1e-9 or abs(r["delta"] - (-1050.0)) < 1e-9
    a.mark({"BTCUSDT": 99.0})                        # 空單 -10% 價格 → +50
    assert abs(a.equity - 1100.0) < 1e-9

def test_drawdown_and_day_roll():
    a = PaperAccount(1000.0, taker_fee=0.0)
    a.rebalance("BTCUSDT", 1000.0, price=100.0)
    a.mark({"BTCUSDT": 80.0})                        # -20%
    assert abs(a.drawdown - 0.2) < 1e-9
    a.roll_day()
    assert a.day_pnl == 0.0
    assert abs(a.drawdown - 0.2) < 1e-9              # 回撤不因換日重置

def test_tiny_delta_ignored():
    a = PaperAccount(1000.0, taker_fee=0.001)
    assert a.rebalance("BTCUSDT", 0.5, price=100.0) is None
    assert a.equity == 1000.0
```

- [ ] **Step 2: 確認失敗 → 實作 `autotrader/account.py`**

```python
class PaperAccount:
    def __init__(self, capital: float, taker_fee: float):
        self.capital = capital
        self.taker_fee = taker_fee
        self._pos: dict[str, dict] = {}      # symbol -> {"notional": USD, "entry": price}
        self._realized = 0.0
        self._fees = 0.0
        self._unrealized = 0.0
        self._day_base: float | None = None  # 當日起始 equity
        self.peak_equity = capital

    @property
    def positions(self) -> dict:
        return {s: p["notional"] for s, p in self._pos.items() if p["notional"] != 0.0}

    @property
    def equity(self) -> float:
        return self.capital + self._realized - self._fees + self._unrealized

    @property
    def day_pnl(self) -> float:
        base = self._day_base if self._day_base is not None else self.capital
        return self.equity - base

    @property
    def drawdown(self) -> float:
        return max(0.0, 1.0 - self.equity / self.peak_equity)

    def mark(self, prices: dict) -> None:
        self._unrealized = sum(
            p["notional"] * (prices[s] / p["entry"] - 1.0)
            for s, p in self._pos.items()
            if p["notional"] != 0.0 and s in prices)
        self.peak_equity = max(self.peak_equity, self.equity)

    def rebalance(self, symbol: str, target_notional: float, price: float):
        cur = self._pos.get(symbol, {"notional": 0.0, "entry": price})
        delta = target_notional - cur["notional"]
        if abs(delta) < 1.0:
            return None
        if cur["notional"] != 0.0:                       # 先實現既有部位
            self._realized += cur["notional"] * (price / cur["entry"] - 1.0)
        fee = abs(delta) * self.taker_fee
        self._fees += fee
        self._pos[symbol] = {"notional": target_notional, "entry": price}
        self._unrealized = 0.0 if len(self._pos) == 1 else self._unrealized
        self.mark({symbol: price})
        return {"symbol": symbol, "delta": delta, "fee": fee}

    def roll_day(self) -> None:
        self._day_base = self.equity
```

注意 `rebalance` 後對其他幣的未實現需保留——實作時 `mark` 只重算傳入 prices 的幣會出錯；正確做法：內部快取每幣最新價 `self._last_price`，`mark`/`rebalance` 更新快取後全量重算未實現。實作者請以測試為準修正此細節（測試單幣情境已覆蓋，請自行加一個雙幣測試確保正確）。

- [ ] **Step 3: 測試通過（含自加的雙幣測試）→ Commit** `feat: paper account with mark-to-market and fees`

---

### Task 4: RiskManager（四層確定性規則）

**Files:**
- Create: `autotrader/risk.py`
- Test: `tests/test_risk.py`

**Interfaces:**
- Consumes: `Target`（Task 2）、account 快照
- Produces: `RiskManager(params: RiskParams)`；`RiskParams` dataclass（欄位=Global Constraints 的 risk 參數）。核心方法：

```python
adjudicate(targets: dict[str, float],      # 淨目標名目 USD（Engine 已合成）
           positions: dict[str, float],    # 現有名目
           equity: float, drawdown: float, day_pnl: float,
           stale: bool, kill: bool, halted: bool,
           families: dict[str, str],       # symbol -> 主導策略 family(Engine 提供)
           ) -> tuple[dict[str, float], list[dict]]
```
  回傳（裁決後名目, 裁決記錄 list）。每筆記錄 `{"rule": str, "symbol": str|None, "action": "pass|scale|reject|flatten", "detail": str}`。
- 規則優先序（高→低，前面的規則觸發後仍繼續套用後面的裁剪）：
  1. `kill=True` 或 `halted=True` → 全部歸零（flatten），一筆記錄
  2. `drawdown >= dd_halt(0.40)` → 全部歸零＋記錄 `halt`（呼叫端據此寫 HALT 檔）
  3. `drawdown >= dd_stop_directional(0.25)` → family=="directional" 的 symbol 歸零
  4. `drawdown >= dd_halve(0.15)` → 全部目標 ×0.5
  5. `day_pnl <= -daily_loss_pct×equity` → 只准減倉：|target| 不得超過 |position| 且同號（否則裁到 position 與 target 同號部分的較小值；反向一律裁 0）
  6. `stale=True` → 凍結：target 一律改為 position（不動作）
  7. 單幣上限：|target| ≤ symbol_cap × equity
  8. 總槓桿上限：Σ|target| ≤ leverage_cap × equity，超過等比例縮
- 無規則觸發時回傳原 targets＋空記錄（不記 pass，避免 journal 洪水）。

- [ ] **Step 1: 寫失敗測試（每條規則至少一例）**

```python
from autotrader.risk import RiskManager, RiskParams

P = RiskParams(leverage_cap=3.0, symbol_cap=1.5, daily_loss_pct=0.08,
               dd_halve=0.15, dd_stop_directional=0.25, dd_halt=0.40)

def rm(): return RiskManager(P)

BASE = dict(positions={}, equity=1000.0, drawdown=0.0, day_pnl=0.0,
            stale=False, kill=False, halted=False,
            families={"BTCUSDT": "directional"})

def test_pass_through_clean():
    out, log = rm().adjudicate({"BTCUSDT": 500.0}, **BASE)
    assert out == {"BTCUSDT": 500.0} and log == []

def test_kill_flattens_all():
    out, log = rm().adjudicate({"BTCUSDT": 500.0}, **{**BASE, "kill": True,
                               "positions": {"BTCUSDT": 300.0}})
    assert out == {"BTCUSDT": 0.0}
    assert log[0]["rule"] == "kill" and log[0]["action"] == "flatten"

def test_dd_halt_and_ladder():
    out, log = rm().adjudicate({"BTCUSDT": 500.0}, **{**BASE, "drawdown": 0.41})
    assert out == {"BTCUSDT": 0.0} and any(r["rule"] == "halt" for r in log)
    out, _ = rm().adjudicate({"BTCUSDT": 500.0}, **{**BASE, "drawdown": 0.26})
    assert out == {"BTCUSDT": 0.0}                     # directional 停用
    out, _ = rm().adjudicate({"BTCUSDT": 500.0}, **{**BASE, "drawdown": 0.16})
    assert out == {"BTCUSDT": 250.0}                   # 砍半

def test_daily_loss_reduce_only():
    ctx = {**BASE, "day_pnl": -90.0, "positions": {"BTCUSDT": 300.0}}
    out, _ = rm().adjudicate({"BTCUSDT": 500.0}, **ctx)   # 加倉 → 裁到現倉
    assert out == {"BTCUSDT": 300.0}
    out, _ = rm().adjudicate({"BTCUSDT": 100.0}, **ctx)   # 減倉 → 放行
    assert out == {"BTCUSDT": 100.0}
    out, _ = rm().adjudicate({"BTCUSDT": -200.0}, **ctx)  # 反向 → 裁 0
    assert out == {"BTCUSDT": 0.0}

def test_stale_freezes():
    ctx = {**BASE, "stale": True, "positions": {"BTCUSDT": 300.0}}
    out, log = rm().adjudicate({"BTCUSDT": 800.0}, **ctx)
    assert out == {"BTCUSDT": 300.0} and log[0]["rule"] == "stale"

def test_symbol_and_leverage_caps():
    out, _ = rm().adjudicate({"BTCUSDT": 2000.0}, **BASE)
    assert out == {"BTCUSDT": 1500.0}                  # symbol_cap 1.5×1000
    fam = {"BTCUSDT": "directional", "ETHUSDT": "directional", "SOLUSDT": "directional"}
    out, _ = rm().adjudicate({"BTCUSDT": 1500.0, "ETHUSDT": 1500.0, "SOLUSDT": 1500.0},
                             **{**BASE, "families": fam})
    assert abs(sum(abs(v) for v in out.values()) - 3000.0) < 1e-6   # 等比縮到 3x
```

- [ ] **Step 2: 確認失敗 → 實作 `autotrader/risk.py`**（依規則優先序直寫；每條規則一個私有方法回傳 (targets, records)，`adjudicate` 串起來。程式骨架自由，行為以測試為準。）

- [ ] **Step 3: 測試通過 → Commit** `feat: deterministic four-layer risk manager`

---

### Task 5: StrategyEngine（插槽、路由、淨額合成）

**Files:**
- Create: `autotrader/engine.py`
- Test: `tests/test_engine.py`

**Interfaces:**
- Consumes: `Strategy`、`MarketView`、`Target`、`BarConfirm`
- Produces: `StrategyEngine(slots: list[tuple[Strategy, float]])`（float=allocation，Σ應≤1，建構時 assert）：
  - `engine.on_bar(bc: BarConfirm, view: MarketView) -> dict[str, float]`——只把 bc 分發給 `decision_interval == bc.interval` 的策略；各策略回傳的 `Target.exposure` 轉名目：`exposure × allocation × view.equity`；同 symbol 跨策略名目相加成淨目標。**沒有任何策略回應時回 `{}`（代表「不改變現狀」，呼叫端不動作）**——與「回 {symbol:0}」（明確平倉）語義不同，測試需覆蓋此區分。
  - `engine.families -> dict[str, str]`——每 symbol 取 |名目| 貢獻最大的策略 family（供 Risk 第 3 層用）；上次 on_bar 的結果。
  - `engine.tp_sl -> dict[str, tuple]`——每 symbol 淨額主導策略的 (tp, sl)（M3 OMS 用；M2 只透傳進 journal）。

- [ ] **Step 1: 寫失敗測試**

```python
from autotrader.engine import StrategyEngine
from autotrader.strategy import Strategy, Target, MarketView
from autotrader.market_state import MarketState, BarConfirm
from autotrader.bybit_ws import Kline

def k(interval, start_ms, close=100.0):
    return Kline("BTCUSDT", interval, start_ms, close, close + 1, close - 1, close, 1.0, True)

def bc15(): return BarConfirm("BTCUSDT", "15", k("15", 0))

def view(equity=1000.0):
    return MarketView(MarketState(["BTCUSDT"], ["15"]), {}, equity, {})

class Long50(Strategy):
    name, decision_interval = "long50", "15"
    def on_bar(self, v, bc): return {"BTCUSDT": Target(0.5)}

class Short100(Strategy):
    name, decision_interval = "short100", "15"
    def on_bar(self, v, bc): return {"BTCUSDT": Target(-1.0)}

class Hourly(Strategy):
    name, decision_interval = "hourly", "60"
    def on_bar(self, v, bc): return {"BTCUSDT": Target(1.0)}

def test_allocation_scales_and_nets():
    e = StrategyEngine([(Long50(), 0.6), (Short100(), 0.4)])
    out = e.on_bar(bc15(), view())
    assert abs(out["BTCUSDT"] - (0.5*0.6*1000 - 1.0*0.4*1000)) < 1e-9   # 300-400=-100

def test_routing_by_decision_interval():
    e = StrategyEngine([(Hourly(), 1.0)])
    assert e.on_bar(bc15(), view()) == {}      # 1h 策略不吃 15m bar → 不改變現狀

def test_silence_vs_explicit_zero():
    class Flat(Strategy):
        decision_interval = "15"
        def on_bar(self, v, bc): return {"BTCUSDT": Target(0.0)}
    assert StrategyEngine([(Flat(), 1.0)]).on_bar(bc15(), view()) == {"BTCUSDT": 0.0}

def test_allocation_sum_guard():
    import pytest
    with pytest.raises(AssertionError):
        StrategyEngine([(Long50(), 0.7), (Short100(), 0.7)])
```

- [ ] **Step 2: 確認失敗 → 實作 `autotrader/engine.py`**（依介面直寫；families/tp_sl 在 on_bar 內順帶累計。）

- [ ] **Step 3: 測試通過 → Commit** `feat: strategy engine with slots, routing, netting`

---

### Task 6: 基準策略（EMA 交叉，煙霧用）

**Files:**
- Create: `autotrader/strategies/__init__.py`, `autotrader/strategies/ema_cross.py`
- Test: `tests/test_ema_cross.py`

**Interfaces:**
- Produces: `EmaCross(fast=20, slow=60, symbols=("BTCUSDT","ETHUSDT","SOLUSDT"))`：15m 決策；對 bc.symbol 計算收盤 EMA(fast)/EMA(slow)：fast>slow → `Target(1.0)`、fast<slow → `Target(-1.0)`；歷史不足 slow×3 根 → `{}`。**定位是管線煙霧測試，不是 alpha**——名字和 docstring 要寫明。

- [ ] **Step 1: 寫失敗測試**

```python
from autotrader.strategies.ema_cross import EmaCross, ema
from autotrader.strategy import MarketView
from autotrader.market_state import MarketState, BarConfirm
from autotrader.bybit_ws import Kline

def k(start_ms, close):
    return Kline("BTCUSDT", "15", start_ms, close, close, close, close, 1.0, True)

M15 = 900_000

def test_ema_math():
    assert abs(ema([1.0]*10, 5) - 1.0) < 1e-9
    assert ema([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 3) > ema([1]*10, 3)

def feed(ms, closes):
    for i, c in enumerate(closes):
        ms.on_event(k(i * M15, c))

def test_uptrend_goes_long_downtrend_short():
    s = EmaCross(fast=3, slow=6)
    ms = MarketState(["BTCUSDT"], ["15"])
    feed(ms, [100 + i for i in range(30)])              # 單調上升
    v = MarketView(ms, {}, 1000.0, {})
    bc = BarConfirm("BTCUSDT", "15", ms.bars("BTCUSDT", "15", 1)[0])
    assert s.on_bar(v, bc)["BTCUSDT"].exposure == 1.0
    ms2 = MarketState(["BTCUSDT"], ["15"])
    feed(ms2, [200 - i for i in range(30)])             # 單調下降
    v2 = MarketView(ms2, {}, 1000.0, {})
    assert s.on_bar(v2, bc)["BTCUSDT"].exposure == -1.0

def test_insufficient_history_silent():
    s = EmaCross(fast=3, slow=6)
    ms = MarketState(["BTCUSDT"], ["15"])
    feed(ms, [100, 101])
    bc = BarConfirm("BTCUSDT", "15", ms.bars("BTCUSDT", "15", 1)[0])
    assert s.on_bar(MarketView(ms, {}, 1000.0, {}), bc) == {}
```

- [ ] **Step 2: 確認失敗 → 實作**（`ema(values, n)` 標準遞迴 EMA：alpha=2/(n+1)，種子=首值。策略只對 `bc.symbol` 回目標。）

- [ ] **Step 3: 測試通過 → Commit** `feat: ema-cross baseline strategy (pipeline smoke, not alpha)`

---

### Task 7: 回測掛具（歷史 K 線抓取＋重播 runner）

**Files:**
- Create: `autotrader/backtest.py`, `scripts/run_backtest.py`
- Test: `tests/test_backtest.py`

**Interfaces:**
- Consumes: 全部前置 task＋`backfill` 的 REST 端點常數
- Produces:
  - `fetch_klines(symbol, interval, start_ms, end_ms, session) -> list[Kline]`（REST 分頁抓、升冪、confirm=True；每頁 1000 根、retCode 檢查同 backfill）
  - `run_backtest(strategies: list[tuple[Strategy, float]], klines_by_symbol: dict[str, list[Kline]], params: RiskParams, capital, taker_fee, intervals) -> dict`——重播：把所有 K 線按 start_ms 升冪合流餵 `MarketState.on_event`，對每個 BarConfirm 走 **engine → risk → account** 完整決策鏈（與 live 相同順序），15m 收盤 mark；UTC 換日呼叫 `roll_day`；回傳 `{"final_equity","return_pct","max_drawdown","n_rebalances","total_fees","equity_curve": list[tuple[ts_ms, equity]]}`
  - `scripts/run_backtest.py --symbol BTCUSDT --days 30 --interval 15`：抓歷史 → 跑 EmaCross → 印報告
- 重播時 drawdown/day_pnl/stale/kill/halted 從 account 與常數取（stale/kill/halted 恆 False——回測無斷線）；risk 的 halt 觸發時終止重播（模擬熔斷停機）。

- [ ] **Step 1: 寫失敗測試（合成 K 線端到端）**

```python
from autotrader.backtest import run_backtest
from autotrader.strategies.ema_cross import EmaCross
from autotrader.risk import RiskParams
from autotrader.bybit_ws import Kline

M15 = 900_000
P = RiskParams(leverage_cap=3.0, symbol_cap=1.5, daily_loss_pct=0.08,
               dd_halve=0.15, dd_stop_directional=0.25, dd_halt=0.40)

def k(start_ms, close):
    return Kline("BTCUSDT", "15", start_ms, close, close, close, close, 1.0, True)

def test_uptrend_backtest_profits():
    kl = [k(i * M15, 100 * (1.001 ** i)) for i in range(400)]   # 平滑上升
    r = run_backtest([(EmaCross(fast=5, slow=20), 1.0)], {"BTCUSDT": kl},
                     P, capital=1000.0, taker_fee=0.0, intervals=["15"])
    assert r["final_equity"] > 1000.0
    assert r["max_drawdown"] < 0.05
    assert len(r["equity_curve"]) > 300

def test_fees_reduce_return():
    kl = [k(i * M15, 100 * (1.001 ** i)) for i in range(400)]
    args = ([(EmaCross(fast=5, slow=20), 1.0)], {"BTCUSDT": kl}, P)
    r0 = run_backtest(*args, capital=1000.0, taker_fee=0.0, intervals=["15"])
    r1 = run_backtest(*args, capital=1000.0, taker_fee=0.002, intervals=["15"])
    assert r1["final_equity"] < r0["final_equity"]
    assert r1["total_fees"] > 0

def test_halt_stops_replay():
    up = [k(i * M15, 100 + i) for i in range(100)]
    crash = [k((100 + i) * M15, 200 * (0.93 ** i)) for i in range(60)]  # 連續暴跌
    r = run_backtest([(EmaCross(fast=3, slow=10), 1.0)], {"BTCUSDT": up + crash},
                     P, capital=1000.0, taker_fee=0.0, intervals=["15"])
    assert r["halted"] is True
    assert r["max_drawdown"] >= 0.40 - 0.05
```

- [ ] **Step 2: 確認失敗 → 實作 `autotrader/backtest.py`**（重播迴圈＋`fetch_klines`；後者的網路部分不做單元測試，由 Step 4 實抓驗證。）

- [ ] **Step 3: 測試通過 → Commit** `feat: backtest harness replaying full decision chain`

- [ ] **Step 4: 實資料煙霧測試（人工）**：`.venv\Scripts\python.exe scripts\run_backtest.py --symbol BTCUSDT --days 14` 正常跑完、印出報告（結果好壞不論——EmaCross 是煙霧彈）。把輸出貼進報告。

---

### Task 8: Live 接線（影子 → 紙上交易模式）

**Files:**
- Modify: `autotrader/main.py`, `autotrader/config.py`, `config/config.yaml`
- Test: `tests/test_main_wiring.py`

**Interfaces:**
- Consumes: 全部前置 task
- Produces:
  - Config 新增：`paper_capital: float = 1000.0`、`taker_fee: float = 0.00055`、`decision_interval: str = "15"`、`risk: RiskParams`（yaml 巢狀 dict → RiskParams；secrets 覆蓋機制不變）
  - `build_chain(cfg) -> tuple[StrategyEngine, RiskManager, PaperAccount]`（main.py 內的純工廠函式，策略清單先寫死 `[(EmaCross(), 0.5)]`——留 0.5 給未來微結構槽）
  - `on_bar` 升級（核心邏輯抽成純函式 `process_bar(bc, feed_state, engine, risk, acct, cfg, kill, halted) -> list[dict]` 回傳要寫進 journal 的記錄清單，main 的閉包負責寫入與 HALT 檔）：
    1. 只在 `bc.interval == cfg.decision_interval` 時走決策鏈；其他層的 bar 只記 bar_confirm（同 M1）
    2. `acct.mark(每幣最新 15m 收盤價)`；UTC 換日→`roll_day()`
    3. 組 `MarketView` → `engine.on_bar` → 空 dict 就只記 mark 後權益；否則 `risk.adjudicate`（stale=check_staleness 非空、kill=KILL 檔存在、halted=HALT 檔存在）
    4. 裁決後對每幣 `acct.rebalance(symbol, target, close)`
    5. journal 記錄：`decision` 流寫 `{"event":"paper_decision", "targets":..., "verdicts":..., "rebalances":..., "equity":..., "drawdown":...}`；風控記錄同時寫 `risk` 流
    6. risk 記錄含 `halt` → 寫 `<root>/data/HALT` 檔＋Discord 告警（這步在 main 閉包，不在純函式）
- Journal 新增 `risk` 流即可，Journal 類不用改。

- [ ] **Step 1: 寫失敗測試（process_bar 純函式；假 engine/risk 走真 PaperAccount）**

```python
from autotrader.main import process_bar
from autotrader.account import PaperAccount
from autotrader.risk import RiskManager, RiskParams
from autotrader.engine import StrategyEngine
from autotrader.strategy import Strategy, Target
from autotrader.market_state import MarketState, BarConfirm
from autotrader.bybit_ws import Kline
from autotrader.config import Config
from pathlib import Path

P = RiskParams(leverage_cap=3.0, symbol_cap=1.5, daily_loss_pct=0.08,
               dd_halve=0.15, dd_stop_directional=0.25, dd_halt=0.40)

class AlwaysLong(Strategy):
    decision_interval = "15"
    def on_bar(self, v, bc): return {"BTCUSDT": Target(1.0)}

def mk():
    cfg = Config(root=Path("C:/x"), symbols=["BTCUSDT"], discord_webhook="")
    ms = MarketState(["BTCUSDT"], ["15"])
    kl = Kline("BTCUSDT", "15", 0, 100, 101, 99, 100, 1.0, True)
    ms.on_event(kl)
    bc = BarConfirm("BTCUSDT", "15", kl)
    return cfg, ms, bc

def test_decision_bar_trades_and_journals():
    cfg, ms, bc = mk()
    acct = PaperAccount(1000.0, 0.0)
    recs = process_bar(bc, ms, StrategyEngine([(AlwaysLong(), 1.0)]),
                       RiskManager(P), acct, cfg, kill=False, halted=False)
    assert acct.positions.get("BTCUSDT", 0.0) == 1000.0     # 1.0×alloc1.0×equity
    assert any(r["event"] == "paper_decision" for r in recs)

def test_non_decision_bar_no_trade():
    cfg, ms, bc = mk()
    bc60 = BarConfirm("BTCUSDT", "60", bc.kline)
    acct = PaperAccount(1000.0, 0.0)
    recs = process_bar(bc60, ms, StrategyEngine([(AlwaysLong(), 1.0)]),
                       RiskManager(P), acct, cfg, kill=False, halted=False)
    assert acct.positions == {}

def test_kill_flattens():
    cfg, ms, bc = mk()
    acct = PaperAccount(1000.0, 0.0)
    acct.rebalance("BTCUSDT", 500.0, 100.0)
    process_bar(bc, ms, StrategyEngine([(AlwaysLong(), 1.0)]),
                RiskManager(P), acct, cfg, kill=True, halted=False)
    assert acct.positions == {}
```

- [ ] **Step 2: 確認失敗 → 實作**（config 巢狀 risk 解析：`raw.pop("risk", {})` → `RiskParams(**{defaults, **raw_risk})`；main.py 閉包改組。）

- [ ] **Step 3: 全測試通過 → Commit** `feat: live paper-trading wiring with risk chain and HALT file`

- [ ] **Step 4: 上線驗證（人工）**：重啟影子程序（kill python，daemon 拉起），確認 15 分鐘內出現一筆 `paper_decision` journal（含 equity/targets/verdicts）、無 handle_error。建 KILL 檔 → 下一根 15m bar 倉位歸零且記錄 flatten → 刪 KILL 檔恢復。把觀察貼進報告。

---

## Self-Review 紀錄

- Spec 覆蓋：第 3 節（介面/插槽/家族）→ Task 2/5/6；第 4 節四層規則 → Task 4（單筆層的「價格護欄/強平緩衝」屬 OMS 前置檢查，M3 實作，此為刻意延後非遺漏）；回測掛具與「live/回測同碼」→ Task 7 重播走 engine→risk→account 同鏈。自動再訓練（nightly）屬 M3。
- 語義決策已定：Engine 回 `{}`=不改變現狀 vs `{s:0.0}`=明確平倉，兩者在 Task 5/8 都有測試釘住。
- 已知風險：PaperAccount 多幣未實現的重算細節（Task 3 已註明，實作者需加雙幣測試）；回測 halt 終止語義在 Task 7 測試釘住。
- 型別一致性：`RiskParams` 欄位名在 Task 4/7/8 一致；`process_bar` 參數順序在 Task 8 內一致。
