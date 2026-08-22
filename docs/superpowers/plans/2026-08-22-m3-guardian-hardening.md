# M3: 風控守護者重設計＋狀態持久化＋日報 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 修掉 M2 總審查的 4 個 Critical（同根因：風控只透過策略目標行動、狀態全在記憶體）＋Important 硬化項，補上每日巡檢日報，並實地演練 KILL/HALT。M3 結束時紙上平台達到「可信任」標準：策略沉默時風控仍守著每個持倉、重啟不失憶、每天一份 Discord 日報。**不含 OMS/真錢（M4）。**

**Architecture:** 核心設計變更是「守護者語義」：每個決策 bar 無條件跑 risk.adjudicate，裁決對象是 targets ∪ positions 的聯集（策略沒提到的持倉幣視為「維持現倉」進入裁決）——保護性規則因此永遠掃得到每個持倉，與策略是否開口無關。狀態快照原子寫檔、開機載回。

**Tech Stack:** 同 M1/M2。repo `C:\Users\User\Desktop\python\autotrader`（main @ b85a89a，73 tests）。

## Global Constraints

- 沿用既有介面；決策鏈（strategy/engine/risk/account/backtest 純邏輯）不得做 IO——快照與日報的檔案/網路 IO 在 main 閉包或獨立模組的明確 IO 函式中
- **live 與 backtest 必須同步改**：本計畫每個觸及決策鏈語義的 task，backtest.py 的重播路徑要做等價修改（同鏈原則）
- 風控規則順序維持 M2 定案：stale 凍結最先 → kill/halted → dd_halt → dd_stop_directional → dd_halve → 日虧只減倉 → 單幣上限 → 總槓桿
- 快照檔：`<root>/data/state/paper_state.json`，原子寫（tmp+os.replace）、含 `version` 欄位
- 測試不得跨測試檔 import；commit 英文＋trailer `Co-Authored-By: Claude Fable 5 <noreply@anthropic.com>`
- 改動期間 live 紙上程序持續跑，只有 task 明說時才重啟（daemon 15s 自動拉起）

---

### Task 1: 守護者語義——風控裁決 targets ∪ positions

**Files:**
- Modify: `autotrader/risk.py`, `autotrader/main.py`, `autotrader/backtest.py`
- Test: `tests/test_risk.py`（追加）, `tests/test_main_wiring.py`（追加）

**Interfaces:**
- `RiskManager.adjudicate` 簽名不變，但語義變更：進入規則管線前先建 `work = {sym: targets.get(sym, positions[sym]) for sym in set(targets) | set(positions) if positions.get(sym, 0.0) != 0.0 or sym in targets}`——策略沒提到的持倉幣以「維持現倉」進入裁決。所有 flatten 類規則（kill/halted/dd_halt/dd_stop_directional）作用在 work 的全部鍵上。families 查不到的 symbol 在 dd_stop_directional 視為 **directional**（保守預設：寧可多砍）。
- `main.py process_bar`：移除 `if targets:` 閘門——決策 bar 上**無條件** adjudicate（engine 回 {} 時 targets={}，守護者仍會拿 positions 建 work）；裁決後與現倉不同的才 rebalance。engine {} 且無持倉 → adjudicate 回 {}，行為同現狀。
- `backtest.py`：同樣移除閘門、同語義。

- [ ] **Step 1: 寫失敗測試**

```python
# tests/test_risk.py 追加
def test_kill_flattens_position_not_in_targets():
    ctx = {**BASE, "kill": True, "positions": {"ETHUSDT": 300.0},
           "families": {"BTCUSDT": "directional"}}
    out, log = rm().adjudicate({"BTCUSDT": 500.0}, **ctx)
    assert out["ETHUSDT"] == 0.0 and out["BTCUSDT"] == 0.0   # 沉默幣也被砍

def test_silent_engine_dd_halt_still_flattens():
    ctx = {**BASE, "drawdown": 0.41, "positions": {"BTCUSDT": 800.0}}
    out, log = rm().adjudicate({}, **ctx)                     # 策略完全沉默
    assert out == {"BTCUSDT": 0.0} and any(r["rule"] == "halt" for r in log)

def test_unknown_family_treated_as_directional():
    ctx = {**BASE, "drawdown": 0.26, "positions": {"ETHUSDT": 300.0},
           "families": {}}                                    # 查不到 family
    out, _ = rm().adjudicate({}, **ctx)
    assert out["ETHUSDT"] == 0.0

def test_no_positions_no_targets_noop():
    out, log = rm().adjudicate({}, **BASE)
    assert out == {} and log == []
```

