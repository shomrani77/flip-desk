import json
import math
import os
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(".")


def load_json(path: Path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        print(f"[JSON_ERROR] {path}: {e}")
        return default


def load_from_dirs(name: str, default):
    search_dirs = [ROOT, ROOT / "out", Path("/tmp/flip-desk-src")]
    for d in search_dirs:
        p = d / name
        if p.exists():
            data = load_json(p, default)
            if data not in (None, {}, []):
                print(f"[SRC_OK] {p}")
                return data
    print(f"[SRC_MISSING] {name}")
    return default


def extract_records(data, keys):
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for k in keys:
            val = data.get(k)
            if isinstance(val, list) and val:
                return val
    return []


def parse_num(val):
    if val is None or val == "":
        return None
    s = str(val).strip().replace(",", "").replace("%", "")
    mult = 1.0
    if s[-1:].upper() == "K":
        mult = 1e3
        s = s[:-1]
    elif s[-1:].upper() == "M":
        mult = 1e6
        s = s[:-1]
    elif s[-1:].upper() == "B":
        mult = 1e9
        s = s[:-1]
    try:
        n = float(s)
        return n * mult if math.isfinite(n) else None
    except ValueError:
        return None


def compute_rsi(closes, period=14):
    if len(closes) < period + 1:
        return None
    gains, losses = [], []
    for i in range(1, len(closes)):
        diff = closes[i] - closes[i - 1]
        gains.append(max(diff, 0.0))
        losses.append(max(-diff, 0.0))
    avg_g = sum(gains[-period:]) / period
    avg_l = sum(losses[-period:]) / period
    if avg_l == 0:
        return 100.0
    rs = avg_g / avg_l
    return 100.0 - (100.0 / (1.0 + rs))


def compute_ema(values, period):
    if len(values) < period:
        return None
    k = 2.0 / (period + 1.0)
    ema = sum(values[:period]) / period
    for v in values[period:]:
        ema = v * k + ema * (1.0 - k)
    return ema


def compute_cci(highs, lows, closes, period):
    if len(closes) < period:
        return None
    tp = [
        (h + l + c) / 3.0
        for h, l, c in zip(highs[-period:], lows[-period:], closes[-period:])
    ]
    mean_tp = sum(tp) / period
    md = sum(abs(x - mean_tp) for x in tp) / period
    if md == 0:
        return 0.0
    return (tp[-1] - mean_tp) / (0.015 * md)


def compute_bb(closes, period=20, mult=2.0):
    if len(closes) < period:
        return None, None
    window = closes[-period:]
    mean = sum(window) / period
    var = sum((x - mean) ** 2 for x in window) / period
    sd = math.sqrt(var)
    return mean + mult * sd, mean - mult * sd


def fetch_yf_metrics(ticker: str):
    try:
        import yfinance as yf  # type: ignore
    except ImportError as e:
        print(f"[YF_IMPORT_ERROR] {ticker}: {e}")
        return {}
    try:
        t = yf.Ticker(ticker)
        d1 = t.history(period="4mo", interval="1d", auto_adjust=False)
        d15 = t.history(period="10d", interval="15m", auto_adjust=False)
        out = {}
        if d1 is not None and not d1.empty:
            c1 = [float(x) for x in d1["Close"].dropna().tolist()]
            v1 = [float(x) for x in d1["Volume"].dropna().tolist()]
            out["price"] = c1[-1] if c1 else None
            out["volume"] = v1[-1] if v1 else None
            out["ema25"] = compute_ema(c1, 25)
            out["rsi1d"] = compute_rsi(c1, 14)
        else:
            print(f"[YF_EMPTY_1D] {ticker}")

        if d15 is not None and not d15.empty and len(d15) >= 55:
            h15 = [float(x) for x in d15["High"].tolist()]
            l15 = [float(x) for x in d15["Low"].tolist()]
            c15 = [float(x) for x in d15["Close"].tolist()]
            high_p = max(h15[-96:]) if len(h15) >= 96 else max(h15)
            low_p = min(l15[-96:]) if len(l15) >= 96 else min(l15)
            pivot = (high_p + low_p + c15[-1]) / 3.0
            rng = high_p - low_p
            bb_u, bb_l = compute_bb(c15, 20, 2.0)
            out.update({
                "rsi15": compute_rsi(c15, 14),
                "cci15": compute_cci(h15, l15, c15, 15),
                "cci15_prev": compute_cci(h15[:-1], l15[:-1], c15[:-1], 15),
                "cci25": compute_cci(h15, l15, c15, 25),
                "cci50": compute_cci(h15, l15, c15, 50),
                "bb_upper": bb_u,
                "bb_lower": bb_l,
                "fib_r1": pivot + 0.382 * rng,
                "fib_s1": pivot - 0.382 * rng,
            })
        else:
            print(f"[YF_EMPTY_15M] {ticker} (len={0 if d15 is None else len(d15)})")
        return out
    except Exception as e:
        print(f"[YF_ERROR] {ticker}: {e}")
        return {}


def main():
    watch = load_from_dirs("quad-sa-watch.json", {})
    quad = load_from_dirs("quad-data.json", {})
    sa_data = load_from_dirs("sa-data.json", {})

    watch_rows = extract_records(watch, ("items", "rows", "data"))
    quad_rows = extract_records(quad, ("rows", "items", "data"))
    sa_rows = extract_records(sa_data, ("rows", "items", "data"))

    print(f"[COUNTS] watch={len(watch_rows)} quad={len(quad_rows)} sa={len(sa_rows)}")

    candidates = []
    for it in watch_rows:
        sym = str(it.get("symbol") or it.get("الرمز") or "").strip()
        if sym:
            candidates.append(("SA", f"{sym}.SR", sym, "BUY", it))
    for r in quad_rows:
        sym = str(r.get("symbol") or r.get("الرمز") or "").strip()
        mkt = "SA" if str(r.get("market") or "").upper() in ("SA", "TADAWUL") else "US"
        side = "SELL" if str(r.get("side") or "").upper() in ("SELL", "SHORT") else "BUY"
        if sym:
            yf_sym = f"{sym}.SR" if mkt == "SA" else sym
            candidates.append((mkt, yf_sym, sym, side, r))
    for r in sa_rows[:15]:
        sym = str(r.get("الرمز") or r.get("symbol") or "").strip()
        if sym:
            candidates.append(("SA", f"{sym}.SR", sym, "BUY", r))

    use_yf = os.environ.get("ENABLE_YF_QUEUES", "1") == "1"
    seen = set()
    cci_queue = []
    open_breakout_queue = []

    for mkt, yf_sym, sym, side, src in candidates:
        key = (mkt, sym, side)
        if key in seen:
            continue
        seen.add(key)

        vol = parse_num(
            src.get("volume")
            or src.get("daily_volume")
            or src.get("vol")
            or src.get("الحجم")
            or src.get("الكمية")
            or src.get("الفوليوم")
        )
        price = parse_num(
            src.get("price") or src.get("close") or src.get("السعر")
        )
        metrics = fetch_yf_metrics(yf_sym) if use_yf else {}

        vol_final = metrics.get("volume") if metrics.get("volume") is not None else vol
        price_final = metrics.get("price") if metrics.get("price") is not None else price

        row = {
            "market": mkt,
            "symbol": sym,
            "side": side,
            "volume": vol_final,
            "price": price_final,
            "ema25": metrics.get("ema25"),
            "rsi1d": metrics.get("rsi1d"),
            "cci15": metrics.get("cci15"),
            "cci15_prev": metrics.get("cci15_prev"),
            "cci25": metrics.get("cci25"),
            "cci50": metrics.get("cci50"),
            "rsi15": metrics.get("rsi15"),
            "bb_upper": metrics.get("bb_upper"),
            "bb_lower": metrics.get("bb_lower"),
            "fib_r1": metrics.get("fib_r1"),
            "fib_s1": metrics.get("fib_s1"),
        }
        cci_queue.append(row)
        open_breakout_queue.append(row)

    out = {
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "cci_queue": cci_queue,
        "open_breakout_queue": open_breakout_queue,
    }
    (ROOT / "scanner-queues.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"[DONE] wrote scanner-queues.json with {len(cci_queue)} rows")


if __name__ == "__main__":
    main()
