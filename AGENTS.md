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
  `./.venv/bin/python -m unittest discover -s tests` — 148 tests, all green.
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
- **The 1.15× realized-vol proxy IV is the gate's default** — real EOD IV
  is opt-in (Phase 16, side-by-side `_realiv` audits); do not swap the
  default without re-litigating every number.
- **The gate passes on either the 7d or 30d profile while the book trades
  the 7-day hold** — a named design flaw (mentor-flagged, deliberately
  unfixed through submission).
- **The IB bridge is construction-verified, transmit-gated** (≥30 closed
  trades + `IB_TRANSMIT=1`, currently 0/30). Never transmit without both.
- If a GitHub-Actions sandbox is ever built: it must be the **single
  writer** of `data/` — no local runs of `swarm.daily` after cutover.

## Environment

- Python: `./.venv` (3.12, x86_64 build on this arm64 Mac). Dependencies
  pinned in `requirements.txt`. The `swarm.main` smoke check verifies
  UW + schema + LLM round-trips.
- `.env` (gitignored, never committed) holds: `UW_API_KEY`,
  `SWARM_MODEL`, `OPENCODE_API_KEY`/`OPENCODE_BASE_URL`,
  `POLYGON_API_KEY` (Advanced options tier — analytics endpoints,
  holiday calendar, study quotes). See `.env.example`.
- **IB gateway (optional):** TWS/Gateway paper account, port 7496,
  DU-prefixed account (the bridge refuses non-paper accounts in code).
  The paper account's what-if margin engine returns no usable figure
  account-wide (DBL_MAX/None) — documented, not a construction issue.
- `/Users/mr.mac/Code/EPAT/.venv-ib` is an abandoned arm64 experiment
  venv from the retired IBridgePy attempt — the bridge runs on the main
  venv's `ib_insync` (IBridgePy 23.1.12 is gateway-version-gated, error
  977). Not needed for anything.
- `.ua/` (untracked) is third-party analysis-tool cruft — never commit it.

## Commands

```bash
./.venv/bin/python -m unittest discover -s tests   # the suite (148)
./.venv/bin/python -m swarm.main                   # connectivity smoke
./.venv/bin/python -m swarm.daily [date]           # scan -> fill -> mark
./.venv/bin/python -m swarm.paper mark             # mark the book
./.venv/bin/python -m swarm.study reprice          # listed-view refresh
./.venv/bin/python -m swarm.rejections analyze     # grouped kill analysis
./.venv/bin/python -m swarm.execute.ib_adapter status   # the transmit gate
```
