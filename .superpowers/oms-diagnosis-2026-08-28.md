# OMS execution-layer diagnosis — M6 c3 testnet slot

Date: 2026-08-28 · Repo: `C:\Users\User\Desktop\python\autotrader` · READ-ONLY investigation

Two independent failures. **They do not share a root cause.** Failure B (the missed ETH flip)
is a pure logic bug in the decision→OMS target hand-off and would have happened on a perfectly
healthy network. Failure A (the 4843 SOLUSDT `converge_error`s) is an error-handling asymmetry
in the OMS that was *triggered* by a network fault. They share only one contributing factor:
`str(e)` logging that erased the exception type at five sites.

---

## Failure B — the ETHUSDT flip at 12:59:59 UTC never reached the OMS

### Verdict

**No order was ever placed, requested, or cancelled.** The flip target existed inside
`Oms.targets` for roughly **317 milliseconds** and was then overwritten by the *next symbol's*
decision bar with a "hold the current position" value, before the 5-second converge loop ever
looked at it.

### Proof (journal evidence, not inference)

- `data/journal/decision/2026-08-26.jsonl`
  - `12:59:59.716 ETHUSDT targets={'ETHUSDT': 339.34159502666665}` (LONG)
  - `13:00:00.033 BTCUSDT targets={}`  ← 317 ms later
  - `13:00:00.597 SOLUSDT targets={}`
- `data/journal/order/2026-08-26.jsonl`: between the `11:15:30` ETH fill and `14:00:00`
  (SOLUSDT) there is **not a single** `place_order` / `cancel_order` `rest_call`, no
  `intent_failed`, no `intent_uncertain`, no `converge_blocked_stale_bbo`.
- `data/journal/feed_raw.private/2026-08-26.jsonl`: no ETHUSDT `order` topic message at all
  between 11:15:30 and 14:00. The exchange never saw an order.
- **Seq arithmetic (independent confirmation that converge *ran* and chose `none`):**
  `_next_seq()` is consumed once per `_converge_symbol` call that reaches `oms.py:1066`.
  Order link ids: `at-oms-1787742900159-1` (11:15:00, seq 1), `at-oms-1787742930230-7`
  (11:15:30, seq 7), then SOLUSDT `…-1981` / `…-1983` / `…-1985` / `…-1987` at
  14:00:00/05/10/15 — **increments of exactly 2 per 5 s pass**, i.e. two symbols iterated per
  pass, ETHUSDT consuming one seq each pass and emitting nothing. `converge()` returns
  `action="none"` for ETHUSDT only when `diff == 0`, which requires the target to still be
  ≈ the position notional — i.e. still the *old* short target.

### Mechanism (file:line)

1. `main.py:438` — `targets = engine.on_bar(bc, view)`. On a bar where the strategy is silent
   this is `{}`.
