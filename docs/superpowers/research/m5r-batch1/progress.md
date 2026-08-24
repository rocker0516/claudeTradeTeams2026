# SDD ledger — plan: docs/superpowers/plans/2026-08-23-m5r-research-protocol.md

Working repo: C:\Users\User\Desktop\python\autotrader (main, per M1-M4 precedent)
Legacy data (read-only): C:\Users\User\Desktop\python\claudeTradeTeams\data\
v1 engineering reference (R0-1/R0-2 "同 v1"): .superpowers/sdd/2026-08-23-m5r-research-protocol-v1-reference.md
Pre-flight scan: clean. v2 governs; v1 H-series priors excluded from all judgment per v2 revision #1.
Pre-existing uncommitted in autotrader: config.yaml `mode: testnet` + scripts/_smoke_* (M4 testnet runtime state — leave untouched, exclude from commits).

Task R0-1: fix round 1/5 (metrics sort-before-resample + out-of-order test; commits 81b7ed6..4078ab4)
Task R0-1: minor (deferred): load_klines uses inclusive [start,end] bounds vs repo's half-open convention — documented in docstring, downstream consumers must know
Task R0-1: data facts: legacy metrics files are ~15m native cadence (not 5m as briefed); BTC/ETH/SOL metrics files verified strictly ascending; loader auto-detects spacing
Task R0-1: complete (commits 4404cb6..4078ab4, review clean; 335 tests)
Task R0-2: fix round 1/5 (PaperAccount.credit() public method replaces private _realized write + 2 minors; commits ee8382c..9fa3fdd)
Task R0-2: RULING: maker_mix frozen constants compute 3.35bp single-side (plan prose "~3.05bp" is arithmetic slip; constants govern). Stage A floor = 2×3.35 = 6.7bp.
Task R0-2: note: gate_check returns FAIL (not PENDING) when gates 1/2 fail regardless of holdout=None — documented interpretation
Task R0-2: complete (commits 4078ab4..9fa3fdd, review clean; 352 tests)
Task R0-3: implemented (commits 00d299b, af9d9f6, 90547d5); opus review → 1 Critical + 5 Important dispatched as fix round 1
Task R0-3: minor (deferred): capture_ratio sentinel 0.0 on zero/negative theoretical (gate-safe, reporting only); horizon_bars echoed in JSON for e2/e3 where inert; best-horizon arg-max is in-sample-selected (conservative direction, label it); E3-vs-E4 undefined-entry-ATR event-set mismatch first 95 bars; win_rate counts exact zeros as losses; S2 bucket-drop can make 前160根 non-contiguous over calendar time
Task R0-3: reviewer note (interpretation, not defect): S1/S4 level-trigger + cooldown ⇒ sustained regimes emit an event every 16 bars — event counts measure regime persistence; keep in mind when reading stage A event counts
Task R0-3: fix round 1/5 (6/6 addressed — dev-window bounds check, flag scoped to stage c, symbol universe in verdict, paired capture legs, REFUSED path, windowed metrics load; commits 90547d5..0a5097d)
Task R0-3: complete (commits 9fa3fdd..0a5097d, review clean; 434 tests)
Final whole-branch review (fable): NEEDS FIXES → fix wave (stage-B default horizon = stage-A best + horizon_source; capture_ratio non-positive-theoretical guard; HOLDOUT_END pinned 2026-08-31; commits 0a5097d..bf40a81) → scoped re-review: all ADDRESSED, 439 tests. R0 infra APPROVED FOR RESEARCH USE.
Final review triage of deferred minors: all stay deferred except capture_ratio ≤0 guard (fixed in wave). Note: zero-stage-A-event signal refuses all stage-b families (fails closed — moot, such a signal fails stage A anyway).

== STAGE A (dev window 2024-01-01..2025-12-31, 3 symbols, frozen specs, floor 6.7bp) ==
Stage A S1 (mean reversion): FAIL. Best horizon 24h avg 5.22bp < 6.7bp (cond_b/c ok at 24h). ~3200 events/symbol. JSON: a_s1_20260824_190626.json
Stage A S2 (breakout): PASS. Passing horizons: 4h (11.63bp), 24h (12.28bp), 48h (43.39bp), 72h (57.83bp). n=251-267/symbol. Note: ETH-driven (72h ETH +150bp vs SOL −14bp); SOL negative at 48/72h but cross-symbol avg + yearly-sign criteria met per frozen spec. JSON: a_s2_20260824_190633.json
Stage A S3 (top-trader ratio): FAIL. All horizons below floor; SOL strongly negative throughout (72h −83bp). JSON: a_s3_20260824_190644.json
Stage A S4 (crash rebound): FAIL. All horizons below floor; no horizon > 2.17bp avg. JSON: a_s4_20260824_190651.json
Stage A conclusion: only S2 advances to Stage B (E1-E5).

