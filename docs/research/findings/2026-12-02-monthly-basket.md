# Monthly top-25 S&P 500 basket vs SPY (2026-12-02)

**Verdict: fails the bar (t ≥ 3, positive deflated Sharpe). Research only; nothing changes in the model.**

## Test (`docs/research/scripts/basket/basket_bt.py`)
- Point-in-time S&P 500 membership, monthly rebalance 2007–2026 (237 months), equal-weight top 25.
- Factors: 12-1 momentum, low 252-day volatility, gross profit / assets from EDGAR filings filed before each date
  (quality covers 288 names, 2010+), rank blend, and blend with a 15% stop.
- 0.2% cost on the replaced fraction each month. Fixed literature factors, no fitted parameters.
- Survivor-biased: about a third of past members have no Yahoo prices, mostly failures, so results are flattered.

| Basket | Annual return | Years beating SPY | Max drawdown | Excess / month vs SPY | t | DSR |
|---|---:|---:|---:|---:|---:|---:|
| SPY | 12.2% | – | −51% | – | – | – |
| Momentum | 12.0% | 40% | −54% | +0.02% | 0.07 | 0.13 |
| Quality (2010+) | 15.0% | 40% | −32% | −0.05% | −0.29 | 0.07 |
| Low volatility | 10.1% | 40% | −31% | −0.13% | −0.58 | 0.04 |
| Blend | 10.2% | 45% | −37% | −0.20% | −0.96 | 0.02 |
| Blend + 15% stop | 8.3% | 35% | −41% | −0.29% | −1.37 | 0.01 |

- Probability of backtest overfitting across variants: 0.34.
- Halves (2007–16 vs 2017–26) disagree in sign for low vol, quality and momentum.
- Only useful property: low volatility gave up ~2%/yr for a much smaller drawdown (−31% vs −51%).
