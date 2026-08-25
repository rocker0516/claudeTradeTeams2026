# Task R3-2: T 系列挖掘掛具（特徵矩陣＋樹跑器）

Working repo: `C:\Users\User\Desktop\python\autotrader`（實作、測試、commit；分支 main；base = R3-1 完成後 HEAD）

T 系列規格凍結於 2026-08-25 10:38（提案第三部分）。本任務只建掛具與跑 2024 訓練＋2025 驗證的機械流程；**規則的取捨與預註冊是 controller/使用者層的事，掛具只輸出候選與統計**。

**Files:** Create `autotrader/research/mining.py`, `scripts/run_mining.py`; Test `tests/test_mining.py`。sklearn 允許加入依賴（僅研究側；不得被 autotrader live 模組 import）。

## 特徵矩陣（15m bar × 特徵；BTC/ETH/SOL 三幣列合併，不含 symbol one-hot）

全部右移/只看過去；缺值列剔除並計數。

**訊號特徵（凍結）**：
- z_s1：(close − SMA96)/ATR96（重用 S1 實作）。
- z_top：大戶倉位比 z（30 日窗，重用 S3）。
- z_vol：成交量 z（96 窗，重用 S7）。
- z_doi：ΔOI/OI 的 z（96 窗，同 S8 定義）。
- z_taker：taker 失衡 (r−1)/(r+1) 的 z（96 窗，同 S9 定義）。
- z_xsec：該幣 24h 報酬對 31 幣宇宙的橫斷面 z（同 S10 定義；當根宇宙 <10 幣 → 缺值）。

**狀態描述子（凍結）**：
- vol_state：96 根實現波動（15m 報酬 std）對其 30 日（2880 點）滾動分布的 z。
- trend_state：(close − SMA(close,1920)) / ATR(96)。
- funding_state：當期 8h 資金費率原值（事件時點最近一期已知值）。
- xsec_dispersion：宇宙 24h 報酬橫斷面標準差（當根）。

**標籤**：前向 24h（96 根）與 72h（288 根）報酬符號（分類）；同時保存連續前向報酬 bp 供葉統計。尾端不足剔除。

## 樹協議（凍結）

- 訓練資料：**只有 2024**。驗證資料：2025。兩者都只在開發窗內；2026 絕不載入（沿用 runner 防護模式）。
- `sklearn.tree.DecisionTreeClassifier`，max_depth=3、min_samples_leaf=200、random_state=42（固定，非掃描參數）；兩棵：label=sign(fwd24h)、label=sign(fwd72h)。
- **候選規則抽取**：每個葉節點的根到葉路徑轉成人讀條件（特徵 ≤/> 閾值的合取）；候選 = 訓練集該葉平均前向報酬（多方向：正葉做多、負葉做空，報酬按方向取號）**≥ 6.7bp** 的路徑。
- **驗證（凍結）**：候選規則原樣（同特徵同閾值）套 2025 資料：宣稱 horizon 平均方向報酬 ≥ 6.7bp、n ≥ 100、三幣中 ≥2 幣同號。輸出 SURVIVED / FAILED per rule。
- **挖掘債輸出**：trees=2、examined=葉路徑總數、candidates、survivors——寫入輸出 JSON。
- 條件切片 n（train 與 validate、per symbol）必報。

## Runner

`scripts/run_mining.py --stage mine`：建矩陣（2024+2025，開發窗防護沿用）→ 訓練 → 抽取 → 驗證 → stdout 人讀報告（每條候選：條件、方向、train/validate 的 mean bp/n/per-symbol 符號）＋ JSON 落 `data/research/mining_{timestamp}.json`。

## 測試

- 特徵計算：每特徵合成資料手算對照 ≥1 例；右移/無前視（前綴截斷不變性）測試。
- 規則抽取：小樹合成資料，路徑條件與葉統計正確。
- 驗證邏輯：構造已知 SURVIVED/FAILED 各一例。
- 2026 防護：mine 階段拒載開發窗外資料（測試）。
- 凍結常數 pin（depth 3、min leaf 200、6.7bp、n≥100、random_state 42）。
- 既有測試不得改、全綠。sklearn 不得洩入 live import 路徑（加一測：import autotrader.main 不引入 sklearn——或等效驗證）。

## 約束

- 舊 repo 只讀；commit 排除預先存在未提交檔。
- 跑真實資料的挖掘（--stage mine 全量）不在本任務——controller 執行並入帳。冒煙用合成或小切片。
