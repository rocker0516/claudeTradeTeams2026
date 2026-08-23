# M4: OMS＋Testnet 實單 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 補齊 M3 總審查的三個入場條件（守護 tick、dd_halve 語義、交易所為 ground truth），然後建 OMS：把裁決後的目標倉位變成 **Bybit testnet** 的真實訂單——狀態機、maker 優先執行、對帳、崩潰認領。M4 結束時系統以 `mode: testnet` 在測試網實際下單運轉，紙上模式仍可一鍵切回。**不碰主網真錢（M5）。**

**Architecture:** 新抽象 `ExecutionAdapter`：決策鏈（process_bar→adjudicate）輸出裁決目標後交給 adapter——`PaperAdapter` 包現有 PaperAccount（行為不變）；`OmsAdapter` 走 Bybit。風控輸入（equity/positions/drawdown）在 testnet 模式改由**對帳後的交易所狀態**提供。OMS 內部：純函式決策核（convergence diff→訂單意圖）＋薄 IO 殼（REST/私有 WS），延續全專案的純邏輯/IO 分離紀律。

**Tech Stack:** 同前（websockets/aiohttp；HMAC 簽名用 stdlib hashlib/hmac，不加依賴）。repo `C:\Users\User\Desktop\python\autotrader`（main @ 91ba318，110 tests）。

## Global Constraints

- **只接 Bybit testnet**：REST `https://api-testnet.bybit.com`、私有 WS `wss://stream-testnet.bybit.com/v5/private`、公開行情**仍用主網**（testnet 行情稀薄失真；決策看主網價、下單進測試網——兩者價差由 testnet 成交回報吸收，這是業界慣例的 testnet 侷限，記入文件）
- API 金鑰放 `config/secrets.yaml`（gitignored）：`bybit_testnet_api_key` / `bybit_testnet_api_secret`；**程式碼/journal/報告絕不落金鑰**
- `orderLinkId` 格式：`at-{strategy}-{ms}-{seq}`（≤36 字元、可辨識本系統）
- 交易所持倉為 ground truth：本地狀態是快取，對帳以交易所為準；快照仍只做程序連續性
- 決策鏈介面不變：process_bar 簽名與 journal 格式向後相容；paper 模式行為與 M3 完全一致（既有 110 測試不得破壞）
- 每筆下單/撤單/成交/對帳寫 `order` journal 流
- 測試不得跨測試檔 import；commit 英文＋trailer `Co-Authored-By: Claude Fable 5 <noreply@anthropic.com>`
- 網路 IO 層不做單元測試（沿例）；純函式（簽名、圓整、收斂、狀態機、對帳差異）必須有測試

---

### Task 1: dd_halve 語義定案——每次跨越只砍一次

**Files:**
- Modify: `autotrader/risk.py`；Test: `tests/test_risk.py`（追加）

**Interfaces:**
- 定案（M3 final review I4 的裁決）：dd_halve 從「條件成立即砍半」改為**邊沿觸發**——RiskManager 增加內部旗標 `self._dd_halve_applied: bool`；`drawdown >= dd_halve` 且旗標未立 → 砍半＋立旗標；旗標已立 → 不再砍（沉默倉位不再逐 bar 複利衰減）；`drawdown < dd_halve × 0.8`（遲滯回落）→ 清旗標。旗標**入快照**（RiskManager 增加 `to_dict/from_dict`，snapshot.py dump/restore 帶上；快照 version 升為 2，version 1 檔按既有 corrupt 路徑隔離重來——一次性成本，可接受）。
- dd_stop_directional / dd_halt 維持水平觸發（flatten 是冪等的，重複執行無害）。

- [ ] **Step 1: 寫失敗測試**

