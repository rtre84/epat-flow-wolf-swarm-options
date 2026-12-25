# FlowWolf

A multi-agent LLM swarm that mines, validates, and paper-trades options ideas from Unusual Whales market-flow data, with dated dealer-positioning and IV evidence from Massive (Polygon) analytics.

**Architecture thesis:** *The swarm proposes; code disposes.* LLM agents (CrewAI) generate and debate trade ideas from market-flow context, but every idea is rewritten into a strict, schema-validated `TradeSpec`, backtested by a deterministic Black–Scholes archetype simulator, and only filled on a paper book if it clears statistical gate thresholds. LLMs never touch sizing, fills, or P&L attribution.

## Pipeline

```
UW MCP data
   │
   ▼
┌─ Stage A ─ regime analyst → flow scout ──────────────→ 8 tickers max
├─ Stage B ─ per-ticker dossier → skeptic (antagonist) ─→ surviving ideas
│            (killed candidates → data/rejections/rejections.json,
│             later marked with forward 7-day outcomes)
├─ Stage C ─ chair → TradeSpec JSON (pydantic-validated) → data/specs/trade_specs.json
│
├─ BACKTEST GATE (deterministic) ─ 5y closes + Black–Scholes legs
│            approved only on the TRADED 7d profile: n ≥ 30, win_rate ≥ 0.30, mean_R ≥ 0.05
│            (real EOD IV, strike-anchored, is the default — GATE_REAL_IV=0 reverts)
│
├─ EXECUTOR (deterministic) ── paper fills → data/orders/*.json
├─ TRACKER ─────────────────── mark-to-market → data/pnl/summary.json
└─ LEARN ───────────────────── paper P&L recalibrates chair prompts
```

## Docs

- [`docs/STATE.md`](docs/STATE.md) — current state: phase commits, module behavior, data artifacts, open items
- [`docs/decisions.md`](docs/decisions.md) — locked design decisions, thresholds, and testing gotchas
- [`docs/pit_audit.md`](docs/pit_audit.md) — point-in-time audit: which UW endpoints return as-of data, and the live-scan policy
- [`docs/report_skeleton.md`](docs/report_skeleton.md) — EPAT final report working skeleton: evidence inventory + fill-in slots for the Mon Dec 7 book close

## Strategies

Defined-risk only — 6 archetypes, ≤ $300 max risk; the paper book exits
positions after `dte` **trading bars** (default 7). In practice the chair's
flow thesis has so far emitted only `bull_put_spread`:

| Strategy | Type | Profile |
|---|---|---|
| `long_call` | debit | strongly bullish |
| `long_put` | debit | strongly bearish |
| `bull_call_spread` | debit | bullish |
| `bear_put_spread` | debit | bearish |
| `bull_put_spread` | credit | moderately bullish |
| `bear_call_spread` | credit | moderately bearish |

## Layout

```
swarm/
  main.py            # Phase 1 smoke checks (UW / schema / LLM)
  llm.py             # OpenAI-compatible client (SWARM_MODEL)
  models.py          # TradeSpec, SpecStatus pydantic models + the
                     #   Phase 21 prose-strike cap validator
  specstore.py       # accumulating spec store (upsert by trade_id)
  rejections.py      # rejection log: killed candidates + forward outcomes
  crew.py            # run_scan(): 3-stage CrewAI orchestration + scan CLI
  daily.py           # one-command day: run_scan → fill approved → mark book
  learn.py           # chair_calibration(): P&L facts → chair prompt directive
  study/             # baseline study: Polygon real quotes, flow vs ordinary days
  prompts/           # all agent prompts as .md files (config, not code)
  tools/             # CrewAI tool wrappers
    uw.py              # UW MCP client (rate-disciplined)
    uw_tools.py        # typed CrewAI tools over UW endpoints
    massive_tools.py   # dated wall-map / IV / OI tools (Advanced tier, PIT)
  backtest/
    gate.py          # CloseSeries, Black–Scholes legs, archetype simulator, gate
    real_iv.py       # Phase 19: strike-aware real EOD IV (3-rung ladder,
                     #   single-entry fill resolver, GATE_REAL_IV flag, audit CLI)
  execute/
    paper.py         # fill engine → data/orders/
    tracker.py       # mark-to-market → data/pnl/summary.json
    ib_adapter.py    # IB bridge (ib_insync): paper-only, transmit-gated, dry-run
  market_calendar.py  # holiday guard: scans refuse market-closed dates
  paper.py           # CLI: execute approved specs / mark the book
tests/               # unittest suite (187 tests: gate, executor, tracker,
                     #   spec store, rejections, tools, study, calendar, ib)
reports/raw/         # per-stage agent transcripts (auditable)
data/                # specs, orders, pnl summary, price cache
```

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt   # pinned: crewai, litellm, pydantic, httpx, dotenv

