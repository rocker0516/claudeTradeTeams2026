# M6: c3 testnet 插槽（M5-R 門檻 4）

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development。工程任務照常執行；**門檻 4 的通過標準在第一部分凍結，實作者不准調整；testnet 實測數字照實入帳，不管好壞**。規格歧義回報 controller 裁決。

**Goal:** 讓 c3（S8 OI突增×E1@72h，已過門檻 1-3：dev +48.0%/×1.5 +35.7%/holdout +4.66%）在 autotrader live 系統掛上 Bybit testnet 插槽，連續運行 ≥2 週，行為與回測對得上（門檻 4）。不動真錢；guardian/風控全程有效（live 用 permanent dd_stop——episodic 是回測語意，此分界已有 config 守門）。

**狀態：** 草案，待使用者批准。批准後照 M1-M5 慣例以 SDD 執行於 `C:\Users\User\Desktop\python\autotrader`（main）。

---

## 第一部分：門檻 4 通過標準（凍結——插槽啟動前寫死，不看結果調整）

插槽連續運行 **≥14 天**後評估（中途 crash/restart 不清零時鐘，但 restart 次數入帳；累計 downtime >10% 則時鐘重跑）：

1. **訊號一致性**：每日將 live 決策重放對照——研究引擎在同窗資料上重算 c3 訊號，live 實際發出的訊號轉換與重放結果一致率 ≥95%（不一致事件逐筆歸因：資料差/時序差/bug；bug 修復後時鐘重跑）。
2. **紙上損益對得上**：14 天 testnet 紙上淨損益與同窗研究回測（同資料、maker_mix 成本）之差 ≤（回測毛損益的 20% ＋ 實測費用差）。差異逐項歸因（成交價差、費率差、funding 差）。
3. **成本模型單向修正**（協議既有條款）：實測 maker 成交率出爐後，若低於 70% 假設 → CostModel 向保守方向修正並記錄（此修正不影響門檻 4 判定，但進入未來一切研究）。
4. **系統健康**：全程 guardian 無誤觸發 KILL；snapshot restart 演練 ≥1 次且倉位/時鐘正確恢復；OI feed 中斷時 fail-safe 行為正確（見 Task 1）。

PASS → c3 具備上主網真錢資格（M7 決策，另議，屆時資金規模由使用者裁定）。FAIL → 歸因覆盤，c3 不上真錢；修復屬新一輪（時鐘重跑）。

---

## 第二部分：任務

### Task 1: Live OI feed（最大缺口）
**Files:** Create `autotrader/oi_feed.py`; Modify `autotrader/main.py`（wiring）, `config/config.yaml`; Test `tests/test_oi_feed.py`

- 資料源（凍結）：**Binance USDT-M futures OI**（與研究資料同源同義——研究用的是 Binance metrics 的 OI，不可換 Bybit OI）。REST 輪詢 `GET /futures/data/openInterestHist`（5m 粒度、免 auth、30 天回看）——每 5 分鐘輪詢 BTC/ETH/SOL。
- 語意對齊研究 loader：5m 值重採樣至 15m 網格、**時間戳右移到可得時點**（與 `legacy_data._shift_and_resample` 同義；直接對照其實作寫測試）。
- 落地 jsonl journal（照 M1 落地慣例）＋記憶體滾動窗（≥96×15m）。
- **Fail-safe（凍結）**：OI 資料 staleness > 30 分鐘 → S8 訊號靜默（不產生新進場；既有持倉不動，時間出場照常）＋ Discord 告警。恢復後自動續。
- 開機：REST 回補近 30 天 OI（覆蓋 z96 窗 24h 綽綽有餘）。
- **Parity 驗收**：poller 收的 OI 與 Binance Vision 隔日發布的同時段資料對照，偏差入測試報告（允許小差—venue 快照時點—但需量化記錄）。