```python
# tests/test_main_wiring.py 追加（用既有 mk()/AlwaysLong 模式）
def test_kill_flattens_even_when_strategy_silent():
    cfg, ms, bc = mk()
    acct = PaperAccount(1000.0, 0.0)
    acct.rebalance("BTCUSDT", 500.0, 100.0)

    class Silent(Strategy):
        decision_interval = "15"
        def on_bar(self, v, b): return {}

    process_bar(bc, ms, StrategyEngine([(Silent(), 1.0)]),
                RiskManager(P), acct, cfg, kill=True, halted=False)
    assert acct.positions == {}                               # M2 的漏洞：以前這裡會留倉
```

- [ ] **Step 2: 確認失敗（test_kill_flattens_even_when_strategy_silent 必須在改動前 FAIL——它證明漏洞存在）**
- [ ] **Step 3: 實作**：risk.py 在 adjudicate 開頭建 work（含 union 邏輯與 families 保守預設）；main.py/backtest.py 移除閘門（journal 記錄邏輯：targets 為空且無 rebalance 時仍走原「只記權益」精簡格式，避免 journal 膨脹——實作者以測試不破為準）。
- [ ] **Step 4: 全測試通過 → Commit** `fix: guardian semantics — risk adjudicates targets union positions`

---

### Task 2: Per-symbol K 線新鮮度

**Files:**
- Modify: `autotrader/market_state.py`, `autotrader/risk.py`, `autotrader/main.py`, `autotrader/backtest.py`
- Test: `tests/test_market_state.py`, `tests/test_risk.py`（追加）

**Interfaces:**
- `MarketState` 新增 `self._last_confirm_ms: dict[tuple[str, str], int]`（symbol×interval 最後**已確認** bar 的收到時刻，wall clock）；新方法 `symbol_staleness(symbol, interval, clock_ms=None) -> float`（秒；未見過回 inf）。既有全域 `staleness()` 保留（餵 Feed 心跳用）。
- `RiskManager.adjudicate` 參數 `stale: bool` 改為 `stale_symbols: set[str]`（呼叫端所有位置同步改）；stale 凍結規則只凍結名單內的 symbol。
- `main.py process_bar`：對每個 work 相關 symbol 算 `feed_state.symbol_staleness(sym, cfg.decision_interval)`，超過 `cfg.staleness_kline_sec × 3`（15m bar 天然 900s 一根，閾值=2700s，**新 config 欄位 `staleness_decision_sec: int = 2700`**）者入 stale_symbols。
- `backtest.py`：`stale_symbols=set()`（回測無斷線）。

- [ ] **Step 1: 寫失敗測試**

```python
# tests/test_market_state.py 追加（重用 k() factory）
def test_symbol_staleness_per_symbol():
    ms = MarketState(["BTCUSDT", "ETHUSDT"], ["15"])
    ms.on_event(k("15", 0))                                   # 只有 BTC 來過
    base = ms._last_confirm_ms[("BTCUSDT", "15")]
    assert 4.9 < ms.symbol_staleness("BTCUSDT", "15", clock_ms=base + 5000) < 5.1
    assert ms.symbol_staleness("ETHUSDT", "15", clock_ms=base + 5000) == float("inf")
```

```python
# tests/test_risk.py 追加
def test_stale_freezes_only_listed_symbols():
    ctx = {**BASE, "positions": {"BTCUSDT": 300.0, "ETHUSDT": 200.0},
           "families": {"BTCUSDT": "directional", "ETHUSDT": "directional"}}
    ctx["stale_symbols"] = {"ETHUSDT"}
    out, _ = rm().adjudicate({"BTCUSDT": 800.0, "ETHUSDT": 800.0}, **ctx)
    assert out["BTCUSDT"] == 800.0            # 新鮮 → 放行
    assert out["ETHUSDT"] == 200.0            # 過期 → 凍結在現倉
```

