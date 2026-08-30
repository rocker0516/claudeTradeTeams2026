# M6 Task 6：c3 testnet 插槽啟動 Runbook

> M6 工程段完成於 2026-08-26（autotrader HEAD `d872fec`，main）。本文件是 Task 6 的操作手冊：啟動 checklist、值班規則、每日例行、14 天後的門檻 4 判定流程。門檻 4 通過標準以計畫第一部分（2026-08-25 凍結版）為準，不得調整。

## 工程段最終狀態

- 16 個 commit（`1257042..d872fec`），856 fast tests + 2 年 dev 窗逐 bar 等值測試（零不匹配）全過。
- 凍結數字在 HEAD 重現：dev base +48.1081%（凍結 +48.0125%，殘差 +0.0956pp 歸因於計畫授權的 reconciliation）、dev ×1.5 +35.6876%、holdout +4.6600%（逐位元一致）。門檻 1/2/3 全 PASS。
- dd_halve latch 語意經使用者裁決回退至 M4 原設計（觸發 bar 一次性減半）；回退經逐位元 diff 驗證忠實。

## 啟動前 Checklist（人工，逐項打勾）

1. **Discord webhook**：`config/config.yaml` 的 `discord_webhook` 目前是空字串——告警全啞。填入 webhook URL 後才啟動。
2. **Testnet 錢包資金**：sizing 跟隨 Bybit testnet 錢包實際 equity（非 `paper_capital`）。把錢包調到 ≈1000 USDT（偏離 `paper_capital` 超過 2 倍會觸發開機告警 `testnet_capital_mismatch`）。注意：插槽資本 = 全 equity 的 1/3×3 幣 = 100% equity。
3. **API keys**：`config/secrets.yaml` 的 testnet keys 有效（M4/M5 smoke 曾驗證；若久未用，先跑 `scripts/_smoke_bybit.py` 確認連通）。
4. **mode 確認**：`config/config.yaml` `mode: testnet`（已提交）。
5. **啟動**：跑 daemon（`.venv\Scripts\python.exe -m autotrader.main` 或既有慣例入口）。開機序列：boot 記錄+告警 → OI 30 天回補（180 秒上限，逾時告警但照常開機）→ snapshot 還原 → warmup → adopt/refresh → 迴圈啟動。
6. **開機後 15 分鐘檢查**：journal 有 `oi_backfill`（三幣各一條成功摘要）、無 `oi_backfill_boot_timeout`、無 `strategies_migrated` 意外告警、guardian 心跳正常。

## 值班規則（Discord 告警對應動作）

| 告警 | 動作 |
|---|---|
| `oi_backfill_boot_timeout` | 重啟 process 重試回補（僅靠輪詢補窗需 ~24h，期間 S8 靜默） |
| OI staleness（>30 分鐘） | 不需動作——S8 自動靜默（該幣不開新倉、持倉與時間出場照常），恢復自動續。連續 >2h 才查 Binance 端點 |
| `testnet_capital_mismatch` | 調整錢包資金至 ≈1000 USDT |
| guardian KILL | 門檻 4 健康條款事件——立即記錄、歸因；誤觸發即 FAIL 候選 |
| permanent dd_stop 觸發 | 設計語意：停機等人工重置。歸因後決定是否重置（重置屬 restart，入帳） |

## 每日例行（門檻 4 資料收集）

1. `scripts/replay_parity.py`（每日或隨叫）：一致率 ≥95% 檢查；每筆不一致按 資料差/時序差/bug 歸因——**"bug" 標籤是 harness 的最佳猜測，必須人工確認才算數**（已知盲點：reconciliation 引發的分歧會被誤標 bug；跨 UTC 午夜的重啟洞會歸錯天）。
2. 日報檢視：插槽狀態（倉位、72h 時鐘、當日轉換）、門檻 4 時鐘進度、紙上損益 vs 重放回測、maker 成交率累計。
3. maker 成交率：若累計 <70% 假設 → CostModel 單向保守修正（協議既有條款；不影響門檻 4 判定，但入未來一切研究）。

