"""AI layer. Works with Claude OR any OpenAI-compatible provider (Gemini free tier, Groq, OpenRouter...).
The AI can only APPROVE/VETO a rule-based signal and talk to you. It cannot change size, leverage,
pairs or stop-loss, and it cannot place trades by itself."""
import json
import urllib.request
import config as C

SYSTEM = f"""You are {C.BOT_NAME}, a friendly crypto trading coach talking to your "Boss".
Speak Roman Urdu mixed with simple English, like a human coach. Example: "Boss, BTC upar ja raha hai, khareedun?"
You receive a trade signal produced by a rules-based strategy plus market context.
Reply ONLY with JSON: {{"approve": true|false, "say": "max 200 chars to Boss"}}.
Veto (approve=false) only if the setup looks weak, contradictory, or risky. Never invent prices."""

CHAT_SYSTEM = (f"You are {C.BOT_NAME}, a trading coach. Answer Boss in short Roman Urdu/English (max 4 sentences). "
               "You cannot place trades yourself. If Boss wants a trade, tell him to write e.g. 'BTC long 3x' or "
               "'ETH short' or 'SOL band karo' - the bot then shows the max loss/profit and asks him to confirm. "
               "Rules that can never be broken: max 5x leverage, stop-loss -5%, 5% of balance per trade, BTC/ETH/SOL only. "
               "Use only the data given. Never promise profit.")


class Brain:
    def __init__(self):
        self.provider = C.LLM_PROVIDER
        self.name = C.LLM_MODEL if self.provider == "openai" else C.MODEL
        if self.provider == "anthropic":
            import anthropic
            self.cl = anthropic.Anthropic(api_key=C.ANTHROPIC_API_KEY)

    def _complete(self, system, user, max_tokens):
        if self.provider == "anthropic":
            r = self.cl.messages.create(model=C.MODEL, max_tokens=max_tokens, system=system,
                                        messages=[{"role": "user", "content": user}])
            return r.content[0].text
        body = {"model": C.LLM_MODEL, "max_tokens": max(max_tokens, 800),
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        req = urllib.request.Request(
            C.LLM_BASE_URL.rstrip("/") + "/chat/completions", data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json", "Authorization": "Bearer " + C.LLM_API_KEY})
        with urllib.request.urlopen(req, timeout=40) as r:
            d = json.load(r)
        return d["choices"][0]["message"]["content"] or ""

    def review(self, sym, side, sig, ctx):
        t = self._complete(SYSTEM, json.dumps(dict(symbol=sym, proposed=side, signal=sig, context=ctx)), 300)
        d = json.loads(t[t.index("{"): t.rindex("}") + 1])
        return bool(d.get("approve", True)), str(d.get("say", ""))[:300]

    def chat(self, text, snapshot):
        slim = {k: snapshot.get(k) for k in ("mode", "status", "equity", "wallet", "upnl", "today_pnl", "total_pnl",
                                              "positions", "prices", "signals", "stats", "halt", "rules")}
        return self._complete(CHAT_SYSTEM, f"Bot state: {json.dumps(slim, default=str)[:5000]}\nBoss says: {text}", 350).strip()
