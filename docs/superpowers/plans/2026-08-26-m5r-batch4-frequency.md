# M5-R Batch 4（頻率提升批次）Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 以既存 S8（OI 突增）edge 的兩個正交維度提高交易頻率——S11（8h 短 horizon → composite c6）與 S8U（宇宙擴展至 turnover 前 15 → composite c7），各自獨立走 M5-R 門檻 1-3。

**Architecture:** 全部研究工作在 `autotrader` repo（研究碼 `autotrader/research/`、CLI `scripts/run_research.py`）；資料只讀舊 repo `claudeTradeTeams/data/`（klines 15m×31 幣、`data/binance/metrics/` 32 幣 OI 已齊至 2026-08-23）；研究帳本在 `claudeTradeTeams/docs/superpowers/research/m5r-batch4/progress.md`。零新依賴。

**Tech Stack:** Python 3.10、pyarrow、pytest；現有 event_study / exits / composite / run_backtest 鏈全部複用。

**Spec:** `claudeTradeTeams/docs/superpowers/specs/2026-08-26-m5r-batch4-frequency-design.md`

## Global Constraints

- 凍結成本：maker_mix 單邊 3.35bp（`CostModel()` 預設）；majors 階段 A 地板 6.7bp；**alt（非 BTC/ETH/SOL）地板 10bp（單邊 5bp）**。
- dev = 2024-01-01..2025-12-31；holdout = 2026-01-01..2026-08-25（stage c `HOLDOUT_END = 2026-08-31` 已含護欄）。**holdout 每個 composite 一次性，需使用者事前授權**（c6、c7 各一次）。
- **S11 修訂（相對 spec，執行前已與使用者確認方向）**：batch-3 stage A 全網格讀數已存在（`data/research/a_s8_20260825_115709.json`）——1h/4h/24h/48h 全 FAIL，**8h 是唯一過地板的短 horizon（+8.25bp，兩年皆正）**。S11 不重跑 stage A、不加 16h 格（事後插格 = 掃描，違反零掃描原則）。S11 ≡ S8@8h(32 bars) × E1–E5 → c6。
- **`autotrader/research/composite.py` 任何改動後，必須重跑 c3 dev 凍結數字回歸**（base return_pct 與最近一次 M6 重驗證輸出逐位一致；M6 教訓）。`account.py`/`risk.py`/`engine.py` 本批**禁止改動**。
- 事件冷卻 16 根、warmup lead-in 30 天、B2-1 申報欄——全部沿用，零調整。
- 所有 stage 輸出 JSON 落 `autotrader/data/research/`（既有慣例：`a_*`/`b_*`/`c_*` 前綴）；每個 run 完成即記帳本。
- TONUSDT 2026-06-15 下市：若入選宇宙，照 spec 納入存續期、末根強制平倉（Task 8），不得事前/事後剔除。
- commit 訊息沿用現有慣例（`research:` / `feat:` / `test:` 前綴皆可，向 repo 近期 log 對齊）。

## File Structure

| 檔案 | 動作 | 職責 |
|---|---|---|
| `autotrader/research/universe.py` | Create | S8U 宇宙凍結：turnover 排名（純資料，無報酬） |
| `autotrader/research/event_study.py` | Modify | 加 `stage_a_verdict_per_symbol()`（純新增） |
| `autotrader/research/composite.py` | Modify | `CompositeC3` 加 `last_bar_ms_by_symbol` 強制平倉（純新增參數，預設 None＝行為不變） |
| `scripts/run_research.py` | Modify | `--symbols` 覆寫（stage a）、c6/c7 slots、c7 混合成本、`--uniform-cost-bp` |
| `tests/research/test_universe.py` | Create | 宇宙排名單元測試 |
| `tests/research/test_event_study.py` | Modify | per-symbol verdict 測試 |
| `tests/research/test_composite.py` | Modify | 下市強平、c6/c7 slot 測試 |
| `claudeTradeTeams/docs/superpowers/research/m5r-batch4/progress.md` | Create | 批次帳本 |

---

### Task 1: 批次帳本初始化＋S11 修訂入帳

**Files:**
- Create: `claudeTradeTeams/docs/superpowers/research/m5r-batch4/progress.md`

**Interfaces:**
- Produces: 帳本檔，後續每個 task 追加條目（append-only，格式對齊 batch-3 `progress.md`）。

- [ ] **Step 1: 建立帳本**

寫入 `claudeTradeTeams/docs/superpowers/research/m5r-batch4/progress.md`：

