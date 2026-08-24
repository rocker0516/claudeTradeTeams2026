# Task R0-1: 舊資料橋接（legacy data bridge）

Working repo: `C:\Users\User\Desktop\python\autotrader`（在此 repo 實作、測試、commit；分支 main）

**Files:** Create `autotrader/research/__init__.py`, `autotrader/research/legacy_data.py`; Test `tests/test_legacy_data.py`

## 規格（凍結）

- 舊 repo 資料在 `C:\Users\User\Desktop\python\claudeTradeTeams\data\`：`klines/{SYMBOL}_{interval}.parquet`（或近似命名——**實作者先探查實際目錄結構與檔案 schema，並在報告記錄**）、`funding/`、`binance/`（大戶倉位比等 metrics，5min）。**只讀，絕不寫舊 repo。**
- `load_klines(symbol, interval, start, end) -> list[Kline]`（轉成 autotrader 的 Kline dataclass，`confirm=True`，時間升冪）。
- `load_funding(symbol) -> list[(ts_ms, rate)]`（pd-free 結構）。
- `load_metrics(symbol) -> dict of series`（top-trader 倉位比等，重採樣到 15m，**時間戳右移到可得時點防前視**——5min 值只在其時戳之後可用）。
- parquet 讀取允許 `pyarrow` 直讀（autotrader 尚無此依賴，加入 pyproject）。不引入 pandas。
- 測試：合成 parquet 寫入 tmp、讀回驗證排序/型別/前視位移。

## 約束

- 舊 repo 一律唯讀；任何寫入只發生在 autotrader repo。
- 不修改 autotrader 既有模組（本任務只新增檔案＋pyproject 依賴一行）。
- commit 訊息照 autotrader 現行風格（見 `git log`）。不要把預先存在的未提交變更（`config/config.yaml`、`scripts/_smoke_*` 等）捲進 commit。
- 舊研究的「結論」不得寫入程式註解或文件作為依據；資料層事實（schema、覆蓋範圍、時戳語意）照實記錄。