（既有 stale 測試改為 `stale_symbols={"BTCUSDT"}` 形式，語義不變。）

- [ ] **Step 2: 確認失敗 → 實作**（BASE dict 的 `stale` 鍵改名；main/backtest 呼叫端全改；config 加欄位含預設。）
- [ ] **Step 3: 全測試通過 → Commit** `feat: per-symbol kline staleness drives per-symbol freeze`

---

### Task 3: 狀態持久化（快照）

**Files:**
- Create: `autotrader/snapshot.py`；Modify: `autotrader/account.py`（補 to_dict/from_dict 所需存取）, `autotrader/engine.py`（同）, `autotrader/main.py`, `autotrader/config.py`
- Test: `tests/test_snapshot.py`

**Interfaces:**
- `snapshot.dump_state(acct, engine) -> dict`／`snapshot.restore_state(data, acct, engine) -> None`：純函式（不碰檔案）。內容：`{"version": 1, "account": {capital, realized, fees, unrealized 可重算不存, positions: {sym: {notional, entry}}, last_price, peak_equity, day_base, last_day}, "engine": {"families": ..., "tp_sl": ...}}`
- `snapshot.save(path, data)`：寫 `path.tmp` 後 `os.replace`（原子）；`snapshot.load(path) -> dict | None`（不存在/壞 JSON/version 不符回 None，**不 raise**——快照壞了寧可從零開始並告警，不可擋開機）。
- `main.py`：`build_chain` 後嘗試 `load`＋`restore_state`，成功時寫 system journal `{"event":"state_restored", "equity":..., "positions":...}`＋Discord 通知；每個決策 bar 處理完後 `save`（在閉包，非 process_bar）。config 加 `state_path` property（root/data/state/paper_state.json）。
- account/engine 內部欄位若為私有（`_pos` 等），在各自類上加 `to_dict()/from_dict()` 方法而非讓 snapshot 掏私有欄位。

- [ ] **Step 1: 寫失敗測試**

```python
from autotrader.snapshot import dump_state, restore_state, save, load
from autotrader.account import PaperAccount
from autotrader.engine import StrategyEngine
from autotrader.strategy import Strategy

def test_roundtrip_preserves_drawdown_and_positions(tmp_path):
    a = PaperAccount(1000.0, 0.001)
    a.rebalance("BTCUSDT", 500.0, 100.0)
    a.mark({"BTCUSDT": 80.0})                       # 造出回撤
    e = StrategyEngine([(Strategy(), 0.5)])
    e.families["BTCUSDT"] = "directional"; e.tp_sl["BTCUSDT"] = (None, 95.0)
    dd, eq = a.drawdown, a.equity

    p = tmp_path / "s.json"
    save(p, dump_state(a, e))
    a2, e2 = PaperAccount(1000.0, 0.001), StrategyEngine([(Strategy(), 0.5)])
    restore_state(load(p), a2, e2)
    assert abs(a2.equity - eq) < 1e-9
    assert abs(a2.drawdown - dd) < 1e-9             # 回撤階梯重啟後不歸零＝本 task 的存在理由
    assert a2.positions == a.positions
    assert e2.families == {"BTCUSDT": "directional"}

def test_load_corrupt_returns_none(tmp_path):
    p = tmp_path / "s.json"
    p.write_text("{not json", encoding="utf-8")
    assert load(p) is None
    assert load(tmp_path / "missing.json") is None

def test_save_atomic_no_partial_file(tmp_path):
    p = tmp_path / "s.json"
    save(p, {"version": 1, "x": 1})
    assert not (tmp_path / "s.json.tmp").exists()
    import json; assert json.loads(p.read_text(encoding="utf-8"))["x"] == 1
```

- [ ] **Step 2: 確認失敗 → 實作**（account/engine 加 to_dict/from_dict；main 接線。）
- [ ] **Step 3: 全測試通過 → Commit** `feat: atomic state snapshot — dd ladder survives restarts`
- [ ] **Step 4: 實機驗證（人工）**：重啟 live 程序，確認 system journal 出現 `state_restored` 且 equity/positions 與重啟前最後一筆 paper_decision 一致；Discord 收到通知。證據貼報告。

