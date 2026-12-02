# Owner-mode edge vs what history delivered (2026-12-02)

**Change (ranking/display only; buy/sell rules unchanged):** Owner rows need 3+ years of trading before 12-month
target-first odds are shown, and positive Owner edges are halved (`EDGE_SHRINK_BY_MODE` in `backend/signals/best_setups.py`).

## Test
- 118 currently scanned names, monthly entries 2012–2025, 12-month first touch of target vs stop, 0.2% cost.
- Odds estimated per date from data before that date only (no look-ahead). No parameters fitted beyond the shrink ratio.
- Survivor-biased: today's names, so failed stocks are missing; realised edges are if anything flattered.

| Odds from history | Predicted hit | Actual hit | Predicted edge | Actual edge |
|---|---|---|---|---|
| Under 20% | 10% | 18% | −0.5% | +3.5% |
| 20–40% | 29% | 25% | +6.8% | +4.3% |
| 40–60% | 46% | 29% | +12.1% | +4.1% |
| 60%+ | 70% | 55% | +18.9% | +9.6% |

- Count-weighted over positive-edge buckets, realised / predicted edge ≈ 0.53 → shrink 0.5.
- Ranking still carries signal: monthly top 3 by edge had median 12-month return +21% vs +16% for all names.
- Names with under ~3 years (NBIS, SNDK, GEV at 1.8–2.7y) get odds from a single run-up (SNDK 75% target-first).
