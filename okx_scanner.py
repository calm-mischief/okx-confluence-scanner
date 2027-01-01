#!/usr/bin/env python3
"""
OKX Confluence Scanner v2.0 — standalone OKX Public API scanner.

Zero API keys, zero third-party packages (Python stdlib only).
Educational / paper-analysis tool: it only reads public OKX market data and
never places, modifies, or cancels an order.

Strategy engine — "4H F + C" (the setup selected from a 6-month OKX backtest):
  Trend filter (4H):  close > EMA200 and EMA50 > EMA200  -> LONG
                      close < EMA200 and EMA50 < EMA200  -> SHORT
  C_PULLBACK (2.5R):  RSI(14) on 4H pulls back and turns back with the trend
                      LONG : previous RSI < 42, RSI rising, RSI <= 52
                      SHORT: previous RSI > 58, RSI falling, RSI >= 48
  F_SMC (3.0R):       4H liquidity sweep, or 4H FVG + order block, with the trend
  Risk model:         SL distance = max(1.5 x ATR(14, 4H), 0.6% of price)
                      Full target at 2.5R (C) or 3.0R (F) — no 70% partial at 1R.

A multi-timeframe confluence score (A+ ... D) is also computed from EMA
alignment, 24h range position, BOS, 5m/15m liquidity signals, relative volume,
funding rate, and open interest.

See BACKTEST.md for the historical results behind these rules.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

VERSION = "2.0"
BASE_URL = "https://www.okx.com/api/v5"
USER_AGENT = "okx-confluence-scanner/2.0"
REQUEST_TIMEOUT = 8.0
REQUEST_RETRIES = 3

# 50 active OKX USDT perpetual pairs — the exact universe used in the 6-month backtest.
DEFAULT_FUT = [
    "BTC", "ETH", "SOL", "XRP", "BNB", "DOGE", "ADA", "TRX", "AVAX", "LINK",
    "SUI", "LTC", "BCH", "DOT", "NEAR", "APT", "ARB", "OP", "ATOM", "INJ",
    "TIA", "AAVE", "UNI", "FIL", "ETC", "HBAR", "WLD", "PEPE", "SHIB", "ZEC",
    "STRK", "HOME", "HYPE", "BICO", "BTW", "RIVER", "PUMP", "TRUMP", "TRIA", "ENA",
    "TAO", "PIEVERSE", "TURBO", "OKB", "CNPY", "ONDO", "ZAMA", "VVV", "MINA", "FARTCOIN",
]

GRADE_RANK = {"A+": 5, "A": 4, "B": 3, "C": 2, "D": 1}


# --------------------------------------------------------------------------- #
# HTTP / indicator helpers
# --------------------------------------------------------------------------- #

def fetch_json(url: str, timeout: float = REQUEST_TIMEOUT,
               retries: int = REQUEST_RETRIES) -> Dict[str, Any]:
    """GET a JSON endpoint with small exponential backoff on transient errors."""
    last_err: Optional[Exception] = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as exc:  # network error, timeout, bad JSON
            last_err = exc
            if attempt < retries - 1:
                time.sleep(0.35 * (attempt + 1))
    assert last_err is not None
    raise last_err


def calc_rsi(closes: List[float], period: int = 14) -> float:
    """Wilder RSI. Returns 50.0 when there is not enough history."""
    if len(closes) < period + 1:
        return 50.0
    gains = [max(0.0, closes[i] - closes[i - 1]) for i in range(1, period + 1)]
    losses = [max(0.0, closes[i - 1] - closes[i]) for i in range(1, period + 1)]
    avg_g, avg_l = sum(gains) / period, sum(losses) / period
    for i in range(period + 1, len(closes)):
        d = closes[i] - closes[i - 1]
        avg_g = (avg_g * (period - 1) + max(0.0, d)) / period
        avg_l = (avg_l * (period - 1) + max(0.0, -d)) / period
    return 100.0 if avg_l == 0 else round(100.0 - (100.0 / (1.0 + avg_g / avg_l)), 1)


def calc_ema(vals: List[float], span: int) -> float:
    if not vals:
        return 0.0
    k = 2.0 / (span + 1.0)
    e = vals[0]
    for v in vals[1:]:
        e = v * k + e * (1.0 - k)
    return e


def calc_atr(candles: List[List[str]], period: int = 14) -> float:
    """ATR(period) over the last `period` closed 4H bars (candles oldest -> newest)."""
    if len(candles) < period + 1:
        return float(candles[-1][4]) * 0.02 if candles else 0.0
    trs = []
    for k in range(len(candles) - period, len(candles)):
        h = float(candles[k][2])
        l = float(candles[k][3])
        pc = float(candles[k - 1][4])
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    return sum(trs) / len(trs) if trs else float(candles[-1][4]) * 0.02


def fetch_4h_history(inst: str, target: int = 225, timeout: float = REQUEST_TIMEOUT) -> List[List[str]]:
    """Fetch up to `target` 4H candles (oldest -> newest) so EMA 50/200 is exact."""
    rows: List[List[str]] = []
    after = ""
    for page in range(4):
        endpoint = "candles" if page == 0 else "history-candles"
        url = f"{BASE_URL}/market/{endpoint}?instId={inst}&bar=4H&limit=100"
        if after:
            url += f"&after={after}"
        try:
            data = fetch_json(url, timeout=timeout).get("data") or []
        except Exception:
            break
        if not data:
            break
        rows.extend(data)
        after = data[-1][0]
        if len(rows) >= target:
            break
    seen = {int(x[0]): x for x in rows}
    return [seen[k] for k in sorted(seen.keys())]


# --------------------------------------------------------------------------- #
# Smart-money / liquidity detectors (pure functions on OHLCV lists)
# --------------------------------------------------------------------------- #

def detect_fvg(candles: List[List[str]]) -> str:
    """Most recent unmitigated 3-candle Fair Value Gap (bull or bear)."""
    if len(candles) < 6:
        return "NONE"
    # candles oldest -> newest: [ts, o, h, l, c, v]
    for i in range(len(candles) - 2, max(1, len(candles) - 10), -1):
        h_prev = float(candles[i - 2][2])
        l_prev = float(candles[i - 2][3])
        h_cur = float(candles[i][2])
        l_cur = float(candles[i][3])
        if l_cur > h_prev:
            return "BULL_FVG"
        if h_cur < l_prev:
            return "BEAR_FVG"
    return "NONE"


def detect_sweep(candles: List[List[str]]) -> str:
    """Recent liquidity sweep: wick breaks prior 10-bar high/low, close rejects back."""
    if len(candles) < 14:
        return "NONE"
    prior = candles[-13:-3]
    ph = max(float(x[2]) for x in prior)
    pl = min(float(x[3]) for x in prior)
    last = candles[-2]  # last closed candle
    h, l, c = float(last[2]), float(last[3]), float(last[4])
    if l < pl and c > pl:
        return "BULL_SWEEP"
    if h > ph and c < ph:
        return "BEAR_SWEEP"
    return "NONE"


def detect_ob(candles: List[List[str]]) -> str:
    """Simple Order Block: last opposite candle before an impulsive body move."""
    if len(candles) < 8:
        return "NONE"
    for i in range(len(candles) - 3, max(1, len(candles) - 9), -1):
        o1, h1, l1, c1 = map(float, candles[i][1:5])
        o2, h2, l2, c2 = map(float, candles[i + 1][1:5])
        body1 = abs(c1 - o1)
        body2 = abs(c2 - o2)
        if body1 > 0 and body2 >= body1 * 1.8:
            if c1 < o1 and c2 > o2:
                return "BULL_OB"
            if c1 > o1 and c2 < o2:
                return "BEAR_OB"
    return "NONE"


# --------------------------------------------------------------------------- #
# Core scan
# --------------------------------------------------------------------------- #

def _sig(x: float, digits: int = 10) -> float:
    """Trim floating-point noise without losing precision on micro-cap prices."""
    return float(f"{x:.{digits}g}")


def _fetch_swap_or_spot(base: str, timeout: float) -> Tuple[str, str, Dict[str, Any]]:
    """Return (inst_id, market_type, ticker_data) — USDT-SWAP first, spot fallback."""
    inst = f"{base}-USDT-SWAP"
    payload = fetch_json(f"{BASE_URL}/market/ticker?instId={inst}", timeout=timeout)
    if payload.get("data"):
        return inst, "swap", payload["data"][0]
    inst = f"{base}-USDT"
    payload = fetch_json(f"{BASE_URL}/market/ticker?instId={inst}", timeout=timeout)
    if payload.get("data"):
        return inst, "spot", payload["data"][0]
    raise LookupError(f"{base}: no OKX USDT-SWAP or USDT spot ticker")


def analyze_symbol(sym: str, timeout: float = REQUEST_TIMEOUT) -> Optional[Dict[str, Any]]:
    """Run the full v2.0 scan for one coin. Returns None if data is unavailable."""
    base = sym.upper()
    try:
        inst, market, td = _fetch_swap_or_spot(base, timeout)
        is_swap = market == "swap"

        last = float(td["last"])
        open24 = float(td.get("open24h") or last)
        high24 = float(td.get("high24h") or last)
        low24 = float(td.get("low24h") or last)
        chg24 = ((last - open24) / open24 * 100.0) if open24 else 0.0

        c4h = fetch_4h_history(inst, target=225, timeout=timeout)
        c1h = list(reversed(fetch_json(
            f"{BASE_URL}/market/candles?instId={inst}&bar=1H&limit=32", timeout=timeout
        ).get("data") or []))
        c15 = list(reversed(fetch_json(
            f"{BASE_URL}/market/candles?instId={inst}&bar=15m&limit=32", timeout=timeout
        ).get("data") or []))
        c5m = list(reversed(fetch_json(
            f"{BASE_URL}/market/candles?instId={inst}&bar=5m&limit=20", timeout=timeout
        ).get("data") or []))
        if len(c1h) < 20 or len(c15) < 20:
            return None

        cl4h = [float(x[4]) for x in c4h]
        cl1h = [float(x[4]) for x in c1h]
        hi1h = [float(x[2]) for x in c1h]
        lo1h = [float(x[3]) for x in c1h]
        cl15 = [float(x[4]) for x in c15]
        hi15 = [float(x[2]) for x in c15]
        lo15 = [float(x[3]) for x in c15]
        v15 = [float(x[5]) for x in c15]

        rsi1h, rsi15 = calc_rsi(cl1h), calc_rsi(cl15)
        ema50_4h = calc_ema(cl4h[-120:], 50) if len(cl4h) >= 60 else 0.0
        ema200_4h = calc_ema(cl4h[-210:], 200) if len(cl4h) >= 200 else 0.0
        atr4h = calc_atr(c4h, 14) if len(c4h) >= 16 else last * 0.02
        rsi4h = calc_rsi(cl4h[-40:], 14) if len(cl4h) >= 20 else 50.0
        prev_rsi4h = calc_rsi(cl4h[-41:-1], 14) if len(cl4h) >= 21 else 50.0
        fvg4h = detect_fvg(c4h[-14:]) if len(c4h) >= 14 else "NONE"
        ob4h = detect_ob(c4h[-14:]) if len(c4h) >= 14 else "NONE"
        sweep4h = detect_sweep(c4h[-14:]) if len(c4h) >= 14 else "NONE"

        # 4H trend filter — requires a full EMA200 history, same as the backtest.
        if len(cl4h) >= 200:
            if last > ema200_4h and ema50_4h > ema200_4h:
                ema_t4h = "BULL"
            elif last < ema200_4h and ema50_4h < ema200_4h:
                ema_t4h = "BEAR"
            else:
                ema_t4h = "RANGE"
        else:
            ema_t4h = "RANGE"

        # 4H F + C setup (EMA 50/200 + ATR 1.5x SL + full 2.5R / 3.0R target, no 1R partial).
        setup: Optional[str] = None
        target_r: Optional[float] = None
        stop_loss: Optional[float] = None
        take_profit: Optional[float] = None
        sl_dist: Optional[float] = None
        side: Optional[str] = None

        if ema_t4h in ("BULL", "BEAR"):
            side = "LONG" if ema_t4h == "BULL" else "SHORT"
            if side == "LONG" and prev_rsi4h < 42 and rsi4h > prev_rsi4h and rsi4h <= 52:
                setup, target_r = "C_PULLBACK", 2.5
            elif side == "SHORT" and prev_rsi4h > 58 and rsi4h < prev_rsi4h and rsi4h >= 48:
                setup, target_r = "C_PULLBACK", 2.5
            elif side == "LONG" and (
                sweep4h == "BULL_SWEEP" or (fvg4h == "BULL_FVG" and ob4h == "BULL_OB")
            ):
                setup, target_r = "F_SMC", 3.0
            elif side == "SHORT" and (
                sweep4h == "BEAR_SWEEP" or (fvg4h == "BEAR_FVG" and ob4h == "BEAR_OB")
            ):
                setup, target_r = "F_SMC", 3.0

            if setup and target_r:
                sl_dist = max(last * 0.006, atr4h * 1.5)
                stop_loss = last - sl_dist if side == "LONG" else last + sl_dist
                take_profit = last + target_r * sl_dist if side == "LONG" else last - target_r * sl_dist

        ema9_1h, ema21_1h = calc_ema(cl1h[-25:], 9), calc_ema(cl1h[-25:], 21)
        ema9_15, ema21_15 = calc_ema(cl15[-25:], 9), calc_ema(cl15[-25:], 21)
        ema_t1h = "BULL" if ema9_1h > ema21_1h else "BEAR"
        ema_t15 = "BULL" if ema9_15 > ema21_15 else "BEAR"
        bias = ema_t4h if ema_t4h in ("BULL", "BEAR") else ema_t1h

        bos1h = "BULL" if last > max(hi1h[-14:-2]) else ("BEAR" if last < min(lo1h[-14:-2]) else "RANGE")
        bos15 = "BULL" if last > max(hi15[-14:-2]) else ("BEAR" if last < min(lo15[-14:-2]) else "RANGE")
        fvg = detect_fvg(c5m if len(c5m) >= 8 else c15)
        ob = detect_ob(c15)
        sweep = detect_sweep(c5m if len(c5m) >= 14 else c15)

        avg_v15 = (sum(v15[-24:-4]) / 20.0) if len(v15) >= 24 else 1.0
        cur_v15 = (sum(v15[-4:-1]) / 3.0) if len(v15) >= 4 else avg_v15
        rel_vol = round(cur_v15 / avg_v15, 2) if avg_v15 > 0 else 1.0

        range_pos = ((last - low24) / (high24 - low24) * 100.0) if high24 > low24 else 50.0
        dist_low = max(0.0, (last - low24) / last * 100.0)
        dist_high = max(0.0, (high24 - last) / last * 100.0)
        nearest_edge = min(dist_low, dist_high)

        funding: Optional[float] = None
        oi_usd_m: Optional[float] = None
        if is_swap:
            try:
                fr = fetch_json(
                    f"{BASE_URL}/public/funding-rate?instId={inst}", timeout=timeout
                ).get("data")
                if fr:
                    funding = round(float(fr[0]["fundingRate"]) * 100.0, 4)
            except Exception:
                pass
            try:
                oi = fetch_json(
                    f"{BASE_URL}/public/open-interest?instId={inst}", timeout=timeout
                ).get("data")
                if oi:
                    oi_usd_m = round(float(oi[0]["oiUsd"]) / 1e6, 1)
            except Exception:
                pass

        # Multi-timeframe confluence score (context only; F+C setup drives A+).
        pts = 0
        reasons: List[str] = []
        if ema_t4h == bias and ema_t4h in ("BULL", "BEAR"):
            pts += 1
            reasons.append("4H EMA 50/200 aligned")
        if ema_t15 == bias:
            pts += 1
            reasons.append("1H/15m EMA aligned")
        if (bias == "BULL" and range_pos <= 40) or (bias == "BEAR" and range_pos >= 60):
            pts += 2
            reasons.append("Discount/Premium zone")
        elif nearest_edge <= 1.2:
            pts += 1
            reasons.append("Near 24h edge")
        if (bias == "BULL" and (bos15 == "BULL" or bos1h == "BULL")) or (
            bias == "BEAR" and (bos15 == "BEAR" or bos1h == "BEAR")
        ):
            pts += 2
            reasons.append("BOS confirmation")
        elif (bias == "BULL" and sweep == "BULL_SWEEP") or (bias == "BEAR" and sweep == "BEAR_SWEEP"):
            pts += 2
            reasons.append("5m liquidity sweep")
        if (bias == "BULL" and fvg == "BULL_FVG") or (bias == "BEAR" and fvg == "BEAR_FVG"):
            pts += 1
            reasons.append("5m FVG aligned")
        if (bias == "BULL" and ob == "BULL_OB") or (bias == "BEAR" and ob == "BEAR_OB"):
            pts += 1
            reasons.append("15m order block aligned")
        if rel_vol >= 1.25:
            pts += 1
            reasons.append(f"Relative volume {rel_vol}x")
        if funding is not None:
            if (bias == "BULL" and funding <= 0.015) or (bias == "BEAR" and funding >= -0.015):
                pts += 1
                reasons.append("Healthy funding")
            else:
                pts -= 1
                reasons.append("Crowded funding")

        grade = "A+" if setup else ("A" if pts >= 6 else "B" if pts >= 4 else "C" if pts >= 2 else "D")
        if setup:
            reasons.insert(0, f"4H {setup} ({target_r}R)")
            pts = max(pts, 8)

        return {
            "symbol": base,
            "instId": inst,
            "market": market,
            "price": _sig(last),
            "change24hPct": round(chg24, 2),
            "bias": bias,
            "side": side,
            "setup": setup,
            "targetR": target_r,
            "grade": grade,
            "score": pts,
            "entry": _sig(last) if setup else None,
            "stopLoss": _sig(stop_loss) if stop_loss is not None else None,
            "takeProfit": _sig(take_profit) if take_profit is not None else None,
            "riskPct": round(sl_dist / last * 100.0, 2) if sl_dist else None,
            "atr4h": _sig(atr4h),
            "ema50_4h": _sig(ema50_4h),
            "ema200_4h": _sig(ema200_4h),
            "emaTrend4h": ema_t4h,
            "emaTrend1h": ema_t1h,
            "emaTrend15m": ema_t15,
            "rsi4h": rsi4h,
            "prevRsi4h": prev_rsi4h,
            "rsi1h": rsi1h,
            "rsi15m": rsi15,
            "fvg4h": fvg4h,
            "ob4h": ob4h,
            "sweep4h": sweep4h,
            "bos1h": bos1h,
            "bos15m": bos15,
            "fvg5m": fvg,
            "ob15m": ob,
            "sweep5m": sweep,
            "rangePos24h": round(range_pos, 1),
            "distLow24hPct": round(dist_low, 2),
            "relVol": rel_vol,
            "fundingPct": funding,
            "oiUsdM": oi_usd_m,
            "candles4h": len(c4h),
            "reasons": reasons[:6],
        }
    except Exception:
        return None


# --------------------------------------------------------------------------- #
# Output formatting
# --------------------------------------------------------------------------- #

def _fmt_price(x: Optional[float]) -> str:
    if x is None:
        return "-"
    if x == 0:
        return "0"
    if abs(x) >= 1000:
        return f"{x:,.2f}"
    if abs(x) >= 1:
        return f"{x:.4f}".rstrip("0").rstrip(".")
    return f"{x:.6g}"


def _fmt_setup(row: Dict[str, Any]) -> str:
    if not row.get("setup"):
        return "-"
    return f"{row['setup']} {row['targetR']}R"


def print_table(rows: List[Dict[str, Any]], total: int, elapsed: float) -> None:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    setups = [r for r in rows if r.get("setup")]
    grade_counts: Dict[str, int] = {}
    for r in rows:
        grade_counts[r["grade"]] = grade_counts.get(r["grade"], 0) + 1
    grades_txt = ", ".join(f"{g}:{grade_counts[g]}" for g in ("A+", "A", "B", "C", "D") if g in grade_counts)

    print(f"OKX Confluence Scanner v{VERSION} | 4H F+C engine | {now}")
    print(f"Scanned {len(rows)}/{total} USDT pairs in {elapsed:.1f}s | "
          f"4H setups: {len(setups)} | Grades: {grades_txt or 'none'}")
    print()

    header = (f"{'SYMBOL':<10} {'GRADE':<5} {'SETUP':<15} {'BIAS':<5} {'PRICE':>12} "
              f"{'RSI4H':>6} {'STOP':>12} {'TARGET':>12} {'RISK%':>6} {'FUND%':>8} {'OI$M':>9}")
    print("=== 4H F + C SETUPS (EMA 50/200 trend + C_PULLBACK 2.5R / F_SMC 3.0R, ATR 1.5x stop) ===")
    if setups:
        print(header)
        for r in setups:
            fund_s = f"{r['fundingPct']:+.4f}" if r['fundingPct'] is not None else "n/a"
            oi_s = f"{r['oiUsdM']:.1f}" if r['oiUsdM'] is not None else "n/a"
            print(
                f"{r['symbol']:<10} {r['grade']:<5} {_fmt_setup(r):<15} {r['bias']:<5} "
                f"{_fmt_price(r['price']):>12} {r['rsi4h']:>6} {_fmt_price(r['stopLoss']):>12} "
                f"{_fmt_price(r['takeProfit']):>12} {r['riskPct']:>6} {fund_s:>8} {oi_s:>9}"
            )
    else:
        print("  No active 4H F+C setup on the scanned pairs right now.")
    print()

    print("=== FULL CONFLUENCE WATCHLIST (A+ to D) ===")
    print(f"{'SYMBOL':<10} {'GRADE':<5} {'PTS':>3} {'BIAS':<5} {'4H TREND':<9} {'PRICE':>12} "
          f"{'24H%':>8} {'RSI4H':>6} {'RSI1H':>6} {'RV':>6} {'SETUP':<15} TOP REASON")
    for r in rows:
        top = r["reasons"][0] if r["reasons"] else "-"
        print(
            f"{r['symbol']:<10} {r['grade']:<5} {r['score']:>3} {r['bias']:<5} {r['emaTrend4h']:<9} "
            f"{_fmt_price(r['price']):>12} {r['change24hPct']:>+8.2f} {r['rsi4h']:>6} {r['rsi1h']:>6} "
            f"{r['relVol']:>6} {_fmt_setup(r):<15} {top}"
        )
    print()
    print("Educational / paper-analysis output only — no orders are placed. Not financial advice.")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="OKX Confluence Scanner v2.0 — zero-dependency 4H F+C scanner (public data only).",
    )
    p.add_argument("--symbols", help="Comma-separated coin list (e.g. BTC,ETH,SOL). Default: 50-coin universe.")
    p.add_argument("--limit", type=int, default=0, help="Scan only the first N coins (0 = all).")
    p.add_argument("--workers", type=int, default=6, help="Concurrent HTTP workers (default 6).")
    p.add_argument("--timeout", type=float, default=REQUEST_TIMEOUT, help="Per-request timeout in seconds.")
    p.add_argument("--json", action="store_true", help="Print machine-readable JSON instead of a table.")
    return p


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)

    if args.symbols:
        symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    else:
        symbols = list(DEFAULT_FUT)
    if args.limit and args.limit > 0:
        symbols = symbols[:args.limit]
    if not symbols:
        print("No symbols to scan.", file=sys.stderr)
        return 2

    t0 = time.time()
    results: List[Dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futures = [pool.submit(analyze_symbol, sym, args.timeout) for sym in symbols]
        for fut in as_completed(futures):
            try:
                item = fut.result()
            except Exception:
                item = None
            if item:
                results.append(item)

    results.sort(key=lambda r: (0 if r["setup"] else 1, -GRADE_RANK.get(r["grade"], 0), -r["score"], r["symbol"]))
    elapsed = time.time() - t0

    if args.json:
        payload = {
            "version": VERSION,
            "strategy": "4H F + C (EMA 50/200 trend, ATR 1.5x stop, C_PULLBACK 2.5R, F_SMC 3.0R)",
            "generatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "requested": len(symbols),
            "scanned": len(results),
            "setups": sum(1 for r in results if r["setup"]),
            "results": results,
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print_table(results, len(symbols), elapsed)

    return 0 if results else 1


if __name__ == "__main__":
    raise SystemExit(main())
