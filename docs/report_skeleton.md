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

**Build history:** 23 phases, `12909b4` → `80d7bbc`, 187/187 tests green
— the phase table lives in `docs/STATE.md`; the REPORT compresses it
to a summary paragraph (mentor round 3: a standalone document, not a
change log — the table itself is appendix material, not body text).

## 2. Evidence Chain (every claim → artifact)

| Claim | Artifact |
|---|---|
| Schema-valid ideas accumulate without loss | `data/specs/trade_specs.json` (4 approved specs; upsert by trade_id; approved records immutable) |
| Approved specs were backtested with budget-capped strikes | `data/backtests/*.json` gate audits incl. `risk_budget` sensitivity |
| Approved specs filled inside the $300 cap | `data/orders/*.json` |
| Marked / closed with realized P&L | `data/pnl/summary.json` — closed Dec 7: +$780.78 book-level, 2/2 position-once winners |
| Killed ideas logged and judged | `data/rejections/rejections.json` + `analysis.json` |
| The filters' dollar counterfactual — every rejected idea reconstructed as the executor would have filled it | `data/rejections/counterfactual_pnl.json` |
| Backtests used real historical quotes | `data/study/baseline_4y.*`, raw dumps, `listed_marks.json` |
| No look-ahead bias in live claims | `docs/pit_audit.md` |

## 3. Live Book — two trades, two views (mentor-corrected)

**Two trade ideas, not four.** The three MU order records share one entry
(2026-11-25 @ 601.25) and one strike set — economically one position
(×6 contracts); two of its three specs come from the back-dated scans the
PIT policy excludes. The book = **MU bull put spread + SMTC bull put
spread**, both entered Nov 25, both **closed Dec 7 as expiry winners**.
Total committed risk $819 book-level; the performance claim counts the
position once: +$392.82 on $407.16 (see the CLOSED block below).

**View A — proxy book** (what the code trades): geometry strikes
(MU 577.2/575.2, SMTC 89.2/87.2) at 1.15× realized vol, exits after 7
*trading bars* — **closes Mon Dec 7** (Thanksgiving shifts the count; not
calendar Dec 4). Exits ran effectively hold-to-expiry — the pre-Phase-20
credit stop fired only at full spread width, and BOTH positions actually
closed under that rule. The 2×-premium stop has since shipped (Phase 20,
Dec 10; gap booking corrected Phase 22, mentor round 3): credit exits at
min(2× entry credit, full width), booked at the observed close capped at
the width. Under the honest booking the audits show the stop's cost on
the monthly and recent profiles — MU 30d 0.249→0.178, SMTC 7d
0.061→0.017 — and **SMTC's approval flips to a refusal** under the full
modern stack while MU holds (7d 0.137). It governs future positions
only, never the closed book.

**View B — listed structures** (what the chair wrote, priced at real
Polygon closes, `data/study/listed_marks.json`):

| Trade | Listed structure | Entry credit (real) | Entry IV (real / proxy) | Mark | Unrealized |
|---|---|---|---|---|---|
| MU | 595/590P exp 2026-12-11 | 2.30 | **97.5% / 153.9%** | 0.01 (settled) | **+2.29 pts/contract — expired worthless Dec 11** (spot finished 756.75, 26% above entry) |
| SMTC | 90/85P exp 2026-12-18 | 1.40 | **104.2% / 189.4%** | 0.00 (settled) | **+1.40 pts/contract — expired worthless Dec 18** (spot finished 125.22, 39% above the short) |

The listed structures captured richer credits than the proxy fills
(MU 2.30 vs 0.97) — a documented fidelity gap between the simulator's
geometry and the real chain. **The proxy IV is now quantified: it ran
56.4 (MU) and 85.2 (SMTC) IV points hot vs the real listed IV at entry**
— crash-week realized vol × 1.15 wildly overstated the pricing
assumption. Real strike-anchored IV has since SHIPPED as the gate's
and fills' default (Phase 19, Dec 9; `GATE_REAL_IV=0` reverts) — the
side-by-side audits above quantify the anchor-dependence.

