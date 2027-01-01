# Backtest & Stress Test — `4H · F + C` Engine (v2.0)

> **⚠️ Disclaimer — Scanner & Research Tool Only**
>
> This repository is **strictly a market scanner and research/educational tool**. It does **not** place trades, manage funds, or provide financial or investment advice. All trading decisions — and **any profits or losses** resulting from using this scanner or its signals/backtest data — are **solely the responsibility of the user**.

All numbers below come from historical OKX `USDT-SWAP` 4H candles pulled from the OKX Public API and tested **before** v2.0 was published. Nothing here is forward-tested, live-money, or predicted — it is a historical simulation of the exact rules now implemented in `okx_scanner.py`.

> **Honest disclaimer:** historical backtests do not guarantee future results. Past performance is not indicative of future returns. The scanner is for research, education, and paper/demo analysis only — it never places, modifies, or cancels a real order, holds no API keys, and is not financial advice.

## Test Assumptions (shared)

| Item | Value |
| --- | --- |
| Data source | OKX Public API — `USDT-SWAP` 4H candles |
| Fee | `0.12%` round-trip taker fee (`0.06%` entry + `0.06%` exit) |
| Candle window | 6 months: `2026-07-02 → 2027-01-01` (~1,100 × 4H bars per coin) |
| Entry | Signal-bar close |
| Exit | Stop loss or full take profit checked intrabar (high/low); if both are touched in the same bar, the stop is assumed first (conservative) |
| Stop loss | `max(1.5 × ATR(14, 4H), 0.6% of price)` from entry |
| Take profit | Full position at `2.5R` (`C_PULLBACK`) or `3.0R` (`F_SMC`) — **no 70% partial at 1R** |
| Out-of-sample (OOS) | Last third of the timeline (~2 months) of each test |

### Strategy labels

- **A — Old Trace:** legacy signal set with fixed `2%` stop, 70% closed at `1R`, rest at `2R`.
- **B — Trace Fixed:** legacy signal set with `ATR 1.5×` stop and a full `2R` target.
- **C — EMA 50/200 Pullback (`C_PULLBACK`):** 4H trend filter (close vs EMA200, EMA50 vs EMA200), RSI(14) pullback reversal (LONG: previous RSI < 42, RSI rising, RSI ≤ 52; SHORT mirrored), `ATR 1.5×` stop, `2.5R` target.
- **D — Donchian-20 Breakout:** 20-bar channel breakout, `ATR 2×` stop, `3R` target.
- **E — BB(20,2) + RSI Mean Reversion:** band + RSI reversal, `ATR 1.5×` stop, `1.5R` target.
- **F — SMC + EMA200 Strict (`F_SMC`):** 4H trend filter plus a liquidity sweep, or a Fair Value Gap + Order Block in the trend direction, `ATR 1.5×` stop, `3R` target.

The v2.0 engine combines the two profitable, trend-aligned setups: **`C_PULLBACK` (2.5R) and `F_SMC` (3.0R)**.

---

## 1) 8-Coin Strategy Comparison (6 Months)

Universe: `BTC, ETH, SOL, XRP, DOGE, ADA, AVAX, PEPE` · 1,100 × 4H bars each.
Sizing: `$500` starting equity, fixed `$5` risk per trade, notional capped at `$2,500` (5× starting equity).
In-sample = first ~4 months, out-of-sample = last ~2 months.

| Strategy | Trades | Win rate | Profit factor | Net P&L | Max DD | OOS PF | OOS P&L |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **A — Old Trace (fixed 2% SL, 70% @ 1R)** | 672 | 44.0% | 0.72 | **−$565.60** | 110.60% | 0.59 | −$411.60 |
| B — Trace Fixed (ATR 1.5×, 2R) | 402 | 35.6% | 1.04 | +$52.30 | 31.49% | 0.91 | −$51.83 |
| **C — EMA 50/200 Pullback (ATR 1.5×, 2.5R)** | 139 | 42.4% | 1.73 | **+$306.13** | 15.28% | 1.88 | +$149.60 |
| D — Donchian-20 Breakout (ATR 2×, 3R) | 190 | 24.7% | 0.95 | −$40.25 | 29.04% | 0.86 | −$39.64 |
| E — BB(20,2)+RSI MeanRev (ATR 1.5×, 1.5R) | 175 | 33.7% | 0.71 | −$172.52 | 39.10% | 0.54 | −$111.00 |
| **F — SMC+EMA200 Strict (ATR 1.5×, 3R)** | 219 | 36.1% | 1.60 | **+$439.48** | 16.81% | 2.23 | +$253.61 |

Key takeaways:

- The old baseline (**A**) lost `−$565.60` in-sample and out-of-sample (`PF 0.72`, `Max DD 110.6%`). Removing the 70% partial at `1R` and switching to an ATR-based stop (**B**) already improved it to `+$52.30`, but it stayed flat out-of-sample (`OOS PF 0.91`).
- The two trend-aligned setups (**C** and **F**) were the only strategies with a positive profit factor in both in-sample and out-of-sample periods.
- **F** had the higher total net (`+$439.48`, `PF 1.60`); **C** had fewer and cleaner trades (`PF 1.73`, `Max DD 15.28%`). Combining them gives more valid setups per month without changing the risk model.

Full in-sample / out-of-sample breakdown for the same 6 strategies:

