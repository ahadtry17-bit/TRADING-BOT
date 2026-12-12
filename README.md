# ClaudeBot Pro - Auto Trading Bot (Binance Futures, Railway ready)

Bot **khud trade karta hai** (BTC / ETH / SOL), Roman Urdu mein baat karta hai, aur har waqt batata hai **faida ya nuksan**.

## Ye bot kya karta hai
- **4 indicators ka vote**: EMA trend, MACD, RSI, Bollinger + 1-hour trend filter + volatility filter. Sirf tab trade jab score kaafi ho.
- **Trade management**: Stop-Loss -5%, Take-Profit +7.5%, trailing stop (3% profit ke baad).
- **Risk tools**: max 2 open positions, 8 trades/din, 45 min cooldown, daily loss limit 3%, max drawdown 15% par bot band.
- **Claude AI**: har signal ko review karke approve/veto karta hai aur Roman Urdu mein bolta hai. AI size/leverage/SL nahi badal sakta.
- **Web dashboard (sab kuch yahin)**: balance, equity, PNL, positions, signals, trade history, **live chat**, **permission buttons (Haan/Nahi)**, Pause/Resume/Close-all buttons.
- **Backtester**: `backtest.py` - strategy ko purane Binance data par parakh lo.

## Rules jo kabhi nahi tootte (code mein hard-coded)
| Rule | Value |
|---|---|
| Max leverage | **5x** (default 3x) |
| Stop-loss | **-5%** price move (exchange order + 5 sec watchdog) |
| Per trade | **5%** of balance margin |
| Pairs | **BTC, ETH, SOL** only |
| Mode | **Testnet** default. Live ke liye 2 alag switch chahiye |

## Faida / nuksan kahan dikhega
1. **Dashboard** (Railway ka URL): Equity, Aaj ka PNL, Total PNL, Win rate, Profit factor, har trade.
2. **Chat box**: har trade band hone par "FAIDA +12.30" ya "NUKSAN -8.10", roz raat 12 baje (UTC) report, aur `/pnl` likho to report.
3. PNL Binance ke asal fills se aata hai (fees minus kar ke).

## Step 1 - Keys
1. **Binance Futures Testnet**: https://testnet.binancefuture.com -> login -> neeche **API Key** tab -> key + secret.
2. **Claude API key**: https://console.anthropic.com

## Step 2 - Pehle apne PC par test (backtest)
```
pip install -r requirements.txt
python backtest.py --days 90
```
Result mein Return%, Win%, MaxDD% aur Buy&Hold dikhega. Agar strategy negative hai to live mat jao.

## Step 3 - Railway par deploy
1. Ye poora folder GitHub par naye **private** repo mein upload karo (`.env` upload mat karna).
2. https://railway.app -> **New Project -> Deploy from GitHub repo** -> apna repo chuno. `Dockerfile` khud detect hoga.
3. Service -> **Variables** mein `.env.example` wali values daalo (`BINANCE_API_KEY`, `BINANCE_API_SECRET`, `DASHBOARD_PASSWORD`, `ANTHROPIC_API_KEY`).
4. Service -> **Settings -> Networking -> Generate Domain** -> dashboard ka link. Login: user `boss`, password aapka `DASHBOARD_PASSWORD`.
5. **Volume** add karo, mount path `/data` (taake trade history redeploy par na mitay).
6. Settings mein **Region**: Singapore ya Europe chuno. US region par Binance block (HTTP 451) kar sakta hai.
7. Deploy ke baad dashboard ke chat mein "Salam Boss!" aana chahiye.

## Chat aur buttons
Dashboard ke neeche chat box mein likho: `/status` `/pnl` `/positions` `/pause` `/resume` `/closeall` `/unhalt`. Baqi kuch bhi likho to Claude Roman Urdu mein jawab deta hai. Upar buttons bhi hain.

## Bara trade permission
Agar position ~1500 USDT se bari ho (`BIG_TRADE_USDT`), dashboard ke upar peela box aata hai: **"Boss, permission do?"** with **Haan / Nahi** buttons (ya chat mein `haan` / `nahi`). Tab ka title bhi "Permission!" ho jata hai. 3 minute mein jawab na aaye to trade **cancel** (safe). Is liye dashboard tab khula rakho, warna bare trades skip honge.

## Live (asli paisa) - sirf bohat soch ke
1. Kam az kam 2-4 hafte testnet par result dekho.
2. Binance API key mein **Withdraw permission kabhi on na karo**.
3. Variables: `TESTNET=false` aur `CONFIRM_LIVE=YES_I_ACCEPT_RISK`, aur mainnet keys.
4. Chhoti raqam se shuru karo jo khone ka dukh na ho.

## Sach (zaroor parho)
- **Koi bhi bot faida ki guarantee nahi de sakta.** Ye strategy testnet/backtest par bhi nuksan de sakti hai. Leverage se nuksan bhi barhta hai.
- -5% stop-loss price par hai; 3x par ye margin ka ~-15% aur 5x par ~-25% hai.
- Exchange wala SL reject ho jaye (Binance ne conditional order API badli hai) to 5-second watchdog band karta hai - bot chalta rehna chahiye. Tez crash mein gap ho sakta hai.
- Railway restart/redeploy ke dauran bot kuch seconds band hota hai.
