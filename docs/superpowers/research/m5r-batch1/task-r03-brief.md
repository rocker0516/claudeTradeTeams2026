# Task R0-3: 事件研究引擎（event study + exits + runner + 訊號）

Working repo: `C:\Users\User\Desktop\python\autotrader`（在此 repo 實作、測試、commit；分支 main）

**Files:** Create `autotrader/research/event_study.py`, `autotrader/research/exits.py`, `autotrader/research/signals.py`, `scripts/run_research.py`; Tests `tests/test_event_study.py`, `tests/test_exits.py`, `tests/test_signals.py`

所有規格凍結（2026-08-23 預註冊）。**只准照規格實作，不准調參、不准加變體。**規格歧義：在報告記錄你的解讀；真正阻塞才回 NEEDS_CONTEXT。

## 1. event_study.py

- `collect_events(signal_fn, klines) -> list[Event]`，`Event(ts_ms, symbol, direction)`（direction: +1 多 / −1 空）。
  - **觸發冷卻（凍結）**：同幣同向 16 根（15m）內不重複計。
- `forward_returns(events, klines, horizons) -> per-horizon 統計表`。
  - **Horizons（凍結）**：+1h、+4h、+8h、+24h、+48h、+72h（15m bar 上換算 = 4、16、32、96、192、288 根）。
  - 前向報酬 = 訊號方向 × (close[t+h] − close[t]) / close[t]，以 bp 表示；t = 事件 bar 的 close（事件在 bar confirm 時觸發，用該 bar close 為進場參考價——不可用未來價）。
  - 每 horizon 統計：平均(bp)、中位(bp)、勝率、t 統計（mean/(std/√n)）、逐年拆分（至少 mean bp per year）、事件數。
  - 尾端不足 h 根的事件該 horizon 剔除（不補零）。
- **組件級通過判定 helper**（凍結標準）：`stage_a_verdict(per_symbol_tables) -> dict`——存在至少一個 horizon 使（a）跨三幣平均前向報酬 ≥ 6.7bp（= 2×maker_mix 單邊 3.35bp，常數已由 R0-2 CostModel 凍結，從 CostModel 導出勿另抄數字）、（b）2024 與 2025 逐年平均同號、（c）每幣事件數 ≥ 100。輸出通過與否＋逐 horizon 明細。
- 純函式；合成資料測試（人造已知漂移驗統計正確，例如注入固定 +X bp/step 漂移驗 mean/t 正負）。

## 2. exits.py

對一個事件集，每種出場規則模擬事件級持有路徑，回傳每事件實際報酬（bp，**含出場腿成本**＝CostModel 單邊等效費率；進場腿成本在階段 A/B 同樣以單邊計入淨值比較時處理，實作上：capture 計算的「實際捕獲」= 毛捕獲 − 2×單邊成本，「理論」= 最佳 horizon 毛前向報酬 − 2×單邊成本；在報告中寫明公式）。

**出場家族（凍結）**：
- E1 固定 horizon：持有至指定 horizon 平倉（基準線）。
- E2 訊號衰竭：進場訊號強度回到中性帶即平倉（各訊號的中性帶見 signals.py 規格；需 signal 提供 per-bar 強度序列）。
- E3 ATR 追蹤止損：2.5×ATR(96) 追蹤（多倉：自進場後最高 close 回落 2.5×ATR 平倉；空倉對稱）。ATR 用 Wilder。
- E4 不對稱：固定止損 2×ATR（自進場價）＋時間出場（指定 horizon）——先觸發者先出。
- E5 無止損對照：純時間出場（指定 horizon）、無任何止損（在本實作中與 E1 等價是預期的——E1/E5 概念區別在階段 B 報告解讀，實作可共用路徑但保留兩個入口名）。
- 所有出場檢查在 bar close 評估（15m 粒度，不做盤中細粒度假設）；出場成交價 = 觸發 bar 的 close（保守、無前視）。
- `capture_ratio(actual_net_bp, theoretical_net_bp) -> float`；**組件級通過標準（凍結）**：capture_ratio ≥ 0.70 且事件級平均淨報酬 > 0。
- 每出場規則另回報：回撤分布（事件內最大不利偏移 MAE 的 mean/p95）、平均持有根數。
- 純函式；合成路徑測試（已知路徑手算驗證各家族觸發點）。

