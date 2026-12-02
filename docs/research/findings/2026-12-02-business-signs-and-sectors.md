# Business signs before big runs; sector ETF rotation (2026-12-02)

## Business signs (`docs/research/scripts/winners/business_signs_bt.py`)
PIT S&P 500, 525 names with fresh EDGAR filings, monthly 2009–25, 12-month hold from next open, 0.2% cost, survivor-biased.
Winner = top 5% of members' next-year return (base 5.1%).

| Signs | Names/month | Winner % | Beat SPY | vs SPY/yr (t) |
|---|---:|---:|---:|---:|
| Any | 323 | 5.1 | 45% | −0.3 (−0.3) |
| SUE top 20% | 65 | 5.6 | 45% | −0.8 (−1.2) |
| Earnings-day gap top 20% | 65 | 6.8 | 47% | +1.2 (1.1) |
| SUE + gap + revenue accel | 8 | 6.0 | 48% | +4.0 (2.0) |
| All 4 (+ top-20% 12-1 momentum) | 3 | 9.7 | 53% | +6.7 (2.2) |

All 4: 2009–15 beat SPY 68%, +8.5 pts (t 3.0); 2017–25 47%, +2.2 pts (t 0.8), winner rate 8.5%. 3-month DSR 0.95. Fails t ≥ 3 overall.

## Sector rotation (`docs/research/scripts/sectors/sector_rotation_bt.py`)
11 SPDRs, 2000–26, month-end signal, next-close fill, 0.1%/side. 12 rules (12-1, 6, 3-month momentum, ± trend filter, top 1–3).
Best (12-1 top 2): 9.4%/yr vs SPY 8.1%, t 0.84, DSR 0.17, PBO 0.30. Since 2013, 11 of 12 rules trail SPY.
Equal-weight sectors beat SPY in 12 of 13 years 2000–12 (t 3.05), but trail since 2013 (12.96% vs 14.49%).