```markdown
# M5-R BATCH-4 RESEARCH LEDGER (frequency batch: S11 + S8U)
Spec: docs/superpowers/specs/2026-08-26-m5r-batch4-frequency-design.md (commit 816bdb8)

== PRE-REGISTRATION AMENDMENTS ==
S11 grid amendment (recorded BEFORE any new run): batch-3 stage A already
produced the full frozen-grid readings for S8
(autotrader data/research/a_s8_20260825_115709.json):
  1h −0.27bp FAIL / 4h +0.56bp FAIL (2025 neg) / 8h +8.25bp PASS (both years pos)
  / 24h +2.03bp FAIL (2024 neg) / 48h +0.03bp FAIL / 72h +18.03bp PASS.
Ruling: S11 = S8@8h(32 bars) only. The spec's 16h cell is DROPPED — inserting
a new grid cell between a known-pass (8h) and known-fail (24h) after seeing
those readings is post-hoc scanning; prohibited. Stage A is NOT re-run.

== TASK LOG ==
(entries appended per task below)
```

- [ ] **Step 2: Commit（claudeTradeTeams repo）**

```bash
git -C /c/Users/User/Desktop/python/claudeTradeTeams add docs/superpowers/research/m5r-batch4/progress.md
git -C /c/Users/User/Desktop/python/claudeTradeTeams commit -m "Batch-4 ledger init: S11 grid amendment (8h only, 16h dropped as post-hoc scan)"
```

---

### Task 2: S8U 宇宙凍結（turnover 排名）

**Files:**
- Create: `autotrader/autotrader/research/universe.py`
- Test: `autotrader/tests/research/test_universe.py`

**Interfaces:**
- Consumes: `legacy_data.load_klines(symbol, "15", start, end) -> list[Kline]`、`legacy_data.discover_universe_symbols() -> list[str]`；`Kline` 欄位（`bybit_ws.Kline`，含 `turnover`——實作前先確認欄位名，若為其他名稱以實際為準並同步測試）。
- Produces: `rank_universe(root=None) -> list[tuple[str, float]]`（降冪）、`frozen_universe(root=None) -> list[str]`（前 15）。Task 4/9 依賴 `frozen_universe`。

- [ ] **Step 1: 寫失敗測試**

```python
# tests/research/test_universe.py
from autotrader.research import universe


def _mk_kline(ts, turnover):
    from autotrader.bybit_ws import Kline
    return Kline(symbol="X", start_ms=ts, open=1.0, high=1.0, low=1.0,
                 close=1.0, volume=1.0, turnover=turnover, confirmed=True)
    # 註：Kline 建構子欄位以 bybit_ws.Kline 實際定義為準，測試對齊之。


def test_rank_universe_orders_by_turnover(monkeypatch):
    data = {
        "AAAUSDT": [_mk_kline(i * 900_000, 100.0) for i in range(10)],
        "BBBUSDT": [_mk_kline(i * 900_000, 300.0) for i in range(10)],
        "CCCUSDT": [_mk_kline(i * 900_000, 200.0) for i in range(10)],
    }
    monkeypatch.setattr(universe, "discover_universe_symbols", lambda root=None: list(data))
    monkeypatch.setattr(universe, "load_klines",
                        lambda sym, interval, s, e, root=None: data[sym])
    ranked = universe.rank_universe()
    assert [s for s, _ in ranked] == ["BBBUSDT", "CCCUSDT", "AAAUSDT"]


def test_frozen_universe_caps_at_size(monkeypatch):
    data = {f"S{i:02d}USDT": [_mk_kline(0, float(100 - i))] for i in range(20)}
    monkeypatch.setattr(universe, "discover_universe_symbols", lambda root=None: list(data))
    monkeypatch.setattr(universe, "load_klines",
                        lambda sym, interval, s, e, root=None: data[sym])
    out = universe.frozen_universe()
    assert len(out) == universe.UNIVERSE_SIZE == 15
    assert out[0] == "S00USDT"


def test_symbol_with_no_klines_ranks_last(monkeypatch):
    data = {"AAAUSDT": [_mk_kline(0, 100.0)], "EMPTYUSDT": []}
    monkeypatch.setattr(universe, "discover_universe_symbols", lambda root=None: list(data))
    monkeypatch.setattr(universe, "load_klines",
                        lambda sym, interval, s, e, root=None: data[sym])
    ranked = universe.rank_universe()
    assert ranked[-1] == ("EMPTYUSDT", 0.0)
```

- [ ] **Step 2: 跑測試確認失敗**

```bash
cd /c/Users/User/Desktop/python/autotrader && ./.venv/Scripts/python.exe -m pytest tests/research/test_universe.py -v
```
Expected: FAIL（`No module named autotrader.research.universe`）

- [ ] **Step 3: 實作**

