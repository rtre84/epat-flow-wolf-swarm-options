# FlowWolf — EPAT Final Report: Working Skeleton

_Status: draft skeleton, mentor-corrected (Dec 1, 2026). Sections 1–5 are
written from existing artifacts; `FILL` markers show where the paper book's
realized numbers land after the positions close (Mon Dec 7, trading-bar
convention). This file is the compilation checklist for the final report
(`FlowWolf_EPAT_Report.docx`)._

**Headline (mentor's framing, adopted):** *a carefully built pipeline, a
null baseline, and too few live trades to judge.*

---

## 1. Objective & Architecture

**Thesis:** *"The swarm proposes; code disposes."* LLM agents generate and
debate trade ideas from Unusual Whales market-flow data, but every idea is
rewritten into a schema-validated `TradeSpec`, backtested by a deterministic
simulator, and only filled on a paper book if it clears statistical gate
thresholds. LLMs never touch sizing, fills, or P&L.

**Pipeline** (from `README.md`): UW MCP data → Stage A (regime → scout,
≤8 candidates) → Stage B (dossier → skeptic) → Stage C (chair →
`TradeSpec`) → BACKTEST GATE → EXECUTOR (paper fills) → TRACKER → LEARN.

**Build history:** phase table from `docs/STATE.md` (Phases 1–13, commits
`12909b4` → `47a9c5c`, 121/121 tests green).

## 2. Evidence Chain (every claim → artifact)

| Claim | Artifact |
|---|---|
| Schema-valid ideas accumulate without loss | `data/specs/trade_specs.json` (4 approved specs; upsert by trade_id; approved records immutable) |
| Approved specs were backtested with budget-capped strikes | `data/backtests/*.json` gate audits incl. `risk_budget` sensitivity |
| Approved specs filled inside the $300 cap | `data/orders/*.json` |
| Marked / closed with realized P&L | `data/pnl/summary.json` — **FILL after Dec 7 close** |
| Killed ideas logged and judged | `data/rejections/rejections.json` + `analysis.json` |
| Backtests used real historical quotes | `data/study/baseline_4y.*`, raw dumps, `listed_marks.json` |
| No look-ahead bias in live claims | `docs/pit_audit.md` |

## 3. Live Book — two trades, two views (mentor-corrected)

**Two trade ideas, not four.** The three MU order records share one entry
(2026-11-25 @ 601.25) and one strike set — economically one position
(×6 contracts); two of its three specs come from the back-dated scans the
PIT policy excludes. The book = **MU bull put spread + SMTC bull put
spread**, both entered Nov 25. Total committed risk $819 (all six MU
contracts counted; **FILL: performance stats count the position once,
excluding the two back-dated spec records**).

**View A — proxy book** (what the code trades): geometry strikes
(MU 577.2/575.2, SMTC 89.2/87.2) at 1.15× realized vol, exits after 7
*trading bars* — **closes Mon Dec 7** (Thanksgiving shifts the count; not
calendar Dec 4). Exits are effectively hold-to-expiry: the credit stop
fires only at full spread width; a 2×-premium stop is a documented next
step, not current behavior.

**View B — listed structures** (what the chair wrote, priced at real
Polygon closes, `data/study/listed_marks.json`):

| Trade | Listed structure | Entry credit (real) | Entry IV (real / proxy) | Mark | Unrealized |
|---|---|---|---|---|---|
| MU | 595/590P exp 2026-12-11 | 2.30 | **97.5% / 153.9%** | 0.41 | +1.89 pts/contract |
| SMTC | 90/85P exp 2026-12-18 | 1.40 | **104.2% / 189.4%** | 0.16 | +1.24 pts/contract |

The listed structures captured richer credits than the proxy fills
(MU 2.30 vs 0.97) — a documented fidelity gap between the simulator's
geometry and the real chain. **The proxy IV is now quantified: it ran
56.4 (MU) and 85.2 (SMTC) IV points hot vs the real listed IV at entry**
— crash-week realized vol × 1.15 wildly overstated the pricing
assumption. Real historical IV (entitlement verified 2026-12-02) is
documented as the post-submission fix.

**Expected clean expiry:** as of Dec 2, MU has moved 601 → ~719 and
SMTC 93 → ~107 (`listed_marks.json:underlying_now`) — both positions
are deep in-the-money-safe, supporting the "expected to expire
cleanly" line for the Mon Dec 7 close. (Residual risk: the tracker's
stop fires only at full spread width, so a loss-close remains
possible — check `exit_kind` on both Nov-25 orders after the mark.)

**FILL (after Dec 7):** proxy-book realized P&L, win rate, mean R; listed
view marked through its real expiries.