== STAGE B (S2, dev window, best horizon = 72h/288 bars, 774 events pooled) ==
S2×E1 fixed-72h:      capture 1.000, mean net +50.24bp, MAE 437/1325 (mean/p95), held 288 bars — PASS
S2×E2 exhaustion:     capture 2.496, mean net +126.99bp, MAE 667/1668, held avg 1611 bars (~16.8 days) — PASS
S2×E3 2.5ATR trail:   capture −0.018, mean net −0.90bp, held 23 bars — FAIL (trailing stop destroys the alpha)
S2×E4 2ATR+time:      capture 0.244, mean net +12.28bp, held 92 bars — FAIL
S2×E5 no-stop:        ≡E1 — PASS
Protocol conclusion (frozen rule): E5 beats both stop families → 「此進場不需要止損」. Best exit = E2 (signal exhaustion).
Interpretation notes for stage C: E2 holds ~17 days ⇒ heavy event overlap; stateful single-position-per-symbol strategy (breakout in / opposite-80-bar-cross out, i.e. turtle-structure) is the faithful composite. MAE is large (p95 >1300bp) — risk layer will matter. JSONs: b_s2_e{1..5}_20260824_1907*.json

== STAGE C (composite C1 = S2×E2, pre-registered 2026-08-24) ==
Task C-1: implemented (commits c2f4ad4, f72d734, f27025b; 452 tests). FIRST dev run (SUPERSEDED by fix round — kept for the record): base +6.8774%, ×1.5 +6.9788%, max_dd ~25.2%, turnover 10.8, n_trades 1277 — gates 1/2 nominally PASS BUT equity bit-identical 2024-05-03..2025-12-31: RiskManager dd_stop (0.25, no reset) permanently flattened the strategy 4 months in. PASS certifies 4 months + flat. METHODOLOGY ESCALATION to user pending.
Task C-1: opus review → Needs fixes. RULING: emit-on-change is the faithful reading of the frozen spec (hold position, no 3h re-truing); re-emit churn made n_trades 1277 vs 184 real transitions, fees measured drift-rebalancing not the strategy. Fix round 1 dispatched (emit-on-change + n_signal_transitions; MAXBARS insufficiency loud guard; real stage-c wiring smoke test; equality-semantics mirror; frozen-defaults pin; dead taker_fee arg; risk-rule evidence in JSON).
Task C-1: minor (deferred, live-path/testnet-slot blockers to fix BEFORE any testnet run): backfill warmup 800 bars < 161×12 needed (cold start silent ~20 days); CompositeC1._exposure not persisted in snapshot (restart flattens position); funding windowing keyed off module SYMBOLS not loaded keys.
Task C-1: reviewer context note: dd_halve is edge-latched and was being undone by re-emit each 3h (pre-existing EmaCross interaction too) — emit-on-change changes this interaction; dd_stop lock question escalated regardless.
Task C-1: fix round 1/5 (emit-on-change + n_signal_transitions; boundary-gap/insufficient-history loud counters; real stage-c wiring smoke; equality mirror; frozen-defaults pin; dead arg; first-dd_stop timestamp in JSON; commits f27025b..5117356)
Task C-1: complete (commits bf40a81..5117356, review clean; 457 tests)
C1 DEV RESULT (superseded by C-2 rerun; kept for record): base +10.3055% / ×1.5 +10.2110%, max_dd 25.17/25.20%, turnover_x 5.17, n_trades 33, n_signal_transitions 184, first dd_stop 2024-05-04T10:45Z. Gates 1/2 nominally PASS but account risk-locked flat 2024-05-04..2025-12-31 (dd_stop 0.25 no-reset silenced 151/184 transitions).
USER RULING (2026-08-24): 回測改用可重置 dd_stop — no-reset dd_stop is live-guardian semantics (human reset), not backtest-evaluation semantics; rerun dev both legs. PROTOCOL AMENDMENT recorded.
CONTROLLER IMPLEMENTATION RULING (mechanical necessity, logged): "recover to <15% dd" cannot fire while flat (equity frozen ⇒ dd frozen). Adopted episodic semantics instead: trigger at dd≥25% → flatten that bar + reset peak reference to current equity + re-arm immediately. Re-entry happens naturally at next signal transition (emit-on-change ⇒ built-in cooldown). Backward compat: new RiskParams field, default = old permanent behavior; only stage-c backtest opts in.
Task C-2: complete (commit 5117356..e6242fb, review Approved; 462 tests). Minor (deferred, cosmetic): same-bar dd_halt+dd_stop logs a spurious episode timestamp in an already-terminal scenario.
C1 (S2×E2) AUTHORITATIVE DEV RESULT under episodic dd_stop: base +0.2374% / ×1.5 −0.3470%, TRUE max_dd 36.20/36.41%, turnover_x 31.81, n_trades 207, n_signal_transitions 184, 3 dd_stop episodes (2024-05-04, 2024-10-25, 2025-10-12). Gate 1 PASS (barely), Gate 2 FAIL → COMBO C1 DEAD per protocol. Holdout untouched (no one-shot consumed).
PRE-REGISTERED COMBO #2 (2026-08-24, before any c2 run): composite c2 = S2 breakout entry × E1 fixed-horizon exit (288 bars = stage-A best 72h). Stateful translation: enter on 3h close breaking prior-160 extreme (long/short); hold exactly 288 15m bars then exit to flat; reverse breakout during hold flips and restarts the clock; when flat, any 3h boundary close breaking prior-160 extreme re-enters. No stop/TP (stage-B E5 ruling). Episodic dd_stop risk layer. All other frozen params identical to C1.
Task C-3: complete (commit e6242fb..1c176f4, opus review Approved; 469 tests; c1 refactor proven byte-identical by full-window replay)
C2 (S2×E1) DEV RESULT: base +54.3246% / ×1.5 +45.8753%, TRUE max_dd 23.69/23.81%, turnover_x 73.58, n_trades 457/462, n_signal_transitions 436 (218 round trips, all holds exactly 288 bars), 0 dd_stop episodes, 9 dd_halve firings. Gate 1 PASS, Gate 2 PASS. Holdout untouched.
C2 EVIDENTIAL-WEIGHT AUDIT (reviewer, independently re-derived): top-5 episodes = 67% of gross, top-10 = 108% (other 208 net negative); win rate 50.5%; long side +156bp/event (n=122) vs short −40bp (n=96); 2024 = +14,903bp vs 2025 = +274bp. Real, look-ahead-free, accounting reconciled — but small-n fat-tail long-2024-driven. Holdout (~65 episodes after 20-day warmup burn) ≈ low-power test. HOLDOUT ONE-SHOT DECISION → user.
Task C-3: minor (deferred): reverse-flip path zero real-data coverage; flip-on-horizon-bar tie favors flip (never fired); exit-bar breakout ignored until next boundary (conservative); warmup burns first ~20 days inside eval window; dd_halve/dd_stop can desync strategy _exposure from account (return-reducing, self-healing; matters for holdout interpretation)