cp .env.example .env              # then fill in:
#   UW_API_KEY        Unusual Whales (Basic tier)
#   SWARM_MODEL       e.g. openai/<model-id> (any OpenAI-compatible endpoint)
#   OPENCODE_API_KEY / OPENCODE_BASE_URL   the LLM endpoint
#   POLYGON_API_KEY   Massive/Polygon — holiday guard + study + dated
#                     analytics + (Phase 19 default) the gate's and fills'
#                     real EOD IV (analytics endpoints need the Advanced
#                     options tier)
```

> **Required:** Unusual Whales API access, any OpenAI-compatible LLM
> endpoint, and a Massive/Polygon key (the market-calendar guard and the
> dated evidence tools call it on every scan; responses are cached).
> Secrets live in `.env` — never commit it.

## Usage

```bash
# Verify connectivity + schema + LLM round-trip
./.venv/bin/python -m swarm.main

# Full scan (no fills): agents propose → gate backtests → specs accumulate
# in data/specs/trade_specs.json (upserted by trade_id; history is kept)
./.venv/bin/python -m swarm.crew
./.venv/bin/python -m swarm.crew 2026-11-05   # explicit scan date

# Daily flow (one command): scan → fill approved specs → mark the book → JSON report
# (weekends and market-closed holidays skip the scan but still mark open positions)
./.venv/bin/python -m swarm.daily
./.venv/bin/python -m swarm.daily 2026-11-05   # explicit date

# Fill only gate-approved, not-yet-executed specs (paper book)
./.venv/bin/python -m swarm.paper execute

# Mark the book daily: closes stopped/expired positions, writes summary
./.venv/bin/python -m swarm.paper mark

# Rejection log: every killed candidate, tracked with forward 7d outcomes
./.venv/bin/python -m swarm.rejections list      # view the log
./.venv/bin/python -m swarm.rejections mark      # fill pending outcomes (UW closes)
./.venv/bin/python -m swarm.rejections backfill  # rebuild from scan transcripts
./.venv/bin/python -m swarm.rejections analyze   # grouped by ticker x week, strike-aware wins

# Side-by-side audits: stored specs re-gated at strike-anchored real IV
# (writes data/backtests/<id>_skewiv.json; originals never touched;
#  --suffix _stop2x re-runs under the Phase 20 stop, etc.)
./.venv/bin/python -m swarm.backtest.real_iv 2026-11-25_MU   # or --all [--suffix S]

# Baseline study: mechanical flow rule vs ordinary days, real Polygon quotes
./.venv/bin/python -m swarm.study run --tickers SPY,QQQ,NVDA,TSLA,MU \
    --start 2025-11-01 --end 2026-11-25          # → data/study/baseline.{json,md}

