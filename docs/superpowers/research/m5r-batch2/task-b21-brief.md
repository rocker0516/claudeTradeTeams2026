# Task B2-1: 第二批訊號（S5–S7）＋已批准申報欄＋批次2前置修正

Working repo: `C:\Users\User\Desktop\python\autotrader`（實作、測試、commit；分支 main；base 961ba08）

## A. 第二批訊號（規格凍結 2026-08-24 23:31，使用者批准——只准照規格實作）

加入 `autotrader/research/signals.py`（比照 S1–S4 介面：`events(...)` 經 16 根冷卻＋E2 強度序列/中性帶），註冊進 `scripts/run_research.py` 的 `--signal s5|s6|s7`：

### S5：資金費極端反向
- 資料：R0-1 `load_funding(symbol)` → list[(ts_ms, rate)]（8h 資金費）。
- 訊號：費率**穿越** +0.0005（+0.05%）→ 空事件；穿越 −0.0005 → 多事件（穿越制：前一期未達、當期達到）。事件時戳＝資金費時戳後的**首根 15m bar**（該 bar confirm 時觸發；無前視——費率在其時戳即為已知）。
- E2 中性帶：費率絕對值回到 ≤ 0.0001（1× 基準）。
- 事件稀疏是已知風險，照實入帳。

### S6：雙時間框架均值回歸 confluence
- z_fast = (close − SMA(close,96)) / ATR(96)（15m，Wilder；同 S1 實作重用）。
- z_slow = 同公式於 3h 聚合 bar（重用既有 12 根 UTC 聚合），窗 96 根 3h。
- 聯合條件：z_fast ≥ +2 且 z_slow ≥ +2 → 空事件；z_fast ≤ −2 且 z_slow ≤ −2 → 多事件。**穿越制**：前一根 15m bar 聯合條件不成立、當根成立才觸發（z_slow 在非 3h 邊界沿用最近一根已收 3h bar 的值）。
- E2 中性帶：|z_fast| ≤ 0.5。

### S7：成交量異常延續
- 成交量 z-score：窗 96 根（15m），對 volume。z **上穿** +3 且當根報酬 ≠ 0 → 事件方向 = 當根報酬符號（close vs 前根 close）。
- E2 中性帶：成交量 z 回到 ≤ +1。
- 注意：Kline 需有 volume 欄——確認 R0-1 loader 與 Kline dataclass 有 volume；若 legacy parquet 有量但 loader 未載，擴充 loader（向後相容）。

## B. 已批准申報欄（reporting-only，不改任何門檻）

- 階段 A 輸出（每訊號×幣）新增：top-5 事件毛利占比（以最佳 horizon 的前向報酬計）、多/空分腿平均 bp 與事件數、逐年×分腿平均。
- 階段 B 輸出新增：`net_bp_per_bar` = 事件級平均淨報酬 / 平均持有根數；並在 JSON 與 stdout 都顯示。
- 階段 C 排序規則**不變**（未批准啟用）。

## C. 批次2前置修正（batch-1 final review 遺留）

1. **Warmup lead-in**：stage a/b/c 載資料時向**過去**多載 lead-in（常數 2880 根 = 30 天，涵蓋最大窗），指標計算用 lead-in、事件收集/評估只在 [start, end] 內。Lead-in 只往過去延伸（例如 dev 跑載入 2023-12 起），**絕不**向未來/holdout 方向延伸；end 邊界防護不變。若 legacy 資料無更早資料，fallback 現行為（burn-in 於窗內）並在輸出記 warning。
2. **Stage-B artifact 標註**：best_horizon 為 in-sample 選擇——JSON 加 `best_horizon_selection: "in_sample_argmax"` 說明欄。
3. **win_rate 零報酬處理**：明確化——零報酬事件從勝率分母排除，另報 `n_zero_return`（改動要同步既有測試預期時允許修測試，但語意變更要在報告記錄）。
4. **E3/E4 事件集註記**：stage-B 輸出加 `n_dropped_undefined_atr`（E3/E4 因進場 ATR 未定義而剔除的事件數），讓跨家族比較的樣本差可見。

## 約束

- S1–S4 行為不得變（既有測試除 win_rate 語意外不得改）。
- 舊 repo 只讀；stage a/b 的 end 界防護與 holdout 防護不得鬆動（lead-in 只往過去）。
- 全部合成資料測試：每訊號 ≥2 例（方向正確、冷卻、無前視、穿越制語意）；申報欄各一測；lead-in 有測（事件不落在 lead-in 內、指標暖機正確）。
- commit 照 repo 風格；排除預先存在未提交檔（config/config.yaml、scripts/_smoke_*、scripts/_exchange_state.py、scripts/_place_foreign_order.py）。
- 跑數字不在本任務範圍（controller 執行階段 A）。
