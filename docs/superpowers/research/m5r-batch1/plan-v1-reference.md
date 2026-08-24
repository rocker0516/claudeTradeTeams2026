# M5-R: 策略研究協議＋第一批預註冊假設

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. R0 系列是工程任務照常執行；H 系列是研究假設——**規格已凍結，實作者只准照規格實作與回報數字，不准調參、不准加變體、不准因結果難看而「修理」規格**。任何規格歧義回報 controller 裁決，不得自行解釋。

**Goal:** 在 M5（主網真錢）之前，用已建成的同鏈回測掛具跑一批預先註冊的策略假設，找出能通過四門檻的策略；找不到就誠實地繼續掛煙霧策略並研究下一批。testnet 驗收週照跑不受影響。

---

## 第一部分：研究協議（憲法，適用於本批與未來所有批次）

### 資料窗與統計純潔性帳本

| 時段 | 狀態 | 用途 |
|---|---|---|
| 2024-01 ~ 2025-12 | 舊研究已重度開採（多條死線） | **開發窗**——新假設在此開發；已開採意味 in-sample 樂觀偏誤更高，判讀時自知 |
| 2026-01 ~ 2026-06 | 半汙染（慢因子線燒過一次、onchain 篩查掃過） | holdout 前段——與舊死線家族不同的假設可用，判讀打折並註明 |
| 2026-07 ~ 現在 | 乾淨 | **holdout 後段**——每條假設只准看一次 |
| 現在以後（testnet paper） | 永遠乾淨 | 第四門檻的實測場 |

**Holdout 規則**：開發窗內可以看結果、可以棄線，但**一條假設進 holdout 只有一次機會**——FAIL 即該線終結，不准回頭調參再試；「調整後的新版本」算新假設，須重新預註冊且其 holdout 判讀自動降級（同族重複測試懲罰）。每次 holdout 動用記入研究帳本（ledger）。

### 四門檻（使用者定案，拒絕複雜數字門檻）

1. **全成本為正**（開發窗，成本模型見下）
2. **成本 ×1.5 仍為正**（開發窗）
3. **holdout 為正**（2026 段）
4. **模擬盤對得上回測**（通過 1–3 後掛上 testnet 插槽 ≥2 週，方向與量級一致）

四關全過才有資格討論 M5 真錢。過 1–3 敗在 4 → 回頭查執行差異（不是查訊號）。

### 成本模型（凍結）

- **maker_mix**：每次換手 70% maker（費 0.02%）＋30% taker（費 0.055%＋滑價 0.01%）→ 單邊等效 **~3.05bp**。依據：M4 實測 OMS 為 post-only 優先＋30s 追價轉市價；testnet 驗收週的真實 maker 成交率出來後**只准向保守方向修正**（實測更差就用實測，實測更好仍用 3.05bp）。
- 門檻 2 用此值 ×1.5。資金費率：H 系列一律**計入**（老資料有 funding 序列；回測掛具 R0-2 補上）。

### 預註冊紀律

- 每條假設的規格（訊號公式、參數值、進出場、決策頻率、幣種、窗口）在**看資料之前**寫死於本文件。參數值只准取「先驗慣例值」（如 20 日、z=2），不准掃描。
- 實作者回報的數字不論好壞照實入帳。禁止：跑完加濾網、換參數重跑、只報好看的切片。
- 每條假設一份結果記錄：全窗與逐年權益、報酬、maxdd、換手、費用、交易數、門檻判定。

---

## 第二部分：R0 基建任務（SDD 照常執行）

### Task R0-1: 舊資料橋接

**Files:** Create `autotrader/research/__init__.py`, `autotrader/research/legacy_data.py`; Test `tests/test_legacy_data.py`

