"""Tiny dependency-free web dashboard (Railway needs a listening port)."""
import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import config as C

PAGE = """<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>ClaudeBot</title><style>
:root{--bg:#0f1115;--card:#181b22;--tx:#e8eaf0;--mut:#8b93a7;--g:#2ecc71;--r:#ff5c5c;--a:#f5b942}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--tx);font:14px system-ui,sans-serif;padding:16px;max-width:1100px;margin:auto}
h1{font-size:20px;margin:0 0 12px;display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.b{font-size:11px;padding:2px 8px;border-radius:99px;background:#2a2f3a}.live{background:#5c1f1f;color:#ff9a9a}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin-bottom:12px}
.c{background:var(--card);border-radius:10px;padding:12px}.c small{color:var(--mut);display:block;margin-bottom:4px}.c b{font-size:20px}
.g{color:var(--g)}.r{color:var(--r)}h2{font-size:13px;color:var(--mut);margin:16px 0 6px;text-transform:uppercase;letter-spacing:.05em}
table{width:100%;border-collapse:collapse;background:var(--card);border-radius:10px;overflow:hidden}
td,th{padding:7px 10px;text-align:left;border-bottom:1px solid #232834;font-size:13px}th{color:var(--mut);font-weight:500}
.log{background:var(--card);border-radius:10px;padding:10px;font:12px ui-monospace,monospace;max-height:260px;overflow:auto}
.wrap{overflow-x:auto}
button{background:#2a2f3a;color:var(--tx);border:0;border-radius:8px;padding:8px 14px;font:inherit;cursor:pointer}
button:hover{background:#363c4a}.warn{background:#5c1f1f}.yes{background:#1f6b3f}.no{background:#7a2a2a}
.ctl{display:flex;gap:8px;flex-wrap:wrap;margin:0 0 12px}
.perm{background:#3a2e10;border:1px solid var(--a);border-radius:10px;padding:12px;margin-bottom:12px}
.perm div{margin:6px 0}.perm button{margin-right:8px}
#cf{display:flex;gap:8px;margin-top:8px}#ci{flex:1;background:var(--card);color:var(--tx);border:1px solid #2a2f3a;border-radius:8px;padding:10px;font:inherit}
.me{color:var(--a)}.bot{color:#7cc4ff}</style></head><body>
<h1>🤖 ClaudeBot <span class="b" id="mode"></span><span class="b" id="status"></span></h1>
<div class="perm" id="perm" hidden><b>⚠️ Boss, permission do?</b><div id="permq"></div>
<button class="yes" id="yes">Haan ✅</button><button class="no" id="no">Nahi ❌</button> <small id="permt"></small></div>
<div class="grid" id="cards"></div>
<div class="ctl"><button data-c="pause">⏸ Pause</button><button data-c="resume">▶ Resume</button>
<button data-c="closeall" class="warn">Close all positions</button><button data-c="unhalt">Unhalt</button></div>
<h2>Chat with ClaudeBot</h2><div class="log" id="chat"></div>
<div class="ctl" id="chips" style="margin-top:8px"></div>
<form id="cf"><input id="ci" maxlength="500" autocomplete="off" placeholder="Boss, kuch bhi likho… (jaise: BTC ka kya scene hai?)"><button>Send</button></form>
<h2>Open positions</h2><div class="wrap"><table id="pos"></table></div>
<h2>Signals (last candle)</h2><div class="wrap"><table id="sig"></table></div>
<h2>Recent trades</h2><div class="wrap"><table id="tr"></table></div>
<h2>System log</h2><div class="log" id="log"></div>
<p style="color:var(--mut);font-size:12px" id="rules"></p>
<script>
const $=id=>document.getElementById(id);
const cls=v=>v>0?'g':(v<0?'r':'');
const fm=(v,d=2)=>Number(v).toLocaleString(undefined,{minimumFractionDigits:d,maximumFractionDigits:d});
function el(t,txt,c){const e=document.createElement(t);if(txt!==undefined)e.textContent=txt;if(c)e.className=c;return e}
function table(t,head,rows){t.replaceChildren();const h=el('tr');head.forEach(x=>h.append(el('th',x)));t.append(h);
 if(!rows.length){const r=el('tr');const d=el('td','—');d.colSpan=head.length;r.append(d);t.append(r)}
 rows.forEach(r=>{const tr=el('tr');r.forEach(c=>tr.append(el('td',c[0],c[1])));t.append(tr)})}
['BTC long 3x','BTC short 3x','ETH long 3x','ETH short 3x','SOL long 3x','SOL short 3x','BTC band karo','sab band karo','/pnl'].forEach(t=>{const b=el('button',t);b.type='button';b.onclick=()=>{$('ci').value=t;$('ci').focus()};$('chips').append(b)});
async function post(path,body){const r=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});return r.json().catch(()=>({}))}
$('yes').onclick=async()=>{await post('/api/answer',{yes:true});load()};
$('no').onclick=async()=>{await post('/api/answer',{yes:false});load()};
document.querySelectorAll('[data-c]').forEach(b=>b.onclick=async()=>{const c=b.dataset.c;
 if((c==='closeall'||c==='unhalt')&&!confirm('Pakka Boss? '+c))return;await post('/api/chat',{text:'/'+c});load()});
$('cf').onsubmit=async e=>{e.preventDefault();const t=$('ci').value.trim();if(!t)return;$('ci').value='';
 await post('/api/chat',{text:t});load()};
async function load(){
 const r=await fetch('/api/status');const s=await r.json();
 $('mode').textContent=s.mode;$('mode').className='b '+(s.mode==='LIVE'?'live':'');
 $('status').textContent=s.status+(s.halt?' – '+s.halt:'');
 const st=s.stats;const cards=[
  ['Equity',fm(s.equity)+' USDT',''],['Balance',fm(s.wallet),''],['Unrealized PNL',fm(s.upnl),cls(s.upnl)],
  ['Aaj ka PNL',fm(s.today_pnl),cls(s.today_pnl)],['Total (start se)',fm(s.total_pnl),cls(s.total_pnl)],
  ['Win rate',st.win_rate+'% ('+st.trades+' trades)',''],['Profit factor',st.profit_factor??'-','']];
 $('cards').replaceChildren(...cards.map(c=>{const d=el('div',undefined,'c');d.append(el('small',c[0]),el('b',c[1],c[2]));return d}));
 table($('pos'),['Pair','Side','Qty','Entry','Mark','PNL','Move %','Lev'],s.positions.map(p=>[[p.symbol.replace('USDT','')],[p.side],[Math.abs(p.amt)],[fm(p.entry)],[fm(p.mark)],[fm(p.upnl),cls(p.upnl)],[p.move_pct+'%',cls(p.move_pct)],[p.lev+'x']]));
 table($('sig'),['Pair','Signal','Score','RSI','ATR %','Note'],Object.entries(s.signals).map(([k,v])=>[[k.replace('USDT','')],[v.side||'—'],[v.score],[v.rsi],[v.atr_pct],[v.note]]));
 table($('tr'),['Pair','Side','Entry','Exit','PNL','Reason'],s.recent.map(t=>[[t.symbol.replace('USDT','')],[t.side==='BUY'?'LONG':'SHORT'],[fm(t.entry)],[t.exit?fm(t.exit):'open'],[t.pnl==null?'—':fm(t.pnl),cls(t.pnl||0)],[t.close_reason||t.open_reason||'']]));
 const pm=s.pending;$('perm').hidden=!pm;document.title=pm?'⚠️ Permission! – ClaudeBot':'ClaudeBot';
 if(pm){$('permq').textContent=pm.q;$('permt').textContent=pm.left+'s mein jawab do, warna trade cancel'}
 const ch=$('chat');const near=ch.scrollHeight-ch.scrollTop-ch.clientHeight<60;
 ch.replaceChildren(...s.chat.map(m=>{const d=el('div');d.append(el('span',m[0]+'  ',''),el('b',m[1]+': ',m[1]==='Boss'?'me':'bot'),el('span',m[2]));return d}));
 if(near)ch.scrollTop=ch.scrollHeight;
 $('log').replaceChildren(...s.log.slice().reverse().map(l=>el('div',l[0]+'  '+l[1]+': '+l[2])));
 const r2=s.rules;$('rules').textContent='Rules: max '+r2.max_leverage+'x (using '+r2.leverage+'x) · SL -'+r2.stop_loss+'% · TP +'+r2.take_profit+'% · '+r2.per_trade+'% per trade · '+r2.pairs.join('/');
}
load();setInterval(()=>load().catch(()=>{}),3000);
</script></body></html>"""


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

    def do_GET(self):
        if self.path == "/health":
            return self._send(200, "ok", "text/plain")
        if not self._authed():
            return self._send(401, "login required", "text/plain", {"WWW-Authenticate": 'Basic realm="ClaudeBot"'})
        if self.path == "/api/status":
            if Handler.engine is None:
                return self._send(503, json.dumps({"error": "starting"}), "application/json")
            return self._send(200, json.dumps(Handler.engine.snapshot(), default=str), "application/json")
        if self.path in ("/", "/index.html"):
            return self._send(200, PAGE)
        self._send(404, "not found", "text/plain")


    def do_POST(self):
        if not self._authed():
            return self._send(401, "login required", "text/plain", {"WWW-Authenticate": 'Basic realm="ClaudeBot"'})
        if Handler.engine is None:
            return self._send(503, json.dumps({"error": "starting"}), "application/json")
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
            return self._send(200, json.dumps({"ok": True}), "application/json")
        if self.path == "/api/answer":
            ok = eng.tg.answer(bool(body.get("yes")))
            if ok:
                eng.tg._add("Boss", "haan" if body.get("yes") else "nahi")
            return self._send(200, json.dumps({"ok": ok}), "application/json")
        self._send(404, "not found", "text/plain")


def start(port):
    srv = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return Handler
