# FlowWolf — Current State

_Last updated: 2026-12-09. This file is the source of truth for what exists and
how it behaves. Any refactor must update it in the same change._

## Handoff — final stretch (as of Dec 9, 2026)

**Status:** both mentor review rounds are fully addressed (Phases 11–17);
the paper book is CLOSED — 2 trades, 2 expiry winners (position-once
+$392.82 on $407.16, ~+0.97 R; book-level +$780.78 with the backdated
duplicates noted). Test suite 176/176 green. Phases 18–19 (Dec 9) committed and pushed
`81aa3ed` — the gate approves the traded 7d profile only, and real
strike-anchored EOD IV is the gate+fill default. **Phase 20 (Dec 10,
user-directed) committed and pushed `8385b94`: the 2×-premium stop —
credit exits at min(2× entry credit, full width). Phase 22 (Dec 24,
mentor round 3) corrected its booking to the observed close capped at
the width — the honest `_stop2x` audits LOWER mean_R on the monthly
and recent profiles (MU 30d 0.249→0.178, SMTC 7d 0.061→0.017) and
REFUSE SMTC under the modern stack; MU holds (7d 0.137).** Committed
and pushed `8800342`. **Phase 23 (Dec 24, mentor round 3): the IB
activation gate counts position-once — 2/30, the MU triple is one
position — plus the counterfactual's week block (~six independent
weekly events; W49 alone −$2,968) — committed and pushed `2749051`,
187/187 green.**
**Write-up status (Dec 20): the program has NOT yet requested the
write-up (support staff confirmed); the send is expected the first week
of Jan 2027 — the assumed Dec 17–18 deadline was ours, not theirs. The
wrap-up landed Dec 20: both listed structures SETTLED as realized
winners (MU +2.29 pts/contract at the Dec 11 expiry; SMTC +1.40 at Dec
18 — spot 125.22, 39% above the short), and the final rejection counts
read 63 judged / 35 won / 55.6% (W49 2-of-18, W50 10-of-11).** Live
scans remain worth running through late December: any approved fill now
expires before the likely send date. **Phase 21 (Dec 20): the
prose-strike cap check (the mentor's last named code flag, closed) and
the `swarm.study reprice` CLI wiring — committed and pushed `9f65bed`,
185/185 green.**

**Remaining calendar (nothing else needs building):**

| When | What |
|---|---|
| Fri Dec 11 | `swarm.study reprice` — MU's listed structure settles |
| ~Dec 14 | `swarm.rejections mark` + `analyze` — Dec 1–3 kills mature; final §5 counts |
| Wed Dec 16 evening | Final mark; SMTC's listed view reported as-of ("unexpired at submission") |
| Dec 14–16 | Docx transcription from `docs/report_skeleton.md` — every section is written; only these three refreshes slot in |

**Read first:** the skeleton's compilation checklist (bottom of
`report_skeleton.md`) is the literal to-do list. `AGENTS.md` at the repo
root is the entry point for any new agent session — its "Conventions that
must not be lost" section is binding.

## Phase status

