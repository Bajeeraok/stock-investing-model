# Loss control on short-term uptrend BUYs: stops, earnings, market filters, sizing
2026-11-30 · Status: tested, not shipped

**Verdict: no rule changes.** Stops make losses smaller but do not make the BUY profitable; nothing reaches t ≥ 3.
The current short-term stop (max(1.5 × ATR × prior VIX / 20, 4% of spot)) has the smallest tail of the plain stops tested at the same average return, so it stays.

## Question
Can stop width, breakeven/trailing/time stops, avoiding earnings, market filters or position sizing turn the
short-term band BUY into "losses small and rare, gains bigger"?

## Data
- Universe: point-in-time S&P 500 members (`backend/data/universe/sp500_membership.csv`), Yahoo daily OHLC 2006–2026
  (research panel). **Survivorship bias:** 336 of 994 past members (delisted/acquired) have no Yahoo history, so results are flattered.
- Earnings dates: FMP `/stable/earnings` (date only, no before/after-market flag); 592 of 603 traded tickers have dates.
- Entry: every 5th session, close > MA50 > MA200; buy the next open. Plan: stop 2 × ATR14 below entry, target 3 × ATR14 above,
  max 20 sessions, 10 bp round trip. Gaps fill at the open; stop wins when stop and target are hit the same day.
- 159,509 trades. Split 2006–15 / 2016–26 (rules were fixed before looking; the second half is the check).
- `t_own` = Newey-West t (1 lag) on monthly cohort means of the variant's own returns. Filter rows: "vs base" = mean of the trades the filter skips.

## Results (2016–26 half; 2006–15 has the same signs unless noted)

| Variant | Mean/trade | Loss rate | Avg gain | Avg loss | Worst 1% | Worst 5% avg | Days | t_own | vs base (t) |
|---|---|---|---|---|---|---|---|---|---|
| Base 2×ATR stop / 3×ATR target | 0.28% | 52.7% | 5.27% | −4.19% | −10.1% | −8.8% | 11.4 | 1.2 | — |
| No stop, no target, hold 20 | 0.57% | 45.1% | 5.64% | −5.60% | −21.0% | −17.6% | 20 | 1.3 | +0.24 (1.2) |
| Stop only, no target | 0.34% | 56.3% | 6.11% | −4.12% | −10.3% | −8.9% | 14.4 | 1.4 | +0.08 (1.5) |
| 3×ATR stop | 0.40% | 45.7% | 5.09% | −5.18% | −12.7% | −11.3% | 13.7 | 1.4 | +0.09 (1.7) |
| VIX-scaled stop, 4% floor (current rule) | 0.28% | 52.2% | 5.13% | −4.16% | **−8.7%** | **−7.6%** | 11.6 | 1.4 | +0.02 (1.0) |
| Breakeven after +1 ATR | 0.14% | 71.6% | 5.87% | −2.13% | −9.2% | −8.1% | 8.5 | 0.5 | −0.14 (−2.6) |
| Trail 2 ATR from high | 0.13% | 60.6% | 4.56% | −2.75% | −8.1% | −7.1% | 8.3 | 0.5 | −0.15 (−2.4) |
| Time stop: exit day 10 if red | 0.23% | 58.3% | 5.49% | −3.53% | −9.6% | −8.4% | 10.3 | 0.9 | −0.06 (−2.9) |
| Exit the session before earnings | 0.26% | 51.3% | 4.47% | −3.74% | −9.2% | −8.1% | 10.7 | 1.0 | −0.04 (−1.7) |
| Skip if earnings inside 20 sessions | 0.29% | 52.0% | 5.02% | −4.07% | −9.6% | −8.4% | 12.2 | 1.3 | skipped 0.27% |
| Skip when SPY < 200-day | 0.28% | 52.7% | 5.20% | −4.14% | −10.0% | −8.8% | 11.4 | 0.6 | skipped 0.32% |
| Skip when VIX > 30 | 0.23% | 53.1% | 5.19% | −4.16% | −10.0% | −8.8% | 11.4 | 1.1 | skipped 2.56%* |

\*Only ~2–3% of entries; skipped trades averaged −1.67% in 2006–15 but +2.56% in 2016–26. The sign flips, so it is unstable.

- Benchmark: SPY over the same 20 sessions averaged **+0.74%** against +0.27% per base trade (≈11.5 days held). The entry itself has no edge vs SPY.
- Sizing (monthly cohorts of base trades): equal dollars −0.01%/month, sd 2.16%, worst month −11.4%;
  equal risk (size ∝ 1/ATR%) −0.03%/month, sd 1.99%, worst month −10.3%. Less volatile, no more return.

## Reading
- **Stops trade return for a smaller tail.** Removing the stop doubles the mean but doubles the worst-1% loss (−21% vs −10%).
  Stops make losses smaller, not rarer (loss rate 53% vs 45%).
- **Breakeven, trailing and time stops** raise the loss rate to 58–72% and halve the mean; significantly worse in 2016–26. Rejected.
- **Earnings:** holding through earnings costs nothing on average. Exiting before earnings trims the worst 5% by ~0.7 pt for ~0.02–0.04 pt of mean. Not worth a rule; showing "earnings inside your hold" as a warning is fine (display only).
- **Market filters** (SPY 200-day, VIX > 30) don't separate good from bad entries consistently across halves.
- No variant reaches t ≥ 3, so none clears the promotion bar. Loss control can shape the risk of a signal but cannot create the edge; that has to come from the entry.

## Code
`docs/research/scripts/loss_control/fetch_earnings.py` (FMP_API_KEY), `docs/research/scripts/loss_control/loss_control_bt.py`
(`PANEL_DIR` = research panel; `REBUILD=1` to resimulate). No production code changed.

## Revisit
- Rerun on survivorship-free prices (Sharadar, includes delisted names) before trusting any stop result.
- Rerun once an entry signal shows its own edge (options, mid/small caps, revisions): stops should be judged on a signal worth protecting.