- 舊 repo 資料在 `C:\Users\User\Desktop\python\claudeTradeTeams\data\`：`klines/{SYMBOL}_{interval}.parquet`（或近似命名——實作者先探查實際目錄結構並在報告記錄）、funding、`binance/metrics/`（大戶倉位比等，5min）。**只讀，絕不寫舊 repo。**
- `load_klines(symbol, interval, start, end) -> list[Kline]`（轉成 autotrader 的 Kline dataclass，confirm=True，升冪）；`load_funding(symbol) -> pd-free 結構（list of (ts_ms, rate)）`；`load_metrics(symbol) -> dict of series`（top_ratio 等，重採樣到 15m，**時間戳右移到可得時點防前視**——沿舊研究教訓，metrics 5min 值只在其時戳之後可用）。
- 無 pandas 依賴不現實（parquet 讀取）——允許 `pyarrow` 直讀（autotrader 尚無此依賴，加入 pyproject）。
- 測試：合成 parquet 寫入 tmp、讀回驗證排序/型別/前視位移。

### Task R0-2: 回測掛具研究擴充

**Files:** Modify `autotrader/backtest.py`; Create `autotrader/research/metrics.py`; Test 對應追加

- `run_backtest` 增加 (a) `funding_series: dict[symbol, list] | None`——每 8h 資金費按持倉名目計入 account（正費率多方付）；(b) `cost_model: CostModel(maker_ratio, maker_fee, taker_fee, taker_slip)` 取代單一 taker_fee（預設=現行為，兼容既有測試）；(c) 結果加 `annual: dict[year, {return_pct, max_dd}]`、`turnover_x`（年換手＝Σ|delta|/平均權益/年數）、`n_trades`。
- `research/metrics.py`: `gate_check(dev_result, dev_result_1p5x, holdout_result) -> dict`（三門檻判定，輸出人讀摘要）。
- 測試：funding 計入方向正確（多倉正費率扣錢）、cost model 等效換算、annual 切分。

### Task R0-3: 研究 runner

**Files:** Create `scripts/run_research.py`, `autotrader/research/hypotheses.py`; Test `tests/test_hypotheses.py`

- `hypotheses.py`：本批三條假設策略類（實作於此、規格見第三部分；Strategy 介面、可掛回測與未來 testnet 插槽）。
- `scripts/run_research.py --hypothesis h1 --window dev|dev1.5x|holdout`：載資料（R0-1）→ 跑回測（R0-2）→ 印結果與 gate_check；`--window holdout` 需 `--i-understand-one-shot` 旗標才執行（防手滑燒 holdout）。
- 策略單元測試：合成資料上訊號方向正確（每假設至少 2 例）。

---

## 第三部分：第一批預註冊假設（規格凍結於 2026-08-23，尚未看任何結果）

**共同設定**：BTCUSDT/ETHUSDT/SOLUSDT 等權（各 1/3 配額）；決策 15m bar；風控用現行 RiskParams；開發窗 2024-01-01 ~ 2025-12-31；holdout 2026-01-01 ~ 2026-08-22（H2/H3 家族與舊燒線不同，2026H1 判讀註記半汙染；H1 屬均值回歸家族、與舊燒線〔慢因子橫斷面〕不同構，同樣註記）；成本=maker_mix；funding 計入。

### H1：單幣均值回歸（舊研究倖存家族的 maker 重審）

- **先驗**：舊研究中均值回歸類是唯一毛 alpha 倖存家族，全部死於 taker 成本；maker_mix 成本減半後可能翻案。
- **訊號（凍結）**：z = (close − SMA(close, 96)) / ATR(96)，全部在 15m bar 上計（96 根=24h）。ATR 用 Wilder 平滑。
- **規則（凍結）**：|z| ≥ 2.0 → 反向進場（z 正做空、z 負做多），exposure = ∓1.0；|z| ≤ 0.5 → 平倉；單次持倉最長 96 根強制平倉。無 TP/SL（出場全由 z 與 timeout）。
- **判讀重點**：換手與費用佔比；2024 vs 2025 是否同號（舊死線的共同簽名是 2024 賺 2025 吐）。

### H2：趨勢跟蹤重審（海龜規格 + maker + 新資料）

- **先驗**：舊 FAIL（-33%）成因＝2025 震盪年＋taker 成本＋31 幣寬組合；本次 3 幣＋maker＋加入 2026 資料重驗結論是否翻轉。**這是複驗不是新挖掘**——規格與舊測試完全同構以保可比性。
- **訊號（凍結）**：3h bar（聚合自 15m）。進場：收盤突破前 160 根 3h 高點（≈20 日）做多／跌破前 160 根低點做空。出場：收盤反向穿越前 80 根（≈10 日）低/高點。exposure = ±1.0。
- **判讀重點**：與舊結果對照（成本差 vs 年份差各貢獻多少）；若 2026 段翻正而 2025 仍吐，結論是 regime 依賴而非成本問題。

### H3：大戶倉位比擇時（唯一跨幣驗證過的正 IC 特徵，獨立成策略）

- **先驗**：top_ratio_z @24h 是舊研究唯一跨幣同號過門檻的特徵（BTC +0.016/ETH +0.021/SOL +0.059，順勢：大戶偏多→未來 24h 偏漲）。從未被單獨當策略測過。
- **訊號（凍結）**：Binance top-trader 多空倉位比（帳戶比不用、用倉位比），z-score 對 30 日滾動窗，重採樣至 15m（右移防前視）。
- **規則（凍結）**：每 1h 決策（15m bar 上每 4 根評估一次）：z > +1 → exposure +1.0；z < −1 → −1.0；|z| ≤ 1 → 0。無額外出場規則。
- **資料限制**：Binance metrics 舊資料覆蓋 BTC/ETH/SOL 自 2024-01；若 R0-1 探查發現截止早於 2026-08，holdout 以實際覆蓋為準並記錄。
- **判讀重點**：訊號稀疏度（在 ±1 帶內的時間占比）；換手應遠低於 H1。

### 本批執行順序與終點

R0-1 → R0-2 → R0-3 →（H1/H2/H3 開發窗全成本＋×1.5）→ 過門檻 1-2 者才准動 holdout（controller 執行、入帳）→ 過門檻 3 者掛 testnet 插槽開始門檻 4。全滅則本批終結，寫研究覆盤、預註冊第二批（候選：資金費條件過濾 overlay、ML triple-barrier with H 系列特徵、多時間框架組合）。

---

## Self-Review 紀錄

- 協議把舊專案的血淚規則制度化：預註冊、holdout 一次性、四門檻、成本保守修正單向閥。
- 三假設皆為「先驗慣例參數」無掃描：z=2/0.5、SMA96、海龜 20/10 日、z=±1、30 日窗——全部是文獻/舊研究慣例值。
- R0 依賴 pyarrow（新依賴）已載明；舊 repo 只讀。
- H2 為複驗設計，明知舊 FAIL 仍跑——其資訊價值在歸因（成本 vs 年份），不在期望翻案。