**Cap flag (mentor): FIXED pre-send (Phase 21, Dec 20).** the chair's
SMTC structure risks **$360 — over the $300 cap** ((5 − 1.40) × 100).
The spec's `max_risk_usd` field read 300, but the prose strikes were
never cap-checked — an enforcement gap: the schema validates the
field, not the structure the prose describes (the MU structure, $270,
fits). `fill_approved` now refuses any spec whose prose structure
exceeds its cap — stated debit × 100, (width − stated credit) × 100,
or the width-only bound when no premium is stated. The retrospective
is sharper than the flag: BOTH live specs fail the width-only check
($500 prose width vs their $300 fields — neither stated its premium;
the listed view later priced them $270 fitting and $360 over), while
the 11-06 backdated record fits exactly at its $300 cap with its
stated $2.00 credit. The executed records predate the rule — noted,
not rewritten; the chair prompt now requires strikes + premium in the
entry_trigger.

**Expected clean expiry:** as of Dec 2, MU had moved 601 → ~719 and
SMTC 93 → ~107 (`listed_marks.json:underlying_now`) — both short
strikes were far OUT of the money (the options profit by expiring
worthless with spot safely above them), supporting the expected clean
close on Mon Dec 7.

**CLOSED (book close, Mon Dec 7, 2026) — position-once, the performance
claim: 2 trades, both expiry winners.**

| Trade | Entry (Nov 25) | Committed | Exit | P&L | R |
|---|---|---|---|---|---|
| MU bull put spread | 601.25 → 678.12 | $206.01 | expiry, Dec 7 | **+$193.98** | **+0.942** |
| SMTC bull put spread | 92.93 → 101.16 | $201.15 | expiry, Dec 7 | **+$198.84** | **+0.988** |

- Position-once aggregate: **+$392.82 realized on $407.16 committed
  (≈ +0.97 R), 2/2 winners** — both expired with the short strikes far
  out of the money (spot finished 13% / 9% above entry, well above the
  sold puts), confirming the pre-close expectation above.
- Book-level accounting (`data/pnl/summary.json`): closed 4, realized
  **+$780.78**, win_rate 100%, mean_r 0.954 — the two backdated MU
  records are bookkeeping duplicates of the MU position (identical entry
  economics, +$193.98 / +0.942R each), EXCLUDED from the performance
  claim per the point-in-time policy.
- **Learning loop: stayed passive by design** — 4 closed < 10 required;
  no directive emitted ("insufficient data never drives the LLM").
- Listed view — **BOTH STRUCTURES SETTLED (final reprice Dec 20). MU
  595/590 expired worthless Dec 11 → the full 2.30 credit captured,
  +2.29 pts/contract realized** (spot finished 756.75 at expiry, 26%
  above entry; IV at settle 88.6 vs the 153.9 proxy; the stock has
  since run to 806). **SMTC 90/85 expired worthless Dec 18 → the full
  1.40 credit captured, +1.40 pts/contract realized** (spot finished
  125.22 at expiry, 39% above the 90 short — a +20% rip into expiry;
  the contract chain's last traded close was 0.17 on Dec 15, the
  settle itself being the underlying at expiry). The real-quotes view
  completes with both live structures as realized winners.
- Rejection log, **final refresh Dec 25: 68 judged / 40
  would-have-won / 58.8% take-every-candidate** — the W49 risk-off
  kills went 2-of-18 (vindicated), while BOTH pre-binary stand-downs
  skipped winners: the W50 pre-earnings day 10-of-11, the W51
  pre-MU-binary day 5-for-5 (MU rallied 26% into expiry); the verdict
  stands, with the mechanism visible and cutting both ways.
- Baseline comparison: the two live trades' +0.94/+0.99 R sit above the
  ordinary-day median (+0.27 R pooled) — consistent with the null
  reading, not evidence against it (n=2, labeled as such).
- **The conclusion, stated plainly: under today's rules, neither trade
  would have been taken.** Both ideas carry confidence below the 6.0
  chair floor (4.0 / 4.5) — enforced in code at fill time since
  Phase 11 — and that floor alone refuses both. The real-IV evidence
  is basis-dependent and measured three ways: at the Phase 16 ATM
  anchor both 7-day profiles failed (0.047 / 0.040 < 0.05); at the
  Phase 19 strike-anchored default both cleared (MU 0.126, SMTC
  0.061, `_skewiv` audits — SMTC carrying a `coverage_warning`, 8/483
  strike_real); and under the FULL modern stack — strike-anchored IV
  plus the 2× stop with honest gap booking (Phase 22) — the verdicts
  separate: **MU clears (7d mean_R 0.137), SMTC is REFUSED (0.017 <
  0.05, `_stop2x` audits)**. The stop's true cost shows on the monthly
  and recent profiles (MU 30d 0.249→0.178) — the earlier
  "mean_R rises on every profile" reading was an artifact of booking
  stops at the level instead of the observed close, corrected per the
  mentor's round 3. At n=4 the gate's discriminating power remains
  untested — but under today's complete ruleset the gate itself, not
  just the chair's floor, would have refused SMTC.
