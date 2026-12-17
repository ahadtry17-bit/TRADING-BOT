"""Binance USD-M Futures wrapper (testnet by default)."""
import time
from decimal import Decimal, ROUND_DOWN
import config as C


def floor_to(value, step):
    step = Decimal(str(step))
    return float((Decimal(str(value)) / step).to_integral_value(ROUND_DOWN) * step)


class Exchange:
    def __init__(self):
        from binance.client import Client
        try:
            self.c = Client(C.API_KEY, C.API_SECRET, testnet=C.TESTNET, ping=False)
        except TypeError:
            self.c = Client(C.API_KEY, C.API_SECRET, testnet=C.TESTNET)
        if C.DEMO:  # Binance Demo Trading endpoints
            self.c.FUTURES_URL = "https://demo-fapi.binance.com/fapi"
            self.c.FUTURES_DATA_URL = "https://demo-fapi.binance.com/futures/data"
            self.c.API_URL = "https://demo-api.binance.com/api"
        self.f = {}
        for s in self.c.futures_exchange_info()["symbols"]:
            if s["symbol"] in C.ALLOWED_PAIRS:
                fl = {x["filterType"]: x for x in s["filters"]}
                mn = fl.get("MIN_NOTIONAL", {})
                self.f[s["symbol"]] = dict(
                    step=fl["LOT_SIZE"]["stepSize"], minq=float(fl["LOT_SIZE"]["minQty"]),
                    tick=fl["PRICE_FILTER"]["tickSize"],
                    minn=float(mn.get("notional", mn.get("minNotional", 5))))
        try:
            self.c.futures_change_position_mode(dualSidePosition="false")
        except Exception:
            pass  # already one-way, or positions open

    # ---- reads ----
    def balance(self):
        for b in self.c.futures_account_balance():
            if b["asset"] == "USDT":
                return dict(wallet=float(b["balance"]), available=float(b["availableBalance"]))
        return dict(wallet=0.0, available=0.0)

    def positions(self):
        out = []
        for p in self.c.futures_position_information():
            amt = float(p["positionAmt"])
            if p["symbol"] in C.ALLOWED_PAIRS and amt != 0:
                out.append(dict(symbol=p["symbol"], amt=amt, entry=float(p["entryPrice"]),
                                mark=float(p["markPrice"]), upnl=float(p.get("unRealizedProfit", 0)),
                                lev=p.get("leverage", "?")))
        return out

    def prices(self):
        return {t["symbol"]: float(t["price"]) for t in self.c.futures_symbol_ticker()
                if t["symbol"] in C.ALLOWED_PAIRS}

    def klines(self, sym, interval, limit=400):
        raw = self.c.futures_klines(symbol=sym, interval=interval, limit=limit)[:-1]  # drop forming candle
        return dict(t=[int(x[0]) for x in raw], o=[float(x[1]) for x in raw],
                    h=[float(x[2]) for x in raw], l=[float(x[3]) for x in raw],
                    c=[float(x[4]) for x in raw], v=[float(x[5]) for x in raw])

    def realized_since(self, sym, since_ms):
        """Net realized PnL (after fees) of fills since since_ms. None if unavailable."""
        try:
            tr = self.c.futures_account_trades(symbol=sym, startTime=max(0, int(since_ms) - 2000))
            return sum(float(t["realizedPnl"]) - float(t.get("commission", 0)) for t in tr)
        except Exception:
            return None

    # ---- sizing ----
    def qty_for(self, sym, margin, lev, price):
        f = self.f[sym]
        qty = floor_to(margin * lev / price, f["step"])
        if qty < f["minq"] or qty * price < f["minn"]:
            raise ValueError("size too small for exchange minimums")
        return qty

    # ---- actions ----
    def open(self, sym, side, lev, qty):
        """Market entry (isolated margin). Returns (entry_price, protection_notes)."""
        try:
            self.c.futures_change_margin_type(symbol=sym, marginType="ISOLATED")
        except Exception:
            pass
        self.c.futures_change_leverage(symbol=sym, leverage=lev)
        self.c.futures_create_order(symbol=sym, side=side, type="MARKET", quantity=qty)
        time.sleep(0.6)
        entry = 0.0
        for p in self.c.futures_position_information(symbol=sym):
            if float(p["positionAmt"]) != 0:
                entry = float(p["entryPrice"])
        return entry, self.protect(sym, side, entry)

    def protect(self, sym, side, entry):
        """Exchange-side SL + TP. Bot watchdog enforces them too if these are rejected."""
        tick, notes = self.f[sym]["tick"], []
        long_ = side == "BUY"
        opp = "SELL" if long_ else "BUY"
        sl = entry * (1 - C.STOP_LOSS_PCT / 100) if long_ else entry * (1 + C.STOP_LOSS_PCT / 100)
        tp = entry * (1 + C.TP_PCT / 100) if long_ else entry * (1 - C.TP_PCT / 100)
        for typ, px in (("STOP_MARKET", sl), ("TAKE_PROFIT_MARKET", tp)):
            try:
                self.c.futures_create_order(symbol=sym, side=opp, type=typ,
                                            stopPrice=floor_to(px, tick), closePosition="true",
                                            workingType="MARK_PRICE")
                notes.append(f"{typ} @ {floor_to(px, tick)}")
            except Exception as e:
                notes.append(f"{typ} rejected ({str(e)[:60]}) - watchdog covers it")
        return notes

    def close(self, sym):
        for p in self.c.futures_position_information(symbol=sym):
            amt = float(p["positionAmt"])
            if amt != 0:
                try:
                    self.c.futures_cancel_all_open_orders(symbol=sym)
                except Exception:
                    pass
                self.c.futures_create_order(symbol=sym, side="SELL" if amt > 0 else "BUY",
                                            type="MARKET", quantity=abs(amt), reduceOnly="true")
                return True
        return False