2. `main.py:477` → `risk.py:102-106`:

   ```python
   work = {
       sym: targets.get(sym, positions.get(sym, 0.0))
       for sym in set(targets) | set(positions)
       if positions.get(sym, 0.0) != 0.0 or sym in targets
   }
   ```

   A symbol the strategy said nothing about, but that carries a nonzero position, is injected
   into the adjudicated dict with **its current position notional** ("maintain current
   position"). This is intentional so flatten rules can act on silent symbols — but it is
   emitted as a *target*, indistinguishable from a strategy-authored one.
3. `main.py:482` → `adapter.py:222` — `self.oms.set_target(sym, notional)`.
4. `oms.py:726-727` — `self.targets[symbol] = notional`, unconditional overwrite.
5. `oms.py:1149` — the converge loop sleeps **5 s** between passes, so any target whose
   lifetime is shorter than one pass is invisible to execution.

Because all three symbols' 15-minute bars confirm within ~1 s of each other, **every strategy
target for a symbol that already holds a position is destroyed by the very next symbol's
bar.**

### Reproduced with the project's own code (`.venv` run, read-only)

```
rm.adjudicate({}, {"ETHUSDT": -318.8679, ...}, 1017.95, 0.0019, 46.7, set(), False, False, {...})
  -> adjudicated: {'ETHUSDT': -318.8679}   verdicts: []
OmsAdapter.apply(...) -> SET_TARGET ETHUSDT -318.8679   # clobbers the +339.34 flip
converge(target=+339.34, pos=-0.13) -> place Buy 0.26   # what should have happened
converge(target=-340.19, pos=-0.13) -> none             # what actually happened, forever
```

Note `verdicts == []` — the clobber leaves no risk record, which is why the decision journal
looks innocent.

### Why 11:14:59 (ETH short) and 14:00:00 (SOL short) *did* work

Both were opened **from flat**. At 11:14:59 the account held no position, so the following BTC
bar produced `work == {}` and overwrote nothing. At 14:00:00 SOLUSDT was flat, so the
14:00:00.760 ETHUSDT bar re-targeted only ETHUSDT and left SOLUSDT alone — SOL's order went out
25 ms later. **The system can open from flat; it can never flip, reduce, or close via a new
strategy target.**

### Live consequence (still true as of 2026-08-28 03:45 UTC)

The exchange holds **ETHUSDT Sell 0.13** (`feed_raw.private/2026-08-28.jsonl`, 01:59:58) while
`data/state/paper_state.json` records strategy exposure `ETHUSDT: +1.0`. The position is
inverted relative to intent and, under this bug, unreachable: every decision bar re-pins the
OMS target to the current short's notional, so `diff == 0` forever.

### Minimal fix proposal (NOT implemented)

The "maintain current position" value must reach the *rules* without being published as a
target. Smallest correct change:

- `risk.py:102-107` — keep `work` as-is for rule evaluation, but track
  `synthesized = set(work) - set(targets)`, and after the rule pipeline compute
  `passthrough = {s for s in synthesized if out[s] == positions.get(s, 0.0)}` (synthesized
  symbols no rule actually changed).
- `risk.adjudicate` returns `(out, records, passthrough)`.
- `main.py:482` / `adapter.py:192-223` — `apply()` skips `set_target` for symbols in
  `passthrough`. Rule-modified synthesized symbols (kill / halt / dd flatten) still go
  through unchanged, so no protective behaviour is lost.

Defence in depth, worth doing alongside but not sufficient alone:

- `oms.py:726` — make `set_target` refuse to overwrite an existing target with a value that
  merely equals the current position notional.
- `adapter.py:222` — trigger an immediate converge pass for changed symbols instead of waiting
  up to 5 s (`oms.py:1149`), which removes the race window entirely.

---

## Failure A — 4843 SOLUSDT `converge_error`s, none for BTC/ETH

### Verdict

Every `converge_error` is **one failed `cancel_order` REST call** whose exception is not a
`BybitError` and therefore escapes `_execute_intent`. It is SOL-specific because SOLUSDT was
the only symbol holding a **wedged `"pending"` order** when the network died — it has nothing
to do with lot filters, `qty_step`, `min_qty`, Decimal conversion, an unconvergeable rounded
qty, a missing instrument filter, missing BBO, or division by zero. All of those were examined
(`oms_core.py:43-127`, `oms.py:549-568`, `oms.py:980-1000`) and are not implicated. In
particular the hypothesised `target_notional=0.0` / `position_qty_signed=-3.5` path does *not*
raise: `converge()` returns a clean `place Buy 3.5 reduce_only` intent for those inputs.

### Proof

`data/journal/order/*.jsonl`, `rest_call` op/ok counts vs `converge_error` counts:

| day | `cancel_order` ok=false | `converge_error` |
|---|---|---|
| 2026-08-26 | 489 | 489 |
| 2026-08-27 | 4354 | 4354 |

Exact 1:1, and `cancel_order` ok=true is 0 across the whole window.

Inter-arrival of `converge_error` on 8/27: **15 s (2816×) / 16 s (1516×)** = `asyncio.sleep(5)`
(`oms.py:1149`) + the 10 s aiohttp total timeout (`bybit_private.py:149,153`). One timed-out
cancel per pass, confirmed.

### The trigger chain (all timestamps 2026-08-26 UTC, from journals)

1. `20:01:12` — `poll_error` begins; `get_open_orders` / `get_positions` start timing out. REST
   is degrading **~2 h before** `converge_error` starts, and ~4 h before the stated outage
   window. The 60 s poll backstop — the only thing that can resolve a `pending` order — is
   already dead at this point.
2. `21:54:00` — a **foreign** fill closes the SOL short: `feed_raw.private` shows
   `ORD SOLUSDT orderLinkId="" Buy Filled 3.5 EC_NoError`, then `POS SOLUSDT size 0`.
   Journaled as `unknown_order_update` with `order_link_id: ""`. `Oms.positions["SOLUSDT"]`
   → `0.0` (`oms.py:766-772`), while `Oms.targets["SOLUSDT"]` still holds the short's notional.
3. `21:54:01.145` — converge computes `diff = -3.5` and issues a place:
   `at-oms-1787781241145-9909`.
4. `21:54:12` — `intent_uncertain {"action":"place","symbol":"SOLUSDT","error":""}`. The
   `place_order` POST timed out after ~11 s. Per `oms.py:925-935` and `oms.py:949-953` the
   `OrderState` is **deliberately left `status="pending"`**.
5. `oms.py:171` — `LIVE_STATUSES = frozenset({"pending", "open", "partial"})`, so
   `_open_order_for("SOLUSDT")` (`oms.py:905-909`) returns that ghost order on every pass.
6. `21:54:43` — first `converge_error`: `created_ms + 30 s` (`cfg.chase_deadline_sec`) plus one
   pass. `chase_deadline_passed` (`oms.py:570-574`) → True → `oms_core.py:196-210` returns
   `action="replace_with_market"`.
7. `oms.py:970-978` — the `replace_with_market` branch calls `cancel_order` inside a
   `try / except **BybitError**`. `asyncio.TimeoutError` is not a `BybitError`, so it propagates
   out of `_execute_intent` → out of `_converge_symbol` → is caught by the loop's last-resort
   handler at `oms.py:1112-1122` and journaled as `converge_error` with `str(e) == ""`.
8. The loop repeats every ~15 s for 22 h. It ended only because the **process restarted at
   2026-08-27 18:50:04** (`adopt_summary ours=0 foreign=0`, fresh `get_instruments_info`),
   clearing `_orders` and `targets`. The last `converge_error` is 18:35:30 — the old process
   died ~15 min before the restart.

### Why never BTCUSDT / ETHUSDT

- **BTCUSDT** was never in `Oms.targets` (no target, no position), so `_converge_loop`
  (`oms.py:1103`) never iterated it.
- **ETHUSDT** *was* in `targets`, but — because of Failure B — its target always equalled its
  own position notional, so `converge()` returned `action="none"` and **made no REST call at
  all**. No call, no exception. (The two failures interlock here: B is what kept ETH silent
  enough to stay out of A.)
- **SOLUSDT** was the only symbol reaching `_execute_intent` while REST was down, and it
  reached it on the one branch that is not exception-safe.

### The underlying asymmetry

`_place_and_track` (`oms.py:944-953`) catches `BybitError` **and** bare `Exception`, so *place*
failures are always swallowed and journaled quietly as `intent_uncertain`. `_execute_intent`'s
`cancel` branch (`oms.py:962-968`) and `replace_with_market` branch (`oms.py:970-978`) catch
only `BybitError`. **Only cancels can ever escape into the converge loop.**

### Minimal fix proposal (NOT implemented)

1. `oms.py:962-978` — add a generic `except Exception as e:` to both `cancel_order` call sites,
   journaling `cancel_uncertain` (symbol, `cancel_link_id`, `repr(e)`) and returning — symmetric
   with `_place_and_track`. This alone turns a 22-hour exception storm into a deduped warning.
2. **Age out `"pending"` orders.** `_place_and_track` leaves `status="pending"` indefinitely and
   the only resolver is the 60 s poll backstop (`oms.py:1160-1228`) — which was *also* failing.
   Add a pending TTL (e.g. `> 3 × chase_deadline_sec` with no exchange confirmation **and** at
   least one successful `get_open_orders` in between) after which the order is dropped from
   `_orders` and state is re-derived from exchange truth. Without this, one lost place response
   wedges a symbol indefinitely whenever the poll backstop is down too.
3. **Per-symbol circuit breaker in `_converge_loop`** (`oms.py:1109-1122`): after N consecutive
   `converge_error`s for the same symbol, back off exponentially to ~60 s and fire one
   non-deduped alert, instead of retrying every 15 s for a day.

---

## Failure C — the empty-exception source (`"error": ""`)

**Confirmed, not inferred.** `bybit_private.py:145-172` performs every REST call with
`aiohttp.ClientTimeout(total=10)` (lines 149, 153). On expiry aiohttp raises
`asyncio.TimeoutError`. Verified in this repo's own interpreter (`.venv/Scripts/python.exe`,
Python 3.10.11, aiohttp 3.14.3):