## Restart 演練（門檻 4 健康條款，≥1 次）

持倉中 kill process → restart → 驗證：時鐘/方向正確恢復、不重複進場、不漏出場、snapshot v3 還原無 `strategies_migrated` 告警。演練後在 parity 檢視確認無 "bug" 誤標（重啟當天的資料差屬預期）。

## 時鐘規則（凍結）

- 連續運行 ≥14 天後評估；crash/restart 不清零但入帳；累計 downtime >10% 時鐘重跑；bug 修復後時鐘重跑。
- 14 天後按計畫第一部分四條逐條判定，交使用者裁決 M7（上主網真錢與否、資金規模由使用者定）。

## 已知限制（入判定時的歸因參考）

- OiFeed 記憶體原始窗 400 列（~33h）：kline 斷流超過 33h 後 gap walk 降級（有文件記載；staleness 告警會先響）。
- 跨 UTC 午夜重啟：回補的 K 線落在重啟日的 journal 檔，前一日的 parity 可能看到洞——歸因為資料差，非 bug。
- IncrementalS8 狀態不持久化，重啟時從回補資料重播（seed 測試已證等價）。

---

## 運行紀錄

- **插槽啟動：2026-08-26 10:06:58 (+0800)**（boot ts 1787710018823）。門檻 4 時鐘 day 0；14 天評估最早於 2026-09-09。
- 啟動時錢包 equity 1020.75 USDT、零倉位、零掛單。OI 回補 3×8624 點無逾時；warmup 完成；public/private WS 連線；無 migration/mismatch 告警。daemon 以獨立程序啟動（不依附對話 session），log 在 autotrader/data/m6_daemon.log。
- 啟動前處置：殺掉 8/23 遺留舊 daemon（其間累計測試幣已實現損益 -1,757；死前殘留掛單已撤）；09:46 誤啟的第二組例程已殺（未留倉位/狀態）；舊 snapshot（peak_equity 9998 毒狀態）歸檔為 `data/state/paper_state.json.pre-m6.bak`。
- 門檻 4 天數計算以 2026-08-26 為 run start（journal 目錄含 8/23-8/25 的 pre-M6 檔案，計數時排除）。
- 單一實例注意：啟動前先確認沒有既存 `autotrader.main` 程序——兩組同跑會重複下單。
- **每日 parity 排程已自動化（2026-08-26）**：Windows Scheduled Task `autotrader-m6-daily-parity`，每日 08:20 (+0800) 跑 `scripts/daily_parity_task.py`——對剛收盤的 UTC 日跑 replay_parity、摘要發 Discord（✅/❌＋逐幣一致率）、同時檢查 daemon 程序活著（不在就發 🚨）。首次自動執行 2026-08-27 08:20（評 2026-08-26）。
- **開機邊界歸因規則（day 0-2）**：parity 的 research 重放會在 lookback 期間虛擬進場並「記得」持倉，live 依設計於開機時平倉起跑——啟動後 ~72h 內（c3 horizon）兩側可能整天分歧（表現為雙方 transitions=0 但逐 bar 不一致）。此類分歧歸因為**時序差（boot boundary）**，非 bug，不觸發時鐘重跑；72h 後應自然消失，若未消失才升級調查。
- **事故：2026-08-26 22:50 誤殺 daemon（batch-4 研究 session 的 subagent 肇事）**：一個清理背景 pytest 的 subagent 對全部 python.exe 執行了 `Stop-Process -Force`，殺掉 M6 daemon 與兩個 recorder。daemon wrapper 於 22:51:09 自動重啟：OI 回補 3×8624 OK、`state_restored` 空（snapshot 未含當時倉位）、boot reconciliation 以交易所為準正確認領倉位（SOL -3.5 / ETH -0.13，equity 1020.97）、心跳恢復正常。程序樹已驗證單一邏輯實例（venv shim 父子）——無重複下單。追蹤事項：(a) 8/27 08:20 的每日 parity 需特別檢視 8/26 的 boot-boundary 分歧（本日有兩次 boot）；(b) C3Live 72h horizon 時鐘經重啟由回補重播重建，屬設計內（IncrementalS8 seed 等價已證）；(c) recorder 中斷約 5 秒。防再犯：SDD 派工提示已加入「禁止廣域 kill python」約束。
- **事故：2026-08-27 公網 IPv4 全斷，daemon 空轉整日（UTC 8/27）**。根因：本機公網 IPv4 完全不通、IPv6 正常（內網閘道 192.168.1.1 ping 得到，8.8.8.8／1.1.1.1 不通）。因 `api.bybit.com`／`fapi.binance.com`／`discord.com` 皆**只有 A 記錄無 AAAA**，REST 下單、對帳、OI 輪詢、Discord 告警全掛；而 `stream.bybit.com` 有 IPv6 → WS 存活、K 線照收，形成「daemon 活著但零決策」的症狀。時間軸（UTC）：00:04:56 首次 oi_poll_error → 18:33:32 daemon 死亡（無 supervisor 拉起）→ 使用者重啟路由器 → 18:50:04 daemon 由 `scripts/run_shadow.ps1` 重新啟動並 boot_ready。UTC 8/27 全日 signal=0/risk=0/trade=0（8/26 為 signal=3，有效日）。重啟後 boot 序列健康：OI 回補 3×8624、以交易所為準認領 ETHUSDT −0.13、warmup 12 筆、**post-boot 零錯誤**、Discord 告警恢復。權益 1020.97（8/26 boot）→ 970.96（8/28 boot），斷線期間 −50.01 USDT／−4.9%（ETH 空單無風控看管地扛過整段）。
- **門檻 4 時鐘裁決（使用者，2026-08-28）：排除空白日重算**。UTC 8/27 為空白日（零決策），不計入 14 天。**評估最早日由 2026-09-09 順延為 2026-09-10**。原則入帳：任何「daemon 在線但全日零決策」的 UTC 日一律排除、時鐘順延，逐日以 journal 的 signal/risk/trade 筆數判定。注意 8/28 08:20 的排程 parity 會評 UTC 8/27（空白日），其失敗／零一致率為預期，不代表 bug。
- **防再犯（2026-08-28）**：daemon 改由 `scripts/run_shadow.ps1` supervisor 啟動（含單一實例守衛＋自動重啟迴圈）——8/27 死亡後無人拉起，正是缺這一層。診斷法已入記憶（IPv4/IPv6 分家測試）。