```python
# autotrader/research/universe.py
"""S8U universe freeze (batch 4): rank symbols by dev-window mean per-bar
quote turnover. Turnover is NOT a return series -- computing it before
stage A does not constitute peeking (spec sec 4). The ranking is
deterministic and parameter-free (rank-based, no threshold)."""

from autotrader.research.legacy_data import discover_universe_symbols, load_klines

DEV_START_MS = 1_704_067_200_000  # 2024-01-01T00:00:00Z
DEV_END_MS = 1_767_225_599_999    # 2025-12-31T23:59:59.999Z
UNIVERSE_SIZE = 15


def mean_bar_turnover(symbol: str, root=None) -> float:
    kl = load_klines(symbol, "15", DEV_START_MS, DEV_END_MS, root=root)
    if not kl:
        return 0.0
    return sum(k.turnover for k in kl) / len(kl)


def rank_universe(root=None) -> list[tuple[str, float]]:
    syms = discover_universe_symbols(root=root)
    return sorted(((s, mean_bar_turnover(s, root=root)) for s in syms),
                  key=lambda t: (-t[1], t[0]))


def frozen_universe(root=None) -> list[str]:
    return [s for s, _ in rank_universe(root=root)[:UNIVERSE_SIZE]]
```

- [ ] **Step 4: 跑測試確認通過**（同 Step 2 指令）Expected: PASS
- [ ] **Step 5: 跑全 fast 測試**

```bash
cd /c/Users/User/Desktop/python/autotrader && ./.venv/Scripts/python.exe -m pytest tests -x -q
```
Expected: 全過（基準 856+）

- [ ] **Step 6: 對真實資料執行排名並凍結**

```bash
cd /c/Users/User/Desktop/python/autotrader && ./.venv/Scripts/python.exe -c "from autotrader.research.universe import rank_universe; [print(f'{i+1:2d} {s:12s} {t:.3e}') for i, (s, t) in enumerate(rank_universe())]"
```

- [ ] **Step 7: 凍結名單入帳本**——把完整 31 幣排名與前 15 名單（標注 majors / alts / 是否含 TONUSDT）追加到 batch-4 `progress.md`（條目標題 `== UNIVERSE FREEZE (task 2) ==`），並記：alt 地板 10bp、majors 6.7bp。commit 兩個 repo：

```bash
git -C /c/Users/User/Desktop/python/autotrader add autotrader/research/universe.py tests/research/test_universe.py
git -C /c/Users/User/Desktop/python/autotrader commit -m "research: batch-4 S8U universe freeze (dev-window turnover ranking, top-15)"
git -C /c/Users/User/Desktop/python/claudeTradeTeams add docs/superpowers/research/m5r-batch4/progress.md
git -C /c/Users/User/Desktop/python/claudeTradeTeams commit -m "Batch-4: freeze S8U universe (turnover top-15)"
```

---

### Task 3: stage A per-symbol 支援（`--symbols` 覆寫＋per-symbol verdict）

**Files:**
- Modify: `autotrader/autotrader/research/event_study.py`（檔尾新增函式）
- Modify: `autotrader/scripts/run_research.py`（argparse＋stage a 的 SYMBOLS 解析）
- Test: `autotrader/tests/research/test_event_study.py`（新增測試）

**Interfaces:**
- Consumes: `forward_returns` 輸出表 `{symbol: {label: {"n", "mean_bp", "annual": dict[int, float], ...}}}`；`STAGE_A_MIN_EVENTS_PER_SYMBOL = 100`、`STAGE_A_YEARS = (2024, 2025)`。
- Produces: `stage_a_verdict_per_symbol(per_symbol_tables, floor_bp_by_symbol, horizon_label) -> dict[str, dict]`；CLI `--symbols AAAUSDT,BBBUSDT`（僅 stage a 生效；未給時維持既有 SYMBOLS，輸出不變）。Task 4 依賴兩者。

- [ ] **Step 1: 寫失敗測試**