```
>>> repr(str(asyncio.TimeoutError()))
"''"
```

Corroborating evidence: the 15 s `converge_error` cadence = 5 s sleep + 10 s timeout, and the
`intent_uncertain` landed ~11 s after its own order-link-id timestamp. Both match the 10 s
budget. `ClientConnectorError` / `ClientOSError` carry non-empty messages, so they are excluded.
`bybit_private.py:167-172` journals `str(e)` and re-raises, which is why the `rest_call`
`ok:false` records are equally blank.

The type is lost at five sites, all using `str(e)`:

- `oms.py:1117` — `converge_error`
- `oms.py:1238` — `poll_error`
- `oms.py:1427` — `reconcile_error`
- `oms.py:952` — `intent_uncertain`
- `bybit_private.py:170` — `rest_call` `ok:false`

### Retry loop

Yes. `_converge_loop` (`oms.py:1097-1151`) is `while self._running: … await asyncio.sleep(5)`
with a per-symbol `try / except Exception` (`oms.py:1109-1122`) that swallows and continues.
No backoff, no consecutive-failure counter, no cap. `_order_poll_loop` (`oms.py:1229-1242`,
60 s) and `_reconcile_loop` (`oms.py:1418-1431`, 300 s) have the same shape — hence 1155
`poll_error` and 262 `reconcile_error` records over the same window.

