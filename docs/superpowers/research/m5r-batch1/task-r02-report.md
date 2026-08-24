# Task R0-2 Report: 回測掛具研究擴充

Repo: `C:\Users\User\Desktop\python\autotrader`, branch `main`, commit `ee8382c`.

## What changed

- `autotrader/backtest.py`: `run_backtest` gained two new optional
  parameters (`funding_series`, `cost_model`), both `None` by default, plus
  a new `CostModel` dataclass and two private helpers (`_annual_breakdown`,
  `_turnover_x`). Result dict gained `annual`, `turnover_x`, `n_trades`,
  `total_funding_pnl`.
- `autotrader/research/metrics.py` (new): `gate_check(dev_result,
  dev_result_1p5x, holdout_result) -> dict`.
- `tests/test_backtest.py`: 3 pre-existing tests left byte-identical; 11
  new tests appended (funding direction x2 + negative-rate sign flip, cost
  model math + equivalence + fallback, annual breakdown x2, n_trades,
  turnover_x).
- `tests/test_research_metrics.py` (new): 4 tests covering gate_check's
  pass/fail/pending combinations.

No other file under `autotrader/` was touched.

## Design decisions / ambiguity resolutions

**Funding-account plumbing (the one place I touched a "private" attribute).**
The brief forbids modifying any other `autotrader/` module, but crediting
funding into the account's equity requires writing to `PaperAccount`'s
internal PnL state — there's no public setter for that (only `mark()` and
`rebalance()` mutate equity, and neither fits an external cash flow that
isn't tied to a price mark or a trade). I resolved this by having
`run_backtest` add the funding PnL directly to `account._realized` (and
bump `account.peak_equity` afterward, since that field *is* public and
`drawdown` depends on it staying current). This keeps `account.py`
unmodified per the constraint, but it does reach into a private attribute
from another module — flagging this explicitly since it's a deliberate
trade-off, not an oversight. Everything else (`account.positions`,
`account.equity`, `account.peak_equity`) is accessed only through the
public API.

**Funding timestamp alignment.** The brief says "費率在其時戳生效，用當時持倉名目計算"
(the rate takes effect at its own timestamp, computed from the notional
held at that time). Since position notional only changes at decision-bar
rebalances, I process pending funding events **inside the decision-interval
loop, right after `account.mark(marks)` and before that bar's own
strategy/risk/rebalance logic** — draining all funding events whose
timestamp is `<= bc.kline.start_ms`, in chronological order, using
whatever notional the account already holds for that symbol (i.e. the
notional set by the *previous* bar's rebalance, since this bar hasn't
traded yet). This means a funding settlement and a strategy's reaction to
it can happen within the same decision bar but funding always applies
first — matching how real exchanges settle funding as a discrete event a
bar's decision logic then reacts to, not the other way around.

**Cost model numbers vs. the brief's prose approximation.** The brief gives
exact constants (maker_ratio=0.70, maker_fee=0.02%, taker_fee=0.055%,
taker_slip=0.01%) and an exact formula, then separately states the result
is "~3.05bp". Plugging the exact constants into the exact formula gives
`0.7*0.0002 + 0.3*(0.00055+0.0001) = 0.000335` = **3.35bp**, not 3.05bp.
I implemented the formula and constants exactly as specified (both are
called out as frozen) and did not fudge either to hit the prose
approximation — I'm treating "~3.05bp" as an imprecise rounding in the
brief's prose rather than a spec value to reverse-engineer into. Flagging
this discrepancy explicitly; `test_cost_model_effective_fee_math` pins the
computed value to 0.000335 (3.35bp) as the source of truth. If 3.05bp was
actually intended, that would mean one of the four constants differs from
what's written verbatim in the brief.

**Annual `max_dd` peak baseline.** For each calendar year (UTC, derived
from `ts_ms`), `return_pct` is measured against the equity the account
*entered* that year with (prior year's closing equity, or `capital` for
the first year present in the curve). `max_dd` uses a **local peak that
resets to that same entering-equity value at the start of each year** —
so a drawdown that began in a prior year isn't double-counted into this
year, and a rally within the year can't retroactively "erase" a prior
year's dip. This is a reasonable, defensible convention but not the only
possible one (a global running peak carried across years is the other
common choice); the brief only says "按年切分" without specifying, so I
picked the one that makes each year's `max_dd` a self-contained answer to
"how bad did this specific year get." Documented in `_annual_breakdown`'s
docstring.

**`turnover_x` denominator.** `Σ|notional change|` accumulates from every
*executed* rebalance's `abs(delta)` (the same dollar amount the fee is
charged on) — not the account's own dust-filtered position diffs, since a
no-op rebalance (delta < $1, not a dust-flatten) never reaches `account.rebalance`
and correctly contributes 0. Average equity is the mean of `[capital] +
all equity_curve points`. Years is `(last_ts - first_ts) / (365.25 days)`
from the equity curve's own span. For very short backtests (days, not
years) this annualizes into large numbers by construction — that's
expected behavior of annualization, not a bug.

**`n_trades`.** Set equal to `n_rebalances` (both count only executed,
non-no-op rebalances). The brief lists them as separate result fields but
doesn't describe a different counting rule for `n_trades`, and I couldn't
find a principled distinction between "trade" and "rebalance" in this
account model (one rebalance call == one fill == one trade here), so I
made it an alias rather than invent a second definition.

## Test evidence

```
.venv\Scripts\python -m pytest tests/ -q
349 passed in 0.76s
```

All 349 tests pass, including the 3 pre-existing `test_backtest.py` tests
(`test_uptrend_backtest_profits`, `test_fees_reduce_return`,
`test_halt_stops_replay`) unmodified. The 14 new tests specifically
targeting this task's brief:

- `test_funding_long_positive_rate_reduces_equity` /
  `test_funding_short_positive_rate_increases_equity` /
  `test_funding_negative_rate_reverses_direction` — isolate the funding
  effect by diffing a funded vs. unfunded backtest run over flat-price data
  (a fixed-exposure test strategy holds a stable notional so the only
  source of equity change is the funding settlement); confirms exact sign
  and magnitude (`notional * rate`).
- `test_cost_model_effective_fee_math` — pins `CostModel().effective_fee`
  to the exact formula result (0.000335).
- `test_cost_model_equivalent_to_flat_fee` — a `CostModel` with
  `maker_ratio=1.0` collapses to a pure maker fee and produces an
  equity-curve-identical backtest to passing that same rate as `taker_fee`
  directly.
- `test_omitting_cost_model_matches_prior_taker_fee_behavior` — explicit
  `funding_series=None, cost_model=None` matches the old-style call with
  neither parameter passed.
- `test_annual_breakdown_cross_year` — direct unit test of
  `_annual_breakdown` with a hand-computed 2-year synthetic equity curve
  (2022: -10% return, 25% max_dd; 2023: +50% return, 0% max_dd).
- `test_annual_breakdown_present_in_backtest_result` — integration check
  that `run_backtest`'s `annual` key covers exactly the years present in
  its own `equity_curve`.
- `test_n_trades_matches_n_rebalances`, `test_turnover_x_positive_when_trades_occur`.
- `tests/test_research_metrics.py` (4 tests) — `gate_check` all-pass,
  fail-on-cost-stress (positive at base cost, negative at 1.5x), pending
  (holdout=None with gates 1+2 passing), and fail-on-dev-window (gates 1+2
  already fail, holdout untouched — reports FAIL, not PENDING, since the
  research protocol only spends the holdout after gates 1+2 clear).

## Concerns

- The `account._realized` private-attribute write (see above) is the one
  place this implementation reaches outside `backtest.py`'s own state to
  satisfy the "modify only backtest.py / research/metrics.py" constraint.
  If a future change to `PaperAccount`'s internals renames or restructures
  `_realized`, this will silently break (not a test failure at commit
  time, but worth knowing about). A cleaner long-term fix would be a
  public `PaperAccount.credit(amount)` method, which is out of scope here
  per the "don't touch other modules" constraint.
- The `~3.05bp` vs `3.35bp` discrepancy noted above — worth a sanity check
  with whoever wrote the brief in case one of the four constants was
  transcribed wrong.

## Fix round (coordinator review)

The review approved the task overall but raised one Important finding and
two Minor ones. The controller explicitly relaxed the "don't touch other
modules" constraint for exactly the Important finding, so `account.py` was
touched this round (nothing else in `autotrader/` besides it and
`backtest.py`).

**Important — replace the private-attribute write with a public method.**
Added `PaperAccount.credit(amount: float) -> None` in `autotrader/account.py`:
adds `amount` to `_realized` and then does `peak_equity = max(peak_equity,
equity)` — the exact same two operations `backtest.py` was previously doing
from outside the class (`account._realized += funding_pnl` +
`account.peak_equity = max(...)`). `backtest.py`'s funding-settlement block
now calls `account.credit(funding_pnl)` instead of touching `_realized`
directly; the manual `peak_equity` line there is gone since `credit()` owns
that invariant now. No other change to `account.py` — `mark()` and
`rebalance()` are untouched, and `credit()` doesn't touch positions or fees.

**Minor 1 — precise `funding_series` type.** `run_backtest`'s signature now
reads `funding_series: dict[str, list[tuple[int, float]]] | None = None`
(was the untyped `dict | None`).

**Minor 2 — `n_trades` comment.** Added an inline comment on the `n_trades`
line in the result dict: "Alias of n_rebalances: this account model
executes one fill per accepted rebalance, so 'number of trades' and 'number
of rebalances' count the same events."

**New test — `PaperAccount.credit()`** (`tests/test_account.py`, 3 tests):
- `test_credit_positive_flow_increases_equity_and_peak` — a positive credit
  on a flat account raises both equity and peak_equity by the same amount;
  drawdown stays 0.
- `test_credit_negative_flow_decreases_equity_without_moving_peak` — a
  negative credit lowers equity but leaves peak_equity at its prior value
  (no new high), producing the expected nonzero drawdown.
- `test_credit_drawdown_consistency_after_prior_gain` — after a price move
  raises equity/peak to 1100, a debit credit(-50) drops equity to 1050
  without moving the peak (drawdown = 50/1100), and a subsequent
  credit(+100) pushes equity past the old peak to a new peak of 1150 with
  drawdown back to 0. This is the case the Important finding specifically
  asked for: drawdown/peak stay internally consistent across a credit that
  crosses (and one that doesn't cross) the existing peak.

### Commands and output

```
.venv\Scripts\python -m pytest tests/test_backtest.py tests/test_account.py -v
```
26 passed (13 in test_backtest.py incl. the 3 pre-existing untouched tests,
13 in test_account.py incl. the 3 new credit() tests).

```
.venv\Scripts\python -m pytest tests/ -q
```
352 passed in 0.75s (up from the prior round's 349 -- +3 for the new
credit() tests; no regressions, no test modified except the pure addition
to test_account.py).

### Files changed this round

- `autotrader/account.py` — added `PaperAccount.credit()`.
- `autotrader/backtest.py` — funding-settlement block now calls
  `account.credit()`; `funding_series` type annotation tightened;
  `n_trades` comment added.
- `tests/test_account.py` — 3 new tests for `credit()`.

Excluded from the commit, as before: `config/config.yaml`,
`scripts/_smoke_*`, `scripts/_exchange_state.py`,
`scripts/_place_foreign_order.py` (pre-existing uncommitted files, not
part of this task).
