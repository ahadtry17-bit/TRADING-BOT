#!/usr/bin/env python3
"""Backtest the SAME strategy + risk rules on real Binance history (public data, no keys needed).

    python backtest.py --days 90 --leverage 3

Each pair is simulated separately starting from 1000 USDT, 5% margin per trade, fees + slippage included.
Past results do NOT guarantee future results - use this to see if the strategy has an edge at all.
"""
import argparse
import time

from bot import config as C
from bot.strategy import analyze

FEE, SLIP, START = 0.0005, 0.0002, 1000.0   # 0.05% taker per side, 0.02% slippage
MIN_PER_BAR = {"5m": 5, "15m": 15, "30m": 30, "1h": 60}


def fetch(symbol, days, interval):
    from binance.client import Client
    cl = Client()
    need = int(days * 1440 / MIN_PER_BAR[interval]) + 400
    out, end = [], int(time.time() * 1000)
    while len(out) < need:
        chunk = cl.futures_klines(symbol=symbol, interval=interval, endTime=end, limit=1500)
        if not chunk:
            break
        out = chunk + out
        end = int(chunk[0][0]) - 1
    out = out[-need:]
    return dict(o=[float(x[1]) for x in out], h=[float(x[2]) for x in out],
                l=[float(x[3]) for x in out], c=[float(x[4]) for x in out])


def simulate(d, lev, tp, min_score, htf_factor, cooldown_bars=3):
    o, h, l, c = d["o"], d["h"], d["l"], d["c"]
    n, warm = len(c), 400
    eq, peak_eq, max_dd = START, START, 0.0
    trades, i = [], warm
    while i < n - 1:
        sig = analyze(h[i - 399:i + 1], l[i - 399:i + 1], c[i - 399:i + 1], htf_factor, min_score)
        if not sig["side"]:
            i += 1
            continue
        dr = 1 if sig["side"] == "LONG" else -1
        entry = o[i + 1] * (1 + SLIP * dr)
        notional = eq * C.TRADE_PCT / 100 * lev
        pk, j, exit_move, why = 0.0, i + 1, None, None
        while j < n:
            worst = (l[j] if dr == 1 else h[j])
            best = (h[j] if dr == 1 else l[j])
            wm = (worst - entry) / entry * 100 * dr
            bm = (best - entry) / entry * 100 * dr
            if wm <= -C.STOP_LOSS_PCT:
                exit_move, why = -C.STOP_LOSS_PCT, "SL"; break      # SL assumed first if both hit
            if bm >= tp:
                exit_move, why = tp, "TP"; break
            pk = max(pk, bm)
            cm = (c[j] - entry) / entry * 100 * dr
            if pk >= C.TRAIL_ACTIVATE_PCT and cm <= pk - C.TRAIL_GAP_PCT:
                exit_move, why = cm, "TRAIL"; break
            j += 1
        if exit_move is None:
            j = n - 1
            exit_move, why = (c[j] - entry) / entry * 100 * dr, "END"
        pnl = notional * exit_move / 100 - notional * FEE * 2 - notional * SLIP
        eq += pnl
        peak_eq = max(peak_eq, eq)
        max_dd = max(max_dd, (peak_eq - eq) / peak_eq * 100)
        trades.append(pnl)
        i = j + 1 + cooldown_bars
    wins = [t for t in trades if t > 0]
    losses = [t for t in trades if t <= 0]
    return dict(trades=len(trades), win_rate=len(wins) / len(trades) * 100 if trades else 0,
                ret=(eq / START - 1) * 100, max_dd=max_dd,
                pf=(sum(wins) / -sum(losses)) if losses and sum(losses) < 0 else float("inf") if wins else 0,
                hold=(c[-1] / c[warm] - 1) * 100)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=90)
    ap.add_argument("--leverage", type=int, default=C.LEVERAGE)
    ap.add_argument("--tp", type=float, default=C.TP_PCT)
    ap.add_argument("--min-score", type=float, default=C.MIN_SCORE)
    ap.add_argument("--interval", default=C.INTERVAL, choices=list(MIN_PER_BAR))
    a = ap.parse_args()
    lev = max(1, min(a.leverage, C.MAX_LEVERAGE))
    htf = {"5m": 12, "15m": 4, "30m": 2, "1h": 4}[a.interval]
    print(f"Backtest {a.days}d | {a.interval} | {lev}x | SL -{C.STOP_LOSS_PCT}% TP +{a.tp}% | min score {a.min_score}\n")
    print(f"{'Pair':8} {'Trades':>7} {'Win%':>6} {'Return%':>9} {'MaxDD%':>8} {'PF':>6} {'Buy&Hold%':>10}")
    rets = []
    for sym in C.ALLOWED_PAIRS:
        r = simulate(fetch(sym, a.days, a.interval), lev, a.tp, a.min_score, htf)
        rets.append(r["ret"])
        print(f"{sym[:-4]:8} {r['trades']:>7} {r['win_rate']:>6.1f} {r['ret']:>9.2f} {r['max_dd']:>8.2f} "
              f"{r['pf']:>6.2f} {r['hold']:>10.2f}")
    print(f"\nAverage strategy return: {sum(rets) / len(rets):.2f}% over {a.days} days (each pair from 1000 USDT)")
    print("If this is negative or below Buy&Hold risk-adjusted, do NOT go live. Tune on testnet first.")


if __name__ == "__main__":
    main()