```python
def test_dd_halve_applies_once_not_compounding():
    r = rm()
    ctx = {**BASE, "drawdown": 0.16, "positions": {"BTCUSDT": 400.0}}
    out1, _ = r.adjudicate({}, **ctx)
    assert out1 == {"BTCUSDT": 200.0}                 # 第一次:砍半
    ctx2 = {**BASE, "drawdown": 0.17, "positions": {"BTCUSDT": 200.0}}
    out2, log2 = r.adjudicate({}, **ctx2)
    assert out2 == {"BTCUSDT": 200.0} and log2 == []  # 第二次:不再砍

def test_dd_halve_rearms_after_recovery():
    r = rm()
    r.adjudicate({}, **{**BASE, "drawdown": 0.16, "positions": {"BTCUSDT": 400.0}})
    r.adjudicate({}, **{**BASE, "drawdown": 0.11, "positions": {"BTCUSDT": 200.0}})  # <0.12 回落清旗
    out, _ = r.adjudicate({}, **{**BASE, "drawdown": 0.16, "positions": {"BTCUSDT": 200.0}})
    assert out == {"BTCUSDT": 100.0}                  # 重新武裝後再砍

def test_dd_halve_flag_roundtrips_snapshot():
    from autotrader.snapshot import dump_state, restore_state
    # dump_state/restore_state 簽名擴充為含 risk(見實作),旗標須存活重啟
```

（第三個測試依實作後的實際簽名補完——dump_state(acct, engine, risk)。）

- [ ] **Step 2: 確認失敗 → 實作**（risk.py 旗標＋遲滯；snapshot.py 簽名擴充 `dump_state(acct, engine, risk)`／`restore_state(data, acct, engine, risk)`、VERSION=2；main.py/backtest.py 呼叫端同步。既有 dd_halve 測試按新語義忠實更新。）
- [ ] **Step 3: 全測試通過 → Commit** `fix: dd_halve edge-triggered with hysteresis, flag persisted`

---

### Task 2: 守護 tick——不等 bar confirm 的裁決

**Files:**
- Create: `autotrader/guardian.py`；Modify: `autotrader/main.py`；Test: `tests/test_guardian.py`

**Interfaces:**
- `guardian.guardian_check(positions, equity, drawdown, day_pnl, stale_symbols, kill, halted, risk) -> dict[str, float] | None`：純函式——無持倉回 None；有持倉則以 `targets={}` 呼叫 `risk.adjudicate`（守護者語義下＝全體「維持現倉」進裁決）；裁決結果與現倉**有差異**才回傳裁決目標，否則 None。
- `main.py` 新增 `_guardian_loop()`（gather 成員，每 60 秒）：讀 KILL/HALT 檔與 per-symbol staleness（**staleness 這裡逾時＝`staleness_decision_sec` 同值**）→ `guardian_check` → 有動作時：經 adapter 執行（Task 7 前先直接對 PaperAccount rebalance，用各幣最後已知決策層收盤價；無價幣走既有 rebalance_skipped 路徑）→ 寫 `risk` journal `{"event":"guardian_action",...}` ＋ Discord 告警（dedup_key="guardian_action"）。無動作時完全沉默（不寫 journal——守護 tick 的常態是無事）。
- 效果：全 feed 死亡時，KILL/HALT/回撤仍能在 ≤60 秒內砍倉（paper 用最後價；testnet 模式下 Task 7 讓它走市價單）。

- [ ] **Step 1: 寫失敗測試**

```python
from autotrader.guardian import guardian_check

def test_guardian_none_when_no_positions():
    assert guardian_check({}, 1000.0, 0.0, 0.0, set(), False, False, rm()) is None

def test_guardian_none_when_nothing_to_do():
    out = guardian_check({"BTCUSDT": 300.0}, 1000.0, 0.0, 0.0, set(), False, False, rm())
    assert out is None                                 # 無規則觸發 → 維持現倉 → 無差異

def test_guardian_flattens_on_kill_without_bar():
    out = guardian_check({"BTCUSDT": 300.0}, 1000.0, 0.0, 0.0, set(), True, False, rm())
    assert out == {"BTCUSDT": 0.0}

def test_guardian_dd_halt_without_bar():
    out = guardian_check({"BTCUSDT": 300.0}, 1000.0, 0.41, 0.0, set(), False, False, rm())
    assert out == {"BTCUSDT": 0.0}
```

- [ ] **Step 2: 確認失敗 → 實作 → Step 3: 全測試通過 → Commit** `feat: time-driven guardian tick — flatten without waiting for a bar`
- [ ] **Step 4: 實機煙霧（人工）**：live 程序重啟載入後，建 KILL 檔、**不等 15m bar**，60 秒內 journal 出現 guardian_action 且倉位歸零 → 刪 KILL。證據貼報告。

---

### Task 3: Bybit v5 簽名與私有 REST 客戶端

