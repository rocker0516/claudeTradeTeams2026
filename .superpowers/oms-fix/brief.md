# OMS execution-layer fix — brief

Full diagnosis (READ IT FIRST): `C:\Users\User\Desktop\python\claudeTradeTeams\.superpowers\oms-diagnosis-2026-08-28.md`
Repo: `C:\Users\User\Desktop\python\autotrader` · python `.venv\Scripts\python.exe`

A live testnet trading daemon is RUNNING from this tree. Do not restart or kill it; the
operator handles that. Research-frozen numbers must not move.

## Order: C → B → A (land logging first so the next incident is not blind)

### Fix C — restore exception identity (5 sites)
`oms.py:1117` (converge_error), `oms.py:1238` (poll_error), `oms.py:1427` (reconcile_error),
`oms.py:952` (intent_uncertain), `bybit_private.py:170` (rest_call ok:false).
Replace the `str(e)` payload with `"error": repr(e), "error_type": type(e).__name__`.
Add `"traceback": traceback.format_exc(limit=5)` ONLY for the first N (N=3) occurrences per
(event, symbol) key — a 4843-event storm must not bloat the journal. Keep the existing
`_safe_alert` text human-readable.

### Fix B — stop synthesized "maintain position" targets from clobbering strategy intent
THE BUG: `risk.py:102-106` injects every silent-bar symbol holding a position into the
adjudicated dict with its CURRENT position notional. `adapter.py:222` publishes that via
`oms.set_target`, unconditionally overwriting `Oms.targets[symbol]` (`oms.py:726-727`).
Because the 3 symbols' 15m bars confirm ~0.3s apart and the converge loop sleeps 5s
(`oms.py:1149`), a real strategy target lives ~317ms and is destroyed before execution.
Net effect: the system can OPEN from flat but can NEVER flip, reduce, or close.

THE FIX: `adjudicate` must additionally report the set of symbols that were (a) synthesized
(i.e. NOT present in the caller's original `targets` dict) AND (b) emerged from adjudication
numerically unchanged from the injected position value. Call this the `passthrough` set.
`OmsAdapter.apply` must SKIP `oms.set_target` for passthrough symbols.

CRITICAL CONSTRAINT — do NOT change backtest/paper behavior:
In `run_backtest`/PaperAccount the synthesized target is NOT a no-op: `account.rebalance`
marks the held position to the current price (`cur_marked = notional * price/entry`) and
diffs against the nominal target, so price drift produces a real >$1 rebalance every bar.
That behavior is baked into the FROZEN c3 dev result (+48.1081% base / +35.6876% x1.5).
Therefore: the paper/backtest path MUST keep rebalancing passthrough symbols exactly as
today. Only the live `OmsAdapter` skips them. Design the signature change so every existing
caller keeps identical behavior unless it opts in.

A risk-MODIFIED synthesized target (e.g. clamped to 0 by a flatten rule, halved by dd_halve)
is NOT passthrough — it must still be published, or risk actions would stop reaching the OMS.
Test this explicitly.

### Fix A — cancel-path exception asymmetry + wedged pending orders
1. `oms.py:962-968` (cancel branch) and `oms.py:970-978` (replace_with_market branch) catch
   only `BybitError`; `asyncio.TimeoutError` escapes into the converge loop. Add a generic
   `except Exception as e:` to BOTH sites, journal `cancel_uncertain` with symbol,
   cancel_link_id, `repr(e)`, `type(e).__name__`, and return — symmetric with
   `_place_and_track` (`oms.py:944-953`), which already catches bare `Exception`.
2. Pending TTL: `_place_and_track` leaves `status="pending"` forever and its only resolver is
   the 60s poll backstop, which was also down. Drop an order from `_orders` when it has been
   `pending` longer than `3 * cfg.chase_deadline_sec` AND at least one successful
   `get_open_orders` has completed since it was created (so a dead-REST window cannot
   orphan-drop a live order). Re-derive state from exchange truth after dropping.
3. Per-symbol circuit breaker in `_converge_loop` (`oms.py:1109-1122`): after 5 consecutive
   converge_errors for the same symbol, back off that symbol to ~60s and fire ONE
   non-deduped alert. Reset the counter on any success.

## Verification (all mandatory, all FOREGROUND)
1. New unit tests for every fix above, including: passthrough skipped on the live adapter;
   risk-modified synthesized target still published; paper/backtest path unchanged;
   TimeoutError on cancel does not escape; pending TTL does not drop during a REST outage;
   breaker backs off then resets.
2. Full fast suite: `.venv\Scripts\python.exe -m pytest tests -q` (baseline 871 passed).
3. **c3 frozen-number regression (BLOCKING):**
   `.venv\Scripts\python.exe scripts\run_research.py --stage c --strategy c3 --window dev`
   must print base `+48.1081%` and x1.5 `+35.6876%`. ANY deviation = stop, do not commit,
   report BLOCKED with both numbers. This is the guard that the risk-layer change did not
   move research ground truth.

## Hard constraints
- Foreground only; no background execution or monitors.
- NEVER kill python processes (live daemon + recorders on this machine).
- Do not restart the daemon; do not place/cancel any exchange order; do not touch
  data/state/ or config/secrets.yaml.
- Commit to autotrader main. Separate commits per fix (C, B, A) are preferred.