## 3. signals.py（S1–S4，規格凍結；共同：BTCUSDT/ETHUSDT/SOLUSDT，15m bar）

每訊號提供兩個介面：`events(klines) -> list[Event]`（觸發＋方向，經冷卻）與 E2 所需的 per-bar 強度序列＋中性帶定義。

- **S1 均值回歸**：z = (close − SMA(close,96)) / ATR(96)（Wilder）。z ≥ +2 → 空事件；z ≤ −2 → 多事件。E2 中性帶：|z| ≤ 0.5。
- **S2 突破**：3h bar（15m 聚合，每 12 根一根 3h bar，UTC 對齊）。3h 收盤創前 160 根 3h 新高 → 多事件；創前 160 根新低 → 空事件。（「前 160 根」不含當根。）E2 中性帶：3h 收盤反向穿越前 80 根 3h 低/高點（多倉跌破前 80 根低點=衰竭；空倉對稱）。
- **S3 大戶倉位比**：Binance top-trader 倉位比（R0-1 `load_metrics` 的 top_ratio 系列，已右移防前視），z-score 對 30 日滾動窗（30d = 2880 個 15m 點）。z 上穿 +1 → 多事件；下穿 −1 → 空事件（穿越制：前一根 < 閾值、當根 ≥ 閾值才觸發）。E2 中性帶：|z| ≤ 0.5。
- **S4 急跌反彈**：過去 8 根（2h）累計報酬 ≤ −3×ATR(96)/SMA(close,96) → 多事件；≥ +3×ATR(96)/SMA(96) → 空事件。（累計報酬=(close[t]−close[t−8])/close[t−8]；門檻為標準化 ATR 的 3 倍。）E2 中性帶：8 根累計報酬絕對值回到 ≤ 1×ATR/SMA。
- 測試：每訊號至少 2 例合成資料（觸發方向正確、冷卻生效、無前視——訊號只用 ≤t 資訊）。

## 4. scripts/run_research.py

- `--stage a --signal s1|s2|s3|s4 [--start 2024-01-01 --end 2025-12-31]`：載開發窗資料（R0-1）→ collect_events → forward_returns（三幣）→ 印 per-horizon 統計表 + stage_a_verdict。**預設窗＝開發窗 2024-01-01~2025-12-31；不給 holdout 旗標不得載 2026 資料。**
- `--stage b --signal sX --exit e1|e2|e3|e4|e5 [--horizon H]`：對該訊號的開發窗事件集跑指定出場家族 → 印 capture_ratio、事件級平均淨報酬、MAE 分布、平均持有。
- `--stage c ...`：沿用回測掛具（R0-2 run_backtest + gate_check）；`--window holdout` 需 `--i-understand-one-shot` 旗標，否則拒絕執行並提示（防手滑燒 holdout）。stage c 的完整策略組裝這次只需骨架（進場訊號+出場規則→Strategy 適配可留 TODO 註明於後續任務組合時實作），但旗標防護與視窗切分邏輯要到位並測試。
- 輸出人讀表格（stdout）＋同步寫 JSON 到 `data/research/{stage}_{signal}[_{exit}]_{timestamp}.json`（autotrader repo 內）。

## 約束

- 舊 repo 只讀。開發窗外資料（2026+）在 stage a/b 絕不載入。
- 純函式核心、I/O 只在 runner。無 pandas。
- 既有測試不得改且全綠。
- commit 照 repo 風格；排除預先存在的未提交檔（config/config.yaml、scripts/_smoke_*、scripts/_exchange_state.py、scripts/_place_foreign_order.py）。
- 舊研究結論不得寫入註解/文件作為依據。
