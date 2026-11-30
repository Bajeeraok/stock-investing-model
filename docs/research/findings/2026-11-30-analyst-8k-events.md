# Analyst rating changes and SEC 8-K items vs later returns (2026-11-30)

**Verdict: no edge. Nothing changes in the model.** No input reaches t ≥ 3 or DSR ≥ 0.95.

## Method
- Universe: 658 point-in-time S&P 500 names plus ETFs (research panel, 2006–2026); events from 2012 on.
- Analyst events: FMP `/stable/grades` history (616 tickers with data). Upgrades, downgrades, upgrade *to* a Buy-type
  grade, downgrade *from* a Buy-type grade.
- 8-K events: SEC EDGAR submissions (651 tickers; recent-filings list, back to 2003). Items 1.01, 2.05, 2.06, 3.01,
  4.02, 5.02.
- Entry at the close of the first session after the event date (the reaction day is skipped because the publish time
  is unknown, so the test is what we could still trade). Exit 20 and 60 sessions later.
- Return = stock minus SPY, minus 0.2% round-trip cost.
- t-stat on monthly cohort means with Newey-West lags for overlap; DSR across all 20 variants tried.
- Fixed rules, nothing fitted, so the two periods (2012–18, 2019–26) are both out of sample.

## Results (excess vs SPY after costs, %)

| Signal | Days | Events | Mean | t (all) | 2012–18 mean / t | 2019–26 mean / t | DSR |
|---|---|---|---|---|---|---|---|
| Analyst upgrade | 20 | 15,092 | −0.08 | −0.19 | −0.09 / −0.97 | −0.08 / 0.22 | 0.02 |
| Analyst upgrade | 60 | 14,956 | −0.03 | 0.03 | 0.25 / 0.77 | −0.29 / −0.32 | 0.03 |
| Upgrade to Buy | 60 | 12,262 | −0.03 | 0.04 | 0.16 / 0.54 | −0.20 / −0.22 | 0.03 |
| Analyst downgrade | 20 | 15,223 | 0.04 | −0.04 | −0.01 / −1.08 | 0.09 / 0.53 | 0.03 |
| Analyst downgrade | 60 | 15,050 | 0.26 | 0.37 | 0.50 / 0.27 | 0.04 / 0.27 | 0.07 |
| Downgrade from Buy | 60 | 12,170 | 0.19 | 0.09 | 0.54 / 0.28 | −0.13 / −0.07 | 0.04 |
| 8-K 5.02 officer/director change | 60 | 10,330 | −0.59 | −1.02 | −0.61 / −0.61 | −0.58 / −0.89 | 0.00 |
| 8-K 1.01 material agreement | 60 | 5,853 | −0.51 | −1.28 | −0.68 / −1.01 | −0.47 / −0.81 | 0.00 |
| 8-K 2.05 restructuring | 60 | 241 | 0.57 | 0.38 | −0.14 / −0.28 | 0.78 / 0.60 | 0.07 |
| 8-K 2.06 impairment | 60 | 122 | 0.32 | −0.25 | −1.16 / −0.81 | 0.73 / −0.02 | 0.02 |
| 8-K 3.01 listing notice | 20 | 64 | −1.61 | −1.48 | −3.12 / −2.12 | −1.27 / −1.01 | 0.00 |
| 8-K 4.02 restatement | 60 | 19 | −1.46 | −0.64 | −7.68 / −4.31 | 2.17 / 0.47 | 0.01 |

Full 20-variant table: `backend/scripts/analyst_8k_event_backtest.py` output.

## Reading
- Once the reaction day has passed, analyst rating changes carry no further drift on large caps, in either period.
- Officer changes and material agreements lean slightly negative (−0.5% over 60 days) but t is about −1; noise.
- Restatements (4.02) looked bad in 2012–18 (7 events) and reversed in 2019–26 (12 events). Too few to use.
- Not tested: the news-sentiment layer (~10% of confidence). FMP history needs a higher plan, and nightly snapshots
  don't save the layer's score, so there's no history to test. Insider clusters and post-earnings drift were already
  tested with no edge (SIGNAL_RULES.md).
- Display use is still fine: an upcoming or recent 8-K/rating change is context, not a timing signal.