== HOLDOUT LEDGER ENTRY (one-shot, user-authorized 2026-08-24 ~23:00) ==
C2 (S2×E1) HOLDOUT RUN (2026-01-01..2026-08-31, controller-executed with --i-understand-one-shot): total return −2.6790%, TRUE max_dd 36.2672%, turnover_x 72.87, n_trades 112, n_signal_transitions 111, 1 dd_stop episode (ts 1772055000000 ≈ 2026-02-25), fees 11.81, funding −0.27. GATE 3 FAIL → COMBO C2 DEAD. JSON: c_c2_20260824_230004.json
BATCH 1 TERMINAL: S1/S3/S4 dead at stage A; S2 passed A+B; combos S2×E2 (gate 2 FAIL) and S2×E1 (gate 3 FAIL) both dead. One holdout shot consumed (c2). Next per protocol: 覆盤 + pre-register batch 2.
Postmortem + batch-2 proposal written and committed (claudeTradeTeams 5e30b8d) — batch-2 specs PROPOSED, await user ratification before freezing/running.
Final C-range whole-branch review (opus): APPROVED, live-path provably unchanged (dd_stop_mode default permanent survives yaml merge; credit() has zero live callers; snapshot compat safe both ways). Final wave dispatched: I-3 config guard (reject episodic from config files), I-2 no-op-episode fix, minors (dead RISK_PARAMS, stale docstrings, entry>exit assertion).
TESTNET-SLOT PRECONDITIONS (widened per final review — must land before ANY composite gets a testnet slot): (1) backfill warmup 800 bars < 161×12 needed; (2) Strategy state persistence hook missing entirely — CompositeC1._exposure AND CompositeC2._entry_ts lost on restart (position stranded, horizon clock gone); (3) risk-flatten desync: emit-on-change strategy never re-trues after risk layer flattens (waits for next transition) — live design seam, not just research interpretation.
BATCH-2 PRECONDITIONS (must land before batch-2 numbers are read as evidence): no-op-episode fix (in final wave); warmup lead-in loading (stop burning first 20 days of eval window); label in-sample best-horizon selection in stage-B artifacts; win_rate zero-handling; E3/E4 event-set note if ATR exits reused; reverse-flip real-data coverage if flip logic reused.
