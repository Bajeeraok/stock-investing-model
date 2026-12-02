# Do options prices predict next-month stock returns? (2026-12-02)

**Verdict: no. None of the three signals passes the bar (t ≥ 3 and positive deflated Sharpe). Nothing changes in production.**

## Setup
- Script: `docs/research/scripts/options/options_signals.py` (raw Polygon data stays off GitHub; archived privately on the Railway volume).
- 50 most-traded S&P 500 stocks, 23 monthly measurement dates (expiries Jan 2025 – Nov 2026), 1,127 stock-months.
- Measured on the first session after each monthly expiry from end-of-day option closes; entry the next session's close, held to the session after the next measurement date (no look-ahead).
- Return = stock minus universe mean; long-short top vs bottom quintile; 0.2% cost per month.
- Signals are fixed from the literature (no fitting), so no train/test split or embargo was needed. Deflated Sharpe uses 3 trials.

| Signal (expected direction) | IC | Top–bottom %/mo after cost | t | Hit rate | Deflated Sharpe prob |
|---|---|---|---|---|---|
| Call–put IV spread (higher → better) | −0.02 | −0.06 | −0.05 | 48% | 0.14 |
| OTM put skew (higher → worse) | −0.02 | +1.03 | +0.57 | 65% | 0.32 |
| Realized − implied vol (higher → worse) | −0.05 | −2.75 | −1.83 | 39% | 0.00 |

- Halves disagree for every signal (e.g., call–put spread −1.6%/mo in the first half, +1.4%/mo in the second).
- Realized − implied vol ran the *wrong* way (t −1.8): stocks whose options looked cheap vs recent moves did better, not worse.
- Caveat: 23 months is short; a real effect of ~0.5%/mo could not reach t ≥ 3 here. Free Polygon covers ~2 years only.