```python
# 追加到 tests/research/test_event_study.py
from autotrader.research.event_study import stage_a_verdict_per_symbol


def _tbl(mean_bp, annual, n=200):
    return {"8h": {"n": n, "mean_bp": mean_bp, "median_bp": 0.0, "win_rate": 0.5,
                    "t_stat": None, "annual": annual,
                    "annual_n": {y: n // 2 for y in annual}, "n_zero_return": 0}}


def test_per_symbol_verdict_applies_per_symbol_floor():
    tables = {
        "BTCUSDT": _tbl(8.0, {2024: 5.0, 2025: 11.0}),   # >= 6.7 major floor
        "DOGEUSDT": _tbl(8.0, {2024: 5.0, 2025: 11.0}),  # < 10.0 alt floor
    }
    floors = {"BTCUSDT": 6.7, "DOGEUSDT": 10.0}
    v = stage_a_verdict_per_symbol(tables, floors, "8h")
    assert v["BTCUSDT"]["passed"] is True
    assert v["DOGEUSDT"]["passed"] is False and v["DOGEUSDT"]["cond_a"] is False


def test_per_symbol_verdict_requires_both_years_positive_and_n():
    tables = {
        "AUSDT": _tbl(12.0, {2024: -1.0, 2025: 25.0}),        # 2024 neg -> cond_b False
        "BUSDT": _tbl(12.0, {2024: 6.0, 2025: 18.0}, n=50),   # n < 100 -> cond_c False
    }
    floors = {"AUSDT": 10.0, "BUSDT": 10.0}
    v = stage_a_verdict_per_symbol(tables, floors, "8h")
    assert v["AUSDT"]["passed"] is False and v["AUSDT"]["cond_b"] is False
    assert v["BUSDT"]["passed"] is False and v["BUSDT"]["cond_c"] is False


def test_per_symbol_verdict_missing_horizon_fails_closed():
    v = stage_a_verdict_per_symbol({"XUSDT": {}}, {"XUSDT": 10.0}, "8h")
    assert v["XUSDT"]["passed"] is False and v["XUSDT"]["reason"] == "no_events_at_horizon"
```

- [ ] **Step 2: 跑測試確認失敗**

```bash
cd /c/Users/User/Desktop/python/autotrader && ./.venv/Scripts/python.exe -m pytest tests/research/test_event_study.py -k per_symbol -v
```
Expected: FAIL（ImportError）

- [ ] **Step 3: 實作 `stage_a_verdict_per_symbol`**（event_study.py 檔尾新增；純新增，不碰既有函式）

```python
def stage_a_verdict_per_symbol(
    per_symbol_tables: dict[str, dict[str, dict]],
    floor_bp_by_symbol: dict[str, float],
    horizon_label: str,
) -> dict[str, dict]:
    """Batch-4 S8U per-symbol gate: a symbol enters the c7 universe iff at
    ``horizon_label`` (a) its OWN mean forward return >= its OWN cost
    floor (majors 6.7bp, alts 10bp -- caller supplies the map), (b) every
    STAGE_A_YEARS annual mean is strictly positive, (c) n >=
    STAGE_A_MIN_EVENTS_PER_SYMBOL. Fails closed on missing data."""
    out: dict[str, dict] = {}
    for sym, tables in per_symbol_tables.items():
        floor = floor_bp_by_symbol[sym]
        t = tables.get(horizon_label)
        if t is None or t.get("n", 0) == 0:
            out[sym] = {"passed": False, "reason": "no_events_at_horizon",
                        "cond_a": False, "cond_b": False, "cond_c": False,
                        "floor_bp": floor}
            continue
        annual = t["annual"]
        cond_a = t["mean_bp"] >= floor
        cond_b = all(annual.get(y, 0.0) > 0.0 for y in STAGE_A_YEARS)
        cond_c = t["n"] >= STAGE_A_MIN_EVENTS_PER_SYMBOL
        out[sym] = {"passed": cond_a and cond_b and cond_c,
                    "cond_a": cond_a, "cond_b": cond_b, "cond_c": cond_c,
                    "mean_bp": t["mean_bp"], "n": t["n"],
                    "annual": annual, "floor_bp": floor}
    return out
```

- [ ] **Step 4: 跑測試確認通過**（同 Step 2）
- [ ] **Step 5: run_research.py 加 `--symbols`**——argparse 段（~line 1233 附近）加：

```python
p.add_argument("--symbols", default=None,
               help="Comma-separated symbol override (stage a only; batch-4 S8U). "
                    "Default: frozen BTCUSDT,ETHUSDT,SOLUSDT.")
```

stage a 執行路徑（`run_stage_a` 內取用 `SYMBOLS` 之處）改為模組頂層不動、函式內解析：

```python
symbols = tuple(args.symbols.split(",")) if args.symbols else SYMBOLS
```

並把該函式其餘 `SYMBOLS` 引用改為 `symbols`（僅限 stage a 函式作用域；stage b/c 不接受此參數——若使用者傳入則明確 `sys.exit` 拒絕：`--symbols is stage-a only`）。輸出 JSON 的檔名加後綴以免覆蓋三幣正典結果：當 `--symbols` 給定時，檔名前綴由 `a_{signal}_` 改為 `a_{signal}_{first_symbol}_`。verdict 段在 `--symbols` 模式下**同時輸出**既有 `stage_a_verdict`（照舊）與新 `stage_a_verdict_per_symbol`（floor map：majors 6.7、其他 10.0；horizon_label `"72h"`）。