## 4. Baseline Study — no edge detected (mentor-corrected)

Setup: ATM call+put volume z-score ≥ 2 vs trailing 20 days = flow day;
the pipeline's own entry rule (budget-capped bull put spread, real
Polygon EOD closes, expiry settle) replayed on flow vs ordinary days.
Stale/degenerate quotes (credit > 75% of width, or risk < $25) dropped —
the mentor's 4.89-credit-on-a-5-wide example and 13 like it.

- **Coverage honestly stated:** qualifying entries span **Nov 2024 →
  Nov 2026 (~2 years)**, not the nominal 4-year pull window (the credit
  floor skips low-vol years).
- **Result: no edge detected.** Flow 78 entries (mean R +0.118, median
  +0.316) vs ordinary 1,098 (mean +0.039, median +0.266) — a pooled gap
  of +0.079 R that is small relative to bucket dispersion. Per-ticker
  edges (now persisted at `data/study/baseline_4y.json:per_ticker`):
  **MU +0.137 (flow n=27), NVDA +0.144 (n=16), TSLA +0.060 (n=26),
  QQQ −0.275 (n=8), SPY n=1 (listed for completeness, not evidence)** —
  the scatter runs both directions with small flow buckets, which is
  itself the honest reading. The stale rows had previously
  *manufactured* both the
  negative 1-year edge (ordinary mean inflated +0.409 → +0.106 after
  filtering) and TSLA's apparent +0.19 edge.