**Files:**
- Create: `autotrader/bybit_private.py`；Modify: `autotrader/config.py`（金鑰欄位、testnet URL 常數）；Test: `tests/test_bybit_sign.py`

**Interfaces:**
- 純函式 `sign_request(api_key, api_secret, timestamp_ms: int, recv_window: int, payload: str) -> str`：HMAC-SHA256(secret, f"{timestamp_ms}{api_key}{recv_window}{payload}") 的 hex——Bybit v5 規格；GET 的 payload=querystring、POST=json body 字串。
- `BybitPrivate(cfg, journal)`（IO 殼，不單元測試）：`await place_order(symbol, side, qty, order_type, price=None, post_only=False, reduce_only=False, order_link_id=None)`、`cancel_order(symbol, order_link_id)`、`amend_order(...)`、`get_positions()`、`get_wallet()`、`get_open_orders()`、`get_instruments_info(symbol)`（lot filter 快取）、`set_trading_stop(symbol, tp, sl)`。全部打 testnet base URL；retCode!=0 raise `BybitError(retCode, retMsg)`（含 retMsg 不含金鑰）；每次呼叫寫 order journal `{"event":"rest_call","op":...,"ok":...}` 摘要。
- config：`mode: str = "paper"`（"paper"|"testnet"）、金鑰欄位（secrets 覆蓋、預設空字串）。

- [ ] **Step 1: 寫失敗測試（簽名純函式，用自算已知向量釘死）**

```python
from autotrader.bybit_private import sign_request
import hmac, hashlib

def test_sign_known_vector():
    ts, key, secret, win, payload = 1700000000000, "APIKEY", "SECRET", 5000, '{"a":1}'
    expected = hmac.new(b"SECRET", f"{ts}APIKEY{win}{payload}".encode(),
                        hashlib.sha256).hexdigest()
    assert sign_request(key, secret, ts, win, payload) == expected

def test_sign_get_querystring_form():
    s1 = sign_request("k", "s", 1, 5000, "category=linear&symbol=BTCUSDT")
    s2 = sign_request("k", "s", 1, 5000, "category=linear&symbol=ETHUSDT")
    assert s1 != s2 and len(s1) == 64
```

- [ ] **Step 2: 確認失敗 → 實作 → Step 3: 測試通過 → Commit** `feat: bybit v5 private rest client (testnet)`
- [ ] **Step 4: 使用者動作（人工，可先行）**：到 testnet.bybit.com 註冊、領測試金、建 API key（讀寫權限、僅合約），填入 secrets.yaml。實作者以 `get_wallet()` 煙霧驗證連通並貼結果（餘額數字可公開，金鑰不可）。

---

### Task 4: 私有 WS（訂單/持倉/錢包推送）

**Files:**
- Modify: `autotrader/bybit_private.py`（parser 純函式）＋ Create WS 迴圈於同檔；Test: `tests/test_private_ws_parse.py`

**Interfaces:**
- 純函式 `parse_private(raw: dict) -> list[PrivateEvent]`；dataclass：`OrderUpdate(order_link_id, symbol, status, side, qty, cum_exec_qty, price, avg_price, ts_ms)`（status 正規化小寫：new/partiallyfilled/filled/cancelled/rejected）、`PositionUpdate(symbol, size_notional_signed, avg_price, ts_ms)`（Bybit size+side → 帶號名目由呼叫端配合 mark price 計算——**先存帶號數量與均價，名目換算留給 OMS**，欄位名 `qty_signed`）、`WalletUpdate(equity, ts_ms)`。auth/sub 確認訊息回空 list。
- `PrivateWs(cfg, journal, on_event)`：連 testnet 私有 WS→auth（簽名 expires 形式）→訂閱 order/position/wallet→重連退避（借 M1 模式）→事件經 parser 餵 on_event＋raw 落 `feed_raw.private` journal。

- [ ] **Step 1: 寫失敗測試（用 Bybit v5 文件訊息格式，order/position/wallet 各一）→ Step 2: 實作 → Step 3: 測試通過 → Commit** `feat: bybit private ws with normalized events`

---

### Task 5: OMS 決策核（純函式：收斂→訂單意圖）

**Files:**
- Create: `autotrader/oms_core.py`；Test: `tests/test_oms_core.py`