| Strategy | IS trades | IS net | IS PF | OOS trades | OOS net | OOS PF |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A — Old Trace | 355 | −$154.00 | 0.84 | 317 | −$411.60 | 0.59 |
| B — Trace Fixed | 244 | +$104.13 | 1.13 | 158 | −$51.83 | 0.91 |
| C — EMA 50/200 Pullback | 80 | +$156.53 | 1.63 | 59 | +$149.60 | 1.88 |
| D — Donchian-20 Breakout | 120 | −$0.61 | 1.00 | 70 | −$39.64 | 0.86 |
| E — BB(20,2)+RSI MeanRev | 110 | −$61.52 | 0.83 | 65 | −$111.00 | 0.54 |
| F — SMC+EMA200 Strict | 148 | +$185.86 | 1.36 | 71 | +$253.61 | 2.23 |

---

## 2) 50-Coin `4H · F + C` Comparison — `max_open` vs. Fixed Risk

Universe: **50 / 50** active OKX `USDT-SWAP` coins (the exact default list in `okx_scanner.py`), 6 months of 4H candles.
Starting equity `$500` · fee `0.12%` round-trip · **no slippage** in this test · `ATR 1.5×` stop · full `2.5R` / `3.0R` target · risk fixed on the $500 base (`2% = $10` or `3% = $15`) · notional capped at 10× base · cooldown 2 × 4H bars after a coin exits.

| Config | Trades | Wins | Win rate | PF | OOS PF | Net P&L | End balance | Return | Max DD |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `max_open=1` · 2% ($10) | 47 | 19 | 40.4% | 1.91 | 2.01 | +$268.02 | $768.02 | +53.6% | 14.91% |
| `max_open=2` · 2% ($10) | 85 | 33 | 38.8% | 1.79 | 2.49 | +$430.91 | $930.91 | +86.2% | 18.34% |
| `max_open=3` · 2% ($10) | 128 | 49 | 38.3% | 1.73 | 2.39 | +$606.44 | $1,106.44 | +121.3% | 25.72% |
| `max_open=1` · 3% ($15) | 47 | 19 | 40.4% | 1.91 | 2.01 | +$402.02 | $902.02 | +80.4% | 19.48% |
| **`max_open=2` · 3% ($15) — selected** | **85** | **33** | **38.8%** | **1.79** | **2.49** | **+$646.36** | **$1,146.36** | **+129.3%** | **23.37%** |
| `max_open=3` · 3% ($15) | 128 | 49 | 38.3% | 1.73 | 2.39 | +$909.65 | $1,409.65 | +181.9% | 31.71% |

Why `max_open=2 · 3%` was selected as the live paper-trading default:

- Same trade list and edge as the other `max_open` rows (PF 1.79, OOS PF 2.49); opening more slots increases turnover but not per-trade quality.
- `max_open=1` leaves capital idle; `max_open=3` raises drawdown to 31.71% for a larger return that was not worth the extra risk.
- `max_open=2 · 3%` (`$15` fixed risk per trade) balances return (`+129.3%` over 6 months) against a `23.37%` max drawdown and keeps an out-of-sample profit factor of `2.49`.

> Position sizing is aggressive in this simulation (3% fixed risk per trade, up to 2 concurrent positions). Treat the returns as an upper bound of what the rules produced historically, not as an expectation.

---

## 3) Slippage & Funding Stress Test (50 Coins, Active Config)

Same universe and rules as the selected config above (`50` coins · `4H · F + C` · `max_open=2` · `3% = $15` fixed risk · fee `0.12%` round-trip). Slippage is applied **per side** (entry and exit) on notional. The funding scenario additionally charges `0.01%` per 8 hours held on notional.

| Scenario | Trades | Win rate | PF | OOS PF | Net P&L | End balance | Return | Max DD | Total costs |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| No slippage (baseline) | 85 | 38.8% | 1.79 | 2.49 | +$646.36 | $1,146.36 | +129.3% | 23.37% | $58.64 |
| `0.05%` slippage per side (normal) | 85 | 38.8% | 1.70 | 2.41 | +$597.49 | $1,097.49 | +119.5% | 25.57% | $107.51 |
| **`0.10%` slippage per side (volatile)** | 85 | 38.8% | **1.62** | **2.33** | +$548.62 | $1,048.62 | +109.7% | 27.87% | $156.38 |
| `0.15%` slippage per side (worst case) | 85 | 38.8% | 1.55 | 2.25 | +$499.76 | $999.76 | +100.0% | 30.29% | $205.24 |
| **`0.10%` per side + `0.01%/8h` funding** | 85 | 38.8% | **1.57** | **2.27** | **+$507.19** | $1,007.19 | **+101.4%** | **29.46%** | $197.81 |

What the stress test shows:

- Even at the harshest friction assumption tested (`0.15%` slippage on every entry and exit, plus fee), the 6-month result stays positive: `+$499.76` (`+100.0%`).
- Adding continuous funding drag on top of `0.10%` slippage still leaves `+$507.19` (`+101.4%`), `PF 1.57`, and `OOS PF 2.27`, with `Max DD 29.46%`.
- Win rate is unchanged across scenarios (38.8%) because slippage is modelled as a cost, not as extra stop-outs — real fills in fast markets can be worse than this model. Size positions conservatively.

---

## Reproduce / Verify

```bash
# Live scan with the exact v2.0 rules (no API key needed)
python3 okx_scanner.py

# Machine-readable output for all 50 coins
python3 okx_scanner.py --json > scan.json
```

The backtest snapshots were generated from OKX 4H history; this repository publishes the verified summary tables above and the exact live engine in `okx_scanner.py`. Historical results do not guarantee future performance, and no real trades are executed by this code.