| Phase | Scope | Commit | Status |
|---|---|---|---|
| 1 | UW MCP client, pydantic models, LLM smoke (`swarm.main`) | `12909b4` | done |
| 2 | Prompts as `.md` config bricks, 3-stage crew, UW tool wrappers | `c93d5a1` / `9a91a67` | done |
| 3 | Backtest gate (archetype simulator) + crew wiring | `f16623c` | done |
| 4 | Paper executor, tracker, IB adapter stub, CLI | `66c1ac6` | done |
| 5 | Daily flow (`swarm/daily.py`) + learning loop (`swarm/learn.py`) | `f1d0a23` | done |
| 6 | Spec store (accumulate by `trade_id`), scout cap → prompt-native 5, scan CLI | `6db770d` | done |
| 6.1 | Funnel widening: 8 candidates, $100k premium floor, non-sweep block pass | `576a41c` | done |
| 6.2 | Kickoff retry on empty LLM responses; scout `expected_output` cap fix | `a82407f` | done |
| 6.3 | Approved-spec immutability in the spec store | `21b2f58` | done |
| 7 | Risk-budget strikes (mentor feedback): width capped to `max_risk_usd`, width-scaled net floor, budget sensitivity in gate reports | `44a4765` | done |
| 8 | Rejection log (mentor: track the skips) + close-cache refresh fix (stale-cache fill bug) | `711f5dd` | done |
| 9 | Point-in-time fixes (mentor: no look-ahead bias): date params exposed on all dated UW wrappers, scan-date discipline in every task, `docs/pit_audit.md` + locked policy | `980b143` | done |
| 10 | Baseline study (mentor: external backtester): Polygon real historical option quotes, mechanical flow rule, flow days vs ordinary days | `c3602bd` | done |
| 11 | Mentor corrections: rejection-log dedupe + grouped analysis; baseline stale-row filters + tail-risk disclosure; confidence floor enforced in code; stop semantics + expiry convention corrected in docs | `1f82b2a` → `94a5899` | done |
| 12 | Market-holiday guard (Massive calendar) + real listed IV on the reprice view (Advanced-tier entitlement verified) | `fc2b44a` | done |
| 13 | Massive-native evidence tools: dated wall map / IV snapshot / open interest for the dossier stage (two declared non-PIT legs superseded) | `47a9c5c` | done |
| 14 | IB bridge implemented (ib_insync): paper-only guard, transmit gate (≥30 closed + env flag), dry-run validated on the live paper account | `31dbc64` | done |
| 14.1 | Tracker hardening: `mark_all` tolerates foreign files in `data/orders/` (dry-run evidence regression); evidence moved to `data/orders/dryrun/` | `985453b` | done |
| 15 | Baseline per-ticker edge persistence (analysis becomes a committed artifact) | `72113ab` | done |
| 16 | Real EOD IV as an opt-in gate mode; side-by-side audits for the live specs (proxy default unchanged) | `923a474` | done |
| 17 | Mentor round 2: IB combo-direction fix (debit-mirror legs + SELL order — the 201 was our construction bug, not account policy); what-if retry ACCEPTED Dec 8 (construction verified; margin preview unavailable account-wide, sentinel documented) | `3d001cd` | done |
| 18 | Gate approves on the TRADED 7d profile only (mentor-flagged either-leg flaw closed); the 30d profile becomes a diagnostic; re-litigation under the proxy: both live specs still pass 7d (0.133 / 0.059) | `81aa3ed` | done |
| 19 | Real strike-anchored EOD IV as gate AND fill default: 3-rung ladder (`strike_real` → `atm_real` → `proxy_fallback`), ±2-grid-step anchor tolerance (study's `strike_step`), strikes picked before the IV lookup, 3-key `iv_source` + `coverage_warning` >20%, `GATE_REAL_IV=0` proxy escape hatch, executor threading (`OrderRecord.iv_source`, `fill_approved` wires `entry_iv_for`), audit CLI `python -m swarm.backtest.real_iv <id>\|--all` → `<id>_skewiv.json`. Skew audits (Dec 9): at the strike anchor both live specs pass 7d again — MU 0.126 / SMTC 0.061 (vs 0.047 / 0.040 at the Phase 16 ATM anchor) — the 7d verdict at real IV is anchor-dependent and stated with audit numbers, not argued; SMTC carries `coverage_warning` (8/483 strike_real, effectively ATM-basis) | `81aa3ed` | done |
| 20 | The 2×-premium stop shipped: credit stop at `min(2× entry net, full width)` — thin credits exit at −1× credit, rich credits keep the width stop; level-based pnl, split kinds `stopped_2x`/`stopped_width` into `exit_kind`, `stop_mult=None` legacy pin (no env flag), `stop_rule` key in every gate report, audit CLI `--suffix` (`<id>_stop2x.json` evidence). Stop audits (Dec 10, level booking): the tail clips (min_r −0.895/−0.799 off −1.0), win_rate gives back ~10pts, mean_R RISES on every profile (MU 7d 0.126→0.133, SMTC 0.061→0.110) — both live specs remain approved — **superseded by Phase 22's gap booking: the level numbers overstated the stop (see row 22)** | `8385b94` | done |
| 21 | Prose-strike cap validation (the mentor's cap flag, closed): `models.prose_cap_violations` parses the chair's spread prose (sell/buy + put/call legs; stated debit, (width − stated credit)×100, width-only when unstated) and `fill_approved` refuses specs whose described risk exceeds `max_risk_usd` — the confidence-floor precedent; `chair.md` now requires strikes + premium in the prose. Retrospective: both live specs fail width-only ($500 vs their $300 fields — premiums never stated; the listed view priced $270/$360), 11-06 fits exactly at its $300. Also: the documented `swarm.study reprice` subcommand wired at last (argparse had never registered it since Phase 12) | `9f65bed` | done |
| 22 | Mentor round 3 — gap booking: credit stops book the OBSERVED close-out cost capped at the width (`pnl = net − min(value, net + risk)`); a gap through the stop books the gap, never worse than the total loss; the width stop books identically to legacy so every legacy/counterfactual number stands. `_stop2x` audits re-run under the honest booking: the Phase 20 level-booking had overstated the stop — the true effect LOWERS mean_R on the monthly and recent profiles (MU 30d 0.249→0.178, MU 7d-recent 0.224→0.044, SMTC 7d 0.061→0.017), MU's 7d headline holds 0.137, and **SMTC's approval flips to a REFUSAL** under the full modern stack. The wrong "mean_R rises on every profile" claim corrected in every living doc | `8800342` | done |
| 23 | Mentor round 3 — the IB activation gate counts position-once: `activation_state` reads the order records (not summary.json's raw `closed` count, which triple-counts the MU position) and dedupes closed records by (entry_date, underlying) — the repo's position-once convention; the book stands at 2/30. Foreign files tolerated (Phase 14.1); `ORDERS_DIR` becomes the third tmpdir-patch binding (paper, tracker, ib_adapter — the decisions gotcha is updated). Also cleans the module header's stale "built but not yet verified" line (superseded by the Dec 8 retry result below it) | `2749051` | done |

Test suite: `./.venv/bin/python -m unittest discover -s tests` — **187 tests, all green**
(33 learn/paper [19 + 6 Phase 19 resolver pins + 1 Phase 20 stopped_2x
tracker pin + 7 Phase 21 prose-cap pins] + 26 gate [15 + 3 Phase 18
hold-period pins + 8 Phase 20/22 stop-semantics pins — the Phase 22
gap-booking rework replaced the level-booking pins] + 20 specstore + 14
rejections + 10 uw_tools + 8 massive_tools + 35 study [33 + 2 Phase 21
CLI dispatch pins] + 8 market_calendar + 9 ib_adapter [8 + the Phase 23
position-once gate pins] + 24 real_iv
[Phases 16→19: the Phase 16 2-key `iv_source` pins were superseded by the
3-rung ladder, like test_paper.py moved in Phase 7; every other
pre-existing test is unmodified; test_paper's shared fixtures were
extracted to a method-free `_PaperFixtures` base so each test runs once]).

## Module map (as of Phase 6)

- `swarm/models.py` — **new row (Phase 21).** The strict data contract
  (`TradeSpec`, `Strategy`, `SpecStatus` — the only thing downstream
  trusts; an LLM cannot hand the executor anything that is not a valid
  TradeSpec) plus `prose_cap_violations(spec)`: the prose-strike cap
  check that closes the mentor's cap flag — parses the chair's spread
  language (one sold + one bought option leg: "sell the $595 put and
  buy the $590 put"), charges the stated debit, (width − stated
  credit), or the conservative width-only bound when no premium is
  stated, and returns one message per violating field. Pure string
  work, import-light; enforced in `fill_approved` (Phase 21).
- `swarm/specstore.py` — **new (Phase 6).** Owns `data/specs/trade_specs.json`
  as an accumulating store: `save_merged(new)` upserts by `trade_id` (new ids
  append; a re-scan of the same date+ticker replaces the older record; an
  empty scan never discards history). Records without `trade_id` (e.g. the
  chair's empty-day object) are dropped on load. **Phase 6.3:** a stored
  record with `backtest_gate == "approved"` is immutable — a newer same-id
  record is discarded (first approval wins; duplicate ids within a batch
  keep the first; pending/rejected records stay replaceable; blockers are
  reported on stderr). Import-light on purpose:
  tests must not import `swarm.crew` (it spawns the UW MCP server at import).
- `swarm/rejections.py` — **new (Phase 8).** Rejection log: every scanned
  candidate that does NOT become a spec is recorded (`rejection_id` =
  date_ticker) with the first fatal stage (`dossier_floor` / `skeptic_kill`
  / `chair`), dossier score, verdict, and reasoning — parsed from the
  mandated DOSSIER/SKEPTIC blocks stage B already produces (no extra LLM/UW
  cost). `update_outcomes(uw)` fills the forward 7-trading-day return from
  the gate's close series (point-in-time by construction). Accumulates
  upsert-by-id like the spec store; wired into `run_scan` (records) and
  `swarm.daily` (auto-marks outcomes; report key `rejections_marked`).
  CLI: `python -m swarm.rejections list | mark | backfill` — the
  transcript backfill reconstructed 38 records across 9 scan dates,
  27 with outcomes.
- `swarm/crew.py` — `run_scan(day)`: stage A (regime → scout, one crew), stage B
  per-candidate (dossier → skeptic, capped by `MAX_CANDIDATES=8`), stage C chair
  → JSON specs. Persists every stage transcript to `reports/raw/<date>_<stage>.txt`,
  persists gated specs via `specstore.save_merged` (ungated merge first so a
  gate crash cannot lose the scan, then the gated merge replaces the same
  `trade_id`s). Returns dict with `candidates`, `n_specs`, `specs`,
  `empty_day`, `summary`. Weekend (`weekday() >= 5`) early-returns without
  touching files or LLM. Chair description appends `chair_calibration()`
  output when non-empty (`swarm/learn.py`, imported at module top — no cycle).
  **Phase 6 changes:** the in-code "keep it to 3 candidates" scout cap is
  removed — the prompt's candidate cap governs (AT MOST 8 since Phase 6.1:
  `min_premium=100000` + a non-sweep ask-side block pass in `flow_scout.md`,
  `MAX_CANDIDATES=8` in code, AT MOST 8 specs in `chair.md`);
  **Phase 6.2:** every crew kickoff goes through `_kickoff(build)` which
  retries up to `KICKOFF_ATTEMPTS=3` times on the provider's transient
  empty completions (`ValueError: Invalid response from LLM call - None or
  empty.`), building a fresh `Crew` per attempt; the scout task's
  `expected_output` no longer says "at most 3 ranked candidates" (a
  leftover from the original 3-cap that silently pinned every scan to
  3 candidates); `SPEC_FILE` is now a re-export of
  `specstore.SPEC_FILE` (same absolute path; `daily.py` reads `crew.SPEC_FILE`);
  scan-only CLI `main(argv)` accepts an optional `YYYY-MM-DD` date
  (`python -m swarm.crew [date]`) and prints `total_specs` (accumulated count).
  **Phase 19 note:** the `gate_spec(sp, uw)` call now defaults to real
  strike-anchored IV (env flag) — a scan that produces specs spends the
  batched, cached Massive analytics pulls per ticker; heavy only on the
  first run after a close-cache refresh, free afterwards.
- `swarm/paper.py` — CLI (`execute`, `mark`). **Phase 5 change:** the fill loop
  was extracted into `fill_approved(specs, uw) -> (filled_ids, skipped_entries)`
  which validates each approved spec via `TradeSpec.model_validate`, stamps
  `sp["status"] = "executed"` on success, and catches per-spec failures so one
  bad fill cannot abort the rest. `cmd_execute` is now a thin wrapper.
  **Phase 19:** `fill_approved(specs, uw, iv_resolver=None)` wires
  `real_iv.entry_iv_for` when no resolver is given and the mode is active
  (`GATE_REAL_IV != "0"`, the default) — fills price at the gate's own IV
  basis; mode off keeps the legacy proxy fills byte-identically.
  **Phase 21:** after the confidence floor, `fill_approved` refuses any
  spec whose prose structure exceeds the cap
  (`models.prose_cap_violations` — the mentor's cap flag, closed at the
  same enforcement point as the Phase 11 floor; the executed records
  predate the rule, noted not rewritten).
  Note: `paper.SPEC_FILE` is cwd-relative (`data/specs/trade_specs.json`),
  identical to `crew.SPEC_FILE` when run from the repo root.
- `swarm/daily.py` — `run_day(day)` = `run_scan` → read
  `crew.SPEC_FILE` → `fill_approved` on pending approved specs → write specs
  back when filled → `mark_all` if any open order exists → JSON report dict
  (`date`, `weekend`, `scan`, `total_specs`, `filled`, `fill_errors`, `book`;
  `total_specs` is the accumulated spec count after the scan). CLI:
  `./.venv/bin/python -m swarm.daily [YYYY-MM-DD]`. The `UWMCPClient` is
  created lazily (each instance spawns an MCP server process).
- `swarm/learn.py` — **new.** `chair_calibration(summary_path=None)` reads
  `data/pnl/summary.json` (`SUMMARY_PATH`, cwd-relative). Pure/deterministic,
  no LLM. Rules in `docs/decisions.md`.
- `swarm/execute/paper.py` — `execute_paper`, `MULTIPLIER=100`,
  `MIN_CONTRACT_RISK_USD=25`, writes `data/orders/*.json`. **Phase 7:**
  strikes come from `_pick_strikes(..., spec.max_risk_usd)` — identical
  budget-capped geometry as the gate's simulation — and the degenerate-net
  floor is the gate's width-scaled default (no local override), so a
  gate-approved structure always funds inside the spec's cap.
  **Phase 19:** `execute_paper(spec, uw, dte=7, iv_resolver=None)` —
  with a resolver, the fill prices at Massive's real EOD IV through the
  gate's own ladder (one cached call; a miss prices the proxy and says
  so); without one the legacy proxy fill is byte-identical.
  `OrderRecord` gains `iv_source` (null = legacy proxy basis — the four
  closed records stay null and proxy-priced, noted not rewritten);
  `entry_iv` always stores the resolved level; the tracker keeps marking
  at the stored `entry_iv`, unchanged.
- `swarm/execute/tracker.py` — `mark_all(uw)` re-marks open records using the
  gate's close logic, closes on stop/expiry, writes `data/pnl/summary.json`
  with keys `tracked, open, closed, realized_pnl_usd, open_committed_risk_usd,
  win_rate, mean_r, records` (`win_rate`/`mean_r` are `None` until ≥ 1 closed).
  **Phase 20:** the close-membership tuple takes the split credit-stop
  kinds — `stopped_2x` / `stopped_width` flow verbatim into `exit_kind`
  (debits keep the plain `stopped`); the four closed records are all
  `expiry`, so no historical record is touched.
- `swarm/execute/ib_adapter.py` — **Phase 14: implemented (was a stub).**
  IB bridge on `ib_insync` (IBridgePy 23.1.12 rejected by the current
  gateway's minimum-version enforcement, errorCode 977, observed
  2026-12-03 — evidence in the IBridgePy Log; the integration contract
  is unchanged). Safety model: `_connect()` refuses non-DU (non-paper)
  accounts; `execute_real()` raises unless the activation gate holds
  (≥ 30 closed paper POSITIONS **and** `IB_TRANSMIT=1` — Phase 23,
  mentor round 3: counted position-once, the order records deduped by
  (entry_date, underlying), so the three MU records are ONE position;
  summary.json's raw record count, which triple-counts MU, is no
  longer the gate's source; the book stands at 2/30); the deliverable is
  `dry-run`, which builds the chair's listed spread as a real BAG combo,
  resolves both legs' conIds on IB, and requests a what-if margin check —
  nothing is ever transmitted. Live evidence 2026-12-03 (paper account
  DUR235755): all four legs qualified (MU 595/590 conIds 948163132 /
  940452800; SMTC 90/85 744982703 / 744982653); the what-if margin call
  was refused with error 201 — first recorded as an account policy,
  then diagnosed by the mentor (Phase 17) as OUR construction bug: a
  SELL order over sell-structured legs nets to a guaranteed-loss
  structure, exactly what IB's error names. **The Dec 8 retry was
  ACCEPTED — construction verified per the mentor's bar — and its
  output is committed evidence (mentor round 3, Dec 24):
  `data/orders/dryrun/2026-12-08_retry_{MU,SMTC}.json` (what-if error
  null; margin preview DBL_MAX, unavailable account-wide), alongside
  the Dec 3 error files it answers.** **Phase 14.1:** the
  evidence files live under `data/orders/dryrun/` (outside the tracker's
  order glob) and `mark_all` tolerates foreign files — regression-tested.
  CLI:
  `python -m swarm.execute.ib_adapter status | dry-run <id> | orders`.
- `swarm/backtest/gate.py` — `gate_spec`: **Phase 18 — approval requires
  the TRADED 7d profile** (`gate_pass == 7d_pass`: `n ≥ 30, win_rate ≥
  0.30, mean_R ≥ 0.05`); the 30d profile stays in the report as a
  diagnostic and approves nothing. Hard-reject `net ≤ max(0.25 pt, 10%
  of width)` or `risk ≤ 0`. **Phase 19 — real strike-anchored EOD IV is
  the DEFAULT:** `run_gate` builds the `real_iv` lookup itself when none
  is passed and `GATE_REAL_IV != "0"` (contract_type follows the
  strategy's direction), `simulate_archetype` picks strikes BEFORE the
  IV lookup so the anchor is the traded short strike (the long strike
  for longs), and reports carry the 3-key `iv_source` tally plus a
  `coverage_warning` when >20% of priced entries fall back past the
  strike. Without a lookup (escape hatch) the report has NO `iv_source`
  key: byte-identical to the pre-Phase-19 proxy default. **Exits
  (Phase 20 — the 2× premium stop shipped):** a credit position stops
  when the close-out cost reaches `min(CREDIT_STOP_MULT × entry net,
  full width)` — a thin credit exits at −1× its credit, a rich credit
   (2× net ≥ width) keeps the total-loss width stop; **Phase 22 (mentor
   round 3): pnl books the OBSERVED close-out cost, capped at the
   width** — a gap through the stop books the gap, never worse than the
   total loss; the width stop books identically to legacy, so all
   legacy/counterfactual numbers stand; split kinds `stopped_2x` /
   `stopped_width` flow into `exit_kind` (debits keep the plain
   `stopped` and their 2%-of-entry rule); `stop_mult=None` restores the
   legacy width-only rule (pre-Phase-20 the stop fired only at full
   width — effectively hold-to-expiry, the Phase 11 mentor correction
   this resolves); every gate report carries a `stop_rule` key stating
   its own exit semantics. Evidence: `<id>_stop2x.json` side-by-sides
   under the honest booking — the stop trades ~8–10pts of win_rate for
   tail protection on the weekly headline (MU 7d 0.137) but LOWERS
   mean_R on the monthly and recent profiles (MU 30d 0.249 → 0.178,
   MU 7d-recent 0.224 → 0.044, SMTC 7d 0.061 → 0.017) — **SMTC's
   approval flips to a REFUSAL under the full modern stack; MU alone
   remains approved.** (The pre-Phase-22 level-booked audits — git
   history, commit `8385b94` — had overstated the stop's benefit; the
   earlier "mean_R rises on every profile" claim was that artifact.)
  risk-budget-aware — `_pick_strikes(spot, direction, dte, max_risk_usd)`
  sizes width `min(geometric, floor(cap×0.8/100))` pts, min 1 pt;
  `gate_spec` threads the spec's `max_risk_usd` through `run_gate →
  evaluate → simulate_archetype` so the backtest simulates the exact
  fillable structure; `run_gate` adds a `risk_budget` block (cap, width
  rule, legacy-geometry budget at latest close) when a budget is given.
  `max_risk_usd=None` keeps the legacy geometry. **Phase 8:** the close
  cache refreshes when its newest bar is more than one calendar day old
  (`_should_refresh`) — the MU cache written 2026-11-07 had silently
  frozen fills and marks at the 11-06 close; the three corrupt MU fills
  were re-executed at the true 11-25 close after the fix. **Phase 16
  (opt-in):** `simulate_archetype / evaluate / run_gate / gate_spec`
  accept `iv_lookup` — real EOD ATM IV per entry with per-entry proxy
  fallback, tallied in the report's `iv_source {real, proxy_fallback}`
  ONLY when a lookup is given (no lookup → no key, byte-identical
  default), and `gate_spec(..., audit_suffix=...)` writes side-by-side
  audits (`<trade_id>_realiv.json`) without overwriting the originals.
- `swarm/backtest/real_iv.py` — **new (Phase 16), REWORKED (Phase 19) into
  the pricing basis of record.** `mode_active()`: `GATE_REAL_IV=0` is the
  byte-identical proxy escape hatch; anything else (incl. unset) keeps
  real IV on. `build_iv_map(ticker, days, dte_list, contract_type)` pulls
  Massive's historical Greeks & IV endpoint (`/options/v1/analytics`) ONCE
  PER DISTINCT expiry (`next_expiry(day, dte)` across the days — batched,
  never per-day; every response cached through the shared study client)
  and reduces each date to `{"atm": iv, "strikes": {strike: iv}}` — the
  ATM row (over ALL usable rows) plus every usable row inside the
  `[0.90, 1.10] × underlying` band the traded geometry lives in.
  `resolve_ladder(entry, ticker, strike)` is the pure 3-rung reducer:
  nearest band row within `ANCHOR_GRID_STEPS=2` grid steps (grid from the
  study's `contracts.strike_step`) → `strike_real`; else the ATM row →
  `atm_real`; no data → None (the gate/fill prices the proxy and records
  `proxy_fallback`). `iv_lookup_for(...)` wraps the map into the gate's
  strike-aware `lookup(day, dte, strike)`; `entry_iv_for(...)` is the
  fill engine's single-entry resolver (one cached call per fill, the same
  ladder). Days with no rows (pre-2022-09 coverage, thin expiries, and
  long-listed monthlies whose single-expiry response hits Massive's 50k
  -row cap — e.g. the 2026-12-18 monthly, truncated past 2026-09-02)
  fall back per-entry, tallied in `iv_source`, warned past 20%
  (`coverage_warning`) — never silently. Audit CLI: `python -m
  swarm.backtest.real_iv <id>|--all [--suffix S]` re-gates stored specs
  with an explicit strike-aware lookup and the current-default exit
  rule, writing `<id><S>.json` side-by-side (spec store untouched);
  default suffix `_skewiv` (Phase 19), `_stop2x` the Phase 20
  convention. Evidence: `2026-11-25_{MU,SMTC}_realiv.json` (Phase 16
  ATM-only), `_skewiv.json` (Phase 19 strike-anchored), `_stop2x.json`
  (Phase 20, the 2× stop on top); originals and approved records
  immutable.
- `swarm/prompts/` — `chair.md`, `regime_analyst.md`, `flow_scout.md`,
  `dossier_analyst.md`, `skeptic.md` loaded via `prompts.load(name)`
  (`resources.files("swarm.prompts")`).
- `swarm/market_calendar.py` — **new (Phase 12).** Market-closed guard:
  `closed_dates()` from Massive's `/v1/marketstatus/upcoming` (cached via
  the study client); `run_scan` refuses holiday dates exactly like
  weekends, spending no LLM/UW. Early-close days remain trading days.
  Forward-looking only — the PIT policy already excludes backdated runs.
- `swarm/study/` — **new (Phase 10).** The baseline study (mentor
  requirement: an external backtester using real historical option quotes
  that accepts our own signal dates, comparing flow days against ordinary
  days over years of history):
  - `client.py` — Polygon/Massive REST client, key via `.env`
    (`POLYGON_API_KEY`), every response cached under
    `data/study/cache/` (resumable pulls), retries on 429/5xx and
    transport drops. Historical aggregates only — point-in-time by
    construction.
  - `contracts.py` — pure strike-grid helpers ($1 grid on index ETFs and
    sub-$200 names, $2.5/$5 above), Friday expiry selection, Polygon
    `O:SYMYYMMDD[C/P]NNNNNNNN` tickers.
  - `flow_rule.py` — mechanical flow signal: ATM call+put volume z-score
    vs the trailing 20 days (window excludes the scored day); volume only,
    no OI (historical OI needs a higher tier).
  - `replay.py` — the live pipeline's entry rule on real EOD closes
    (short 0.96×spot put spread on the real grid, width capped to the
    $300 budget, 7+ day expiry, expiry settle). Skips quotes-missing,
    degenerate, and unfundable structures — the gate's filters plus the
    executor's cap. Honest finding: high-priced names on $5 grids cannot
    fund a $300 spread at all (real chains list no narrower strikes);
    entries concentrate on $1/$2.5-grid names.
  - `report.py` — flow vs ordinary buckets (n, win rate, mean R, median R,
    deep-loss count) → `data/study/baseline.{json,md}`. **Phase 15:**
    `per_ticker_stats(entries)` (pure) splits bucket-tagged entries per
    ticker × bucket; `report(..., entries=...)` adds a `per_ticker` block
    (flow/ordinary stats + edge per name, edge None when a bucket is
    empty) and `markdown()` renders it as a second table, so the merge
    artifact `data/study/baseline_4y.{json,md}` persists the per-ticker
    edge analysis as a committed artifact instead of a raw-dump
    recomputation.
  - `reprice.py` — **Phase 12:** the chair's listed structures at real
    Polygon closes PLUS real entry/current IV and delta from the
    historical Greeks & IV endpoint, compared against the proxy book's
    1.15×-realized-vol entry IV (finding: the proxy ran 56.4 / 85.2 IV
    points hot at the two live entries).
  - CLI: `python -m swarm.study run --tickers SPY,QQQ,NVDA,TSLA,MU
    --start 2025-11-01 [--z 2.0] [--stride 1]`; **Phase 21:** the
    documented `python -m swarm.study reprice` subcommand is wired at
    last — argparse had never registered it (the docs had cited it
    since Phase 12; `python -m swarm.study.reprice` was the only
    working form).
- `swarm/tools/massive_tools.py` — **new (Phase 13).** CrewAI wrappers
  over the Advanced-tier Massive analytics endpoints (entitlement
  verified 2026-12-02), all date-parametered and point-in-time:
  `get_wall_map` (call/put walls, gamma flip, GEX, P/C ratio, dated),
  `get_iv_snapshot` (real EOD IV/delta/OI around the money, nearest
  weekly), `get_open_interest` (per-contract OI by strike). Responses
  cache via the shared study client; the client is lazy (import-safe).
  These supersede the current-only UW `get_gex_levels` / `get_max_pain` /
  `get_options_chain` legs for positioning and IV evidence — every agent
  carries both tool sets (`crew.TOOL_HINT` states the preference), and
  `dossier_analyst.md` instructs citing the dated evidence.
- `swarm/tools/uw.py` — minimal streamable-HTTP MCP client (no SDK).
- `swarm/tools/uw_tools.py` — typed CrewAI tools over UW endpoints
  (rate-disciplined, one lazily-initialized shared client — import spawns
  no MCP session since Phase 9). **Phase 9 (point-in-time):** all dated
  endpoints accept the scan date (`date_param` / `newer_than` /
  `older_than` / `min_date`); `get_upcoming_earnings` windows from
  `min_date`, not the wall clock; `get_market_state`,
  `get_options_chain`, and `get_insider_activity_by_ticker` are
  current-only (no historical mode in the UW API — see
  `docs/pit_audit.md`). Argument forwarding is unit-tested
  (`tests/test_uw_tools.py`), and `crew.TOOL_HINT` carries the
  scan-date discipline to every agent task.

## Data artifacts

| Path | Contents |
|---|---|
| `data/specs/trade_specs.json` | accumulated gated ideas, upserted by `trade_id` (`backtest_gate`: `approved` / `pending_backtest` / reject, plus `status`); scans never overwrite history |
| `data/orders/*.json` | paper fill records (Phase 19: `iv_source` names the pricing basis — strike_real / atm_real / proxy_fallback; null = legacy proxy fill) |
| `data/rejections/rejections.json` | every killed candidate: stage, score, reason, forward 7d outcome |
| `data/rejections/counterfactual_pnl.json` | the dollar counterfactual (Dec 23; regenerated Dec 25 on the fullest judged set — the first 62 fills reproduce identically): 66 fills, **−$865 on $15,242 committed (−5.7%, mean R −0.066, 61% wins)** vs the real book's +$392.82; construction validated by reproducing the real fills to the penny (MU entry_iv 1.5388 / net $96.99); per-week block (mentor round 3): ~seven independent weekly events — the week of Nov 30 alone −$2,968 (3/18), the other six weeks +$2,103 — W49 accounts for the entire drawdown |
| `data/study/baseline.{json,md}` | flow-days vs ordinary-days baseline (Polygon real quotes) |
| `data/study/baseline_4y.{json,md}` | merged multi-ticker baseline (all raw dumps pooled) incl. the per-ticker edge block `per_ticker` |
| `data/study/cache/` | cached Polygon responses (resumable pulls) |
| `data/pnl/summary.json` | tracker summary (learning-loop input) |
| `data/backtests/cache/` | 5y close series per ticker |
| `data/backtests/*.json` | gate audits: originals + Phase 16 `_realiv` (ATM-only) + Phase 19 `_skewiv` (strike-anchored) + Phase 20 `_stop2x` (the 2× stop on top) side-by-sides |
| `reports/raw/` | per-stage agent transcripts |

## Known open items

1. **Not yet verified live:** the chair actually stamping
   `backtest_gate: "approved"` (lowercase string) + `status` fields end-to-end
   through a real LLM scan. Safe to leaves as-is: fills are paper-only and
   per-spec errors are caught.
2. **Path inconsistency:** `paper.SPEC_FILE` (cwd-relative) vs
   `crew.SPEC_FILE` (absolute, now a re-export of `specstore.SPEC_FILE`).
   `docker`-free daily flow uses `crew.SPEC_FILE`.
   Do not "fix" this in passing — any unification is a refactor demanding a
   doc update first.
3. `reports/parse_warnings.log` is touched but never filled with content.
4. **Scheduled-run date stamping (observed Dec 21, fixed going
   forward):** the 18:00-ET automation fired with the machine's local
   date already rolled to Dec 22, so the scan stamped itself
   2026-12-22 and its dated-evidence legs queried a not-yet-real date
   (the chair's "dated gamma/IV missing" note may partly reflect
   that). The run is kept as recorded — the log never rewrites
   evidence; scheduled commands now pin the trading date explicitly,
   and the missed as-of-Dec-21 scan was re-run Dec 22 morning
   (`swarm.daily 2026-12-21`).
5. **Scheduled-trigger execution failure (Dec 22, once):** the pinned
   18:00-ET automation fired but captured no output and wrote no
   artifacts — no transcripts, no records, tree clean. The manual
   re-run that evening (`swarm.daily 2026-12-22`) behaved perfectly,
   separating the scan (sound) from the trigger-time execution (failed
   once, cause unknown). Both Dec 21 and Dec 22 were recovered
   manually with pinned dates; the Dec 24 collector remains armed.

## Next planned work (do not start before documenting)

- First real `swarm.daily` run under the Phase 19 default (costs LLM + UW +
  the batched Massive IV pulls; run on a weekday — analytics responses
  cache, so repeat scans are cheap).
- IB adapter activation policy after ≥ 30 closed positions (2/30 today,
  position-once since Phase 23).
- README roadmap remainder: a real 2×-premium stop, executable entry
  triggers, the volume/OI flow rule.
