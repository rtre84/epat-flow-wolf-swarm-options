# Baseline: mechanical flow rule vs ordinary days

Rule: ATM call+put volume z-score ≥ 2.0 (trailing 20 days) = flow day.
Universe: MU, NVDA, QQQ, SPY, TSLA; 2024-11-26 → 2026-11-13.
Per-ticker ranges: MU 2024-11-26→2026-11-03; NVDA 2024-11-26→2026-11-04; QQQ 2024-12-24→2026-11-13; SPY 2025-03-05→2026-11-02; TSLA 2024-11-26→2026-11-13.
Entry: bull put spread, short 0.96×spot (grid), width capped to the $300 budget, 7+ day expiry, real EOD closes; expiry settle. Stale/degenerate quotes (credit > 75% of width, or risk < $25) are dropped.

| bucket | n | win rate | mean R | median R | mean credit | lost ≥90% |
|---|---|---|---|---|---|---|
| flow days | 78 | 78.2% | +0.118 | +0.316 | 0.69 | 17 |
| ordinary days | 1098 | 74.8% | +0.039 | +0.266 | 0.64 | 245 |

**Flow edge: +0.079 R** (flow mean R minus ordinary mean R)

Read near-zero edges as **no edge detected**: the point estimate is small relative to bucket dispersion, so the honest claim is absence of evidence, not a measured gap.