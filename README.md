# OKX Confluence Scanner

A lightweight, zero-key Python scanner that pulls real-time market structure and derivatives data from the **OKX Public API** and grades USDT pairs from **`A+` to `D`**.

No API key required. No paid plan. Standard library only.

## What It Checks

For each configured symbol (`*-USDT-SWAP`, with spot fallback):

- **1H & 15m OHLCV Candles** (real closed/live bars from OKX)
- **EMA(9) / EMA(21) Trend Alignment** across `1H` and `15m`
- **Market Structure / BOS** (Break of Structure vs. recent swing high/low)
- **RSI(14)** momentum & overextension filter
- **Relative Volume (15m)** vs. prior 20-bar average
- **24h Range Position** (Discount / Premium liquidity edges)
- **Perpetual Funding Rate** (crowding health check)
- **Open Interest (USD)**

## Grading System (`A+` to `D`)

Each symbol starts at `0` confluence points:

| Factor | Points |
| --- | --- |
| EMA 9/21 alignment (`1H` & `15m`) | `+1` |
| Discount/Premium zone aligned with bias | `+2` (`+1` if near 24h edge) |
| BOS confirmation (`1H` or `15m`) | `+2` (`+1` on RSI rejection) |
| Balanced `RSI(14)` on `1H` | `+1` |
| Elevated relative volume (`>= 1.25x`) | `+1` |
| Healthy funding rate (not crowded) | `+1` (`-1` if crowded) |

- **`A+` (`>= 7`)**: Strong multi-factor confluence
- **`A` (`5–6`)**: Solid setup
- **`B` (`4`)**: Incomplete — watch for trigger
- **`C` (`2–3`)**: Watch-only
- **`D` (`<= 1`)**: No setup / avoid

## Quick Start

```bash
python3 okx_scanner.py
```

Requires **Python 3.9+** and **zero third-party packages**.

## Disclaimer

For **research, educational, and paper/demo analysis only**. This script does not execute trades and is not financial advice. Always verify levels, liquidity, and risk independently.

---

I run this on a 5-minute automated paper-trading watch inside Pickle. If you want to try Pickle too, here is my invite link (both accounts receive full reset tickets):
https://pickle.com/i/LBTC37KX9ZBG