# Run tests
./.venv/bin/python -m unittest discover -s tests -v
```

## Gate math (v1)

- Entry IV = Massive's real EOD IV for the traded strike (**Phase 19
  default**): each entry resolves through a 3-rung ladder —
  `strike_real` (nearest analytics row to the short strike, within
  2 strike-grid steps) → `atm_real` (the day's ATM row, Phase 16's
  anchor) → the legacy proxy `1.15 × trailing 20-day realized vol`.
  Every report tallies its own coverage (`iv_source`) and warns when
  >20% of priced entries fell back past the traded strike;
  `GATE_REAL_IV=0` restores the proxy default byte-identically. The
  fill engine prices through the same ladder (`fill_approved` wires
  `entry_iv_for`; order records carry `iv_source`). IV is still flat
  per entry — no term structure through the hold, no smile beyond the
  anchored row. Side-by-side audits: Phase 16 ATM-only
  (`<trade_id>_realiv.json`), Phase 19 strike-anchored
  (`<trade_id>_skewiv.json`).
- Price legs vectorized Black–Scholes; strikes from spot geometry with
  **risk-budget width** (Phase 7): spread width =
  `min(5%/4% of spot, floor(max_risk_usd × 0.8 / 100))` pts, minimum 1 pt
  (e.g. $300 cap → ≤2-pt spreads at any spot price; short strike keeps the
  0.96/1.04×spot offset). The gate backtests the exact structure the
  executor can fill, and its report logs the budget the legacy fixed-%
  geometry would have needed.
- Simulate every eligible historical entry (5-day stepping). Exits carry
  the **2×-premium stop (Phase 20; gap booking Phase 22)**: a credit
  position stops when the close-out cost reaches `min(2 × entry credit,
  full width)` — a rich credit (2× credit ≥ width) keeps the
  total-loss width stop. P&L books the OBSERVED close-out cost, capped
  at the width — a gap through the stop books the gap, never worse
  than the total loss; winners ride to expiry. Debits keep their
  2%-of-entry stop. Audit evidence (`_stop2x.json`, honest booking):
  the stop trades ~8–10pts of win_rate for tail protection on the
  weekly headline (MU 7d 0.137, holding above the bar) — but LOWERS
  mean_R on the monthly and recent profiles (MU 30d 0.249 → 0.178,
  SMTC 7d 0.061 → 0.017), and **SMTC's approval flips to a refusal**
  under the full modern stack; MU alone remains approved.
- Approve only on the **traded holding period** (Phase 18): the 7d profile
  must clear `n ≥ 30, win_rate ≥ 0.30, mean_R ≥ 0.05` — the 30d profile
  stays in the report as a diagnostic and approves nothing (the
  mentor-flagged either-leg flaw, fixed). Hard-reject
  `net ≤ max(0.25 pt, 10% of width)` or `risk ≤ 0`

## Limitations (honest)

- UW Basic tier: no SMA/RSI endpoints — computed locally; ~80–110 UW calls/scan
  budget (8 candidates × dossier+skeptic verification + stage A; funnel widened
  in Phase 6.1). The Massive analytics calls (walls/IV/OI) are cached, so
  repeat scans cost nothing extra — but every gate run now also pulls the
  real-IV history per ticker (batched per expiry, cached/resumable; first run
  after a close-cache refresh is the heavy one).
- Entry IV is real and strike-anchored (Phase 19) but **flat through the
  hold** — no term structure, no smile beyond the anchored row, no bid/ask
  spread, theta is only the Black–Scholes time term, and early exercise is
  unmodeled. The old proxy's error is quantified: it ran 56–85 IV points
  hot vs the real listed IV at the live entries
  (`data/study/listed_marks.json`). The 7-day verdict at real IV is
  anchor-dependent, now measured both ways: at the Phase 16 ATM anchor
  both live profiles slipped under the 0.05 mean_R bar (0.047 / 0.040,
  `_realiv.json`); at the Phase 19 strike anchor (the shipped default)
  the put skew restores the premium and both clear again (0.126 / 0.061,
  `_skewiv.json`) — with SMTC's audit warning that only 8/483 entries
  found a strike row (effectively ATM-basis).
- Entry triggers are advisory; fills happen at latest close
- No bid/ask spread, theta decay, or early-exercise modeling in the backtest
- IB adapter is **construction-verified per the mentor's bar** (ib_insync
  bridge, Phase 14; direction-corrected Phase 17 after the mentor
  diagnosed the Dec 3 what-if rejection — a SELL order over
  sell-structured legs nets to a guaranteed-loss structure — as our
  construction bug). The Dec 8 retry was ACCEPTED by the paper account
  with no error; its output is committed evidence
  (`data/orders/dryrun/2026-12-08_retry_{MU,SMTC}.json`, next to the
  Dec 3 error-201 files it supersedes in the story). The what-if
  margin preview returns no usable figure account-wide (DBL_MAX for
  the combos, nothing for a plain stock control — a paper-account
  engine state, documented; the defined-risk margins are stated from
  the structures instead). No order ever transmitted. Activation
  remains gated on ≥ 30 closed paper POSITIONS (counted position-once,
  mentor round 3 — the three MU records are one position; the book
  stands at 2/30) plus an explicit env flag.

## Roadmap (v2)

- ~~Real EOD IV in the gate, replacing the 1.15× realized-vol proxy~~ —
  **shipped (Phase 19):** strike-anchored real EOD IV is the default for
  the gate AND the fill engine through a 3-rung ladder
  (`GATE_REAL_IV=0` reverts to the proxy; the Phase 16 ATM-only audits
  remain as before/after evidence). The gate's 7d/30d either-leg flaw is
  also fixed (Phase 18): approval requires the traded 7-day profile.
- ~~A real 2×-premium stop~~ — **shipped (Phase 20; gap booking Phase
  22):** credit stops at `min(2 × entry credit, full width)`, split
  exit kinds (`stopped_2x` / `stopped_width`) recorded per close,
  every gate report carrying its own `stop_rule`; the `_stop2x.json`
  audits under the honest booking show the stop's cost on the monthly
  and recent profiles — and SMTC's approval flipping to a refusal
  (7d mean_R 0.017) while MU holds (0.137).
- Massive's exposure analytics and historical OI as study signal features
  (verified on the Advanced tier); a volume/OI flow rule the current baseline
  deliberately avoided
- Point-in-time backdated re-scan variant (the November window) — needs the
  PIT policy amendment signed off
- Make entry triggers executable in the paper book (e.g. VWAP reclaim guards)
- Activate the Interactive Brokers paper adapter once the book records ≥ 30 closed POSITIONS (position-once, 2/30 today)
- ~~Wire the learning loop end-to-end~~ — shipped: after each mark, `swarm.learn.chair_calibration()` reads `data/pnl/summary.json` and appends a directive to the chair prompt (raise to 8/10 confidence when win_rate < 0.30 or mean_R < 0.05 with ≥ 10 closed trades)

## Data artifacts

| Path | Contents |
|---|---|
| `data/specs/trade_specs.json` | accumulated ideas + gate verdicts (upserted by trade_id; approved records are never replaced) |
| `data/rejections/rejections.json` | killed candidates: stage, score, reason, forward 7d outcome |
| `data/rejections/analysis.json` | the grouped would-have-won analysis (ticker × week) |
| `data/rejections/counterfactual_pnl.json` | the dollar counterfactual: every judged rejection as a $300-budget fill — 66 fills, −$865 on $15,242 (−5.7%, mean R −0.066) vs the real book's +$392.82; ≈ seven independent weeks (the week of Nov 30 alone −$2,968, the rest +$2,103) |
| `data/study/baseline.{json,md}` | flow-days vs ordinary-days baseline (Polygon real quotes) |
| `data/study/baseline_4y.*` + raw dumps | the ~2-year qualifying-coverage merged baseline |
| `data/study/listed_marks.json` | the chair's listed structures at real quotes + real IV vs proxy |
| `data/orders/` | paper fill records |
| `data/pnl/summary.json` | realized P&L, win rate, mean R |
| `data/backtests/cache/` | 5y close series per ticker |
| `data/backtests/*.json` | gate audits: originals + Phase 16 `_realiv` (ATM-only) + Phase 19 `_skewiv` (strike-anchored) + Phase 20 `_stop2x` (2× stop) side-by-sides |
| `reports/raw/` | agent transcripts per stage |
