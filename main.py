"""Entry point:  python main.py"""
import signal
import sys
import time

import config as C
import web


def main():
    handler = web.start(C.PORT)           # start /health first so Railway sees the service as alive
    problems = C.validate()
    if problems:
        for p in problems:
            print("CONFIG ERROR:", p, flush=True)
        time.sleep(5)
        sys.exit(1)

    from store import Store
    from exchange import Exchange
    from channel import WebChannel
    from engine import Engine

    store = Store(C.DB_PATH)
    ex = Exchange()
    tg = WebChannel()
    brain = None
    if C.USE_AI:
        try:
            from ai import Brain
            brain = Brain()
        except Exception as e:
            print("AI disabled:", e, flush=True)

    eng = Engine(ex, store, tg, brain)
    handler.engine = eng

    def stop(*_):
        eng.running = False
        sys.exit(0)

    signal.signal(signal.SIGTERM, stop)
    print(f"DB: {C.DB_PATH} | AI: {(brain.provider + ' / ' + brain.name) if brain else 'off'}", flush=True)
    eng.run()


if __name__ == "__main__":
    main()
