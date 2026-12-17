"""Dependency-free web server: dashboard (ui.html), live feed (SSE), JSON API."""
import base64
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import config as C

HERE = os.path.dirname(os.path.abspath(__file__))
MANIFEST = json.dumps({
    "name": "ClaudeBot", "short_name": "ClaudeBot", "start_url": "/", "display": "standalone",
    "background_color": "#070a12", "theme_color": "#070a12",
    "icons": [{"src": "/icon.svg", "sizes": "any", "type": "image/svg+xml", "purpose": "any"}]})
ICON = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512"><defs><linearGradient id="g" x1="0" y1="0" '
        'x2="1" y2="1"><stop offset="0" stop-color="#22d3ee"/><stop offset="1" stop-color="#a78bfa"/></linearGradient>'
        '</defs><rect width="512" height="512" rx="120" fill="#070a12"/><rect x="96" y="120" width="320" height="270" '
        'rx="70" fill="url(#g)"/><circle cx="198" cy="250" r="32" fill="#070a12"/><circle cx="314" cy="250" r="32" '
        'fill="#070a12"/><rect x="226" y="318" width="60" height="14" rx="7" fill="#070a12"/></svg>')


def _page():
    try:
        with open(os.path.join(HERE, "ui.html"), encoding="utf-8") as f:
            html = f.read()
        import config as C
        return html.replace("const PAIRS=['BTCUSDT','ETHUSDT','SOLUSDT'];", "const PAIRS=" + json.dumps(list(C.ALLOWED_PAIRS)) + ";")
    except Exception:
        return "<h3 style='font-family:sans-serif;color:#fff;background:#000;padding:20px'>ui.html file missing - GitHub par ui.html bhi upload karo</h3>"


class Handler(BaseHTTPRequestHandler):
    engine = None

    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="text/html; charset=utf-8", extra=None):
        data = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, default=str), "application/json", {"Cache-Control": "no-store"})

    def _authed(self):
        if not C.DASHBOARD_PASSWORD:
            return True
        h = self.headers.get("Authorization", "")
        if h.startswith("Basic "):
            try:
                user, _, pw = base64.b64decode(h[6:]).decode().partition(":")
                return user == C.DASHBOARD_USER and pw == C.DASHBOARD_PASSWORD
            except Exception:
                return False
        return False

    def _deny(self):
        self._send(401, "login required", "text/plain", {"WWW-Authenticate": 'Basic realm="ClaudeBot"'})

    def _stream(self, since):
        eng = Handler.engine
        self.send_response(200)
        for k, v in (("Content-Type", "text/event-stream"), ("Cache-Control", "no-cache, no-transform"),
                     ("X-Accel-Buffering", "no"), ("Connection", "keep-alive")):
            self.send_header(k, v)
        self.end_headers()
        try:
            while eng.running:
                d = eng.live(since)
                if d["chat"]:
                    since = d["chat"][-1][0]
                self.wfile.write(b"data: " + json.dumps(d, default=str).encode() + b"\n\n")
                self.wfile.flush()
                time.sleep(2)
        except Exception:
            pass      # client went away

    def do_GET(self):
        u = urlparse(self.path)
        path, q = u.path, parse_qs(u.query)
        if path == "/health":
            import config as C
            return self._send(200, "ok " + C.VERSION + " mode=" + C.MODE + " pairs=" + ",".join(C.ALLOWED_PAIRS), "text/plain")
        if path == "/manifest.json":
            return self._send(200, MANIFEST, "application/manifest+json")
        if path == "/icon.svg":
            return self._send(200, ICON, "image/svg+xml", {"Cache-Control": "max-age=86400"})
        if not self._authed():
            return self._deny()
        if path in ("/", "/index.html"):
            return self._send(200, _page(), extra={"Cache-Control": "no-cache"})
        if Handler.engine is None:
            return self._json({"error": "starting"}, 503)
        try:
            since = int(q.get("since", ["0"])[0])
        except ValueError:
            since = 0
        if path == "/api/status":
            return self._json(Handler.engine.snapshot())
        if path == "/api/live":
            return self._json(Handler.engine.live(since))
        if path == "/api/stream":
            return self._stream(since)
        if path == "/api/klines":
            try:
                d = Handler.engine.chart(q.get("symbol", ["BTCUSDT"])[0].upper(), q.get("interval", ["15m"])[0],
                                         int(q.get("limit", ["90"])[0]))
            except Exception as ex:
                return self._json({"error": str(ex)[:120]}, 502)
            return self._json(d) if d else self._json({"error": "bad symbol/interval"}, 400)
        self._send(404, "not found", "text/plain")

    def do_POST(self):
        if not self._authed():
            return self._deny()
        if Handler.engine is None:
            return self._json({"error": "starting"}, 503)
        # JSON content-type is required: blocks cross-site form posts (CSRF)
        if not self.headers.get("Content-Type", "").startswith("application/json"):
            return self._send(415, "json only", "text/plain")
        try:
            n = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(min(n, 4096)) or b"{}")
        except Exception:
            return self._send(400, "bad json", "text/plain")
        eng = Handler.engine
        if self.path == "/api/chat":
            eng.handle_user(str(body.get("text", "")))
            return self._json({"ok": True})
        if self.path == "/api/answer":
            ok = eng.tg.answer(bool(body.get("yes")))
            if ok:
                eng.tg._add("Boss", "haan" if body.get("yes") else "nahi")
            return self._json({"ok": ok})
        self._send(404, "not found", "text/plain")


def start(port):
    srv = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return Handler