**Interfaces（全部純函式/dataclass，OMS 的大腦，重測試區）：**
- `LotFilter(qty_step, min_qty, tick_size)`；`round_qty(qty, f) -> float`（向下取步進；<min_qty 回 0.0）；`round_price(price, f, side)`（買向下賣向上取 tick——掛單不越線）
- `OrderIntent(action, symbol, side, qty, price, order_type, post_only, reduce_only, order_link_id)`；action ∈ place/cancel/replace/none
- `converge(symbol, target_notional, position_qty_signed, avg_price, mark_price, open_order, f: LotFilter, chase_deadline_passed: bool, seq: int, strategy: str, now_ms: int) -> OrderIntent`：
  - `target_qty = target_notional / mark_price`（帶號）；`diff_qty = round_qty(target_qty - position_qty_signed)`；|diff| 圓整後為 0 → 有掛單則 cancel、無則 none
  - 無掛單且 diff≠0 → place post-only 限價 at-touch（買掛 bid、賣掛 ask——**bbo 由呼叫端傳入 mark_price 同源**；本函式收 `bid/ask` 參數）
  - 有掛單且方向/數量與 diff 不符 → cancel（下一輪重掛）
  - 有掛單且 `chase_deadline_passed` → cancel＋place taker 市價（reduce_only 依 diff 與現倉方向判定）
  - order_link_id 用約定格式生成
- `reconcile_diff(local_positions: dict, exch_positions: dict, tol_qty: float) -> list[dict]`：回傳差異清單（symbol、local、exchange、abs diff）——對帳的純比較核。

- [ ] **Step 1: 寫失敗測試（圓整邊界、at-touch 掛價、chase 轉市價、reduce_only 判定、對帳差異各至少一例——至少 10 個測試）→ Step 2: 實作 → Step 3: 測試通過 → Commit** `feat: oms decision core — convergence to order intents`

---

### Task 6: OMS 運行時（狀態機＋執行迴圈）

**Files:**
- Create: `autotrader/oms.py`；Test: `tests/test_oms_runtime.py`（狀態機部分）

**Interfaces:**
- `Oms(cfg, private: BybitPrivate, journal, alerter)`：
  - `oms.set_target(symbol, notional)`＋內部 `_orders: dict[order_link_id, OrderState]`（本地狀態機：pending/open/partial/filled/cancelled，由私有 WS OrderUpdate 驅動、REST 60s 輪詢兜底）
  - 執行迴圈 `_converge_loop()`（每 5 秒）：對每個有目標的 symbol 取 BBO（主網 Feed）＋掛單狀態→`oms_core.converge`→執行 intent（place/cancel/市價）；30 秒 chase deadline 由掛單時間戳判
  - `oms.positions_signed_qty` / `oms.equity`：由 PositionUpdate/WalletUpdate 快取，`refresh()` 用 REST 強制同步
  - TP/SL：engine.tp_sl 有值時 `set_trading_stop`（交易所端，程序死了保護仍在）
  - 崩潰認領：`await oms.adopt()`——開機拉 open orders＋positions；orderLinkId 前綴 `at-` 認領入狀態機；**非本系統前綴的掛單撤掉＋告警**
- 狀態機轉移純函式 `apply_order_update(state, update) -> state` 抽出可測。

- [ ] **Step 1: 寫失敗測試（狀態機轉移：new→partial→filled、cancel 競態=filled 後到的 cancel 忽略、未知 order_link_id 忽略＋計數）→ Step 2: 實作 → Step 3: 測試通過 → Commit** `feat: oms runtime — state machine, converge loop, adopt`

---

### Task 7: ExecutionAdapter＋模式接線

**Files:**
- Create: `autotrader/adapter.py`；Modify: `autotrader/main.py`；Test: `tests/test_adapter.py`

**Interfaces:**
- `ExecutionAdapter`（協定）：`apply(adjudicated: dict[str, float], prices: dict[str, float]) -> list[dict]`（回 journal 記錄）、`account_view() -> (positions_notional: dict, equity: float, drawdown: float, day_pnl: float)`、`await refresh()`。
- `PaperAdapter(acct)`：包 PaperAccount，行為＝M3 現狀（rebalance/mark 邏輯搬進來，process_bar 改吃 adapter——**這是重構，110 個既有測試是安全網**）。
- `OmsAdapter(oms, risk_meta)`：apply→oms.set_target；account_view→交易所快取換算（drawdown/day_pnl 由 adapter 內自己的 peak/day-base 追蹤器計算，邏輯與 PaperAccount 同款抽出共用 `EquityTracker` 小類）；快照對 OmsAdapter 存 EquityTracker（peak/day_base/last_day），倉位不入快照（交易所是 ground truth）。
- `main.py`：`build_chain(cfg)` 依 `cfg.mode` 組 adapter；guardian loop 與 process_bar 都經 adapter。paper 模式全行為不變（既有測試＋新 adapter 測試雙保險）。