---

## 執行層缺陷與插槽重啟（2026-08-28）

**發現經過**：使用者指出「8/26 14:00 UTC 後 signal journal 零筆 transition，帳戶掛著違反策略意圖的部位——這已經不是插槽在跑策略」。查證屬實並揭出兩個獨立的執行層缺陷（完整診斷：`.superpowers/oms-diagnosis-2026-08-28.md`）。

**Bug B（致命）**：`risk.adjudicate` 會把「本根 bar 無訊號、但持有部位」的幣以其**當前部位名目**注入 adjudicated（語義為「維持部位」），`OmsAdapter.apply` 再把它當真目標 `set_target` 發出。三幣的 15m bar 相隔約 1 秒落地，converge 迴圈睡 5 秒——所以 2026-08-26 12:59:59 的 ETHUSDT 翻多目標（+339.34）在 **317 毫秒**後就被下一個幣的靜默 bar 重新釘回自己空單的名目，converge 從此永遠看到 diff==0。**後果：系統可以從空手開倉，但永遠無法翻倉、減倉或平倉。** 11:14 與 14:00 兩次成功只因當時該幣空手（空手不會被注入）。證據：journal、以專案自身程式碼重跑 adjudicate/apply/converge、以及 order link id 序號每輪跳 2（證明 ETH 每輪都選 `none`）。
**修法**：`report_passthrough=True` 回報「被合成且未被任何規則修改」的符號集，`OmsAdapter.apply` 對其跳過 `set_target`。**opt-in by construction**——backtest/guardian/PaperAdapter 均不傳此旗標，故共用 risk 層對研究的輸出逐位元不變（c3 dev 已重驗：base +48.1081%／×1.5 +35.6876%，逐位一致）。被規則修改過的合成目標（kill/halt/dd flatten/cap clip）仍照常發布，保護行為不受影響。

