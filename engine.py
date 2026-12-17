"""Trading engine: scan -> risk gate -> (AI review) -> (permission) -> trade -> watchdog -> PnL reports."""
import threading
import time
from collections import deque
from datetime import datetime

import config as C
from risk import Risk, day_start_ms, utc_day
from strategy import analyze, exit_reason

COIN = lambda s: s.replace("USDT", "")
ADVICE_WORDS = ("salah", "salaah", "mashwara", "mashwaraa", "mashvara", "advice", "kya karun", "kya karu", "kya kare",
                "सलाह", "मशवरा", "मशविरा", "क्या करूँ", "क्या करूं", "مشورہ", "صلاح", "کیا کروں")


class Engine:
    def __init__(self, ex, store, tg, brain=None):
        self.ex, self.store, self.tg, self.brain = ex, store, tg, brain
        self.risk = Risk(store)
        self.lock = threading.RLock()
        self.running = True
        self.paused = False
        self.daily_halt = None
        self.user_busy = False
        self.thinking = 0
        self.last_eq_ts = 0
        self._chart_cache = {}
        self.advised = {}
        self.last_candle = {}
        self.peaks = {}
        self.log = deque(maxlen=60)
        self.state = dict(wallet=0.0, available=0.0, upnl=0.0, equity=0.0, positions=[], prices={},
                          signals={}, updated=0)

    # ───────── helpers ─────────
    def say(self, who, msg):
        self.log.append((round(time.time(), 1), who, msg))
        print(f"[{datetime.now().strftime('%H:%M:%S')}] {who}: {msg}", flush=True)
        if who == C.BOT_NAME:
            self.tg.send(msg)      # coach lines also appear in the dashboard chat

    def hard_halted(self):
        return self.store.kv_get("hard_halt") == "1"

    def halt_reason(self):
        if self.hard_halted():
            return f"MAX DRAWDOWN {C.MAX_DRAWDOWN_PCT}% hit - /unhalt likho"
        return self.daily_halt

    def status(self):
        if self.halt_reason():
            return "HALTED"
        return "PAUSED" if self.paused else "RUNNING"

    # ───────── state refresh ─────────
    def refresh(self):
        bal, pos, prices = self.ex.balance(), self.ex.positions(), self.ex.prices()
        upnl = sum(p["upnl"] for p in pos)
        equity = bal["wallet"] + upnl
        with self.lock:
            self.state.update(wallet=bal["wallet"], available=bal["available"], upnl=upnl,
                              equity=equity, positions=pos, prices=prices, updated=time.time())
        if self.store.kv_get("start_equity") is None and equity > 0:
            self.store.kv_set("start_equity", equity)
        if equity > 0 and time.time() - self.last_eq_ts >= 60:
            self.last_eq_ts = time.time()
            self.store.add_equity(round(equity, 2))
        today = utc_day()
        if self.store.kv_get("day") != today:
            if self.store.kv_get("day"):
                self.tg.send("Din khatam - report:\n" + self.report())
            self.store.kv_set("day", today)
            self.store.kv_set("day_start_equity", equity)
            self.daily_halt = None
        start = float(self.store.kv_get("start_equity", equity) or equity)
        if equity > 0 and equity <= start * (1 - C.MAX_DRAWDOWN_PCT / 100) and not self.hard_halted():
            self.store.kv_set("hard_halt", "1")
            self.say("RISK", f"Max drawdown {C.MAX_DRAWDOWN_PCT}% hit - naye trades band")
            self.tg.send(f"STOP Boss! Account {C.MAX_DRAWDOWN_PCT}% neeche chala gaya. Naye trades band. "
                         "Dekh kar /unhalt likho.")
        ds = float(self.store.kv_get("day_start_equity", equity) or equity)
        if equity > 0 and equity <= ds * (1 - C.DAILY_LOSS_LIMIT_PCT / 100) and not self.daily_halt:
            self.daily_halt = f"daily loss limit {C.DAILY_LOSS_LIMIT_PCT}% hit - kal tak band"
            self.say("RISK", self.daily_halt)
            self.tg.send(f"Boss, aaj ka loss limit ({C.DAILY_LOSS_LIMIT_PCT}%) hit ho gaya. Aaj aur trade nahi.")

    def reconcile(self):
        """Match exchange positions with the trade log."""
        live = {p["symbol"]: p for p in self.state["positions"]}
        for t in self.store.open_trades():
            if t["symbol"] not in live:
                self.finalize(t, "closed on exchange (SL/TP)")
        for sym, p in live.items():
            if not self.store.open_for(sym):
                side = "BUY" if p["amt"] > 0 else "SELL"
                self.store.add_open(sym, side, abs(p["amt"]), int(float(p["lev"])) if str(p["lev"]).replace('.', '').isdigit() else 1,
                                    p["entry"], "adopted existing position")

    def finalize(self, trade, reason):
        with self.lock:
            if not self.store.open_for(trade["symbol"]) or self.store.open_for(trade["symbol"])["id"] != trade["id"]:
                return
            sym = trade["symbol"]
            time.sleep(1.0)
            pnl = self.ex.realized_since(sym, trade["opened_ms"])
            exit_px = self.state["prices"].get(sym) or trade["entry"]
            if pnl is None:
                d = 1 if trade["side"] == "BUY" else -1
                pnl = (exit_px - trade["entry"]) * trade["qty"] * d
            self.store.close(trade["id"], exit_px, pnl, reason)
            self.peaks.pop(sym, None)
        word = "FAIDA" if pnl > 0 else "NUKSAN"
        msg = f"{COIN(sym)} band: {reason} | {word} {pnl:+.2f} USDT"
        self.say(C.BOT_NAME, "Boss, " + msg)
        if pnl < 0 and self.loss_streak() >= 2:
            self.say(C.BOT_NAME, f"Boss, lagataar {self.loss_streak()} loss ho gaye. Meri salah: thoda ruko, "
                                 "bazaar ko samjho, aur size mat barhao. '/salah' likho to poori tasveer bataunga.")

    # ───────── reports ─────────
    def report(self):
        s_all, s_day = self.store.stats(), self.store.stats(day_start_ms())
        st = self.state
        start = float(self.store.kv_get("start_equity", st["equity"]) or st["equity"])
        pf = s_all["profit_factor"]
        return (f"Equity: {st['equity']:.2f} USDT (start {start:.2f}, total {st['equity'] - start:+.2f})\n"
                f"Aaj: {s_day['trades']} trades, PNL {s_day['total_pnl']:+.2f}\n"
                f"Total: {s_all['trades']} trades, win {s_all['win_rate']}%, PNL {s_all['total_pnl']:+.2f}, "
                f"profit factor {pf if pf is not None else '-'}\n"
                f"Open unrealized: {st['upnl']:+.2f}")

    def _positions_view(self):
        out = []
        for p in self.state["positions"]:
            mv = (p["mark"] - p["entry"]) / p["entry"] * 100 * (1 if p["amt"] > 0 else -1)
            out.append(dict(p, side="LONG" if p["amt"] > 0 else "SHORT", move_pct=round(mv, 2)))
        return out

    def live(self, since=0):
        """Light payload pushed to the dashboard every ~2s."""
        st = self.state
        start = float(self.store.kv_get("start_equity", st["equity"]) or st["equity"])
        pend = self.tg.pending
        return dict(
            mode="TESTNET" if C.TESTNET else "LIVE", status=self.status(), halt=self.halt_reason(),
            wallet=round(st["wallet"], 2), available=round(st["available"], 2), upnl=round(st["upnl"], 2),
            equity=round(st["equity"], 2), start_equity=round(start, 2), total_pnl=round(st["equity"] - start, 2),
            today_pnl=self.store.stats(day_start_ms())["total_pnl"],
            positions=self._positions_view(), prices=st["prices"], updated=st["updated"],
            thinking=self.thinking > 0 or self.user_busy,
            chat=[m for m in list(self.tg.messages) if m[0] > since][-80:],
            pending=(dict(q=pend["q"], left=max(0, int(pend["deadline"] - time.time()))) if pend else None))

    def chart(self, sym, interval="15m", limit=90):
        """Candles for the Futures screen (cached 12s so many viewers don't hammer Binance)."""
        if sym not in C.ALLOWED_PAIRS or interval not in ("1m", "5m", "15m", "1h", "4h"):
            return None
        limit = max(20, min(int(limit), 200))
        key, now = (sym, interval, limit), time.time()
        hit = self._chart_cache.get(key)
        if hit and now - hit[0] < 12:
            return hit[1]
        k = self.ex.klines(sym, interval, limit + 1)
        n = len(k["c"])
        out = dict(symbol=sym, interval=interval, t=k["t"][-limit:], o=k["o"][-limit:], h=k["h"][-limit:],
                   l=k["l"][-limit:], c=k["c"][-limit:], v=(k.get("v") or [0] * n)[-limit:])
        self._chart_cache[key] = (now, out)
        return out

    def risk_view(self):
        st = self.state
        start = float(self.store.kv_get("start_equity", st["equity"]) or st["equity"])
        ds = float(self.store.kv_get("day_start_equity", st["equity"]) or st["equity"])
        eq = st["equity"]
        return dict(
            daily_loss=round(max(0.0, ds - eq) / ds * 100, 2) if ds else 0.0, daily_limit=C.DAILY_LOSS_LIMIT_PCT,
            drawdown=round(max(0.0, start - eq) / start * 100, 2) if start else 0.0, max_drawdown=C.MAX_DRAWDOWN_PCT,
            trades_today=self.store.opened_since(day_start_ms()), max_trades=C.MAX_TRADES_PER_DAY,
            open_count=len(st["positions"]), max_open=C.MAX_OPEN_POSITIONS)

    def snapshot(self):
        d = self.live(0)
        d.update(stats=self.store.stats(), signals=self.state["signals"], recent=self.store.recent(30),
                 log=list(self.log)[-30:], equity_hist=self.store.equity_series(), risk=self.risk_view(),
                 ai=(self.brain.provider + " / " + self.brain.name) if self.brain else None,
                 rules=dict(max_leverage=C.MAX_LEVERAGE, leverage=C.LEVERAGE, stop_loss=C.STOP_LOSS_PCT,
                            per_trade=C.TRADE_PCT, take_profit=C.TP_PCT, pairs=[COIN(p) for p in C.ALLOWED_PAIRS]))
        return d

    # ───────── scanning & opening ─────────
    def scan(self):
        for sym in C.ALLOWED_PAIRS:
            k = self.ex.klines(sym, C.INTERVAL, 400)
            if len(k["c"]) < 60 * C.HTF_FACTOR:
                continue
            ct = k["t"][-1]
            if self.last_candle.get(sym) == ct:
                continue
            self.last_candle[sym] = ct
            sig = analyze(k["h"], k["l"], k["c"])
            self.state["signals"][sym] = dict(side=sig["side"], score=sig["score"], rsi=sig["rsi"],
                                              atr_pct=sig["atr_pct"], note="; ".join(sig["reasons"])[:160])
            if sig["side"]:
                self.try_open(sym, sig)

    def try_open(self, sym, sig):
        side = "BUY" if sig["side"] == "LONG" else "SELL"
        with self.lock:
            if any(p["symbol"] == sym for p in self.state["positions"]):
                return
            ok, why = self.risk.can_open(sym, len(self.state["positions"]))
            wallet, avail = self.state["wallet"], self.state["available"]
            price = self.state["prices"].get(sym, 0)
        if not ok:
            self.say("RISK", f"{COIN(sym)} {sig['side']} signal skip: {why}")
            return
        lev = self.risk.leverage()
        margin = self.risk.margin(wallet, avail)
        try:
            qty = self.ex.qty_for(sym, margin, lev, price)
        except Exception as e:
            self.say("RISK", f"{COIN(sym)} skip: {e}")
            return
        notional = qty * price
        reasons = ", ".join(sig["reasons"])
        direction = "upar" if sig["side"] == "LONG" else "neeche"
        self.say(C.BOT_NAME, f"Boss, {COIN(sym)} {direction} ja raha hai ({reasons}). {sig['side']} {lev}x soch raha hoon.")

        if self.brain:
            try:
                good, say = self.brain.review(sym, sig["side"], sig, dict(equity=self.state["equity"], open=len(self.state["positions"])))
                self.say(C.BOT_NAME, say)
                if not good:
                    self.say(C.BOT_NAME, "Claude ne veto kiya - trade nahi liya.")
                    return
            except Exception as e:
                self.say("SYS", f"AI review failed ({str(e)[:80]}) - rules-based signal ke saath aage")

        if C.ASK_PERMISSION and notional > C.BIG_TRADE_USDT:
            q = (f"{sig['side']} {COIN(sym)} {lev}x, ~{notional:,.0f} USDT position, margin {margin:,.0f}, "
                 f"SL -{C.STOP_LOSS_PCT}%, TP +{C.TP_PCT}%. Karun?")
            ans = self.tg.ask(q, C.PERMISSION_TIMEOUT)   # shows Haan/Nahi buttons on the dashboard
            if ans is not True:
                self.say(C.BOT_NAME, "Permission nahi mili - trade cancel." if ans is None
                         else "Theek hai Boss, trade cancel.")
                return

        self._execute_open(sym, side, sig["side"], lev, qty, reasons)

    def _execute_open(self, sym, side, sig_side, lev, qty, reasons):
        """Place the order + record it. Used by the auto strategy and by Boss's chat orders."""
        with self.lock:
            if any(p["symbol"] == sym for p in self.state["positions"]):
                return False
            try:
                entry, notes = self.ex.open(sym, side, lev, qty)
            except Exception as e:
                self.say("ERR", f"{sym} order failed: {e}")
                return False
            self.store.add_open(sym, side, qty, lev, entry, reasons[:200])
            self.peaks[sym] = 0.0
            try:
                self.refresh()   # so the next pair in this scan sees the new position (max-positions rule)
            except Exception:
                pass
        self.say(C.BOT_NAME, f"Done Boss! {sig_side} {COIN(sym)} qty {qty} @ {f'{entry:,.4f}'.rstrip('0').rstrip('.')} ({lev}x, SL -{C.STOP_LOSS_PCT}%, "
                             f"TP +{C.TP_PCT}%). " + " | ".join(notes))
        return True

    # ───────── Boss's chat orders ─────────
    def _user_trade(self, it):
        sym, sig_side = it["sym"], it["side"]
        side = "BUY" if sig_side == "LONG" else "SELL"
        try:
            if self.halt_reason():
                return self.say(C.BOT_NAME, f"Boss, abhi trade nahi ho sakta: {self.halt_reason()}")
            with self.lock:
                if any(p["symbol"] == sym for p in self.state["positions"]):
                    return self.say(C.BOT_NAME, f"Boss, {COIN(sym)} par position pehle se khuli hai. Pehle band karo.")
                if len(self.state["positions"]) >= C.MAX_OPEN_POSITIONS:
                    return self.say(C.BOT_NAME, f"Boss, {C.MAX_OPEN_POSITIONS} positions already khuli hain (rule).")
                wallet, avail = self.state["wallet"], self.state["available"]
                price, equity = self.state["prices"].get(sym, 0), self.state["equity"]
            asked = it.get("lev")
            lev = self.risk.leverage(asked)
            notes = []
            if asked and asked > C.MAX_LEVERAGE:
                notes.append(f"Aapne {asked}x kaha, lekin rule max {C.MAX_LEVERAGE}x hai - {lev}x use kar raha hoon.")
            if it.get("size_note"):
                notes.append(f"Size rule fix hai: balance ka {C.TRADE_PCT}% margin per trade.")
            margin = self.risk.margin(wallet, avail)
            qty = self.ex.qty_for(sym, margin, lev, price)
            notional = qty * price
            max_loss, max_gain = notional * C.STOP_LOSS_PCT / 100, notional * C.TP_PCT / 100

            k = self.ex.klines(sym, C.INTERVAL, 400)
            sig = analyze(k["h"], k["l"], k["c"])
            want = 1 if sig_side == "LONG" else -1
            if sig["score"] * want > 0 and sig["htf"] == want:
                verdict = f"SAHI lag raha hai: trend aur indicators saath hain (score {sig['score']})."
            elif sig["score"] * want < 0 and sig["htf"] == -want:
                verdict = (f"GALAT lag raha hai: market ulta chal raha hai (score {sig['score']}, "
                           f"1h trend {'upar' if sig['htf'] == 1 else 'neeche'}). Risk zyada hai.")
            else:
                verdict = f"Saaf nahi, risky: indicators mixed hain (score {sig['score']}, RSI {sig['rsi']})."
            if sig["atr_pct"] > C.MAX_ATR_PCT:
                verdict += " Market bohat tez hil raha hai."
            ds = float(self.store.kv_get("day_start_equity", equity) or equity)
            room = max(0.0, ds * C.DAILY_LOSS_LIMIT_PCT / 100 - max(0.0, ds - equity))

            lines = [f"{sig_side} {COIN(sym)} {lev}x @ ~{price:,.2f}", *notes,
                     f"Position ~{notional:,.0f} USDT (margin {margin:,.0f}). Qty {qty}.",
                     f"Agar SL (-{C.STOP_LOSS_PCT}%) laga: NUKSAN ~{max_loss:,.2f} USDT "
                     f"({max_loss / wallet * 100:.1f}% of balance).",
                     f"Agar TP (+{C.TP_PCT}%) laga: FAIDA ~{max_gain:,.2f} USDT.",
                     f"Aaj ka loss budget bacha: ~{room:,.0f} USDT.", verdict]
            self.say(C.BOT_NAME, "Boss, ye dekho:\n" + "\n".join(lines))
            ans = self.tg.ask(f"{sig_side} {COIN(sym)} {lev}x karun? Max loss ~{max_loss:,.2f} USDT", 120)
            if ans is not True:
                return self.say(C.BOT_NAME, "Theek hai Boss, trade cancel." if ans is False
                                else "Jawab nahi aya - trade cancel.")
            self._execute_open(sym, side, sig_side, lev, qty, "Boss ka hukm (chat)")
        except Exception as e:
            self.say("ERR", f"Boss ka trade fail: {str(e)[:150]}")
        finally:
            self.user_busy = False

    def _handle_order(self, it):
        a = it["action"]
        if a == "ASK":
            return it["why"]
        if a == "CLOSEALL":
            return f"{self.close_all()} position(s) band kar di."
        if a == "CLOSE":
            sym = it["sym"]
            if not any(p["symbol"] == sym for p in self.state["positions"]):
                return f"{COIN(sym)} par koi position khuli nahi."
            with self.lock:
                self.ex.close(sym)
            t = self.store.open_for(sym)
            if t:
                self.finalize(t, "Boss ne band kiya")
            return None
        if self.user_busy:
            return "Boss, pehle wale trade ka jawab do (Haan / Nahi)."
        self.user_busy = True
        threading.Thread(target=self._user_trade, args=(it,), daemon=True).start()
        return None

    # ───────── coach: salah, warnings, profit protection ─────────
    def _view(self, sym):
        k = self.ex.klines(sym, C.INTERVAL, 400)
        return analyze(k["h"], k["l"], k["c"])

    def loss_streak(self):
        n = 0
        for t in self.store.recent(10):
            if t["status"] != "CLOSED":
                continue
            if (t["pnl"] or 0) < 0:
                n += 1
            else:
                break
        return n

    def advice(self):
        """Plain-language advice from live data. Rule based (works without AI). Not a profit guarantee."""
        st = self.state
        eq = st["equity"]
        ds = float(self.store.kv_get("day_start_equity", eq) or eq)
        today = self.store.stats(day_start_ms())["total_pnl"]
        room = max(0.0, ds * C.DAILY_LOSS_LIMIT_PCT / 100 - max(0.0, ds - eq))
        L = ["Boss, meri salah (indicators ka andaza hai, profit ki guarantee nahi):",
             f"Aaj PNL {today:+.2f} USDT. Aaj ka loss budget bacha ~{room:,.0f} USDT."]
        if self.halt_reason():
            L.append(f"Bot abhi ruka hua hai: {self.halt_reason()}")
        if self.loss_streak() >= 2:
            L.append(f"Lagataar {self.loss_streak()} loss aaye. Thoda break lo, size mat barhao, bhaari trade se bacho.")
        sigs = {}
        for sym in C.ALLOWED_PAIRS:
            try:
                sigs[sym] = self._view(sym)
            except Exception:
                pass
        held = set()
        for p in self._positions_view():
            sym, mv, d = p["symbol"], p["move_pct"], (1 if p["side"] == "LONG" else -1)
            held.add(sym)
            sig = sigs.get(sym)
            notional = abs(p["amt"]) * p["entry"]
            to_sl, to_tp = max(0.0, notional * (C.STOP_LOSS_PCT + mv) / 100), max(0.0, notional * (C.TP_PCT - mv) / 100)
            against = bool(sig) and sig["score"] * d < 0 and sig["htf"] == -d
            agree = bool(sig) and sig["score"] * d > 0 and sig["htf"] == d
            coin = COIN(sym)
            if mv <= -3:
                tip = f"SL ke bohot qareeb hai. Aur nuksan na sehna ho to '{coin} band karo' likho."
            elif against and mv < 0:
                tip = f"Trend ulta ho gaya aur trade nuksan mein hai. Meri salah: '{coin} band karo'."
            elif against:
                tip = "Trend ulta ho raha hai. Jo profit hai use bachane ke liye band karna theek rahega."
            elif mv >= C.TRAIL_ACTIVATE_PCT:
                tip = "Achha profit hai. Trailing stop profit lock kar raha hai; chaho to abhi book kar lo."
            elif agree:
                tip = "Trend saath hai. Rukho, bot SL/TP sambhal raha hai."
            else:
                tip = "Market mixed hai. Rukho aur dekho, SL laga hua hai."
            L.append(f"{coin} {p['side']} {p['lev']}x: PNL {p['upnl']:+.2f} ({mv:+.2f}%). SL tak ~{to_sl:,.0f} USDT "
                     f"ka nuksan, TP tak ~{to_tp:,.0f} USDT ka faida. {tip}")
        if not held:
            L.append("Abhi koi position khuli nahi.")
        found = False
        for sym, sig in sigs.items():
            if sym in held or not sig["side"]:
                continue
            found = True
            margin = self.risk.margin(st["wallet"], st["available"])
            notional = margin * C.LEVERAGE
            L.append(f"{COIN(sym)} {sig['side']} setup bana hai (score {sig['score']}). Lena ho to "
                     f"'{COIN(sym)} {sig['side'].lower()} {C.LEVERAGE}x' likho. Max loss ~{notional * C.STOP_LOSS_PCT / 100:,.0f} USDT, "
                     f"TP par ~{notional * C.TP_PCT / 100:,.0f} USDT.")
        if not found:
            L.append("Naye trade ke liye saaf setup nahi. Intezar karna abhi sabse behtar salah hai.")
        L.append("Yaad rakho: har trade mein SL -5% laga hai, aur main aapke saath nazar rakh raha hoon.")
        return "\n".join(L)

    def watch_positions(self):
        """Proactive warnings/tips about open positions and the day (rate limited)."""
        now = time.time()

        def once(key, gap, msg):
            if now - self.advised.get(key, 0) > gap:
                self.advised[key] = now
                self.say(C.BOT_NAME, msg)

        for p in self._positions_view():
            sym, mv, d = p["symbol"], p["move_pct"], (1 if p["side"] == "LONG" else -1)
            coin = COIN(sym)
            notional = abs(p["amt"]) * p["entry"]
            left = max(0.0, notional * (C.STOP_LOSS_PCT + mv) / 100)
            if mv <= -3:
                once((sym, "sl"), 900, f"Boss khabardar! {coin} {mv:+.2f}% par hai, SL ke qareeb. SL tak ~{left:,.0f} USDT "
                                       f"ka nuksan baqi. Band karna ho to '{coin} band karo' likho.")
            if mv >= C.TP_PCT * 0.7:
                once((sym, "tp"), 900, f"Boss {coin} TP ke bohot qareeb hai ({mv:+.2f}%). Profit book karna chaho to "
                                       f"'{coin} band karo'.")
            elif mv >= C.TRAIL_ACTIVATE_PCT:
                once((sym, "profit"), 900, f"Boss {coin} {mv:+.2f}% profit mein hai. Trailing stop chalu hai, profit lock ho raha hai.")
            if now - self.advised.get((sym, "trendchk"), 0) > 300:
                self.advised[(sym, "trendchk")] = now
                try:
                    sig = self._view(sym)
                    if sig["score"] * d < 0 and sig["htf"] == -d:
                        once((sym, "flip"), 1800, f"Boss, {coin} ka trend aapke khilaf ho raha hai (score {sig['score']}). "
                                                  f"Mera mashwara: '{coin} band karo' ya dhyan se dekho.")
                except Exception:
                    pass
        ds = float(self.store.kv_get("day_start_equity", self.state["equity"]) or self.state["equity"])
        today = self.store.stats(day_start_ms())["total_pnl"]
        if ds and today >= ds * C.DAILY_TARGET_PCT / 100 and self.store.kv_get("target_day") != utc_day():
            self.store.kv_set("target_day", utc_day())
            self.say(C.BOT_NAME, f"Mubarak Boss! Aaj ka target ({C.DAILY_TARGET_PCT}%) poora: {today:+.2f} USDT. "
                                 "Meri salah: ab naye bade trade na lo, profit bachao. Chaho to /pause likho.")

    # ───────── safety net ─────────
    def watchdog_loop(self):
        while self.running:
            time.sleep(C.WATCHDOG_SECONDS)
            try:
                for p in self.ex.positions():
                    sym = p["symbol"]
                    move = (p["mark"] - p["entry"]) / p["entry"] * 100 * (1 if p["amt"] > 0 else -1)
                    pk = max(self.peaks.get(sym, move), move)
                    self.peaks[sym] = pk
                    reason = exit_reason(move, pk)
                    if reason:
                        with self.lock:
                            self.ex.close(sym)
                        t = self.store.open_for(sym)
                        if t:
                            self.finalize(t, f"{reason} ({move:+.2f}%)")
            except Exception as e:
                self.say("SYS", f"watchdog: {str(e)[:100]}")

    def close_all(self):
        n = 0
        for p in list(self.state["positions"]):
            with self.lock:
                if self.ex.close(p["symbol"]):
                    n += 1
            t = self.store.open_for(p["symbol"])
            if t:
                self.finalize(t, "manual close-all")
        return n

    # ───────── dashboard chat / commands ─────────
    def handle_user(self, text):
        """Called by the web API for every chat message or button."""
        from channel import YES, NO
        text = text.strip()[:500]
        if not text:
            return
        self.tg.user(text)
        low = text.lower()
        if self.tg.pending and low in (YES | NO):
            self.tg.answer(low in YES)
            return
        self.thinking += 1
        try:
            reply = self.on_text(text)
        except Exception as e:
            reply = f"error: {str(e)[:120]}"
        finally:
            self.thinking -= 1
        if reply:
            self.tg.send(reply)

    def on_text(self, text):
        low = text.strip().lower()
        if low in ("/start", "/help"):
            return ("Commands: /status /pnl /positions /pause /resume /closeall /unhalt\n"
                    "Trade ka hukm: 'BTC long 3x', 'ETH short', 'SOL band karo', 'sab band karo'.\n"
                    "Salah ke liye: 'salah do' ya /salah - main har position aur market par mashwara dunga.\n"
                    "Main pehle loss/profit aur sahi-galat bataunga, phir aap Haan/Nahi dabao.\n"
                    "Baqi kuch bhi likho - main Roman Urdu mein jawab dunga.")
        if low in ("/status", "/pnl"):
            return f"{C.BOT_NAME} [{self.status()}] {'TESTNET' if C.TESTNET else 'LIVE'}\n" + self.report()
        if low == "/positions":
            s = self.snapshot()["positions"]
            return "\n".join(f"{p['side']} {COIN(p['symbol'])} {p['lev']}x entry {p['entry']} "
                             f"PNL {p['upnl']:+.2f} ({p['move_pct']:+.2f}%)" for p in s) or "Koi position open nahi."
        if low == "/pause":
            self.paused = True
            return "Paused. Naye trades band (khule trades ka SL chalta rahega)."
        if low == "/resume":
            self.paused = False
            self.daily_halt = None
            return "Resumed."
        if low == "/closeall":
            return f"{self.close_all()} position(s) band kar di."
        if low == "/unhalt":
            self.store.kv_set("hard_halt", "0")
            self.store.kv_set("start_equity", self.state["equity"])
            return "Halt hata diya. Drawdown ka naya start abhi ki equity se."
        if low in ("pause", "ruk jao"):
            return self.on_text("/pause")
        if low in ("resume", "chalu karo", "start karo"):
            return self.on_text("/resume")
        if low in ("/salah", "/advice") or any(w in low for w in ADVICE_WORDS):
            return self.advice()
        from intent import parse
        it = parse(text)
        if it:
            return self._handle_order(it)
        if self.brain:
            return self.brain.chat(text, self.snapshot())
        return ("Samajh nahi aya. Aise likho: 'BTC long 3x', 'ETH short', 'SOL band karo', 'sab band karo', "
                "ya /pnl /status.")

    # ───────── main loop ─────────
    def run(self):
        threading.Thread(target=self.watchdog_loop, daemon=True).start()
        self.say(C.BOT_NAME, f"Salam Boss! {'TESTNET' if C.TESTNET else 'LIVE'} par ready. Market dekh raha hoon. "
                             "Kuch poochna ho to neeche chat mein likho.")
        while self.running:
            try:
                with self.lock:
                    self.refresh()
                    self.reconcile()
                if not self.paused and not self.halt_reason():
                    self.scan()
                self.watch_positions()
            except Exception as e:
                self.say("ERR", str(e)[:200])
            time.sleep(C.SCAN_SECONDS)