---

### Task 4: 硬化批次（Important/Minor 清單）

**Files:**
- Modify: `autotrader/risk.py`, `autotrader/account.py`, `autotrader/engine.py`, `autotrader/main.py`, `autotrader/backtest.py`
- Test: 各對應測試檔追加

**Interfaces / 變更清單（每項一個測試）：**
1. **日虧閾值改按日初權益**：`risk.py` 日虧規則的 threshold 改 `-daily_loss_pct × (equity - day_pnl)`（equity−day_pnl＝日初權益；呼叫端已傳兩者，不改簽名）。測試：equity=920、day_pnl=-90、daily_loss_pct=0.08 → 日初 1010、閾值 -80.8 → 觸發只減倉。
2. **rebalance 價格 fallback 移除**：`main.py` 對 work 中無 mark 價的 symbol **跳過並產記錄** `{"event":"rebalance_skipped","symbol":...,"reason":"no_price"}`，絕不用別的幣價格成交。backtest.py 同。測試：持倉幣的決策層 bars 為空 → 該幣不動作且記錄存在。
3. **flatten 無視塵埃閾值**：`account.py` rebalance 當 `target_notional == 0.0` 且現倉非零時，即使 |delta|<1 也執行（歸零永遠成交）。測試：現倉 0.8 → rebalance 到 0 → positions 空。
4. **entry==0 防護**：`account.py` rebalance/mark 遇 `price <= 0` raise ValueError。測試：pytest.raises。
5. **engine assert→raise**：`engine.py` 配額檢查改 `raise ValueError`（-O 模式仍有效）。既有 test_allocation_sum_guard 改抓 ValueError。
6. **day-roll 單一實作**：`PaperAccount.maybe_roll(day: int) -> bool`（day 變更時 roll 並回 True）；main.py 與 backtest.py 的重複日切邏輯都改呼叫它。測試：跨日回 True 且 day_pnl 歸零、同日回 False。
7. **公開 fees**：`PaperAccount.fees` property；backtest.py 改用它（棄 `_fees`）。

- [ ] **Step 1: 逐項寫失敗測試（7 個）→ Step 2: 確認失敗 → Step 3: 實作 → Step 4: 全測試通過 → Commit** `fix: hardening batch — day-start loss base, no price fallback, dust-proof flatten, guards`

---

### Task 5: 每日日報

**Files:**
- Create: `autotrader/report.py`, `scripts/daily_report.py`；Modify: `autotrader/main.py`, `autotrader/config.py`
- Test: `tests/test_report.py`

**Interfaces:**
- `report.build_report(journal_dir: Path, day: str, snapshot: dict | None) -> str`：純函式，讀指定日的 journal jsonl（這是 Journal「只寫不讀」原則的**下游豁免**：report 是讀者）。輸出 markdown，欄位順序＝spec 巡檢順序：
  1. **機器活著嗎**：各 feed_raw 流筆數、heartbeat 筆數（應 ≈288）、decision 迴圈數、handle_error/ws_disconnected/warmup_error 計數
  2. 權益與回撤：snapshot 的 equity/drawdown、距 15/25/40% 階梯各差多少、當日損益
  3. 持倉與成交：目前 positions、當日 rebalance 次數與費用合計
  4. 風控裁決摘要：risk 流各 rule 觸發計數；告警次數
- `main.py`：新增 `_daily_report_loop()`（asyncio task，掛進 gather）：每日 UTC 00:05 組報告 → Discord `send`（無 dedup_key，日報必達）＋落地 `data/reports/{day}.md`。日報針對**前一日**。
- `scripts/daily_report.py --day 2026-08-22`：手動補產工具（同 build_report，印 stdout）。
- config 加 `report_hour_utc: int = 0`（測試可調）。

- [ ] **Step 1: 寫失敗測試（餵假 journal 檔）**

