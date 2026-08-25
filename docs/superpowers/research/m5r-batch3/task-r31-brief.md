# Task R3-1: 第三批訊號 S8/S9/S10 實作

Working repo: `C:\Users\User\Desktop\python\autotrader`（實作、測試、commit；分支 main；base 656552d，545 tests）

規格凍結於 2026-08-25 10:38（使用者批准）。只准照規格實作。跑數字不在本任務（controller 執行階段 A）。

## S8：OI 突增延續（BTC/ETH/SOL；比照 S1–S7 介面，經 16 根冷卻）
- 資料：`load_metrics` 的 `oi` 序列（已右移防前視）。
- OI 變化率：ΔOI/OI = (oi[t] − oi[t−1]) / oi[t−1]，在 15m 網格上。
- 訊號：ΔOI/OI 的 z-score（96 根窗，含當根、只看過去）**上穿 +3** 且當根 kline 報酬非零 → 事件方向 = 當根報酬符號（穿越制：前一根 z < 3、當根 ≥ 3；比照 S7 語意）。
- E2 中性帶：z 回到 ≤ +1。

## S9：taker 流不平衡延續（BTC/ETH/SOL）
- 資料：`load_metrics` 的 `taker_ratio`（買/賣量比 r，已右移）。
- **失衡換算（R3-0 裁決入帳）**：imbalance = (r − 1) / (r + 1)——與 (買−賣)/(買+賣) 精確等價；r 非正或缺值的點剔除。
- 訊號：imbalance 的 z-score（96 根窗）**穿越 +2** → 多事件；**穿越 −2** → 空事件（穿越制，比照 S3）。
- E2 中性帶：|z| ≤ 0.5。

## S10：橫斷面短期反轉（全宇宙 31 幣）
- 宇宙：`data/klines/` 有 15m 檔的全部 31 個 symbol（動態列舉，不寫死清單）。
- 每根 15m bar：對宇宙內**當根有資料**的所有幣計算過去 96 根（24h）報酬 ret24 = (close[t] − close[t−96]) / close[t−96]；取橫斷面 z（對當根宇宙的均值/標準差；當根有效幣數 < 10 則該根不產生事件）。
- 訊號：某幣橫斷面 z **下穿 −2** → 該幣多事件；**上穿 +2** → 空事件（穿越制；冷卻 16 根 per symbol+direction）。
- E2 中性帶：|橫斷面 z| ≤ 0.5（強度序列 = 該幣逐 bar 橫斷面 z）。
- **門檻（修訂條款，已批准）**：stage-A 判定於全宇宙——(a) 全宇宙事件平均前向報酬 ≥ 6.7bp（存在至少一個 horizon）；(b) 2024/2025 逐年同號；(c) 全宇宙總事件數 ≥ 1000 且有事件之幣種 ≥ 20。**新增獨立判定函式（如 `stage_a_verdict_universe`），不改既有 `stage_a_verdict`。**

## Runner（scripts/run_research.py）
- `--signal s8|s9`：照 S3/S5 模式（metrics 依賴、三幣）。
- `--signal s10`：載全宇宙 klines（僅此訊號）；印 per-symbol 統計（可摘要前若干＋合計）＋全宇宙 verdict；申報欄（top-5、多空分腿）在宇宙層級照報。
- 視窗/holdout/lead-in 防護一律沿用，不得鬆動。宇宙 klines 載入注意記憶體（31×~70k 根，可行）。

## 測試
- 每訊號 ≥2 例合成資料（方向、冷卻、穿越制、無前視）；S9 換算公式對 (買−賣)/(買+賣) 等價性測試；S10 橫斷面 z 手算對照、<10 幣不觸發、universe verdict 三條件各一測。
- 凍結常數 exact-edge pin（+3/+1、±2/0.5、96、10 幣下限、1000/20 門檻）。
- 既有測試不得改、全綠。

## 約束
- 舊 repo 只讀；commit 排除預先存在未提交檔（config/config.yaml、scripts/_smoke_*、scripts/_exchange_state.py、scripts/_place_foreign_order.py）。