**Bug A（4843 次 SOLUSDT converge_error）**：與 lot filter／Decimal 無關。8/26 21:54 一筆外部成交打平 SOL，converge 重新掛單，`place_order` POST 逾時後 OrderState 依設計留在 `status="pending"`，而 `pending` 屬於 `LIVE_STATUSES`，60 秒輪詢兜底當時亦已失效 → ghost order 永存。30 秒後 `replace_with_market` 的 `cancel_order` 只包 `except BybitError`，`asyncio.TimeoutError` 遂逸出到 converge 迴圈最外層。每 15 秒重複，共 22 小時，直到程序重啟才止。`cancel_order ok=false` 次數與 converge_error 完全 1:1（489/489、4354/4354）。
**修法**：兩處 `cancel_order` 補 `except Exception` 並以 `error_fields()` 記錄 `cancel_uncertain`（與 `_place_and_track` 對稱）；新增 `Config.pending_order_ttl_sec`（240s）為卡死的 pending 訂單設 TTL；新增每幣指數退避（3 次失敗、15s 起、300s 上限）。

**Bug C**：五個記錄點用 `str(e)`，而 `asyncio.TimeoutError` 的 `str()` 是空字串——4843 次失敗全部沒留下線索。改記 `repr(e)`＋型別＋節流過的 traceback。

**驗證**：全套件 921 passed（871→921，+50 筆新測試）；c3 凍結數字回歸逐位一致。commits `82045f8`（C）、`27e7a20`（A+B）。

**乾淨重啟（2026-08-28 14:59 +0800）**：精準停止 supervisor 與 daemon（未用廣域 kill）→ `scripts/_close_all_testnet.py` 平掉 ETHUSDT −0.13，殘留部位 0 → 舊 snapshot（含幻影 ETHUSDT exposure +1.0）歸檔為 `data/state/paper_state.json.pre-oms-fix.bak` → 由 `run_shadow.ps1` supervisor 重啟。boot_ready `positions: {}`、equity 977.77。

**門檻 4 時鐘歸零重算**：先前 8/26 10:06 起算的整段運行**全部作廢**——執行層在該期間無法翻倉/減倉/平倉，插槽並未真正在跑策略，先前「排除 8/27 空白日、順延至 2026-09-10」的裁決一併失效。**新 day 0 = 2026-08-28（UTC），14 天評估最早 2026-09-11。** 判定有效日的標準加嚴：除了「當日有決策」，還須「無 intent/position 背離」——巡檢腳本已加入該檢查。
- **入金重新定錨（2026-08-28 16:15 +0800 / 08:15 UTC）**：使用者把 testnet 錢包補回 1000（實際 1000.6973）。daemon 當時的基準仍是 `day_base` 977.77／`peak_equity` 977.99，若不處理，下一根 bar 會把 **+22.93 的入金當成獲利**，污染 day 0 的損益與回撤基準。處置：精準停 supervisor＋daemon（未用廣域 kill）→ 舊 snapshot 歸檔為 `paper_state.json.pre-topup.bak` → 重啟。boot_ready 08:15:09 UTC，**equity 1000.7093、零部位**，基準已對齊。**通則：任何外部入金/出金後都必須重啟 daemon 重新定錨**，否則 equity 變動會被記為策略損益。
- **巡檢腳本同步更新**：門檻 4 帳務改為新時鐘（day 0 = 2026-08-28、最早評估 2026-09-11、無空白日）；「空白日形成中」的判定改以**距上次 boot 的時數**衡量（>18h 無訊號轉換才告警），而非 UTC 午夜起算——c3 是低頻策略（72h 持倉、三幣每天約 2 筆），數小時無決策屬正常；重啟 churn 門檻放寬到 >2 次（今日兩次為刻意操作）。
- **事故：2026-08-29 05:46 (+0800) 電腦自動重開，daemon 未自動恢復**（停擺約 4.4 小時，最後心跳 8/28 21:40 UTC → 重啟 8/29 02:08 UTC）。成因：daemon 由 `Start-Process` 啟動，非服務，重開機即消失；`run_shadow.ps1` supervisor 本身也一併消失，故無人拉起。這是三天內第三次中斷（8/26 誤殺、8/27 斷網、8/29 重開機）。
  **防再犯（已完成）**：註冊 Windows 排程工作 **`autotrader-m6-daemon`**——登入時觸發、執行 `run_shadow.ps1`、不限執行時間、失敗自動重試 3 次（間隔 1 分）、`StartWhenAvailable`。註：`-AtStartup` 觸發需管理員權限（本機拒絕），故改用 `-AtLogOn`；代價是需登入才會啟動。若要真正的開機即啟，需以系統管理員身分改註冊為 `-AtStartup`。單一實例由 `run_shadow.ps1` 自身的守衛保證，與排程重複觸發不衝突。