```python
from autotrader.report import build_report

def test_report_sections_and_counts(tmp_path):
    d = "2026-08-22"
    (tmp_path / "system").mkdir(parents=True)
    (tmp_path / "system" / f"{d}.jsonl").write_text(
        '{"event":"heartbeat","counts":{"kline":10},"ts_ms":1,"stream":"system"}\n'
        '{"event":"handle_error","error":"x","ts_ms":2,"stream":"system"}\n',
        encoding="utf-8")
    (tmp_path / "decision").mkdir()
    (tmp_path / "decision" / f"{d}.jsonl").write_text(
        '{"event":"paper_decision","symbol":"BTCUSDT","targets":{"BTCUSDT":500.0},'
        '"verdicts":[],"rebalances":[{"symbol":"BTCUSDT","delta":500.0,"fee":0.27}],'
        '"equity":999.7,"drawdown":0.0003,"ts_ms":3,"stream":"decision"}\n',
        encoding="utf-8")
    md = build_report(tmp_path, d, snapshot={"account": {"peak_equity": 1000.0}})
    assert "heartbeat" in md and "1" in md            # 心跳計數
    assert "handle_error" in md                        # 錯誤計數浮出
    assert "999.7" in md and "0.27" in md              # 權益與費用

def test_report_missing_day_says_no_data(tmp_path):
    md = build_report(tmp_path, "2026-01-01", snapshot=None)
    assert "無資料" in md or "no data" in md.lower()
```

- [ ] **Step 2: 確認失敗 → 實作 → Step 3: 全測試通過 → Commit** `feat: daily discord report — machine-alive first`
- [ ] **Step 4: 實機驗證（人工）**：`scripts/daily_report.py --day <今日>` 產出合理報告並手動觸發一次 Discord 發送成功；重啟 live 程序讓排程 task 生效。證據貼報告。

---

### Task 6: 實地演練（KILL / HALT 對真實持倉）

**Files:**
- 無新程式碼（或僅演練輔助腳本 `scripts/drill_halt.py`）；證據寫入 task 報告與 ledger

**Interfaces:** 驗收兩條 M2 未走過的活路徑（此時系統有真實紙上持倉）：

- [ ] **Step 1: KILL 演練**：確認目前有非零持倉 → 建 `<root>/KILL` → 等下一根 15m bar → 驗證 (a) 所有持倉 rebalance 歸零 (b) risk journal 有 kill/flatten 記錄 (c) 快照反映空倉 → 刪 KILL → 下一根 bar 策略恢復建倉。全程 journal 證據留存。
- [ ] **Step 2: HALT 演練**：`scripts/drill_halt.py`——臨時把 dd_halt 覆蓋為(當前 drawdown + 0.001) 的設定注入方式**不可行**（config 熱載不存在），改用直接演練法：手動寫 `<root>/data/HALT` 檔 → 等下一根 bar → 驗證 halted=True 全平＋停開新倉 → 刪 HALT → 恢復。另外驗證「風控自己寫 HALT」的路徑：單元級已蓋，活路徑等真實 dd 觸發（不人造虧損）。記錄此殘留風險於 ledger。
- [ ] **Step 3: 崩潰恢復演練**：kill -9 live 程序於持倉狀態 → daemon 拉起 → 驗證 state_restored 權益/持倉/回撤連續、無重複建倉。
- [ ] **Step 4: 三段證據齊 → ledger 記 M3 complete。**

---

## Self-Review 紀錄

- 總審查 4 Critical 對應：Critical 1+2 → Task 1（union 語義一次解決閘門與 flatten 範圍）；Critical 3 → Task 2；Critical 4 → Task 3。Important 5/6/7 → Task 4 項 2/1/6。deferred 的 HALT/KILL 活路徑觀察 → Task 6。
- OMS/testnet/nightly retrain 明確不在本計畫（M4；nightly retrain 待第一條 ML 策略同進）。
- 型別一致性：`stale_symbols: set[str]` 貫穿 Task 2 各呼叫端；`maybe_roll(day)` 在 Task 4 定義、main/backtest 消費。
- 風險：Task 1 改 adjudicate 語義會動到 M2 的多個既有測試（BASE dict、閘門行為）——實作者需同步更新既有測試而非只加新測試；review 時檢查沒有「為過而過」的測試弱化。