- [ ] **Step 6: 全 fast 測試**（`pytest tests -x -q`）Expected: 全過
- [ ] **Step 7: Commit**

```bash
git -C /c/Users/User/Desktop/python/autotrader add autotrader/research/event_study.py scripts/run_research.py tests/research/test_event_study.py
git -C /c/Users/User/Desktop/python/autotrader commit -m "research: stage-a --symbols override + per-symbol verdict (batch-4 S8U)"
```

---

### Task 4: S8U stage A 逐幣執行＋倖存宇宙 U* 凍結

**Files:**
- Modify: `claudeTradeTeams/docs/superpowers/research/m5r-batch4/progress.md`（帳本）
- 產出: `autotrader/data/research/a_s8_{SYM}_*.json` × 各 alt

**Interfaces:**
- Consumes: Task 2 `frozen_universe()`、Task 3 CLI。
- Produces: 倖存名單 **U\***（過各自地板的幣 ∪ {BTC,ETH,SOL}），寫入帳本；Task 9 的 c7 宇宙即 U*。

- [ ] **Step 1: 對凍結宇宙中每個 alt（排除 BTC/ETH/SOL——已有正典結果）逐幣跑 stage A**

```bash
cd /c/Users/User/Desktop/python/autotrader
# 對 Task 2 凍結名單裡的每個 alt SYMBOL 執行（一幣一跑，isolate 讀數）：
./.venv/Scripts/python.exe scripts/run_research.py --stage a --signal s8 --symbols {SYMBOL}
```

Expected: 每跑輸出 JSON 落 `data/research/`；含 per-symbol verdict（72h、地板 10bp）。若某幣 metrics 缺 OI（coverage report 顯示缺洞），照實記錄 FAIL-by-no-data，不補造。

- [ ] **Step 2: 彙整 U\***——逐幣把 `72h` 的 `mean_bp / n / annual / passed` 表列入帳本（條目 `== S8U STAGE A (task 4) ==`）；U* = passed alts ∪ {BTCUSDT, ETHUSDT, SOLUSDT}。同條目記 8h 讀數（僅記錄，本批不用於 c7）。
- [ ] **Step 3: 帳本 commit**（claudeTradeTeams，訊息 `Batch-4: S8U stage A per-symbol results, freeze U*`）

**合法結局**：若零 alt 過地板 → S8U 終止於此，帳本記結論「c7 = c3，宇宙擴展無增量」，Task 8-10 跳過（Task 11 只審 c6）。

---

### Task 5: S11 stage B（S8@8h × E1–E5）

**Files:**
- 產出: `autotrader/data/research/b_s8_e{1..5}_*.json`
- Modify: 帳本

**Interfaces:**
- Consumes: 既有 stage B CLI（`--horizon 32` = 8h；CLI 會警告 cli_override 偏離 stage-A argmax 72h——**預期中**，8h 是本批預註冊 horizon，帳本記入警告文字即可）。
- Produces: E1–E5 各家族 `mean net_bp / capture / bars_held / n`；過 component gate（`passes_component_gate`）者進 Task 6。

- [ ] **Step 1: 五個出場家族各跑一次**

```bash
cd /c/Users/User/Desktop/python/autotrader
./.venv/Scripts/python.exe scripts/run_research.py --stage b --signal s8 --exit e1 --horizon 32
./.venv/Scripts/python.exe scripts/run_research.py --stage b --signal s8 --exit e2 --horizon 32
./.venv/Scripts/python.exe scripts/run_research.py --stage b --signal s8 --exit e3 --horizon 32
./.venv/Scripts/python.exe scripts/run_research.py --stage b --signal s8 --exit e4 --horizon 32
./.venv/Scripts/python.exe scripts/run_research.py --stage b --signal s8 --exit e5 --horizon 32
```

- [ ] **Step 2: 帳本入帳**（條目 `== S11 STAGE B (task 5) ==`）：每家族 net_bp、capture、net_bp_per_bar、n_dropped_undefined_atr（E3/E4）、與 batch-3 裁定的一致性檢視（S8 是 impulse 訊號——若 E2 再現「秒退」模式，照實記）。裁定最佳出場（預期 E1/E5；若 E5 ≥ E3/E4 → 維持「S8 不需止損」裁定）。**若全家族 FAIL → S11 死於 B，帳本記結論，Task 6-7 跳過。**
- [ ] **Step 3: 帳本 commit**（`Batch-4: S11 stage B results (S8@8h x E1-E5)`）

---

### Task 6: c6 slot 註冊＋c3 凍結數字回歸

**Files:**
- Modify: `autotrader/scripts/run_research.py`（STRATEGY_SLOTS）
- Test: `autotrader/tests/research/test_composite.py`（新增）

