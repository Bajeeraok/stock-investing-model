# 20-day forward record review and 1-month odds remap (2026-12-18)

**Status:** No pipeline bug found. Odds remap tested, not shipped (fails the embargoed holdout).

## Data
Production EOD snapshots 2026-08-25 → 2026-11-19 with a full 20-session outcome: 6,995 stock-days,
61 signal dates, mostly the old 128-ticker list. Prices: yfinance closes; excess = stock − SPY over the
same 20 sessions. Windows overlap, so this is roughly 3–4 independent months, all in one falling market.
Scripts: `~/model_exp/live/{build_ds,analyze,odds,remap_hist}.py` (not committed; inputs are prod snapshots).

## Bug checks (passed)
- Benchmark is SPY on every row; stored excess = return − SPY return to float precision.
- Stored returns match close-to-close prices within 0.005 pts.
- Odds "came true" uses the same event the model is trained on (close 20 sessions later ≥ +N%,
  `signals/ml_models.py` target vs `build_prob_calibration`).
- The old `data/calibration/ml_horizons.json` isotonic map (maps every prob to ~51%) is not used for
  the pooled odds (`method=pooled_blend` is skipped), so it does not distort shown odds.

## What the 20-day record shows
| Slice | n | vs SPY | Beat SPY |
|---|---:|---:|---:|
| All tracked stocks | 6,995 | −2.8% | 41.8% |
| Full-go entries | 111 | +0.5% | 50.5% |
| BUY | 8 | +4.5% | 62.5% |
| AVOID | 135 | +1.9% | 62.2% |
| SELL | 213 | −3.2% | 35.2% |
| 4/4 gates | 130 | +0.7% | 52.3% |
| 3/4 gates | 1,513 | −4.3% | 38.9% |

Per gate (pass vs fail, vs SPY): regime +2.7 pts (works); valuation −2.3, ML −1.1, momentum −1.1 (inverted
in this window). Composite score ranks correctly: per-date rank correlation with 20d excess +0.10,
positive on 72% of dates. The broad −2.8% is mostly the universe (128 high-beta names) trailing SPY.

## 1-month odds remap
Current odds model (≥ 2026.11.1), Nov 5–19, n = 1,374: said 34.6%, came true 14.4%; ranking is good
(AUC 0.70). A remap fit on Nov 5–11 improves Nov 12–19 (Brier skill +7% vs −25% raw), but no 20-session
embargo is possible inside 11 dates, so it fails the agreed design.

Embargoed check on the pooled model's 2019–2026 walk-forward predictions (435k rows): the shown blend is
already calibrated (said 24%, came true 24–26% by year). Fit 2019–22, test 2023–26 (25-session embargo):
| Remap | Skill vs raw on 2023–26 | Live Nov said / skill vs base |
|---|---:|---|
| None (raw) | 0 | 34.6% / −28% |
| Isotonic | −0.6% | 38.0% / −39% |
| Isotonic + market state (SPY 20d, vol, 200d, drawdown) | −1.7% | 40.0% / −54% |

Historically, odds came true more often after SPY fell (32% vs 25% said when SPY 20d < −3%): dips
usually rebounded. November did not. A remap that fixes November would contradict 7 years of history,
so nothing ships. Re-check when the live record covers a second market type.
