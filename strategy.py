"""Multi-indicator strategy (pure Python). Used by the live bot AND the backtester."""
import math
import config as C


def ema(v, n):
    k = 2 / (n + 1)
    out, e = [], None
    for x in v:
        e = x if e is None else x * k + e * (1 - k)
        out.append(e)
    return out


def rsi(c, n=14):
    if len(c) < n + 1:
        return 50.0
    g = l = 0.0
    for i in range(1, n + 1):
        d = c[i] - c[i - 1]
        g += max(d, 0)
        l += max(-d, 0)
    ag, al = g / n, l / n
    for i in range(n + 1, len(c)):
        d = c[i] - c[i - 1]
        ag = (ag * (n - 1) + max(d, 0)) / n
        al = (al * (n - 1) + max(-d, 0)) / n
    return 100.0 if al == 0 else 100 - 100 / (1 + ag / al)


def atr(h, l, c, n=14):
    trs = [max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1])) for i in range(1, len(c))]
    if len(trs) < n:
        return 0.0
    a = sum(trs[:n]) / n
    for x in trs[n:]:
        a = (a * (n - 1) + x) / n
    return a


def macd_hist(c):
    fast, slow = ema(c, 12), ema(c, 26)
    m = [a - b for a, b in zip(fast, slow)]
    sig = ema(m, 9)
    return [a - b for a, b in zip(m, sig)]


def bollinger(c, n=20, k=2.0):
    w = c[-n:]
    mid = sum(w) / n
    sd = math.sqrt(sum((x - mid) ** 2 for x in w) / n)
    return mid - k * sd, mid, mid + k * sd


def analyze(h, l, c, htf_factor=None, min_score=None):
    """Return dict(side, score, reasons, rsi, atr_pct, htf). side is LONG / SHORT / None."""
    htf_factor = htf_factor or C.HTF_FACTOR
    min_score = C.MIN_SCORE if min_score is None else min_score
    out = dict(side=None, score=0.0, reasons=[], rsi=50.0, atr_pct=0.0, htf=0)
    if len(c) < 60 * htf_factor:
        out["reasons"].append("not enough candles")
        return out

    score, why = 0.0, []
    price = c[-1]
    e20, e50 = ema(c, 20)[-1], ema(c, 50)[-1]
    if e20 > e50 and price > e20:
        score += 1.5; why.append("trend up (EMA20>EMA50)")
    elif e20 < e50 and price < e20:
        score -= 1.5; why.append("trend down (EMA20<EMA50)")

    hist = macd_hist(c)
    if hist[-1] > 0 and hist[-1] > hist[-2]:
        score += 1.0; why.append("MACD momentum up")
    elif hist[-1] < 0 and hist[-1] < hist[-2]:
        score -= 1.0; why.append("MACD momentum down")

    r = rsi(c)
    if r < 30:
        score += 1.0; why.append(f"RSI oversold {r:.0f}")
    elif r > 70:
        score -= 1.0; why.append(f"RSI overbought {r:.0f}")

    lo, _, up = bollinger(c)
    if price < lo:
        score += 0.5; why.append("below Bollinger band")
    elif price > up:
        score -= 0.5; why.append("above Bollinger band")

    htf = c[::-1][::htf_factor][::-1]
    htf_dir = 1 if ema(htf, 20)[-1] > ema(htf, 50)[-1] else -1
    a = atr(h, l, c) / price * 100

    out.update(score=round(score, 2), reasons=why, rsi=round(r, 1), atr_pct=round(a, 3), htf=htf_dir)
    if a < C.MIN_ATR_PCT:
        out["reasons"].append("market too quiet - skip")
        return out
    if a > C.MAX_ATR_PCT:
        out["reasons"].append("market too wild - skip")
        return out
    if score >= min_score and htf_dir == 1:
        out["side"] = "LONG"
    elif score <= -min_score and htf_dir == -1:
        out["side"] = "SHORT"
    elif abs(score) >= min_score:
        out["reasons"].append("higher timeframe disagrees - skip")
    return out


def exit_reason(move, peak):
    """move/peak are % in favour of the position (negative = loss)."""
    if move <= -C.STOP_LOSS_PCT:
        return "STOP-LOSS"
    if move >= C.TP_PCT:
        return "TAKE-PROFIT"
    if peak >= C.TRAIL_ACTIVATE_PCT and move <= peak - C.TRAIL_GAP_PCT:
        return "TRAILING-STOP"
    return None
