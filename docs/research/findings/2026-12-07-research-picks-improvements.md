# Research picks: 3-month hold, trend gate, rolling training (2026-12-07)

**Status:** Tested, not shipped. None clears the bar (t >= 3, DSR >= 0.95).

Same setup as the 21-input baseline: PIT S&P 500, walk-forward yearly 2008–2026, 26-session embargo,
10 bps round trip, top decile equal weight, 225 months. Deflation now counts 12 trials (was 4), so the
baseline's DSR drops from 0.895 to 0.71. Script: `backend/scripts/research_plan_steps.py`.

| Variant | CAGR net | vs SPY / month | t | DSR | Worst drop | Since 2021 / month |
|---|---:|---:|---:|---:|---:|---:|
| Baseline, 1-month hold | 17.0% | +0.49% | 2.16 | 0.71 | −47.7% | +0.05% |
| Step 1: 3-month staggered hold | 13.9% | +0.22% | 1.35 | 0.36 | −49.6% | +0.00% |
| Step 2: gate (SPY < 200d MA → cash) | 12.6% | +0.06% | 0.22 | 0.07 | **−21.5%** | −0.38% |
| Step 2: gate → hold SPY | 15.1% | +0.30% | 1.64 | 0.48 | −45.5% | +0.08% |
| Step 3: rolling 5-year training | 10.3% | −0.01% | −0.03 | 0.04 | −66.1% | +0.07% |
| Step 3: rolling 8-year training | 16.2% | +0.44% | 1.93 | 0.60 | −47.7% | +0.27% |

SPY: 11.7% CAGR, −45.5% worst drop. SPY with the same gate to cash: 9.1% CAGR, −19.2% worst drop.
Gated picks vs gated SPY (in-market months only, n=173): +0.40%/month, t 1.70; since 2021 +0.12%.

Takeaways:
- Holding longer lowers turnover (85% → 30%) but cuts the edge more than costs; the signal is one-month.
- The trend gate is what halves drawdowns (it does the same for plain SPY); the picks add ~3.5%/yr on
  top of a gated SPY at similar drawdown, but not significantly.
- Shorter training windows don't revive the post-2021 edge; 8 years helps recent months slightly.
