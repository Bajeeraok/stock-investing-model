# 699-input pooled feature set; outlook-card and live odds calibration
2026-12-07 · Status: tested, not shipped (outlook "Leans up/down" label removed, display only)

**Question.** (1) Do the outlook card's odds, ranges and bad cases hold out of sample? (2) Does a large
price/volume feature set (~700 inputs) beat the current ~21-input pooled set at picking stocks?

**Data.**
- Outlook: 128 tracked tickers, every 21 sessions 2010–2026, each outlook rebuilt from only the prior 10y.
- Feature set: point-in-time S&P 500 members incl. delisted (`data/universe/sp500_membership.csv`,
  `~/bt/ohlcv2000.pkl`), monthly rebalance (21 sessions), target = next-month return rank, LightGBM,
  yearly walk-forward 2008–2026, train rows end 21 + 26 sessions (embargo) before the test year.
  Portfolio = equal-weight top 10% vs SPY, 10 bps round trip per name replaced. n_trials = 4.
  Inputs: ~175 indicators × (raw, cross-sectional rank, own-history z, rank change) + market inputs.

**Results — outlook card (≈16k checks per period).**

| Period | Said higher | Happened | Brier skill vs base rate | In 50% range | Below bad case (10%) |
|---|---|---|---|---|---|
| 1 week | 53.7% | 55.0% | −0.9% | 47.8% | 11.1% |
| 1 month | 56.2% | 57.6% | −1.1% | 47.2% | 10.5% |
| 3 months | 59.4% | 62.1% | 0.0% | 47.7% | 9.2% |
| 1 year | 65.3% | 71.4% | −2.2% | 46.5% | 8.1% |

Ranges and bad cases are calibrated (ranges a bit narrow since 2020: ~42%). "% higher" has no skill;
"similar setups" doesn't help. Ticker list is today's (winner bias at long horizons).

**Results — live (prod `/api/model-check`, window includes Nov 2026 ~9% SPY drop).** 1-month model
odds, current model: 117 calls, said 35%, happened 26%, skill +3.4% (unproven); older model 892 calls,
skill −54%. Level-touch odds (20d): 1,116 calls, said 53%, happened 73%, well ordered but too low.

**Results — feature set (225 months).**

| Set | Inputs | CAGR net | SPY | Excess/month | t | DSR | 2021+ excess/month |
|---|---|---|---|---|---|---|---|
| Baseline (current-style) | 21 | 17.0% | 11.7% | +0.49% | 2.16 | 0.90 | +0.05% |
| Full | 699 | 15.5% | 11.7% | +0.39% | 1.66 | 0.75 | +0.04% |

Full − baseline: −0.10%/month, t −0.62. 48 single inputs have |t| ≥ 3 (≈2 expected by chance),
all negative: short-term reversal (own-history z of RSI, %b, EMA distance) and high share price.
Turnover ~80–85%/month.

**Verdict.** No promotion. More price/volume variants don't add edge; the baseline misses the bar and
its edge has faded since 2021. Outlook card keeps ranges/bad case and drops the lean label.

**Code.** `backend/scripts/research_outlook_calibration.py`, `backend/scripts/research_feature_set.py`
(outputs `data/research/*.json`; panel cache `~/model_exp/fs/`).

**Revisit.** Non-price data (estimate revisions, earnings surprise, insider, quality), 3-month holding
to cut turnover; level-touch recalibration once live record spans more than one selloff.
