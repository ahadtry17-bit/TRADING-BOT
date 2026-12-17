"""Understands Boss's chat orders (Roman Urdu / English / Hindi / Urdu script) - no AI needed.
Examples: 'BTC khareed lo', 'eth short 3x', 'SOL band karo', 'sab band karo', 'बीटीसी लॉन्ग'."""
import re

COINS = {
    "BTCUSDT": ("btc", "bitcoin", "बीटीसी", "बिटकॉइन", "बिटकोइन", "بٹ", "بٹکوائن"),
    "ETHUSDT": ("eth", "ethereum", "ईटीएच", "एथेरियम", "ईथर", "ایتھ", "ایتھیریم"),
    "SOLUSDT": ("sol", "solana", "सोल", "सोलाना", "سول", "سولانا"),
}
BUY = ("khareed", "kharid", "buy", "long", "le lo", "lelo", "खरीद", "लॉन्ग", "लोंग", "लांग", "लो", "خرید", "لانگ")
SELL = ("bech", "sell", "short", "बेच", "शॉर्ट", "शार्ट", "بیچ", "شارٹ")
CLOSE = ("band", "close", "exit", "nikal", "बंद", "निकाल", "بند")
ALL = ("sab", "sub", "all", "saari", "sari", "सब", "सारी", "سب", "سارے")
_SPLIT = re.compile(r"[\s,.;:!?()\[\]/\-]+")


def _coin(tokens):
    for sym, keys in COINS.items():
        for t in tokens:
            for k in keys:
                if (k.isascii() and (t == k or t == k + "usdt" or (len(k) > 3 and t.startswith(k)))) or \
                        (not k.isascii() and k in t):
                    return sym
    try:
        import config as C
        for t in tokens:
            b = t.upper()
            b = b[:-4] if b.endswith("USDT") and len(b) > 4 else b
            if b.isascii() and b.isalnum() and (b + "USDT") in C.ALLOWED_PAIRS:
                return b + "USDT"
    except Exception:
        pass
    return None


def _has(tokens, keys):
    for t in tokens:
        for k in keys:
            if k.isascii():
                if t.startswith(k):
                    return True
            elif k in t:
                return True
    return False


def parse(text):
    """Return None (not an order) or dict(action=OPEN|CLOSE|CLOSEALL|ASK, sym, side, lev, size_note)."""
    low = text.lower().strip()
    if low.startswith("/"):
        return None
    tokens = [t for t in _SPLIT.split(low) if t]
    if not tokens:
        return None
    sym = _coin(tokens)
    buy, sell, close, allw = _has(tokens, BUY), _has(tokens, SELL), _has(tokens, CLOSE), _has(tokens, ALL)

    if close and not (buy or sell):
        if sym:
            return dict(action="CLOSE", sym=sym)
        if allw:
            return dict(action="CLOSEALL")
        return dict(action="ASK", why="Kaunsa coin band karun? (coin ka naam, ya 'sab band karo')")
    if buy == sell:            # neither, or both (ambiguous)
        return None
    if not sym:
        return dict(action="ASK", why="Kaunsa coin? Coin ka naam likho (jaise BTC, ETH, SOL).")

    m = re.search(r"(\d{1,3})\s*[x×]", low) or re.search(r"(?:lev(?:erage)?|लेवरेज|लीवरेज)\s*(\d{1,3})", low)
    lev = int(m.group(1)) if m else None
    size_note = bool(re.search(r"\d\s*(usdt|\$|dollar|डॉलर|ڈالر)", low)) or "$" in low
    return dict(action="OPEN", sym=sym, side="LONG" if buy else "SHORT", lev=lev, size_note=size_note)