- **Tail risk disclosed:** 262 of 1,176 entries (22%) lost ≥90% of the
  money at risk (the mentor's 265-of-1,190 verified exactly pre-filter).
- Interpretation unchanged: any FlowWolf value must come from its
  qualitative filtering — which §5 now judges honestly.

## 5. Rejection Log — the honest verdict (mentor-corrected)

51 rejection records across the scan history (as of Dec 3; the Dec 1–3
re-scans added 13); 26 judged with forward 7-day outcomes; duplicate
records repaired (one fall counted once).

- **Take-every-candidate win rate: 65.4%** — 17 of 26 rejected ideas
  would have won as budget-capped put spreads (strike-aware test: win =
  7-day close above the short strike).
- Grouped by ticker × ISO week (the NVDA kills across Nov 2–11 are one
  earnings-crash event, not seven independent vindications): **NVDA is
  the only group with zero wins** (6 events); the other 20 grouped
  events carry 17 wins — including TSM's Nov W46 group going 0-for-1
  and MU's W46 group 1-of-2, so NVDA is not the only losing name.
- **Verdict: we cannot yet say the filters work.** The evidence is
  consistent with *event avoidance* (dodging one earnings crash) rather
  than selection skill, and the sample of independent events is too
  small. This replaces the earlier "filters demonstrably work" claim.

## 6. Code-Level Guarantees (mentor items, shipped)

- **Risk-budget strikes** — width = min(% geometry, budget-derived);
  gate backtests the exact fillable structure. Artifact-backed contrast:
  the legacy fixed-% geometry would have risked **$3,450/contract (MU)
  and $464.7 (SMTC)** (gate audits' `risk_budget` blocks) vs the actual
  committed **$206.01 and $201.15** (`data/orders:committed_risk_usd`).
- **The chair's 6/10 confidence floor is enforced in code**
  (`fill_approved` rejects confidence < 6). The two live specs
  (4.0 / 4.5) predate the rule — noted, not rewritten.
- **Point-in-time discipline** — UW schema audit, date params on all
  dated endpoints, scan-date instruction in every task; locked policy:
  only live-date scans count toward performance claims.
- **Close-cache self-refresh** (incident disclosure: a stale cache had
  frozen the first fills at a 19-day-old close; repaired and
  regression-tested).

## 7. Limitations & Next Steps

- **Execution is simulated, not real: the Interactive Brokers bridge is
  implemented but transmission-gated.** The adapter (ib_insync, after
  the gateway's minimum-version enforcement rejected IBridgePy
  23.1.12 — error 977) is dry-run validated on the paper account: both
  live structures' four legs qualified with recorded conIds, the BAG
  combos constructed, zero orders transmitted. The what-if margin
  preview was refused by the paper account's riskless-combination
  policy (error 201, captured verbatim in `data/orders/dryrun_*.json`;
  0 open orders — account policy, not construction failure). Activation
  requires ≥ 30 closed paper trades (unreached) plus an explicit
  operator flag. No live orders were ever placed.
- Gate IV is a proxy (1.15× trailing realized vol; no smile/bid-ask/
  theta/early exercise) — directional-grade, and **now quantified: the
  proxy ran 56–85 IV points hot vs the real listed IV at the live
  entries** (MU 153.9% proxy vs 97.5% real; SMTC 189.4% vs 104.2%). Real
  historical Greeks/IV (entitlement verified 2026-12-02) is the
  post-submission fix — **and the opt-in mode is already built (Phase 16):
  side-by-side audits at `data/backtests/2026-11-25_{MU,SMTC}_realiv.json`
  price the same archetypes at ~88% real EOD IV. The honest finding: both
  7-day profiles slip under the 0.05 mean_R bar at real IV (MU +0.047,
  SMTC +0.040; MU 7d-recent −0.057) — the hot proxy was manufacturing
  part of the weekly edge — while both gate approvals survive on the
  30-day leg alone.** Flat-per-entry IV is still flat (no smile), just
  now the right level.
- The side-by-side real-IV audits exist at
  `data/backtests/2026-11-25_{MU,SMTC}_realiv.json` (opt-in Phase 16
  mode; per-entry proxy fallback counted in each report's `iv_source`)
  — closing the loop on the quantified proxy error; the proxy stays the
  submitted default.
- Study exits are expiry-only; the live book's stop fires only at full
  width — both effectively hold-to-expiry; a 2×-premium stop is a next
  step.
- The gate has approved every spec the chair emitted (4/4) — the
  *chair and skeptic* do the rejecting; the gate's discriminating power
  is untested at n=4. Concrete instance: SMTC's audit approved the
  spec while its own recent-30d profile failed (`30d_recent_pass:
  false`, win 0.409, mean R −0.01) — the recent-regime check is
  advisory in v1 (documented limitation).
- Learning loop: by design it stays passive under 10 closed trades
  ("insufficient data never drives the LLM").
- Next steps: real historical IV as the gate default (the OPT-IN mode is
  SHIPPED — Phase 16, side-by-side audits; the default flip is
  post-submission); 2×-premium stop; point-in-time exposure
  analytics (GEX/max-pain — endpoint verified); volume/OI flow rule
  (historical OI — endpoint verified); executable entry triggers; the
  holiday-calendar guard is SHIPPED (Phase 12); IB adapter after 30
  closed trades.

---

### Final calendar (deadline Dec 17–18, 2026; proxy book = 7 trading bars)

| Date | Event |
|---|---|
| Wed Dec 2 / Thu Dec 3 evening | Post-earnings-cluster re-scans — the chair's re-engage levels testable; **Thu = last comfortable day for a fill that expires well before submission** |
| Mon Dec 7 | The 2 live positions close (7 trading bars) → **§6 numbers land**; also the last day a *new* fill can still expire before the deadline (closes ~Dec 16, zero margin) |
| ~Dec 8–9 | Re-run `swarm.rejections analyze` — the Nov 25–Dec 1 kills' outcomes mature; update §5 counts |
| Fri Dec 11 | MU's listed structure settles (real-quotes view completes) |
| Wed Dec 16 evening | Final mark run — everything closed or marked as-of |
| Dec 14–16 | Docx transcription from this skeleton (§6 ready after Dec 7) |

**Deadline notes for the report:** SMTC's listed expiry is **Dec 18 — after
submission**; report its final mark as-of the last day, stated explicitly
("unexpired at submission"). Any position still open at the deadline is
reported marked-to-market, not settled.

### Compilation checklist (final week)

- [ ] Run `swarm.paper mark` Mon Dec 7 evening; paste §3 View A numbers
      from `data/pnl/summary.json` AND the per-position fields of the
      two Nov-25 order records (`pnl_usd`, `pnl_r`, `exit_kind`,
      `closed_date`, `exit_spot`) — position-once stats per the mentor;
      the two back-dated MU records close too but are bookkeeping
      duplicates only
- [ ] Re-run `swarm.study.reprice` after Dec 7, after Dec 11 (MU's
      listed expiry settles), and Dec 16 evening (SMTC final mark,
      reported "unexpired at submission")
- [ ] Re-run `swarm.rejections mark` + `analyze` TWICE: ~Dec 8–9 (Nov
      25–27 kills mature) and ~Dec 14 (the Dec 1 and Dec 3 kills — 14
      of the 23 unjudged — mature only then); update §5 counts and the
      record total each time
- [ ] Copy the build-history line from `docs/STATE.md` (Phases 1–13,
      `12909b4`→`47a9c5c`, 121 tests)
- [ ] Transcribe into the docx Dec 14–16; keep the three tables intact
- [ ] Abstract = the headline: a carefully built pipeline, a null
      baseline, and too few live trades to judge