- **Trade frequency under the current rules: none since Nov 25, and
  that is the design (mentor round 3).** No scan has produced a spec
  in the nine scan dates since the two live entries (Nov 27, Dec 1,
  3, 4, 7, 9, 15, 21, 22) — four consecutive disciplined empty days
  in December alone, each standing down ahead of a stated event or
  condition. Both winners were taken under the pre-floor rules
  (confidence 4.0 / 4.5, proxy IV, hold-to-expiry exits); under
  today's ruleset the chair's 6.0 floor has been met by exactly one
  of the four historical emissions, and the closest approach since —
  Dec 21, three candidates at the floor, all skeptic-downgraded —
  still emitted nothing. The report states the cadence as observed,
  not extrapolated: the current pipeline trades rarely, by
  construction, and any evaluation of it must be built for that
  cadence (the power math in §7 says judgment needs hundreds). The two winners were taken under
  rules the project has since tightened; the report presents them as
  the book's outcome, not as validation of today's pipeline.
- **Named gate-design flaw (mentor): FIXED pre-submission (Phase 18,
  Dec 9).** The gate used to pass on EITHER the 7-day or 30-day profile
  while the paper book trades the 7-day hold — it now requires the
  traded period (`gate_pass == 7d_pass`; the 30d profile is a
  diagnostic). Both live approvals rode the 30-day leg. Re-litigation
  under the proxy default alone: both live specs still pass 7d
  (0.133 / 0.059) — the holding-period fix by itself does not refuse
  them; whether real IV refuses them depends on the anchor (above),
  which the report now states with the audit numbers instead of an
  argument.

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
  of +0.079 R with a **95% range of −0.07 to +0.23** (Welch; bootstrap
  agrees, −0.08 to +0.22) — the interval contains zero, which is the
  statistically honest form of "no edge detected." Per-ticker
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

## 5. Rejection Log — the honest verdict (mentor-corrected; final counts Dec 25)

87 rejection records across the scan history; 68 judged with forward
7-day outcomes (the Dec 21–22 kills pend ~Dec 31/Jan 2, past the send,
reported pending); duplicate records repaired (one fall counted once).
The Dec 15 scan was the second consecutive disciplined empty day —
five candidates (MU, TSLA, WU, GLD, XLI) all killed or below the
chair's 6.0 floor ahead of MU's 12/17 earnings binary.

- **Take-every-candidate win rate: 58.8%** — 40 of 68 rejected ideas
  would have won as budget-capped put spreads (strike-aware test: win =
  7-day close above the short strike). The December cohorts split hard
  in opposite directions: the early-month W49 kills (the risk-off tape)
  went **2-of-18** — the skeptics were nearly all right — while the
  stand-downs skipped winners BOTH times they stood down ahead of
  binaries that never came: W50 (the pre-earnings cluster, Dec 8–9)
  went **10-of-11**, and W51 (the pre-MU-binary day, Dec 15) went
  **5-for-5** — MU did not crash; it rallied 26% into expiry.
  Defensible ex-ante on binary risk; costly ex-post, twice.
- Grouped by ticker × ISO week (the NVDA kills across Nov 2–11 are one
  earnings-crash event, not independent vindications): **the zero-win
  multi-event groups are NVDA (8 events across W45–W49) and the W49
  risk-off cohort; TSM carries 1 win in 4 events across three
  weeks.** The winning groups remain MU (8-of-9) and QQQ (8-of-11 —
  7-of-7 through W48, then 0-of-3 in W49, 1-of-1 in W50).