### Minimal logging fix proposal (NOT implemented)

Replace `str(e)` with a structured triple at all five sites:

```python
"error": repr(e),
"error_type": type(e).__name__,
"traceback": traceback.format_exc(limit=5),
```

`repr(asyncio.TimeoutError())` is `TimeoutError()` — non-empty and diagnostic. Keep records
small: `repr` + `error_type` suffice for triage; gate the traceback behind "first N occurrences
per dedup key" so a 4843-event storm does not bloat the journal.

---

## What I could NOT determine from the available evidence

1. **Who placed the 21:54:00 foreign SOLUSDT Buy 3.5.** It arrives with `orderLinkId: ""` and
   `EC_NoError`, so it is not an OMS order and not visibly a liquidation. Untracked scripts
   exist in the repo (`scripts/_close_all_testnet.py`, `scripts/_place_foreign_order.py`) and
   are plausible sources, but nothing in the journals attributes it. This matters: it is what
   created the target/position divergence that armed the wedge.
2. **Whether `at-oms-1787781241145-9909` ever existed on the exchange.** The place response was
   lost. `adopt_summary ours=0 foreign=0` at the 18:50 restart says it was not resting *then*,
   but that is 21 h later and the poll backstop was down throughout. I cannot tell whether it
   was rejected, never sent, or briefly lived and was cancelled.
3. **The exact `poll_error` / `reconcile_error` exception types.** Almost certainly the same
   `asyncio.TimeoutError`, but with `str(e) == ""` and no type recorded I cannot distinguish a
   timeout from, say, a JSON-decode failure on a captive-portal error page. Same for the two
   `place_order ok=false` records on 8/26.
4. **Why the daemon stopped at 2026-08-27 18:35:30 and restarted at 18:50:04.** No `system`
   journal record explains it (operator restart vs crash vs supervisor). If it crashed, the
   traceback went to stderr, which is not journaled.
5. **Whether the surviving ETH short is still what the strategy wants.** State says `+1.0`
   since `entry_ts 1787748300000`; whether the c3 horizon exit has since fired is a strategy
   question this investigation did not evaluate.
6. **The 13 `unknown_order_update` records with `m6-flatten-*` link ids (8/26 01:43–01:46).**
   Manual/operator flatten orders from outside the OMS. Not analysed further, but they are why
   the account and the strategy diverged earlier that day.

---

## Ordering note for whoever fixes this

Fix **B first**. Until the target-clobber is fixed, the OMS cannot act on any strategy intent
for a symbol that already holds a position, so fixing A alone would only make a broken system
fail more quietly. A's item 1 (the missing `except Exception`) is a two-line change and can ride
along in the same pass. The logging fix (C) should land before either, since without it the next
incident is just as blind.
