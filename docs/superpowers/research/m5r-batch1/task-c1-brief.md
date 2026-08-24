# Task C-1: 階段 C 組合策略——S2×E2 全鏈回測（開發窗＋×1.5 成本）

Working repo: `C:\Users\User\Desktop\python\autotrader`（實作、測試、commit；分支 main）

**Files:** Create `autotrader/research/composite.py`（或掛入 `autotrader/strategies/` 若既有結構更合適——先看現行 Strategy 介面）; Modify `scripts/run_research.py`（stage c 從骨架補完）; Tests 對應

## 預註冊組合規格（凍結，2026-08-24；源自階段 A/B 結果組合，組件規格未改動）

**策略 C1 = S2 突破進場 × E2 訊號衰竭出場（無止損——階段 B E5 對照裁定）**

- 3h bar（15m 聚合，每 12 根 UTC 對齊，同 R0-3 signals.py 的聚合實作——直接重用，不重寫）。
- 進場：3h 收盤創前 160 根 3h 新高（不含當根）→ exposure +1.0；創前 160 根新低 → exposure −1.0。
- 出場：持多時 3h 收盤跌破前 80 根 3h 低點（不含當根）→ exposure 0；持空對稱。
- 反向突破時直接翻倉（+1 → −1 無需先經 0）。
- 無止損、無 TP、無時間出場。
- 三幣 BTCUSDT/ETHUSDT/SOLUSDT 各 1/3 配額；決策在 15m bar confirm、僅在 3h 邊界 bar 生效（非 3h 邊界時 exposure 維持前值）。
- 成本：CostModel maker_mix（R0-2 凍結常數）；funding 計入（R0-1 load_funding）。
- 風控：現行 RiskParams 預設（不為本策略調整）。

## 執行規格

`scripts/run_research.py --stage c --strategy c1 --window dev`：
- 載開發窗資料 → 組合策略跑 `run_backtest`（cost_model=maker_mix, funding_series 計入）→ 印總報酬、annual、max_dd、turnover_x、n_trades。
- 同時自動跑 ×1.5 成本變體（CostModel 各費率×1.5）→ 門檻 1（全成本為正）與門檻 2（×1.5 仍為正）判定用 `gate_check`（holdout=None → pending）。
- `--window holdout` 維持既有 `--i-understand-one-shot` 防護；本任務**不執行** holdout——那是 controller 的一次性動作。

## 測試

- 組合策略單元測試：合成 15m 序列上（a）突破觸發方向正確（b）衰竭出場正確（c）反向翻倉（d）非 3h 邊界不改變 exposure（e）無前視（訊號只用已收 3h bar）。
- stage c runner：dev 窗跑通冒煙（小切片）、×1.5 變體費率正確、gate_check 接線正確。

## 約束

- 組件規格（160/80、聚合、冷卻不適用於 stateful 版本——組合策略是狀態機不是事件集，冷卻是事件研究的去重機制，此處自然不存在）照 R0-3 實作重用；**不准改 R0-3 的訊號/出場模組行為**。
- 舊 repo 只讀；2026+ 資料在 dev 跑絕不載入。
- 既有測試不得改、全綠。commit 排除預先存在未提交檔。
- 跑出來的數字照實回報，不管好壞。**禁止任何因結果而生的規格修改。**
