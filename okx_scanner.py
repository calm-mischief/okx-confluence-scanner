#!/usr/bin/env python3
"""
Standalone zero-key OKX Public API Confluence Scanner (Python stdlib only).
Educational / paper-analysis tool — does NOT place any trades.
"""

import json
import time
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed

SYMBOLS = [
    "BTC", "ETH", "SOL", "XRP", "BNB", "DOGE", "ADA", "TRX", "AVAX", "LINK",
    "TON", "SUI", "LTC", "BCH", "DOT", "NEAR", "APT", "ARB", "OP", "ATOM",
    "INJ", "TIA", "AAVE", "UNI", "FIL", "ETC", "HBAR", "WLD", "PEPE", "SHIB",
]


def fetch_json(url: str, timeout: int = 10) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "okx-confluence-scanner/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def calc_rsi(closes: list[float], period: int = 14) -> float:
    if len(closes) < period + 1:
        return 50.0
    gains = [max(0.0, closes[i] - closes[i - 1]) for i in range(1, period + 1)]
    losses = [max(0.0, closes[i - 1] - closes[i]) for i in range(1, period + 1)]
    avg_g, avg_l = sum(gains) / period, sum(losses) / period
    for i in range(period + 1, len(closes)):
        d = closes[i] - closes[i - 1]
        avg_g = (avg_g * (period - 1) + max(0.0, d)) / period
        avg_l = (avg_l * (period - 1) + max(0.0, -d)) / period
    return 100.0 if avg_l == 0 else round(100.0 - 100.0 / (1.0 + avg_g / avg_l), 1)


def calc_ema(vals: list[float], span: int) -> float:
    if not vals:
        return 0.0
    k = 2.0 / (span + 1.0)
    e = vals[0]
    for v in vals[1:]:
        e = v * k + e * (1.0 - k)
    return e