**Interfaces:**
- Consumes: `CompositeC3(symbols, oi_by_symbol, horizon_bars)`——建構子既有參數，**composite.py 本 task 零改動**。
- Produces: `STRATEGY_SLOTS["c6"]`：S8×最佳出場@32 bars、三幣 1/3。Task 7 依賴。

- [ ] **Step 1: 寫失敗測試**

```python
# 追加到 tests/research/test_composite.py
def test_c6_slot_registered_with_8h_horizon():
    import scripts.run_research as rr
    slots = rr.STRATEGY_SLOTS["c6"](oi_by_symbol={})
    strat, alloc = slots[0]
    assert abs(alloc - 1.0 / 3.0) < 1e-12
    assert strat.horizon_bars == 32
```
（`horizon_bars` 屬性名以 `CompositeC3.__init__` 實際存放為準——若存成私有名，改斷言其行為：從建構參數注入 32 後,composite 的持倉時長邏輯使用 32。測試寫法向 `test_composite.py` 既有 c3 slot 測試對齊。）

- [ ] **Step 2: 跑測試確認失敗**（`pytest tests/research/test_composite.py -k c6 -v`）Expected: FAIL（KeyError 'c6'）
- [ ] **Step 3: 註冊 slot**（run_research.py STRATEGY_SLOTS，緊接 c3 之後）

```python
    "c6": lambda oi_by_symbol=None, **_kw: [
        (CompositeC3(symbols=SYMBOLS, oi_by_symbol=oi_by_symbol, horizon_bars=32),
         1.0 / len(SYMBOLS))
    ],
```

並在 `run_stage_c` 的 strategy_kwargs 分支把 `args.strategy == "c3"` 條件擴為 `in ("c3", "c6")`（兩者都要 `_load_oi_windowed`）。

**前提**：Task 5 最佳出場為 E1/E5（fixed-horizon 語義，CompositeC3 原生支援）。若 Task 5 裁定 E3/E4 勝出，c6 需要新 composite 類——**停下**，回報使用者再擴計畫（YAGNI：不預建）。

- [ ] **Step 4: 跑測試確認通過**；跑全 fast 測試
- [ ] **Step 5: c3 凍結數字回歸**（本 task 雖未動 composite.py，但動了 run_research.py 的 stage c 分支——照全局約束從嚴執行）：

```bash
./.venv/Scripts/python.exe scripts/run_research.py --stage c --strategy c3 --window dev
```
Expected: base return_pct 與最近一次 M6 重驗證逐位一致（+48.1081%；×1.5 +35.6876%）。**不一致 = 阻斷缺陷，立即停手回報。**

- [ ] **Step 6: Commit**（`research: register c6 slot (S8@8h composite, batch-4)`）

---

### Task 7: c6 門檻 1/2（dev base ＋ ×1.5）

**Files:** 產出 `autotrader/data/research/c_c6_*.json`；Modify: 帳本

**Interfaces:**
- Consumes: Task 6 slot；stage c 既有 base＋×1.5 雙腿輸出。
- Produces: c6 Gate 1/2 verdict；PASS → Task 11 集中度審查與 holdout 授權請求。

- [ ] **Step 1: 執行**

```bash
./.venv/Scripts/python.exe scripts/run_research.py --stage c --strategy c6 --window dev
```

- [ ] **Step 2: 帳本入帳**（條目 `== C6 GATES 1/2 (task 7) ==`）：base/×1.5 return（逐年）、TRUE max_dd、turnover_x、n_trades、dd 事件；**n_trades 與 c3（1502）對照＝頻率增益申報**。Gate 1 = 兩年皆正；Gate 2 = ×1.5 仍正。FAIL → c6 終止，記結論。
- [ ] **Step 3: 帳本 commit**（`Batch-4: c6 gates 1/2 result`）

---

### Task 8: 下市合約強制平倉（CompositeC3 擴充）

**前提**：Task 4 的 U* 非空且含資料提早結束的幣（如 TONUSDT）。若 U* 全部覆蓋完整窗（含 holdout 窗，查 kline 末根時戳）→ **本 task 跳過**（YAGNI），帳本記跳過理由。

**Files:**
- Modify: `autotrader/autotrader/research/composite.py`（CompositeC3）
- Test: `autotrader/tests/research/test_composite.py`

**Interfaces:**
- Consumes: CompositeC3 既有 on_bar/targets 流（實作前先讀 `composite.py` 的 CompositeC3 全文，對齊其 targets 發射慣例）。
- Produces: `CompositeC3(..., last_bar_ms_by_symbol: dict[str, int] | None = None)`——預設 None＝行為與現狀逐位相同。語義：對 symbol s，(a) 事件時戳 > `last_bar_ms[s] − horizon_bars×BAR_MS` 的新進場一律不開（末段開倉會被迫在無價區平倉）；(b) 收到 s 的末根 bar（`ts >= last_bar_ms[s]`）時發射 target 0（趁價格新鮮強制平倉）。Task 9 依賴。