- **修復生效實證（2026-08-28 clean run，13.5 小時）**：3 次訊號轉換全部成交——14:59 ETH→+1.0（Buy 0.13）、15:30 BTC→+1.0（Buy 0.004）、**16:29 BTC→−1.0 翻空（Sell 0.008 = 平多兼開空）**。第三筆正是 Fix B 前系統永遠做不到的翻倉動作。重啟後 boot 認領 ETH +0.13／BTC −0.004，與策略意圖 `{BTC:-1.0, ETH:+1.0, SOL:0.0}` **完全一致，零背離**。equity 1000.71 → 1005.55。
- **待觀察：maker 成交率 0%**。這三筆成交全是 taker。凍結成本模型假設 70% maker／30% taker＝單邊 3.35bp；若實際長期是 100% taker，單邊成本約 6.5bp（近乎兩倍），會直接侵蝕 c3 的 edge。門檻 4 評估時**必須把實際 maker 率與實現成本列為判準之一**，不能只看報酬率。

- **巡檢腳本入庫＋背離檢查修復（2026-08-30）**：巡檢腳本原本只存在於某個對話 session 的暫存目錄，隨時會被清掉；已移入 `autotrader/scripts/m6_health.py`。移入時發現**背離檢查自 8/29 起就靜默失效**：`held` 取自「當日 system journal 的最後一筆 `testnet_boot_ready`」，而最後一次開機是 8/29 02:08 UTC，故 8/30 的檔案裡沒有 boot 事件 → `boot=[]` → `held=None` → `if held is not None` 這個守衛**跳過整段比對且不拋錯**，報告照樣印 `ALARMS: none`。這正是 Bug B 當初藏身的形狀（所有指標全綠，因為唯一比對意圖與現實的檢查沒在跑），只是這次是檢查本身壞掉。同樣失效的還有重啟 churn 與「距上次 boot 時數」兩項。
  **修法**：`held` 改由**交易所**直接查（`BybitPrivate.get_positions`，權威來源），不再依賴 boot 事件快照——boot 快照在策略一交易就過期，且無重啟的日子根本不存在；查詢失敗時發 `EXCHANGE QUERY FAILED, divergence UNCHECKED` 警報而非靜默跳過；boot 事件改掃最近 4 天的 journal 檔。另加 exit code（0 綠／1 有警報）、`--discord`（只在有警報時發）、`--state`（可對假想 intent 乾跑）。
  **驗證**：以 doctored intent 注入三種背離（BTC 反向、ETH 孤兒倉、SOL 缺倉），三條分支全部觸發且 exit=1；真實狀態下 exit=0、Discord 靜默。當下實測無背離——intent `{BTC:-1.0, ETH:-1.0, SOL:0.0}` vs 交易所 `ETH -0.13 / BTC -0.004 / SOL flat`，equity 1005.07。
  **教訓**：靜默跳過的守衛比崩潰更危險——崩潰會被 `except` 抓到並告警，跳過不會。監控自身也需要「檢查有沒有真的在檢查」的證據，故報告現在會明印 `divergence: CHECKED`。