- **The dollar counterfactual (Dec 23; regenerated Dec 25 on the
  fullest judged set, `data/rejections/counterfactual_pnl.json`):
  take-every-candidate LOSES money.** Reconstructing each judged
  rejection as the exact trade the executor would have filled — the
  repo's own geometry, proxy IV, $300 sizing, the legacy 7-bar hold —
  validated by reproducing the real book's fills to the penny AND by
  the regeneration reproducing the first 62 fills identically (0
  mismatches): 66 fills would have committed **$15,242 and realized
  −$865 (−5.7%, mean R −0.066, 61% win rate)** — the wins are small
  (best +0.90R), the losses total (25 of 66 exits are full-width
  −1.0R stops); two candidates are degenerate-unfillable at the
  executor's own premium floor and are skipped honestly. The real
  book by comparison: +$392.82 on $407 committed (+96.5%, 2/2). The
  filters skipped a net-losing population, not a missed goldmine —
  and at n=66 the mean-R interval still spans zero (SE ≈ 0.1), so
  the claim is REINFORCED, honestly, not proven. **And the 66 fills
  are ~seven independent weekly events, not 66 independent trials
  (mentor round 3): the week of Nov 30 alone realizes −$2,968 (3
  wins of 18 — the risk-off tape) while the other six weeks sum
  +$2,103 — W49 accounts for the ENTIRE drawdown; the per-week block
  lives in the artifact.**

  **Side by side, by entry week** (the counterfactual's own grouping;
  the real book's two positions closed Mon Dec 7 as expiry winners):

  | Week | Real book | Take-every-candidate |
  |---|---|---|
  | W43 (Oct 26–30) | — no positions | 2 fills · +$270.05 |
  | W45 (Nov 2–6) | — no positions | 18 fills · +$219.27 |
  | W46 (Nov 9–13) | — no positions | 5 fills · −$436.55 |
  | **W48 (Nov 23–27)** | **2 trades entered Nov 25 · +$392.82 on $407.16 · 2/2** | 8 fills · +$380.97 on $1,819.03 |
  | W49 (Nov 30–Dec 4) | — scans stood down / killed all | 18 fills · **−$2,967.73** (3/18) |
  | W50 (Dec 7–11) | — book closed Dec 7; empty days after | 11 fills · +$1,175.65 (10/11) |
  | W51 (Dec 14–18) | — empty day (pre-MU-binary) | 4 fills · +$493.69 (4/4) |
  | **Total** | **+$392.82 on $407.16 · ~+0.97 R · 100%** | **−$864.65 on $15,242.30 · mean R −0.066 · 61%** |

  The one week of direct comparability favors the filters per dollar:
  in W48 — the week they chose to trade — their two selections
  (+$393 on $407) out-earned the eight candidates they rejected that
  same week (+$381 on $1,819), more dollars on one-fifth the capital
  (an observation at n=2-vs-8 in one week, not a claim). Every other
  week the real book risked nothing while the counterfactual swung —
  and W49 alone accounts for the entire counterfactual drawdown.
- **Verdict: "we cannot yet say the filters work" — the fuller sample
  says so more firmly, and the mechanism is now visible.** Roughly half
  the kills would have won either way; the clean vindications (NVDA's
  crash cluster, the W49 tape) are *event avoidance*, not selection
  skill; and the pre-earnings stand-downs that skipped the rally show
  the same discipline cutting the other way. The two empty days (Dec 9,
  Dec 15) are the live face of it. This replaces the earlier "filters
  demonstrably work" claim.

## 6. Code-Level Guarantees (mentor items, shipped)

- **Risk-budget strikes** — width = min(% geometry, budget-derived);
  gate backtests the exact fillable structure. Artifact-backed contrast:
  the legacy fixed-% geometry would have risked **$3,450/contract (MU)
  and $464.7 (SMTC)** (gate audits' `risk_budget` blocks) vs the actual
  committed **$206.01 and $201.15** (`data/orders:committed_risk_usd`).
- **The chair's 6/10 confidence floor is enforced in code**
  (`fill_approved` rejects confidence < 6). The two live specs
  (4.0 / 4.5) predate the rule — noted, not rewritten.
- **The prose structure is cap-checked (Phase 21, the mentor's cap
  flag)** — `prose_cap_violations` parses the chair's spread language
  (sold + bought option legs, stated debit/credit, width-only when
  unstated) and `fill_approved` refuses any spec whose described risk
  exceeds `max_risk_usd` — the same enforcement point as the
  confidence floor. Retrospective: both live specs fail width-only
  ($500 prose width vs $300 fields); the executed records predate the
  rule — noted, not rewritten.
- **Point-in-time discipline** — UW schema audit, date params on all
  dated endpoints, scan-date instruction in every task; locked policy:
  only live-date scans count toward performance claims.
- **Close-cache self-refresh** (incident disclosure: a stale cache had
  frozen the first fills at a 19-day-old close; repaired and
  regression-tested).

## 7. Limitations & Next Steps

- **Execution is simulated, not real: the Interactive Brokers bridge is
  built, and its construction is verified.** The adapter (ib_insync,
  after the gateway's minimum-version enforcement rejected IBridgePy
  23.1.12 — error 977) proved contract qualification on the paper
  account: both live structures' four legs resolved with recorded
  conIds, zero orders transmitted. The Dec 3 what-if rejection was a
  construction bug the mentor diagnosed: a SELL order on top of
  sell-structured legs nets to a *guaranteed-loss* structure — exactly
  what IB's error 201 names — not an account policy as first recorded.
  Fixed Dec 8 (TWS debit-mirror legs + SELL order); **the Dec 8 retry
  was accepted by the paper account — construction verified per the
  mentor's bar — and its output is committed evidence
  (`data/orders/dryrun/2026-12-08_retry_{MU,SMTC}.json`, next to the
  Dec 3 error-201 files it answers: what-if error null).** IB's
  what-if margin preview returns no usable figure
  on this account (DBL_MAX for the combos; a plain stock control also
  returns nothing — an account-wide engine state, documented), so the
  defined-risk margin is stated from the structure: $270 (MU) / $360
  (SMTC) per spread. Activation still requires ≥ 30 closed paper
  POSITIONS — 2/30 today, counted position-once (the mentor's round-3
  fix: the three MU records are one position; summary.json's record
  count triple-counted it) — plus an explicit operator flag. No live orders were ever
  placed.
- Gate IV is a proxy no longer: **real strike-anchored EOD IV is the
  gate's and the fill engine's DEFAULT since Phase 19 (Dec 9)** — a
  3-rung ladder (strike_real → atm_real → the 1.15× realized-vol
  proxy), every report tallying its own coverage (`iv_source`,
  `coverage_warning` past 20% fallback); `GATE_REAL_IV=0` reverts
  byte-identically. The old proxy's error stands quantified: it ran
  56–85 IV points hot vs the real listed IV at the live entries (MU
  153.9% proxy vs 97.5% real; SMTC 189.4% vs 104.2%). The 7-day
  verdict at real IV is now measured at BOTH anchors, and it is
  anchor-dependent: ATM-anchored (Phase 16 `_realiv` audits) both
  profiles slip under the 0.05 mean_R bar (MU +0.047, SMTC +0.040;
  MU 7d-recent −0.057) — the ATM level understates a short strike
  ~4% OTM; strike-anchored (Phase 19 `_skewiv` audits, the shipped
  default) the put skew restores the premium and both clear again
  (MU 0.126, SMTC 0.061). Honest reading: the 7d verdict at real IV
  sits within a few hundredths of the 0.05 bar in either direction
  — neither refusal nor validation is claimable at n=4. **Two stated
  limits of the ladder (mentor):** IV is still flat through the hold
  and per-entry — no term structure, no smile beyond the anchored row
  (flat-per-entry IV is still flat, now at the right strike) — and
  SMTC's anchor coverage is poor (8/483 strike_real; the audit
  carries its `coverage_warning` and must be read as effectively
  ATM-basis). The side-by-side audits remain the evidence:
  `data/backtests/2026-11-25_{MU,SMTC}_realiv.json` (ATM-anchored)
  and `_skewiv.json` (strike-anchored, Phase 19).
- The side-by-side real-IV audits exist at
  `data/backtests/2026-11-25_{MU,SMTC}_realiv.json` (opt-in Phase 16
  mode; per-entry proxy fallback counted in each report's `iv_source`)
  — closing the loop on the quantified proxy error; the proxy stays the
  submitted default.
- Study exits are expiry-only; the live book's stop is the Phase 20
  2×-premium rule (min(2× entry credit, full width), shipped Dec 10) —
  a real, stated fidelity gap between the two engines, replacing the
  earlier misnomer where the docs claimed the stop before the code
  had it.
- **Why "too few live trades" is structural, not a TODO — the power
  math.** Judging a live win-rate edge needs samples on the order of
  hundreds of closed trades per arm: ≈170 per arm (80% power,
  two-sided 5%) even for a strong 65%-vs-50% edge; ≈390 for
  60-vs-50; and the 55.6% take-every-candidate rate the rejection
  counterfactual actually shows sits near ≈1,200 per arm. No paper
  window of weeks produces that at any deadline — the live book is
  therefore structurally a pipeline smoke test (2 specs → schema →
  gate → fill → mark → close, both winners at both pricing bases),
  not an estimator of edge. Judgment lives where the samples are:
  the baseline study (n=1,176 entries, its confidence interval the
  statistically honest form of "no edge"), the take-every-candidate
  counterfactual (63 judged), and the gate's population backtests
  (n≈200-250 per profile). More live trades remain worth collecting —
  the IB activation gate needs ≥30 closed — but no achievable n would
  have moved this headline.
- The gate has approved every spec the chair emitted (4/4) — the
  *chair and skeptic* do the rejecting; the gate's discriminating power
  is untested at n=4. Concrete instance: SMTC's audit approved the
  spec while its own recent-30d profile failed (`30d_recent_pass:
  false`, win 0.409, mean R −0.01) — the recent-regime check is
  advisory in v1 (documented limitation).
- Learning loop: by design it stays passive under 10 closed trades
  ("insufficient data never drives the LLM").
- Next steps: ~~real historical IV as the gate default~~ — SHIPPED
  pre-submission (Phases 18+19, Dec 9: traded-period approval +
  strike-anchored real IV as the gate/fill default; `GATE_REAL_IV=0`
  reverts); ~~2×-premium stop~~ — SHIPPED pre-submission (Phase 20,
  Dec 10; gap booking corrected Phase 22 per the mentor's round 3 —
  stops book the observed close capped at the width; the honest
  `_stop2x.json` audits refuse SMTC and pass MU); point-in-time
  exposure analytics
  (GEX/max-pain — endpoint verified); volume/OI flow rule (historical
  OI — endpoint verified); executable entry triggers; the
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

**Deadline notes for the report:** the EPAT program has not yet requested
the write-up (support staff, confirmed Dec 20); the send is now expected
the **first week of January 2027**. SMTC's listed expiry (Dec 18) has
SETTLED — the earlier "unexpired at submission" convention is retired;
both listed structures report as realized winners. Any position still
open at the send date is reported marked-to-market, not settled.

### Compilation checklist (final week)

**Transcription direction (mentor round 3, Dec 24):** write the report
as a STANDALONE DOCUMENT, not a change log — the phase table and
commit hashes are appendix material; the body tells the story
(objective, architecture, evidence, the honest findings, limitations)
in its own voice. After this round of fixes: no more features.

- [x] Run `swarm.paper mark` Mon Dec 7 evening — DONE: all 4 closed as
      expiry winners; position-once +$392.82 on $407.16 (MU +0.942R,
      SMTC +0.988R); book-level +$780.78, the two back-dated records
      noted as bookkeeping duplicates. §3 CLOSED block carries the table
- [x] Reprice after Dec 7 — DONE (MU +1.65 pts/contract, SMTC +0.15);
      [x] reprice after Dec 11 — DONE (Dec 12): MU's listed expiry
      SETTLED — both puts expired worthless, the full 2.30 credit
      captured, +2.29 pts/contract realized (spot finished 756.75);
      [x] reprice Dec 20 — DONE: SMTC's expiry SETTLED — both puts
      expired worthless (spot finished 125.22, 39% above the short),
      the full 1.40 credit captured, +1.40 pts/contract realized.
      The listed view is COMPLETE: both structures realized winners;
      no further reprice before the send.
- [x] First `swarm.rejections mark` + `analyze` — DONE: 31 judged /
      20 would-have-won / 64.5%; [x] FINAL refresh — DONE (Dec 25):
      **68 judged / 40 would-have-won / 58.8%**; §5 carries the final
      counts and the full cohort split (W49 2-of-18 vindicated; W50
      10-of-11 and W51 5-for-5 — both pre-binary stand-downs skipped
      winners); record total 87, 19 pending (the Dec 21–22 kills,
      past the send)
- [ ] Copy the build-history line from `docs/STATE.md` (Phases 1–17
      through `3d001cd`; 18–19 `81aa3ed`; 20 `8385b94`; 21 `9f65bed`;
      22 `8800342`; 23 `2749051` — 187/187 tests green; compress to a
      summary paragraph per the standalone-document direction)
- [ ] Transcribe into the docx (send expected first week of Jan 2027
      — the program has not yet requested it); keep the four tables
      intact (the §5 real-vs-counterfactual side-by-side joins the
      original three)
- [ ] Abstract = the headline: a carefully built pipeline, a null
      baseline, and too few live trades to judge