- [ ] **Step 1: 寫失敗測試**（兩條：`test_delisted_symbol_flattens_on_its_last_bar`——合成一幣資料在窗中截止，斷言該幣末根 bar 後 target 為 0 且之後不再出現非零 target；`test_no_new_entry_within_final_horizon_window`——事件落在末根前 horizon 內，斷言不開倉。合成 kline/OI 構造方式向 `test_composite.py` 既有 c3 測試 fixtures 對齊。）
- [ ] **Step 2: 確認失敗** → **Step 3: 實作**（純新增參數與兩個守衛；`None` 路徑零行為變化）→ **Step 4: 測試通過** → **Step 5: 全 fast 測試**
- [ ] **Step 6: c3 凍結數字回歸**（composite.py 已改，**必跑**）：同 Task 6 Step 5，逐位一致才可續行。
- [ ] **Step 7: Commit**（`research: CompositeC3 delisted-symbol forced flatten (batch-4 S8U)`）

---

### Task 9: c7 slot＋宇宙載入＋混合成本

**前提**：Task 4 的 U* 至少含一個 alt。

**Files:**
- Modify: `autotrader/scripts/run_research.py`
- Test: `autotrader/tests/research/test_composite.py` 或 `tests/research/test_run_research.py`（向既有 CLI 測試位置對齊）

**Interfaces:**
- Consumes: U*（Task 4 帳本凍結名單，**寫死在 run_research.py 常數 `C7_UNIVERSE: tuple[str, ...]`**——名單是凍結產物，硬編碼即凍結）；`load_metrics(symbol)["oi"]`；Task 8 `last_bar_ms_by_symbol`。
- Produces: `STRATEGY_SLOTS["c7"]`（CompositeC3, symbols=C7_UNIVERSE, horizon_bars=288, 1/N 配額, delist map）；`_c7_cost_model() -> CostModel`（宇宙加權單邊費率：(n_majors×3.35 + n_alts×5.0)/N bp，express 為 `CostModel(maker_ratio=0.0, maker_fee=0.0, taker_fee=blended_rate, taker_slip=0.0)`，`effective_fee` 恰等於 blended）；CLI `--uniform-cost-bp X`（stage c 限定：以單邊 X bp 均一費率覆蓋 base cost，供 5bp 敏感度跑；×1.5 腿照 `_cost_model_1p5x` 從覆蓋後 base 縮放）。

- [ ] **Step 1: 寫失敗測試**（三條：c7 slot 存在且 alloc=1/N、`_c7_cost_model().effective_fee` 等於手算 blended（例：3 majors+9 alts → (3×3.35+9×5)/12 = 4.5875bp）、`--uniform-cost-bp 5` 時 base cost effective_fee == 5e-4）
- [ ] **Step 2: 確認失敗** → **Step 3: 實作**（slot、cost builder、argparse、stage c 的 c7 分支：`_load_oi_windowed` 擴為接受 symbols 參數載入 U* 全幣 OI；delist map 由各幣 kline 末根時戳於 run 時計算——僅當末根 < 窗末 − 1 天才視為下市）→ **Step 4: 通過** → **Step 5: 全 fast 測試**
- [ ] **Step 6: c3 凍結數字回歸**（run_research.py stage c 又被改動，從嚴重跑）：同 Task 6 Step 5。
- [ ] **Step 7: Commit**（`research: register c7 slot (S8U universe composite) + tiered cost`）

---

### Task 10: c7 門檻 1/2＋5bp 敏感度＋majors 對照

**Files:** 產出 `autotrader/data/research/c_c7_*.json`；Modify: 帳本

- [ ] **Step 1: 執行三跑**

```bash
./.venv/Scripts/python.exe scripts/run_research.py --stage c --strategy c7 --window dev
./.venv/Scripts/python.exe scripts/run_research.py --stage c --strategy c7 --window dev --uniform-cost-bp 5.0
```
（第一跑含 base(blended)＋×1.5 兩腿；第二跑為 uniform-5bp 敏感度。）