- [ ] **Step 1: 寫失敗測試（PaperAdapter 等價性：同一序列餵 adapter vs 直接餵 PaperAccount 結果全等；EquityTracker 的 peak/day 邏輯）→ Step 2: 實作 → Step 3: 全測試通過（110+ 不破）→ Commit** `feat: execution adapter — paper and oms behind one interface`

---

### Task 8: 對帳迴圈＋testnet 接線總成

**Files:**
- Modify: `autotrader/oms.py`, `autotrader/main.py`；Test: `tests/test_oms_runtime.py`（追加）

**Interfaces:**
- `_reconcile_loop()`（每 300 秒，testnet 模式）：REST 拉 positions/wallet → `oms_core.reconcile_diff`（tol=1 個 qty_step）→ 有差異：以交易所為準覆蓋本地＋`order` journal `{"event":"reconcile_mismatch",...}`＋Discord 告警；**連續 3 次不一致 → 凍結交易（風控 halted 旗標同款效果）＋強告警**。一致時每小時寫一筆 `reconcile_ok`（產出心跳原則）。
- `main.py` testnet 模式 gather 成員：feed.run＋staleness＋guardian＋daily report＋PrivateWs＋oms._converge_loop＋oms._reconcile_loop；開機順序：`oms.adopt()` → 對帳通過 → 才開放決策（boot journal 記錄 adopt 結果）。
- 日報擴充：testnet 模式加第⑤段——掛單/成交統計、maker 成交率（filled post-only / all filled）、對帳狀態。

- [ ] **Step 1: 寫失敗測試（reconcile_diff 已在 Task 5；此處測「連續不一致計數→凍結」的純邏輯）→ Step 2: 實作 → Step 3: 測試通過 → Commit** `feat: reconcile loop and testnet wiring`

---

### Task 9: Testnet 驗收演練（一週煙霧的開場）

**Files:** 無新程式碼；證據入報告與 ledger

- [ ] **Step 1: 切換 `mode: testnet`＋重啟**：驗證 adopt（首次無單）、EmaCross 訊號在 testnet 實際掛單、post-only 掛單出現在測試網、30 秒未成交追價/轉市價路徑至少觀察到一次、成交後持倉與 position 推送一致。
- [ ] **Step 2: 崩潰演練**：持倉＋掛單中 force-kill → 重啟 → adopt 認領掛單、對帳通過、無重複下單。
- [ ] **Step 3: KILL 演練**：建 KILL → guardian tick 60 秒內市價平掉 testnet 真實倉位。
- [ ] **Step 4: 對帳擾動演練**：手動在 testnet 網頁下一張本系統外的單 → 下輪對帳偵測 mismatch＋告警＋孤兒單處置。
- [ ] **Step 5: 四段證據齊 → ledger 記 M4 complete；系統留在 testnet 模式跑一週（驗收期，日報觀察）。**

---

## Self-Review 紀錄

- M3 入場條件對應：I2 → Task 2（守護 tick；testnet 模式下經 adapter 走市價）；I4 → Task 1（邊沿觸發+遲滯+旗標入快照定案）；ground-truth 原則 → Task 7/8（OmsAdapter 倉位不入快照、對帳以交易所為準、連續不一致凍結）。
- 主網行情+testnet 下單的價差侷限已載明 Global Constraints；maker 成交率統計（日報⑤）就是為了量化這個失真。
- 快照 VERSION 2 破壞相容：一次性、按 corrupt 路徑安全重來，Task 1 載明。
- 型別一致性：`qty_signed`（帶號數量）與 `notional`（帶號名目）在 Task 4/5/6/7 區分明確——OMS 內部以 qty 為準、對決策鏈介面以 notional 為準，換算集中在 OmsAdapter。
- 風險：Task 7 的 PaperAdapter 重構動 process_bar 內臟——等價性測試＋110 既有測試是安全網；review 時盯「為過而過」。
