# Momentum and ML gates vs SPY, historical test (2026-12-18)

**Question:** do stocks that pass the momentum or ML gate beat stocks that fail it, measured as 20-session excess return vs SPY?

**Predeclared bar:** pass minus fail >= +0.3% per 20 sessions with t >= 2, on non-overlapping windows (>= 20 sessions apart). Point-in-time S&P 500 members. No fitting (fixed production thresholds), so no embargo needed beyond the walk-forward OOS odds.

| Gate | Period | Independent windows | Pass share | Pass minus fail | t | Verdict |
|---|---|---:|---:|---:|---:|---|
| Momentum, RSI < 70 part | 2002-2026 | 197 | 90% | -0.04% | -0.23 | Fail (no edge) |
| ML, 1-month odds >= 30% | 2019-2026 | 98 | 49% | +0.74% | 1.99 | Fail (just under t 2) |

By market trend (same windows):

| Gate | SPY above 200-day | SPY below 200-day | Since 2021 |
|---|---|---|---|
| Momentum | -0.12% (t -0.66, n 184) | +1.07% (t 1.12, n 13) | -0.11% (t -0.23) |
| ML | +0.28% (t 0.88, n 80) | +2.74% (t 2.03, n 18) | +0.44% (t 1.16) |

Notes:
- The pattern-score half of the momentum gate (pattern >= 35) cannot be rebuilt historically. In live snapshots it is the deciding part on 11% of rows with RSI < 70.
- ML odds are the walk-forward OOS pooled blend (0.3 model + 0.7 history) at each ticker's own target gain.
- Gate spreads involve no extra trading, so the 10 bps cost only lowers both arms equally.
- Universe uses today's price file (names without price data are skipped), so some survivorship remains in both arms.
- The live November sample had ML pass rows 1.1 points worse than fail rows; history says the gate helps most in downtrends, so November looks like an outlier rather than a reversal.

**Decision:** no production change. Neither gate clears the bar. Removing or reweighting a gate changes calls and needs the full promotion bar.

Script: `model_exp/live/gate_hist.py` (outside repo). ML spacing fixed to dates >= 20 sessions apart because OOS panel dates are staggered per ticker.
