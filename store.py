"""SQLite trade log + key/value state."""
import sqlite3
import threading
import time


class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        with self.lock:
            self.db.execute("""CREATE TABLE IF NOT EXISTS trades(
                id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT, side TEXT, qty REAL, leverage INTEGER,
                entry REAL, exit REAL, pnl REAL, opened_ms INTEGER, closed_ms INTEGER,
                open_reason TEXT, close_reason TEXT, status TEXT)""")
            self.db.execute("CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT)")
            self.db.execute("CREATE TABLE IF NOT EXISTS equity(ts INTEGER, v REAL)")
            self.db.commit()

    def _q(self, sql, args=()):
        with self.lock:
            cur = self.db.execute(sql, args)
            self.db.commit()
            return cur.fetchall() if cur.description else cur.lastrowid

    # ---- kv ----
    def kv_get(self, k, default=None):
        r = self._q("SELECT v FROM kv WHERE k=?", (k,))
        return r[0]["v"] if r else default

    def kv_set(self, k, v):
        self._q("INSERT INTO kv(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, str(v)))

    # ---- equity curve ----
    def add_equity(self, v):
        now = int(time.time())
        self._q("INSERT INTO equity(ts,v) VALUES(?,?)", (now, v))
        self._q("DELETE FROM equity WHERE ts<?", (now - 7 * 86400,))

    def equity_series(self, max_points=160):
        rows = [[r["ts"], r["v"]] for r in self._q("SELECT ts,v FROM equity ORDER BY ts")]
        if len(rows) > max_points:
            step = len(rows) / max_points
            rows = [rows[int(i * step)] for i in range(max_points)] + [rows[-1]]
        return rows

    # ---- trades ----
    def add_open(self, sym, side, qty, lev, entry, reason):
        return self._q("INSERT INTO trades(symbol,side,qty,leverage,entry,opened_ms,open_reason,status) "
                       "VALUES(?,?,?,?,?,?,?,'OPEN')",
                       (sym, side, qty, lev, entry, int(time.time() * 1000), reason))

    def open_trades(self):
        return [dict(r) for r in self._q("SELECT * FROM trades WHERE status='OPEN'")]

    def open_for(self, sym):
        r = self._q("SELECT * FROM trades WHERE status='OPEN' AND symbol=? ORDER BY id DESC LIMIT 1", (sym,))
        return dict(r[0]) if r else None

    def close(self, tid, exit_price, pnl, reason):
        self._q("UPDATE trades SET status='CLOSED', exit=?, pnl=?, closed_ms=?, close_reason=? WHERE id=?",
                (exit_price, pnl, int(time.time() * 1000), reason, tid))

    def recent(self, n=15):
        return [dict(r) for r in self._q("SELECT * FROM trades ORDER BY id DESC LIMIT ?", (n,))]

    def opened_since(self, ms):
        return self._q("SELECT COUNT(*) c FROM trades WHERE opened_ms>=?", (ms,))[0]["c"]

    def last_close_ms(self, sym):
        r = self._q("SELECT MAX(closed_ms) m FROM trades WHERE symbol=? AND status='CLOSED'", (sym,))
        return r[0]["m"] if r and r[0]["m"] else None

    def stats(self, since_ms=0):
        rows = self._q("SELECT pnl FROM trades WHERE status='CLOSED' AND closed_ms>=?", (since_ms,))
        p = [r["pnl"] or 0.0 for r in rows]
        wins, losses = [x for x in p if x > 0], [x for x in p if x <= 0]
        gw, gl = sum(wins), -sum(losses)
        return dict(trades=len(p), wins=len(wins), losses=len(losses),
                    win_rate=round(len(wins) / len(p) * 100, 1) if p else 0.0,
                    total_pnl=round(sum(p), 2), gross_win=round(gw, 2), gross_loss=round(gl, 2),
                    profit_factor=round(gw / gl, 2) if gl > 0 else (None if not wins else 999.0),
                    avg_win=round(gw / len(wins), 2) if wins else 0.0,
                    avg_loss=round(-gl / len(losses), 2) if losses else 0.0,
                    best=round(max(p), 2) if p else 0.0, worst=round(min(p), 2) if p else 0.0)