def analyze_symbol(sym: str) -> dict | None:
    inst = f"{sym.upper()}-USDT-SWAP"
    is_swap = True
    try:
        t_res = fetch_json(f"https://www.okx.com/api/v5/market/ticker?instId={inst}")
        if not t_res.get("data"):
            inst = f"{sym.upper()}-USDT"
            is_swap = False
            t_res = fetch_json(f"https://www.okx.com/api/v5/market/ticker?instId={inst}")
            if not t_res.get("data"):
                return None

        td = t_res["data"][0]
        last = float(td["last"])
        open24 = float(td.get("open24h") or last)
        high24 = float(td.get("high24h") or last)
        low24 = float(td.get("low24h") or last)
        chg24 = ((last - open24) / open24 * 100.0) if open24 else 0.0

        c1h = list(reversed(fetch_json(f"https://www.okx.com/api/v5/market/candles?instId={inst}&bar=1H&limit=40").get("data") or []))
        c15 = list(reversed(fetch_json(f"https://www.okx.com/api/v5/market/candles?instId={inst}&bar=15m&limit=40").get("data") or []))
        if len(c1h) < 20 or len(c15) < 20:
            return None

        cl1h, hi1h, lo1h = [float(x[4]) for x in c1h], [float(x[2]) for x in c1h], [float(x[3]) for x in c1h]
        cl15, hi15, lo15, v15 = [float(x[4]) for x in c15], [float(x[2]) for x in c15], [float(x[3]) for x in c15], [float(x[5]) for x in c15]

        rsi1h, rsi15 = calc_rsi(cl1h), calc_rsi(cl15)
        ema9_1h, ema21_1h = calc_ema(cl1h[-30:], 9), calc_ema(cl1h[-30:], 21)
        ema9_15, ema21_15 = calc_ema(cl15[-30:], 9), calc_ema(cl15[-30:], 21)
        bias = "BULL" if ema9_1h > ema21_1h else "BEAR"

        bos1h = "BULL" if last > max(hi1h[-14:-2]) else ("BEAR" if last < min(lo1h[-14:-2]) else "RANGE")
        bos15 = "BULL" if last > max(hi15[-14:-2]) else ("BEAR" if last < min(lo15[-14:-2]) else "RANGE")

        avg_v15 = sum(v15[-24:-4]) / 20.0 if len(v15) >= 24 else 1.0
        cur_v15 = sum(v15[-4:-1]) / 3.0 if len(v15) >= 4 else avg_v15
        rel_vol = round(cur_v15 / avg_v15, 2) if avg_v15 > 0 else 1.0

        range_pos = ((last - low24) / (high24 - low24) * 100.0) if high24 > low24 else 50.0
        nearest_edge = min(abs(last - low24), abs(high24 - last)) / last * 100.0

        funding, oi_m = None, None
        if is_swap:
            try:
                fr = fetch_json(f"https://www.okx.com/api/v5/public/funding-rate?instId={inst}").get("data")
                if fr:
                    funding = round(float(fr[0]["fundingRate"]) * 100.0, 4)
            except Exception:
                pass
            try:
                oi = fetch_json(f"https://www.okx.com/api/v5/public/open-interest?instId={inst}").get("data")
                if oi:
                    oi_m = round(float(oi[0]["oiUsd"]) / 1e6, 1)
            except Exception:
                pass

        pts = 0
        if (bias == "BULL" and ema9_15 > ema21_15) or (bias == "BEAR" and ema9_15 < ema21_15):
            pts += 1
        if (bias == "BULL" and range_pos <= 40) or (bias == "BEAR" and range_pos >= 60):
            pts += 2
        elif nearest_edge <= 1.2:
            pts += 1
        if (bias == "BULL" and (bos15 == "BULL" or bos1h == "BULL")) or (bias == "BEAR" and (bos15 == "BEAR" or bos1h == "BEAR")):
            pts += 2
        elif (bias == "BULL" and rsi15 < 38) or (bias == "BEAR" and rsi15 > 62):
            pts += 1
        if (bias == "BULL" and 40 <= rsi1h <= 65) or (bias == "BEAR" and 35 <= rsi1h <= 60):
            pts += 1
        if rel_vol >= 1.25:
            pts += 1
        if funding is not None:
            pts += 1 if ((bias == "BULL" and funding <= 0.015) or (bias == "BEAR" and funding >= -0.015)) else -1

        grade = "A+" if pts >= 7 else "A" if pts >= 5 else "B" if pts >= 4 else "C" if pts >= 2 else "D"
        return {
            "sym": sym, "inst": inst, "bias": bias, "grade": grade, "pts": pts,
            "price": last, "chg24h": round(chg24, 2), "rsi1h": rsi1h, "rsi15": rsi15,
            "bos1h": bos1h, "bos15": bos15, "relVol": rel_vol, "funding": funding, "oiM": oi_m,
        }
    except Exception:
        return None


def main() -> None:
    t0 = time.time()
    results = []
    with ThreadPoolExecutor(max_workers=8) as ex:
        for res in as_completed([ex.submit(analyze_symbol, s) for s in SYMBOLS]):
            item = res.result()
            if item:
                results.append(item)

    rank = {"A+": 5, "A": 4, "B": 3, "C": 2, "D": 1}
    results.sort(key=lambda x: (-rank[x["grade"]], -x["pts"], x["sym"]))
    print(f"Scanned {len(results)}/{len(SYMBOLS)} pairs in {time.time() - t0:.1f}s | Grades: {dict(Counter(x['grade'] for x in results))}")
    for x in results[:12]:
        fr_s = f"{x['funding']:+.4f}%" if x["funding"] is not None else "n/a"
        oi_s = f"${x['oiM']}M" if x["oiM"] is not None else "n/a"
        print(f"  {x['sym']:5s} [{x['grade']:2s} {x['pts']}pt] {x['bias']:4s} ${x['price']:<10g} RSI1h={x['rsi1h']:<4} RSI15={x['rsi15']:<4} BOS15={x['bos15']:5s} RV={x['relVol']}x FR={fr_s} OI={oi_s}")


if __name__ == "__main__":
    main()