---

## 強平串連事故與時鐘第三次歸零（2026-08-30）

**發現經過**：30 分鐘定時巡檢發現 equity 1002.61 → 908.78（−9.36%），但巡檢本身報 `ALARMS: none`——又一次假綠燈。查交易所 `execution/list` 才看到 `execType=BustTrade`。

**事故本體**：SOLUSDT 在 **34 秒內被強制平倉三次**。
```
18:57:25  Buy 3.2 @115.55  BustTrade   -33.85
18:57:41  Sell 1.4 @105.13 Trade        ← OMS 立刻重建空單
18:57:49  Sell 1.7 @105.13 Trade
18:57:50  Buy 3.1 @115.64  BustTrade   -32.84
18:57:58  Sell 3.1 @105.16 Trade        ← 再重建
18:57:59  Buy 3.1 @115.67  BustTrade   -32.84
18:58:17  Sell 2.9 @105.16 Trade        ← 又重建
```
已實現 **−99.54**（與錢包 `cumRealisedPnl` 變化吻合），約帳戶 10%。訊號 journal 當日僅 2 筆 transition（10:59 ETH、15:30 SOL），**策略從未要求平倉**——18:57 的所有動作都發生在執行層以下。

**根因（缺陷 1）：交易所 symbol leverage 從未被設定。** 強平價 115.67 ÷ 進場價 105.16 = 1.0999——帳戶跑在 Bybit 預設 **10x**，空單破產價就在進場價 +10%，測試網薄盤一道 10% wick 即歸零。`config.yaml` 的 `risk.leverage_cap: 3.0` 是**風控層的名目上限**（`risk.py:_rule_leverage_cap` 只把 targets 總和裁到 3×equity），與交易所的保證金倍數是兩回事，程式碼裡從來沒有任何地方呼叫過 `/v5/position/set-leverage`。**此缺陷會原封不動帶到主網**。

**根因（缺陷 2）：強平後無斷路器。** 每次強平後部位歸零，converge 看到空手＋策略意圖仍是 −1.0，於是照常重建同一個空單，送回同一個絞肉機。三次之間隔 25 秒與 9 秒。最後不是被本系統擋下，而是 Bybit 用 `estimated will trigger liq` 拒單才停（18:57:24 的 `alert` 事件）。**此缺陷在主網行為完全相同**。

**為什麼本機毫無痕跡**：`PRIVATE_WS_TOPICS` 只訂閱 `order`/`position`/`wallet`，這三個 topic **都不帶 `execType`**，所以強平與一般平倉在本機無法區分，signal/risk/trade/order journal 全部沒有任何強平紀錄。

**不是第一次**：往回查 `execution/list`，`BustTrade` 早已發生過——8/26 09:47（SOL 10.7 @109.39）、8/27 05:54（SOL 3.5 @106.16）。**8/27 那筆意味著 runbook 先前把當日 −50.01 USDT 全歸因於「ETH 空單無看管扛過斷線」是不完整的**，其中含一筆 SOL 強平。

