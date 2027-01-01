# OKX Confluence Scanner — v2.0 (Revised)

A lightweight, zero-key Python scanner that pulls real-time market structure, trend, and derivatives data from the **OKX Public API** and scans all **50 active `USDT-SWAP` crypto pairs** with the backtested **`4H · F + C`** engine.

No API key required. No paid plan. Standard library only. It reads public market data and never places an order.

> **⚠️ Disclaimer — Scanner & Research Tool Only**
>
> This repository is **strictly a market scanner and research/educational tool**. It does **not** place trades, manage funds, or provide financial or investment advice. All trading decisions — and **any profits or losses** resulting from using this scanner or its signals/backtest data — are **solely the responsibility of the user**.

## What's New in v2.0

- **50-coin universe** — the full backtested list of active OKX `USDT-SWAP` pairs (spot fallback if a swap is unavailable).
- **`4H · F + C` strategy engine** — 4H `EMA 50/200` trend filter + `C_PULLBACK` (`2.5R`) and `F_SMC` (`3.0R`) triggers.
- **ATR-based risk model** — stop distance `max(1.5 × ATR(14, 4H), 0.6% of price)`, full target at `2.5R` / `3.0R`; the legacy 70% partial close at `1R` is removed.
- **6-month backtest + slippage stress test** — full numbers in [`BACKTEST.md`](BACKTEST.md).
- **Clean CLI** — table or JSON output, symbol filter, `--limit`, adjustable workers/timeout.

## Strategy Rules (`4H · F + C`)

### 1. 4H trend filter (`EMA 50 / EMA 200`)

Requires at least 200 × 4H candles of history (no trend signal on new listings).

| Condition | Bias |
| --- | --- |
| Close > EMA200 **and** EMA50 > EMA200 | `BULL` |
| Close < EMA200 **and** EMA50 < EMA200 | `BEAR` |
| Anything else | `RANGE` (no setup) |

### 2. Entry triggers (checked in this order)

| Trigger | Target | LONG | SHORT |
| --- | ---: | --- | --- |
| **`C_PULLBACK`** | `2.5R` | Previous 4H RSI(14) < 42, RSI turns up, RSI ≤ 52 | Previous RSI > 58, RSI turns down, RSI ≥ 48 |
| **`F_SMC`** | `3.0R` | 4H `BULL_SWEEP`, **or** 4H `BULL_FVG` + `BULL_OB` | 4H `BEAR_SWEEP`, **or** 4H `BEAR_FVG` + `BEAR_OB` |

- **Sweep:** wick breaks the prior 10-bar high/low and the candle closes back inside the range.
- **FVG:** most recent unmitigated 3-candle Fair Value Gap among the last ~10 bars.
- **Order Block:** last opposite candle before an impulsive body move (`≥ 1.8×` the prior body).

### 3. Stop loss and take profit

```
SL distance = max(1.5 × ATR(14, 4H), 0.6% × entry price)
Stop loss   = entry − SL distance (LONG)  |  entry + SL distance (SHORT)
Take profit = entry + targetR × SL distance (LONG)  |  entry − targetR × SL distance (SHORT)
```

No partial exit at `1R` — the full position runs to `2.5R` (`C_PULLBACK`) or `3.0R` (`F_SMC`).

### 4. Confluence score (`A+` to `D`)

A context score is computed on top of the 4H setup:

| Factor | Points |
| --- | --- |
| 4H EMA 50/200 trend aligned with bias | `+1` |
| 1H / 15m EMA(9/21) aligned with bias | `+1` |
| Discount/Premium 24h zone aligned with bias | `+2` (`+1` if only near the 24h edge) |
| BOS confirmation (`1H` or `15m`) **or** 5m liquidity sweep | `+2` |
| 5m Fair Value Gap aligned with bias | `+1` |
| 15m Order Block aligned with bias | `+1` |
| Relative volume (`15m`, `>= 1.25×`) | `+1` |
| Healthy funding rate (not crowded) | `+1` (`−1` if crowded) |

Grading:

- **`A+`** — an active 4H `F + C` setup is present (score shown as `≥ 8`)
- **`A`** — no 4H setup, but confluence score `≥ 6`
- **`B`** — score `4–5`
- **`C`** — score `2–3`
- **`D`** — score `≤ 1`

## Quick Start

```bash
# Scan all 50 USDT-SWAP coins (table output)
python3 okx_scanner.py

# Faster smoke test
python3 okx_scanner.py --limit 10

# Pick specific coins
python3 okx_scanner.py --symbols BTC,ETH,SOL,PEPE

# Machine-readable JSON (meta + all per-coin fields)
python3 okx_scanner.py --json > scan.json
```

Requires **Python 3.9+** and **zero third-party packages**.

### CLI Options

| Flag | Default | Description |
| --- | --- | --- |
| `--symbols BTC,ETH,...` | 50-coin universe | Comma-separated coin list to scan |
| `--limit N` | `0` (all) | Scan only the first `N` coins |
| `--workers N` | `6` | Concurrent HTTP workers |
| `--timeout SECONDS` | `8` | Per-request timeout |
| `--json` | off | Print JSON instead of the table |

### Table Output

1. **4H F + C SETUPS** — only coins with an active `C_PULLBACK` or `F_SMC` trigger: grade, setup/target, bias, price, RSI(14) 4H, stop loss, take profit, risk %, funding %, open interest ($M).
2. **FULL CONFLUENCE WATCHLIST** — all scanned coins sorted by grade and score, with 4H trend, 24h change, RSI 4H/1H, relative volume, setup, and the top reason.

Every JSON result also includes EMA50/EMA200, ATR(14) 4H, 4H FVG/OB/sweep states, 1H/15m BOS, 5m FVG/sweep, 15m OB, range position, and the list of confluence reasons.

## Backtest Summary (6 Months, Real OKX 4H Data)

Full tables, assumptions, and the slippage/funding stress test are in [`BACKTEST.md`](BACKTEST.md).

| Test | Result |
| --- | --- |
| 8-coin strategy comparison (`$500`, `$5` risk) | Legacy baseline **A lost `−$565.60`** (`PF 0.72`); **`F` `+$439.48`** (`PF 1.60`, `OOS PF 2.23`); **`C` `+$306.13`** (`PF 1.73`, `OOS PF 1.88`) |
| 50-coin `4H · F + C`, active config `max_open=2 · 3% ($15)` | **`+$646.36` / `+129.3%`** · `PF 1.79` · `OOS PF 2.49` · `Max DD 23.37%` · 85 trades · 38.8% win rate |
| Slippage stress `0.10%` per side + `0.01%/8h` funding | **`+$507.19` / `+101.4%`** · `PF 1.57` · `OOS PF 2.27` · `Max DD 29.46%` |

**Historical backtests do not guarantee future results.** These are simulated results on past candles with simplified fill assumptions, not live trading performance. The scanner is for research, educational, and paper/demo analysis only; it does not execute trades and is not financial advice. Always verify levels, liquidity, and risk independently.

## Disclaimer

For **research, educational, and paper/demo analysis only**. This script does not execute trades and is not financial advice. Always verify levels, liquidity, and risk independently.

---

I run this engine on a 5-minute automated paper-trading watch inside Pickle. If you want to try Pickle too, here is my invite link (both accounts receive full reset tickets):
https://pickle.com/i/LBTC37KX9ZBG
