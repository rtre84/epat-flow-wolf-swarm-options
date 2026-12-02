# Baseline: mechanical flow rule vs ordinary days

Rule: ATM call+put volume z-score ≥ 2.0 (trailing 20 days) = flow day.
Universe: NVDA; 2024-07-01 → 2026-11-25.
Entry: bull put spread, short 0.96×spot (grid), width capped to the $300 budget, 7+ day expiry, real EOD closes; expiry settle. Stale/degenerate quotes (credit > 75% of width, or risk < $25) are dropped.

| bucket | n | win rate | mean R | median R | mean credit | lost ≥90% |
|---|---|---|---|---|---|---|
| flow days | 16 | 81.2% | +0.085 | +0.307 | 0.57 | 3 |
| ordinary days | 239 | 71.5% | -0.059 | +0.220 | 0.49 | 58 |

**Flow edge: +0.144 R** (flow mean R minus ordinary mean R)

Read near-zero edges as **no edge detected**: the point estimate is small relative to bucket dispersion, so the honest claim is absence of evidence, not a measured gap.