- [ ] **Step 2: 帳本入帳**（條目 `== C7 GATES 1/2 (task 10) ==`）：三組數字（blended base / ×1.5 / uniform-5bp）逐年 return、TRUE max_dd、turnover_x、n_trades；**對照欄：c3 凍結數字（+48.0125% / ×1.5 +35.7258% / n_trades 1502）**＋邊際貢獻結論（頻率增益倍數、報酬與 dd 變動）。Gate 1/2 判準：blended base 兩年皆正、×1.5 仍正；uniform-5bp 為申報欄（不阻斷，但負值必須在 Task 11 的授權請求中顯著標示）。alt 貢獻為負或不顯著 → 結論「維持 c3」，c7 不申請 holdout。
- [ ] **Step 3: 帳本 commit**（`Batch-4: c7 gates 1/2 + cost sensitivity + majors-only comparison`）

---

### Task 11: 健康審查＋holdout 授權請求（**停點：需使用者裁決**）

**Files:** Modify: 帳本

- [ ] **Step 1: 對過了 Gate 1/2 的每個 composite 做 c2/c5 式證據品質審查**：top-5/top-20 交易占淨利比、逐幣×逐年淨值表（c5 教訓：只有單幣正 = 除名候選）、dd 事件清單、與既有 c3 的訊號重疊度（c6 與 c3 同事件不同 horizon——重疊持倉的相關性風險必須申報）。入帳本（條目 `== EVIDENTIAL-QUALITY AUDIT (task 11) ==`）。
- [ ] **Step 2: 帳本 commit** 後，**向使用者提交 holdout 授權請求**：列出每個候選的完整證據包（Gate 1/2 數字、審查結論、風險註記、目前 holdout 消耗 2/∞ 的狀態），請使用者對 c6、c7 **各自**裁決燒/不燒。**未獲明確授權前，Task 12 禁止執行。**

---

### Task 12: Holdout 執行（**僅限已授權的 composite**）

- [ ] **Step 1: 對每個獲授權的 composite 執行一次性 holdout**

```bash
./.venv/Scripts/python.exe scripts/run_research.py --stage c --strategy c6 --window holdout --i-understand-one-shot
./.venv/Scripts/python.exe scripts/run_research.py --stage c --strategy c7 --window holdout --i-understand-one-shot
```
（只跑獲授權者；授權文字原文引入帳本。）

- [ ] **Step 2: Gate 3 判定入帳**：holdout return（判準：正）、TRUE max_dd、n_trades、與 dev 的一致性檢視。帳本 commit（`Batch-4: holdout runs + gate 3 verdicts`）。

---

### Task 13: 批次收尾（覆盤＋歸檔＋記憶）

- [ ] **Step 1: 寫覆盤**——`claudeTradeTeams/docs/superpowers/plans/2026-08-26-m5r-batch4-postmortem.md`：每候選死亡/存活點、頻率目標達成度（spec sec 8 判準）、holdout 消耗帳（本批 +N，累計 2+N）、Gate 4 排程建議（c3 插槽 ~9/9 出結果；若 c6/c7 過 Gate 3，列插槽並行 vs 排隊的裁決請求＋S8U 的 live 多幣 OI feed 工程量）。
- [ ] **Step 2: 更新記憶**——`project-m5r-batch4.md` 補結果摘要；`MEMORY.md` hook 同步。
- [ ] **Step 3: 兩 repo 最終 commit**（覆盤＋帳本收尾條目）。

---

## Self-Review

**Spec coverage**：宇宙凍結（排名制）→ Task 2；per-symbol 地板與逐幣 stage A → Task 3/4；S11 8h×E1–E5 → Task 5-7；下市強平 → Task 8；成本分層＋敏感度 → Task 9/10；majors 對照 → Task 10；holdout 授權紀律 → Task 11/12；Gate 4 open question → Task 13 覆盤承接。Spec 的 16h 格：以預註冊修訂替代（Task 1 入帳，全局約束記載理由）——**此為對 spec 的唯一偏離，已於帳本與本計畫雙處記錄**。

**Placeholder scan**：Task 6 Step 1 與 Task 8 Step 1 的測試以「向既有測試 fixtures 對齊」表述——保留為刻意指示（既有 fixtures 是實際 API 的正典，重抄反而易錯），實作步驟均給出行為斷言的明確語義。其餘無 TBD。

**Type consistency**：`stage_a_verdict_per_symbol` 的表鍵（`n`/`mean_bp`/`annual`）與 `forward_returns` 實際輸出核對一致（annual 鍵為 int 年份）；`CostModel` 欄位名與 `backtest.py:43-61` 一致；`_cost_model_1p5x` 縮放語義與 c7 的 `--uniform-cost-bp` 互動已明確（覆蓋後再縮放）。

**風險與停點**：三個顯式停點——Task 6（若最佳出場非 E1/E5）、Task 11（holdout 授權）、任何 c3 回歸不一致。兩條合法終止路徑（S8U 零 alt 過地板、S11 死於 stage B）都有記帳指示。
