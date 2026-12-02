# Staged entry vs buy-at-close vs limit at the band (2026-12-02)

**Verdict: no entry style is reliably better; buy rules unchanged.** Script: `docs/research/scripts/entry_bands/staged_entry_bt.py`.

## Test
- Saved production EOD snapshots Mar–Dec 2026; episode = ticker newly enters an entry mode. 0.2% cost, exit at close +20 sessions.
- Limit L = `suggested_buy_price`, else `swing_entry_low`, waiting 10 sessions. Unfilled cash earns 0.
- Staged = half at close, half at L (or at close +10 sessions if unfilled).

| full_go (58 with a limit, all Aug–Dec) | Return | vs SPY |
|---|---:|---:|
| All at close | −1.3% | +1.4 pts |
| Limit only (41% filled) | −1.9% | +1.0 pts |
| Staged | −2.3% | +0.5 pts |

- hard_lock names: limit beat close by 2.7 pts in Aug–Dec (selloff) but lost 0.6 pts in Mar–Jul. The edge is market direction, not entry skill.
- Staging trims the worst 5% outcome by about 2 pts only.

## Band fill odds (weekly sample, low reaches level within 10 sessions)

| Gap below price | swing_entry_low | suggested_buy_price | st_band.low |
|---|---:|---:|---:|
| 0–1% | 90% | 87% | 81% |
| 1–2% | 78% | 65% | 68% |
| 2–4% | 61% | 54% | 56% |
| 4–8% | 49% | 36% | 50% |
| >8% | 34% | 32% | 36% |