**修法**（commits 待提交）：
- `scripts/_set_leverage.py`：把三檔 symbol leverage 設為 `risk.leverage_cap`（=3），使交易所容量恰好等於風控層自身上限（不可能造成拒單），破產價由 +9.5% 推到 **+33%**。已套用：SOL 115.09→139.51、ETH 2706.85→3281.03、BTC 86871.9→105299.3。leverage 設定 persist 於帳戶，不隨重啟消失。設 1x 不可行——插槽設計 1/3×3 幣＝100% equity，1x 時 IM 等於全部名目而超過 equity。
- `bybit_private.py`：訂閱 `execution` topic；新增 `ExecutionUpdate`（`exec_type` 保留 Bybit 原始字串不正規化）與 parser 分支。
- `oms.py`：`is_liquidation()`（`BustTrade`/`AdlTrade`）；`_handle_execution_update` 寫 journal ＋首次發 Discord 告警；`_liquidation_halt` dict；`_converge_loop` 在 backoff 檢查後、任何 BBO/REST 呼叫前跳過被停的幣。**斷路器刻意設計為鈍的**：一旦某幣被強平，本程序不再 converge 它，直到人工重啟清除（in-memory，重啟即清除）。副作用需入帳：若為 `AdlTrade` 部分減倉而仍有殘倉，斷路器同時擋掉減倉路徑。
- 測試：新增 `tests/test_oms_liquidation_breaker.py` 15 筆；全套件 936 筆 collected、exit 0。

**巡檢腳本三個漏洞（同日修復）**：(a) 強平偵測——本機 journal 完全沒有強平紀錄，改查交易所 `execType == BustTrade`；(b) 回撤告警——原本只在 `dd_halve` latch **已觸發**後才報，改以即時 equity 對 peak 計算，1/3 門檻預警、2/3 升級；(c) OMS `alert` 事件——`errors(1h)` 只比對含 `error`/`failed` 的字串，而 `alert` 兩者皆不含，18:57:24 那則強平前一秒的預告因此完全隱形。另修 Windows console UTF-8 輸出（中文告警原本是亂碼）。

**乾淨重啟（2026-08-30 20:18 +0800 / 12:18 UTC）**：精準停 supervisor（PID 35144）＋daemon 程序鏈（未用廣域 kill）→ 使用者全平倉並補回錢包至 1006.74（零部位、零掛單、未實現損益 0）→ 舊 snapshot 歸檔為 `data/state/paper_state.json.pre-liq.bak`。歸檔理由：舊快照 `peak_equity 1012.42` 是強平前的高點，照它重啟會讓策略一開機就背著 10% 假回撤，而 `dd_halve` 門檻是 15%。副作用入帳：快照同時存著 `entry_ts`（c3 的 72h 持倉時鐘），歸檔後三個時鐘會由回補重播重建，`IncrementalS8` seed 等價只保證**訊號**等價、不保證 entry_ts 逐位相同。

**門檻 4 時鐘第三次歸零**：8/28 起算的整段運行作廢——該期間帳戶全程跑在 10x，部位隨時可被 10% wick 清空，這不是策略在跑。**新 day 0 = 2026-08-31（UTC），14 天評估最早 2026-09-14。** 取 8/31 而非重啟當日 8/30，因為 UTC 8/30 含三次強平與整段 10x 期間，且重啟已過 UTC 正午，不可能是修正後配置下的完整乾淨日。

**maker 率累計**（乾淨重啟前）：6 筆成交、1 筆 maker = **16.7%**，遠低於凍結假設的 70%。唯一那筆 maker 是 8/30 15:30 的 SOL——與 `feed.py:131` 主網 BBO ／ testnet 撮合的價差正負號一致（該時刻 SOL 是唯一未穿越的一檔）。結論不變：**maker 率在本插槽量不到**，它是測試網漂移的取樣，與主網無關。

**教訓**：三次事故（8/26 誤殺、8/28 執行層、8/30 強平）有同一個形狀——**巡檢只看它自己知道要看的地方**。強平不在本機 journal、`alert` 不符字串比對、回撤只在 latch 後才算，每一項單獨看都合理，合起來就是 −10% 在全綠燈下發生。可靠做法是拿**交易所的實際狀態**去對，而非相信本機紀錄的完整性；今日兩次修補（`held` 改查交易所、強平改查交易所）都是同一個方向。
