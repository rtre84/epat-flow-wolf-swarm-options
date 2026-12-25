# FlowWolf — Agent Instructions

A multi-agent LLM swarm ("the swarm proposes; code disposes") that mines,
gates, paper-trades, and marks options ideas. Deterministic Python owns
sizing, fills, and P&L; LLM agents only propose and debate. Read the docs
in this order before doing anything non-trivial:

1. `docs/STATE.md` — source of truth: phase history, module map, open items
2. `docs/decisions.md` — locked design decisions and testing gotchas
3. `docs/pit_audit.md` — the point-in-time data policy
4. `docs/report_skeleton.md` — the final report spec and its calendar

## Hard rules (do not re-derive these)

- **Test framework is unittest** (pytest is not installed):
  `./.venv/bin/python -m unittest discover -s tests` — 187 tests, all green.
- **Tests must not import `swarm.crew`** — it spawns the UW MCP server at
  import time. Spec-store and rejection logic live in import-light modules
  (`specstore.py`, `rejections.py`) for exactly this reason.
- **Run from the repo root** — several paths are cwd-relative
  (`paper.SPEC_FILE`, `learn.SUMMARY_PATH`, `market_calendar` caches).
- **Any behavior change updates the docs in the same commit** —
  `STATE.md` (module map + phase row) and `decisions.md` if a locked
  decision is touched. This repo's docs are the project's memory.
- **Do not commit without an explicit user request.** Commit style:
  lowercase summary, body explaining why, push to `origin/main`.
- **Do not fix in passing:** `paper.SPEC_FILE` vs `crew.SPEC_FILE`
  unification (locked, doc-first), the study's `run()` output naming, and
  the 2×-premium stop are all deliberate deferrals with documented
  rationale — see `decisions.md`.

## Conventions that must not be lost

- **The book is reported position-once.** Three MU order records are one
  position (same entry date/price/strikes); two of its specs are from
  back-dated scans excluded by the PIT policy — bookkeeping duplicates,
  never counted in performance claims.
- **Real strike-anchored EOD IV is the gate's AND the fills' default
  (Phase 19)** — a 3-rung ladder (strike_real → atm_real → the 1.15×
  realized-vol proxy), every report tallying its own coverage
  (`iv_source`) and warning when >20% of entries fall back past the
  traded strike. `GATE_REAL_IV=0` is the byte-identical proxy escape
  hatch. Do not re-litigate the ladder without new side-by-side audits
  (`_realiv.json` = Phase 16 ATM-only, `_skewiv.json` = Phase 19
  strike-anchored; originals immutable).
- **The gate approves on the TRADED 7d profile only (Phase 18)** — the
  30d profile is a diagnostic. Empirical re-litigation (the `_skewiv`
  audits, Phase 19): under the shipped strike-anchored real-IV default
  both live specs STILL PASS 7d (MU mean_R 0.126, SMTC 0.061 — the put
  skew at the traded strike restores the premium the ATM anchor
  understated; the "would have refused both" claim held only under the
  Phase 16 ATM anchor: 0.047 / 0.040). The binding rule that would
  have refused both live ideas remains the chair confidence floor
  (4.0 / 4.5 < 6.0) — the report's conclusion keeps that basis.
  SMTC's skewiv audit carries a `coverage_warning` (8/483
  strike_real — effectively ATM-basis): read it as mixed-basis, never
  as silently strike-anchored.
- **Credit exits stop at min(2× entry credit, full width), booked at
  the observed close capped at the width (Phase 20; gap booking Phase
  22)** — `stopped_2x`/`stopped_width` flow into `exit_kind`; every
  gate report carries its own `stop_rule` key. The honest `_stop2x`
  audits: the stop trades ~8–10pts of win_rate for tail protection on
  the weekly headline (MU 7d 0.137) but LOWERS mean_R on the monthly
  and recent profiles (MU 30d 0.249→0.178, SMTC 7d 0.061→0.017), and
  SMTC's approval flips to a REFUSAL under the modern stack — the
  earlier "mean_R up on every profile" claim was an artifact of the
  level booking (mentor-caught). Do not restate exit behavior from
  memory; read the report's `stop_rule`.
- **The prose structure is cap-checked (Phase 21 — the mentor's cap
  flag, closed).** `fill_approved` refuses any spec whose prose
  describes a structure riskier than its `max_risk_usd` field: stated
  debit × 100, (width − stated credit) × 100, or the width-only bound
  when no premium is stated — so prose that describes strikes without
  a premium is refused, forcing the chair to state it (chair.md
  requires it). Both live specs would fail the check width-only
  ($500 prose width vs $300 fields); the executed records predate the
  rule — noted, not rewritten.
- **The IB bridge is construction-verified, transmit-gated** (≥30 closed
  trades + `IB_TRANSMIT=1`, counted position-once since the mentor's
  round-3 fix — the three MU records are ONE position; the book stands
  at 2/30). Never transmit without both.
- If a GitHub-Actions sandbox is ever built: it must be the **single
  writer** of `data/` — no local runs of `swarm.daily` after cutover.

## Environment

- Python: `./.venv` (3.12, x86_64 build on this arm64 Mac). Dependencies
  pinned in `requirements.txt`. The `swarm.main` smoke check verifies
  UW + schema + LLM round-trips.
- `.env` (gitignored, never committed) holds: `UW_API_KEY`,
  `SWARM_MODEL`, `OPENCODE_API_KEY`/`OPENCODE_BASE_URL`,
  `POLYGON_API_KEY` (Advanced options tier — analytics endpoints,
  holiday calendar, study quotes, and — Phase 19 default — the gate's
  and the fills' real EOD IV). See `.env.example`. `GATE_REAL_IV=0`
  (optional) reverts gate and fills to the 1.15× realized-vol proxy.
- **IB gateway (optional):** TWS/Gateway paper account, port 7496,
  DU-prefixed account (the bridge refuses non-paper accounts in code).
  The paper account's what-if margin engine returns no usable figure
  account-wide (DBL_MAX/None) — documented, not a construction issue.
- `/Users/mr.mac/Code/EPAT/.venv-ib` is an abandoned arm64 experiment
  venv from the retired IBridgePy attempt — the bridge runs on the main
  venv's `ib_insync` (IBridgePy 23.1.12 is gateway-version-gated, error
  977). Not needed for anything.
- `.ua/` (untracked) is third-party analysis-tool cruft — never commit it.
- **Scheduled runs must pin the trading date.** The machine's clock
  rolls past midnight local before evening-ET triggers (observed Dec 21:
  the 18:00-ET automation fired with the local date already Dec 22 —
  evening ET is early-morning-next-day in the machine's zone), so
  `date.today()` inside `swarm.daily` stamped the NEXT day and its
  dated-evidence legs queried as-of data that did not exist yet.
  Scheduled commands pass the explicit date
  (`python -m swarm.daily YYYY-MM-DD`); interactive daytime runs are
  unaffected.

## Commands

```bash
./.venv/bin/python -m unittest discover -s tests   # the suite (187)
./.venv/bin/python -m swarm.main                   # connectivity smoke
./.venv/bin/python -m swarm.daily [date]           # scan -> fill -> mark
./.venv/bin/python -m swarm.paper mark             # mark the book
./.venv/bin/python -m swarm.study reprice         # listed-view refresh
./.venv/bin/python -m swarm.rejections analyze    # grouped kill analysis
./.venv/bin/python -m swarm.backtest.real_iv --all  # Phase 19 skew audits
./.venv/bin/python -m swarm.execute.ib_adapter status   # the transmit gate
```