### Task 2: Strategy 狀態持久化
**Files:** Modify `autotrader/strategy.py`（加 `to_dict`/`from_dict` 鉤）, `autotrader/snapshot.py`（VERSION 2→3、含策略狀態；舊 v2 snapshot 一次性遷移：策略狀態缺失→視為 flat 並告警）, `autotrader/research/composite.py`（C3 實作鉤）；Test 追加

- C3 需持久化：`_exposure`、`_entry_ts`（72h 時鐘）、必要的訊號窗狀態（或 boot 時從回補資料重算——實作者擇一並論證，重算較穩）。
- Restart 演練測試：持倉中 kill→restart→時鐘/方向正確、不重複進場、不漏出場。

### Task 3: Warmup 擴充與 risk-desync 對齊
**Files:** Modify `autotrader/backfill.py`（warmup n_bars 800 → 依策略需求參數化；c3 需 ≥96+96 根 15m＋OI 窗）, `autotrader/engine.py` 或 `autotrader/risk.py`（最小修正：risk 層 flatten 後策略下一 decision bar 收到實際倉位通知或 engine 對帳重發——實作者提案、controller 裁決）；Test 追加

- live 的 permanent dd_stop 觸發即停（等人工重置）是**設計語意**，不改；要修的是 dd_halve 等非終止性干預後的策略/帳戶脫鉤（emit-on-change 下策略不會重發）。
- M4 帳本遺留的 blind-flatten/reconcile 語意不動（見 M4 final review 條目）。

### Task 4: c3 live 移植與插槽接線
**Files:** Modify `autotrader/research/composite.py`（或抽到 `autotrader/strategies/c3.py`——實作者判斷，研究版行為不得變）, `autotrader/main.py`, `config/config.yaml`; Test 追加

- O(N²) 修復：訊號計算改增量（滾動 z 窗維護，不重掃全史）；**增量版與研究版在整段 dev 窗逐 bar 等值的測試必須存在**（c3 的身分不可漂移）。
- 插槽配置：testnet paper capital、三幣 1/3、maker_mix 下單策略照 M4 OMS 慣例（PostOnly maker 優先）。
- 決策時點：15m bar confirm（既有 engine 節奏）。

### Task 5: Parity 重放掛具＋日報擴充
**Files:** Create `scripts/replay_parity.py`; Modify `autotrader/report.py`; Test 追加

- 每日（或隨叫）：取 live journal 的行情+OI 資料窗 → 研究引擎重算 c3 訊號 → 與 live 實際轉換逐筆比對 → 一致率+不一致清單。
- 日報加：插槽狀態（倉位、時鐘、當日轉換）、門檻 4 時鐘進度、紙上損益 vs 重放回測、maker 成交率累計。

### Task 6: 插槽啟動與 14 天運行（操作任務，非純程式碼）
- 啟動 checklist（backfill→OI 回補→snapshot 檢查→guardian 確認→啟動）；restart 演練排程；每日 parity 檢視；異常告警值班規則（Discord）。
- 14 天後：門檻 4 判定報告（照第一部分標準逐條），交使用者裁決 M7。

### 執行順序

Task 1 → 2 → 3 → 4 → 5（各自 SDD 審查迴圈）→ 整分支 final review → Task 6 啟動。預估工程段 1-2 個工作日（agent 時間），運行段固定 14 天。

---

## Self-Review
- 門檻 4 標準凍結在前（95% 一致率、20%+費差容忍、成本單向閥、健康四條），避免「跑完再定義及格」。
- OI 源釘死 Binance（同研究資料）——換源等於換訊號。fail-safe 是「靜默不進場」而非「猜值」，保守方向。
- live/回測語意分界維持：permanent dd_stop live、episodic 僅研究——已有 config 守門，本計畫不鬆動。
- c3 增量移植帶「與研究版全窗等值」硬測試，防身分漂移——這是 t1 宇宙釘選同款教訓。
- M4 的 OMS/guardian 成果全程沿用不重寫。
