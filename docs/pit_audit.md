# Point-in-Time Data Audit

_Mentor requirement: backdated scans must not read today's snapshot —
every endpoint returns data as of the scan day, or the run carries look-ahead
bias and is excluded from performance claims._

Audit method: the UW MCP server's `tools/list` input schemas were probed
live (139 tools enumerated; the 10 wrapped endpoints inspected parameter by
parameter) on 2026-11-26. Verdicts below are ground truth from the server,
not documentation inference.

## Endpoint verdicts (as wrapped by `swarm/tools/uw_tools.py`)

| Tool | Date support in UW API | Wrapper exposes it? | Point-in-time? |
|---|---|---|---|
| `get_market_tide` | `date` | yes | **yes** |
| `get_flow_alerts` | `newer_than` / `older_than` | yes (Phase 9; was silently dropped) | **yes** |
| `get_dark_pool_trades` | `newer_than` / `older_than` | yes (Phase 9) | **yes** |
| `get_max_pain` | `date` | yes (Phase 9) | **yes — superseded by Massive `get_wall_map` (Phase 13)** |
| `get_gex_levels` | `date` | yes (Phase 9) | **yes — superseded by Massive `get_wall_map` (Phase 13)** |
| `get_recent_congress_trades` | `date` | yes (Phase 9) | **yes** |
| `get_upcoming_earnings` | `min_date` / `max_date` | yes (Phase 9; `min_date` was hardcoded to today) | **yes** |
| `get_market_state` | none (no params) | — | **no — current-only** |
| `get_options_chain` | `expiry` only, no as-of date | — | **no — current-only; IV evidence superseded by Massive `get_iv_snapshot` (Phase 13)** |
| `get_insider_activity_by_ticker` | none (ticker only) | — | **no — 30d lookback from today** |

**Phase 13 addition (`swarm/tools/massive_tools.py`, Advanced tier,
entitlement verified 2026-12-02):** `get_wall_map`, `get_iv_snapshot`, and
`get_open_interest` read Massive's exposure/Greeks/OI endpoints as of the
scan date — the dealer-positioning and IV evidence of record is now
fully dated. The current-only residue is three legs: `get_market_state`,
`get_options_chain`, and `get_insider_activity_by_ticker` — the UW
gex/max-pain/chain tools remain available only as current-state
cross-checks.

**Phase 19 addition (gate/fill pricing IV):** the gate's and the paper
fills' real EOD IV (`swarm/backtest/real_iv.py`) reads the SAME dated
analytics endpoint, reduced per (day, expiry) to the traded strike's row
— as-of by construction, no new current-only leg. Coverage limits
(pre-2022-09 rows, thin expiries, the 50k-row cap on long-listed
monthlies) are per-entry proxy fallbacks, never silent: each report
tallies its own `iv_source` and warns past 20% fallback
(`coverage_warning`).

## How as-of calling is enforced

- Every agent's task description carries the point-in-time discipline
  (`crew.TOOL_HINT`): pass the scan date to every dated tool
  (`date` / `date_param` / `newer_than` / `older_than` / `min_date`),
  and treat the three current-only tools as such.
- `get_upcoming_earnings` derives its window from `min_date` (+10 days),
  no longer from the wall clock.
- Wrapper argument forwarding is unit-tested (`tests/test_uw_tools.py`).

## Locked policy

1. **Performance claims come only from live-date scans** (scan date =
   the trading day the data describes). The paper book, rejection outcomes,
   and the learning loop consume live scans.
2. **The 2026-11-02 → 11-07 backfill scans are marked look-ahead-biased**
   and excluded from performance claims: they ran on one sitting-day's
   snapshot regardless of the stamped date. The two specs they produced
   (`2026-11-03_MU`, `2026-11-06_MU`) remain in the store as approved
   (immutable by the Phase 6.3 decision) but their evidence is
   contemporaneous-with-Nov-7, not as-of their stamped dates.
3. Backdated scans remain permitted for **volume/diagnostic purposes** but,
   post-Phase 9, seven of ten data legs are as-of correct; the three
   current-only tools (`market_state`, `options_chain`, `insider`) are
   unavoidable look-ahead legs and are declared in every such run.
4. The gate's backtests are point-in-time by construction (historical
   close series, entry stepped 5 trading days); the close cache refreshes
   when older than one trading day (Phase 8), so fills and marks never
   use a stale last bar.
5. **Market-closed dates are refused (Phase 12, shipped).** The earlier
   roadmap note about a holiday-calendar gap is closed:
   `swarm/market_calendar.py` guards scans against NYSE-closed holidays
   (the Thanksgiving 2026-11-26 near-miss was dodged manually; Christmas
   2026-12-24 would now be refused automatically).
