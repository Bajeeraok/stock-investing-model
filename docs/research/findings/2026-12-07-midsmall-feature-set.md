# Mid/small caps (S&P 400 + 600): 21-input vs 699-input pooled model
2026-12-07 · Status: tested, not shipped (survivor-biased screen failed)

**Question.** Is there more stock-picking edge outside large caps, where markets are less efficient?

**Data.** Today's S&P 400 + 600 members (1,000 with prices; no point-in-time list, so survivor-biased:
names that failed or were promoted out are missing). Same method as the S&P 500 run: monthly
rebalance, LightGBM walk-forward 2008–2026, 26-session embargo, 10 bps round trip, top 10% equal
weight. n_trials = 8. Script: `backend/scripts/research_feature_set.py --members ... --out feature_set_midsmall.json`.

**Results (226 months).**

| Set | CAGR net | SPY | Excess/month vs SPY | t | DSR | Top vs universe/month | t | IC t |
|---|---|---|---|---|---|---|---|---|
| 21 inputs | 33.8% | 11.5% | +2.59% | 1.65 | 0.76 | +2.01% | 1.48 | 3.3 |
| 699 inputs | 41.9% | 11.5% | +3.19% | 1.96 | 0.99 | +2.61% | 1.85 | 7.7 |

2016–2020 excess of ~7%/month is the survivor bias showing (today's members are the stocks that made it).

**Verdict.** Fails even with the bias in its favor (t < 2 vs SPY and vs the universe average). Not shipped.
Unlike large caps, the 699-input set ranks better than 21 inputs (IC t 7.7), so revisit only with a
point-in-time mid/small member list including delisted names.
