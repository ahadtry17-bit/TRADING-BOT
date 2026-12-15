"""Risk gate. Every trade must pass here - the AI cannot bypass it."""
import time
import datetime as dt
import config as C


def day_start_ms():
    now = dt.datetime.now(dt.timezone.utc)
    return int(now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp() * 1000)


def utc_day():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")


class Risk:
    def __init__(self, store):
        self.store = store

    @staticmethod
    def leverage(requested=None):
        try:
            lev = int(requested or C.LEVERAGE)
        except Exception:
            lev = C.LEVERAGE
        return max(1, min(lev, C.MAX_LEVERAGE))   # HARD CAP 5x

    @staticmethod
    def margin(wallet, available):
        """5% of wallet as margin, never more than 95% of what is free."""
        return max(0.0, min(wallet * C.TRADE_PCT / 100, available * 0.95))

    def can_open(self, sym, open_count):
        if sym not in C.ALLOWED_PAIRS:
            return False, f"{sym} allowed nahi (sirf BTC/ETH/SOL)"
        if open_count >= C.MAX_OPEN_POSITIONS:
            return False, f"max {C.MAX_OPEN_POSITIONS} positions already open"
        if self.store.opened_since(day_start_ms()) >= C.MAX_TRADES_PER_DAY:
            return False, f"aaj ke {C.MAX_TRADES_PER_DAY} trades poore ho gaye"
        last = self.store.last_close_ms(sym)
        if last and time.time() * 1000 - last < C.COOLDOWN_MIN * 60000:
            return False, f"{sym} cooldown ({C.COOLDOWN_MIN} min)"
        return True, ""
