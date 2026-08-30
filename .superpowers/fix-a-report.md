# Fix A report — OMS exception-handling asymmetry (2026-08-28)

## Status: DONE, targeted tests green

## Files changed
- `autotrader/oms.py`
- `autotrader/config.py`
- `tests/test_oms_runtime.py`
- `tests/test_oms_error_journal.py`

(No changes to risk.py / adapter.py / main.py — those Fix B working-tree
changes were left untouched. Not committed.)

## What was implemented

### 1. Symmetric exception handling (`oms.py::_execute_intent`)
Added `except Exception as e:` to both the `cancel` branch and the
`replace_with_market` branch's `cancel_order` call, mirroring
`_place_and_track`'s existing generic handler. Both now journal a
`cancel_uncertain` event via the existing `error_fields(...)` helper (repr +
type + rationed traceback, not `str(e)`) with `symbol` and `cancel_link_id`.
The `replace_with_market` branch returns without attempting the market place
when the cancel's outcome is unknown (placing on top of a maybe-still-resting
order would risk an unintended extra position). Existing `except BybitError`
branches (→ `intent_failed` + alert) are unchanged and still checked first.

### 2. TTL for wedged "pending" orders
- `config.py`: new `Config.pending_order_ttl_sec: int = 240`, same pattern as
  `chase_deadline_sec`, with the tradeoff documented inline.
- `oms.py`: new pure function `pending_order_expired(status, created_ms,
  now_ms, ttl_sec)` (only ever True for `status == "pending"`), and a new
  `Oms._drop_expired_pending(symbol, now_ms)` method that sweeps
  `self._orders` for that symbol, deletes any expired-pending entry, and
  journals `pending_order_dropped_ttl` (symbol, order_link_id, age_ms,
  ttl_sec) plus a deduped alert. Wired into `_converge_symbol` as the very
  first thing it does each pass, so a ghost order is cleared before any
  decision logic runs, regardless of BBO availability.
- Tradeoff (documented in both config.py and the method's docstring):
  dropping the local state does not guarantee the exchange never got the
  order — if the place actually landed and only the response was lost, a
  duplicate is possible once the symbol is re-evaluated. The 240s default is
  comfortably above the poll backstop's own worst-case resolution window
  (~POLL_GRACE_MS + 2×60s poll cycles), so under normal operation the poll
  backstop resolves the order first and this TTL never fires — it only
  engages when REST is broadly unreachable, the same condition that caused
  the incident, where the alternative (retry every 5s pass forever) is worse.

### 3. Per-symbol backoff (verified absent, then implemented — minimal)
Confirmed no backoff/circuit-breaker existed; `_converge_loop` retried every
5s indefinitely regardless of consecutive failures. Added:
- Pure function `converge_error_backoff_sec(consecutive_errors, at=3,
  base_sec=15, cap_sec=300)`: 0 below the threshold, else exponential
  (`base * 2**(n - at)`, capped).
- `Oms.__init__`: two new dicts, `_consecutive_converge_errors` and
  `_converge_backoff_until_ms`.
- `_converge_loop`: computes one `pass_now_ms` per pass; skips a symbol
  entirely (no BBO/REST call, no journal entry) while inside its backoff
  window. On exception, increments the symbol's streak and — once it reaches
  `CONVERGE_ERROR_BACKOFF_AT` (3) — schedules the backoff window, journals
  `converge_backoff` (symbol, consecutive_errors, backoff_sec), and fires one
  deduped alert. On a clean pass, the streak and any scheduled backoff are
  cleared immediately.

## Targeted test results
```
.venv\Scripts\python.exe -m pytest tests/test_oms_core.py tests/test_oms_runtime.py tests/test_oms_error_journal.py tests/test_oms_fill_journal.py -q
152 passed
```
(`tests/test_oms.py` named in the brief doesn't exist in this repo; the
project's actual OMS test files are the four above — all run, all green.)

New tests added, TDD-first (written failing, then made pass):
- `test_oms_runtime.py`: 4 tests for `pending_order_expired`, 4 for
  `converge_error_backoff_sec` (pure-function level, same style as the
  existing `chase_deadline_passed` tests).
- `test_oms_error_journal.py`: `_execute_intent` cancel-timeout and
  replace-with-market-cancel-timeout tests (item 1), a BybitError-still-uses-
  intent_failed regression guard, `_drop_expired_pending` unit tests plus one
  `_converge_symbol` end-to-end sweep test (item 2), and two `_converge_loop`
  end-to-end backoff tests: engages-and-skips, and resets-after-success
  (item 3).

One existing test needed adjustment because item 3 changes real behavior it
implicitly depended on: `test_converge_error_traceback_is_rationed_...` used
to assume every one of N consecutive loop passes produces a `converge_error`;
with backoff now skipping passes inside the backoff window, that's no longer
true in real time. Fixed by fast-forwarding a fake clock between passes in
that test (documented inline) so it keeps testing traceback rationing in
isolation from the new backoff behavior — its assertions are otherwise
unchanged.

Also extended `_BoomPrivate` (the existing "everything times out" fake in
test_oms_error_journal.py) with a `get_instruments_info` stub, needed so the
backoff-reset test can drive one genuinely successful converge pass instead
of dying on an unrelated `AttributeError` before reaching the reset logic.

## Tradeoffs for the controller to adjudicate
1. **TTL default (240s) and duplicate-order risk**: this is a real,
   documented tradeoff, not a bug — dropping a pending order that actually
   reached the exchange can produce a duplicate on the next converge pass.
   Accepted because it only engages when REST is broadly down (same as the
   incident), and 240s is comfortably above the poll backstop's normal
   resolution window so it doesn't race a healthy system's own recovery
   path. Diagnosis's proposal additionally suggested gating the drop on "at
   least one successful `get_open_orders` in between" — NOT implemented
   (adds cross-loop state tracking beyond "smallest correct TTL" per the
   brief); flagging in case the controller wants that stronger guard instead
   of/in addition to the flat TTL.
2. **Backoff threshold/curve (3 failures, 15s base, 300s cap)**: chosen to
   match `ERROR_TRACEBACK_LIMIT` (3) and to land well under the poll loop's
   60s cadence at the low end while capping well below the incident's
   22-hour duration at the high end. No incident-specific data pins these
   exact numbers — they're a reasonable minimal default, easily tunable if
   the controller wants different pacing.
3. **`cancel_uncertain` after a swallowed exception**: like `intent_uncertain`
   before it, this does not track order fate — the next converge pass simply
   re-evaluates from current state. For `replace_with_market` specifically,
   the market leg is skipped this pass; the original order (if the cancel
   actually landed) is now unresolved locally until the next chase_deadline
   pass or the poll backstop reconciles it. Same shape as the pre-existing
   `intent_uncertain` design, not a new gap introduced here.
