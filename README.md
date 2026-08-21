# claudeTradeTeams

Bybit USDT 本位永續合約的回測研究框架。目前為 **純回測研究** 階段，不含實盤下單。

## 架構

```
tradeteams/
├── data/        資料層：Bybit K線/資金費率/未平倉量 + Binance Vision 大戶指標 + 即時爆倉流錄製
│                + Coin Metrics 鏈上資料（BTC/ETH 交易所流向/儲備，免費日頻）
│                + HF 資料：即時 BBO/逐筆成交錄製 + Bybit 官方歷史 tick 下載
├── features/    特徵層：技術指標與特徵管線（merge_asof 對齊，防前視）
├── ml/          ML 管線：triple-barrier 標籤、purged walk-forward、LightGBM、IC 快篩
├── meta/        Meta-labeling：一次策略（資金費率反轉）+ 事件標籤 + take/skip 模型
├── regime/      市場狀態分類：量化 proxy + LLM(Claude) 分類器，標籤 Parquet 快取（只算缺漏時段）
├── strategy/    策略介面：on_bar(ctx) -> 目標曝險（權益倍數）；examples 僅供引擎驗證
├── backtest/    事件驅動回測引擎：資金費率結算、槓桿、強平、手續費、滑價
├── risk/        風控硬規則：曝險上限、回撤熔斷、單筆停損
├── report/      績效指標與權益曲線/回撤圖
└── hf/          高頻研究：maker 成交模擬（悲觀/隊列規則）、tick 資料存取
```

決策時序：策略在每根 bar **收盤**時輸出目標曝險，引擎在**下一根開盤**執行，避免前視偏差。

## 使用

```powershell
# 安裝
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"

# 下載歷史資料（增量更新，重跑只會補新資料）
.\.venv\Scripts\python.exe scripts\download_data.py --symbol BTCUSDT --interval 60 --start 2025-01-01

# 跑回測（範例策略：ma_cross / buy_and_hold；--gate 加跑上線體檢）
.\.venv\Scripts\python.exe scripts\run_backtest.py --symbol BTCUSDT --interval 60 --strategy ma_cross --gate

# 跑 ML 管線（標籤 → walk-forward → OOS 訊號回測 → 體檢）
# --regime proxy|llm 啟用狀態過濾；llm 需 pip install anthropic + ANTHROPIC_API_KEY，
# 標籤會存進 data/regime/ 快取，歷史時段只呼叫一次
.\.venv\Scripts\python.exe scripts\run_ml_pipeline.py --symbol BTCUSDT --interval 60 `
    --regime proxy --long-regimes trend_up --short-regimes trend_down

# 錄製即時爆倉流（長期掛著跑，自建真爆倉資料庫；歷史爆倉明細交易所已不公開）
# 資料落在 data/liquidations/bybit/，每日 jsonl、跨日自動 compact 成 parquet
.\.venv\Scripts\python.exe scripts\record_liquidations.py

# 下載鏈上資料(Coin Metrics Community,免費;增量更新)
.\.venv\Scripts\python.exe scripts\download_onchain.py

# HF 資料：錄即時 BBO+逐筆成交（data/hf/）；下載歷史 tick 成交（2020-03 起，免費）
.\.venv\Scripts\python.exe scripts\record_hf.py
.\.venv\Scripts\python.exe scripts\download_ticks.py --symbol BTCUSDT --start 2026-06-01 --end 2026-06-30

# 測試
.\.venv\Scripts\python.exe -m pytest tests -q
```

## 開發路線

- [x] Phase 1 – 資料管線（K 線 / 資金費率 / OI）
- [x] Phase 2 – 永續合約回測引擎 + 風控 + 報告
- [x] Phase 3 – ML 管線：triple-barrier 標籤、purged walk-forward、LightGBM 基線
      （管線可用；基線模型尚無預測力，alpha 研究進行中）
- [x] Phase 4 – Regime 層：量化 proxy + LLM 分類器（每日批次、無前視、Parquet 快取）
      + 策略 regime 過濾（block/long/short 名單）
- [~] Phase 5 – 15m 事件策略研究：
      ✅ 資金費率反轉 long-only（z=2.5, tp=4×ATR, 曝險 0.5）**通過上線體檢**
         （全段 +9.0% / Sharpe 0.57 / maxdd -9.9%，見 scripts/sweep_primary.py）
      ⏳ 多幣種驗證（ETH/SOL）、meta ML 層待事件池擴充後重啟
- [ ] Phase 6 – 測試網 paper trading、小額實盤（5m 執行層）
