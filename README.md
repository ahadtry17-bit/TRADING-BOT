# ClaudeBot Pro (flat version - mobile se upload karna aasan)

Is version mein **koi folder nahi** - saari files ek hi jagah hain. Isi liye GitHub par mobile se upload ho jati hain.

## Railway error ka hal: "No module named 'bot'"
Purane version mein `bot` naam ka folder tha jo mobile se upload nahi hua. Ab folder hai hi nahi.
1. GitHub repo kholo -> purani files delete karo (ya naya repo banao).
2. **Add file -> Upload files** -> is zip ki **saari files ek saath** chuno (`main.py`, `Dockerfile`, `railway.json`, `requirements.txt`, `config.py`, `engine.py`, `strategy.py`, `exchange.py`, `store.py`, `risk.py`, `channel.py`, `intent.py`, `ai.py`, `web.py`, `backtest.py`) -> **Commit changes**.
3. Railway khud dobara deploy karega. Logs mein `AI: ...` wali line aani chahiye.
4. Agar phir bhi wahi error aaye: Railway -> Service -> Settings -> **Root Directory** khali rakho.

## Variables (Railway -> Variables)
| Name | Value |
|---|---|
| `BINANCE_API_KEY` | testnet key |
| `BINANCE_API_SECRET` | testnet secret |
| `TESTNET` | `true` |
| `DASHBOARD_PASSWORD` | apna password |

Phir **Settings -> Networking -> Generate Domain** karo. Wahi dashboard hai (user: `boss`).
Region: Singapore ya Europe. Volume: mount path `/data`.

## Chat se trade (aap bolo, bot kare)
Dashboard ke chat mein likho (Roman Urdu / English / Hindi sab chalta hai):
- `BTC long 3x`, `ETH short`, `SOL khareed lo`, `बीटीसी लॉन्ग`
- `BTC band karo`, `sab band karo`
- `/pnl`, `/positions`, `/pause`, `/resume`

Bot **pehle bataata hai**: kitna loss (SL par) aur kitna faida (TP par) ho sakta hai, aaj ka loss budget kitna bacha hai, aur **SAHI / GALAT / RISKY** ka verdict (trend ke hisaab se). Phir aap **Haan / Nahi** dabate ho. Haan ke baghair trade nahi hota.

Rules phir bhi nahi tootte: aap 100x bolo to bot 5x karega, size hamesha balance ka 5%, SL -5%, sirf BTC/ETH/SOL. Ye chat parsing AI ke baghair chalti hai.

## AI (optional) - Claude ke baghair bhi
AI ke baghair bot trade bhi karta hai aur upar wali chat commands bhi chalti hain. AI sirf extra baatein karta hai (aam sawalon ke jawab, har signal par approve/veto).

**Free option (Gemini)**: https://aistudio.google.com se API key lo, phir Variables:
- `LLM_BASE_URL` = `https://generativelanguage.googleapis.com/v1beta/openai/`
- `LLM_API_KEY` = Gemini key
- `LLM_MODEL` = AI Studio mein dikhne wala koi Flash model ka naam

Groq ya OpenRouter ke free models bhi isi tarah chalte hain (unka base URL + key + model naam).
**Claude (paid)**: `ANTHROPIC_API_KEY` daalo. Dono set hon to `LLM_*` wala use hota hai.

Dhyan: free tiers ki limits hoti hain aur badalti rehti hain; "unlimited" free smart AI nahi hota. Limit khatam ho to bot trading nahi rokta, bas AI wale jawab band ho jate hain.

## Rules (hard-coded)
Max leverage 5x (default 3x) | SL -5% | 5% per trade | BTC/ETH/SOL | Testnet default.
Extra: max 2 positions, 8 trades/din, daily loss 3% par band, drawdown 15% par band.

## Faida / nuksan
Dashboard: Equity, Aaj ka PNL, Total PNL, Win rate, Profit factor, har trade. Chat mein har trade band hone par "FAIDA +x" / "NUKSAN -x".

## Backtest (apne PC par)
`pip install -r requirements.txt` phir `python backtest.py --days 90`

## Live (asli paisa)
Pehle 2-4 hafte testnet. Phir mainnet keys (Withdraw permission band!) + `TESTNET=false` + `CONFIRM_LIVE=YES_I_ACCEPT_RISK`.

## Sach
Koi bhi bot profit ki guarantee nahi deta. "SAHI/GALAT" verdict sirf indicators ka andaza hai, pakki baat nahi. Leverage nuksan bhi barhata hai (5x par -5% SL margin ka ~-25%).
