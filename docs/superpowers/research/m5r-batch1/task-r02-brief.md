# Task R0-2: 回測掛具研究擴充

Working repo: `C:\Users\User\Desktop\python\autotrader`（在此 repo 實作、測試、commit；分支 main）

**Files:** Modify `autotrader/backtest.py`; Create `autotrader/research/metrics.py`; Test 對應追加

## 規格（凍結）

`run_backtest` 增加三項能力（全部向後相容——不帶新參數時行為與現行完全一致，既有測試不得改動即應通過）：

1. **funding 計入**：新參數 `funding_series: dict[symbol, list[(ts_ms, rate)]] | None = None`。每 8h 資金費按持倉名目計入 account（**正費率時多方付、空方收**；負費率反向）。funding 時戳與 bar 時間對齊：費率在其時戳生效，用當時持倉名目計算。
2. **成本模型**：新參數 `cost_model: CostModel | None = None`，`CostModel(maker_ratio, maker_fee, taker_fee, taker_slip)`。等效單邊費率 = `maker_ratio*maker_fee + (1-maker_ratio)*(taker_fee+taker_slip)`。未提供時 fallback 現行單一 taker_fee 行為（兼容既有測試）。maker_mix 凍結參數（放 CostModel 預設或常數）：70% maker（0.02%）＋30% taker（0.055%＋滑價 0.01%）→ 單邊等效 ~3.05bp。
3. **結果指標**：結果物件加 `annual: dict[year, {return_pct, max_dd}]`（按年切分）、`turnover_x`（年換手 = Σ|名目變動| / 平均權益 / 年數）、`n_trades`。

`autotrader/research/metrics.py`：`gate_check(dev_result, dev_result_1p5x, holdout_result) -> dict`——三門檻判定（1: 開發窗全成本為正；2: 成本×1.5 仍為正；3: holdout 為正；holdout_result 可為 None＝尚未動用，判定標記 pending），輸出含人讀摘要字串。

## 測試（必須覆蓋）

- funding 方向正確：多倉＋正費率 → 權益減少；空倉＋正費率 → 權益增加。
- cost model 等效換算：CostModel 等效費率數學正確；未提供 cost_model 時與舊行為 byte-level 一致。
- annual 切分：跨年合成資料，各年 return/max_dd 正確。
- gate_check：三種通過/失敗組合。

## 約束

- 既有測試不得修改且必須全綠（backward compat 是硬規格）。
- 不動 `autotrader/` 其他模組。
- commit 照 repo 風格；排除預先存在的未提交檔（config/config.yaml、scripts/_smoke_* 等）。
