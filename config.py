"""All settings. Hard rules are constants; everything else comes from env vars."""
import os


def _b(n, d):
    return os.getenv(n, str(d)).strip().lower() in ("1", "true", "yes", "y", "on")


def _f(n, d):
    try:
        return float(os.getenv(n, d))
    except ValueError:
        return float(d)


def _i(n, d):
    return int(_f(n, d))


BOT_NAME = "ClaudeBot"

# ───────── HARD RULES (cannot be changed from env / AI / Telegram) ─────────
MAX_LEVERAGE = 5
STOP_LOSS_PCT = 5.0          # price move against entry
TRADE_PCT = 5.0              # % of wallet balance used as margin per trade
VERSION = "2026-12-17-demo-coins"


def _pairs():
    raw = os.environ.get("PAIRS", "BTC,ETH,SOL")
    out = []
    for t in raw.replace(";", ",").split(","):
        t = t.strip().upper()
        if not t:
            continue
        t = t if t.endswith("USDT") else t + "USDT"
        if t.isalnum() and t not in out:
            out.append(t)
    return tuple(out[:12]) or ("BTCUSDT", "ETHUSDT", "SOLUSDT")


ALLOWED_PAIRS = _pairs()   # Boss chooses coins via PAIRS variable (max 12); leverage/SL rules stay fixed

# ───────── Exchange ─────────
TESTNET = _b("TESTNET", True)
DEMO = _b("DEMO", False)  # Binance Demo Trading (demo.binance.com) keys
if DEMO:
    TESTNET = False
MODE = "DEMO" if DEMO else ("TESTNET" if TESTNET else "LIVE")
CONFIRM_LIVE = os.getenv("CONFIRM_LIVE", "")
API_KEY = os.getenv("BINANCE_API_KEY", "")
API_SECRET = os.getenv("BINANCE_API_SECRET", "")

# ───────── Strategy / trade management ─────────
LEVERAGE = max(1, min(_i("LEVERAGE", 3), MAX_LEVERAGE))
TP_PCT = _f("TAKE_PROFIT_PCT", 7.5)
TRAIL_ACTIVATE_PCT = _f("TRAIL_ACTIVATE_PCT", 3.0)
TRAIL_GAP_PCT = _f("TRAIL_GAP_PCT", 1.5)
INTERVAL = os.getenv("INTERVAL", "15m")
HTF_FACTOR = {"5m": 12, "15m": 4, "30m": 2, "1h": 4}.get(INTERVAL, 4)
MIN_SCORE = _f("MIN_SCORE", 2.5)
MIN_ATR_PCT = _f("MIN_ATR_PCT", 0.15)
MAX_ATR_PCT = _f("MAX_ATR_PCT", 2.5)

# ───────── Risk limits ─────────
MAX_OPEN_POSITIONS = _i("MAX_OPEN_POSITIONS", 2)
MAX_TRADES_PER_DAY = _i("MAX_TRADES_PER_DAY", 8)
COOLDOWN_MIN = _i("COOLDOWN_MIN", 45)
DAILY_LOSS_LIMIT_PCT = _f("DAILY_LOSS_LIMIT_PCT", 3.0)
MAX_DRAWDOWN_PCT = _f("MAX_DRAWDOWN_PCT", 15.0)
DAILY_TARGET_PCT = _f("DAILY_TARGET_PCT", 2.0)   # coach advises to protect profit when hit

# ───────── Permission ─────────
BIG_TRADE_USDT = _f("BIG_TRADE_USDT", 1500)
ASK_PERMISSION = _b("ASK_PERMISSION", True)
PERMISSION_TIMEOUT = _i("PERMISSION_TIMEOUT", 180)

# ───────── AI / Web ─────────
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-5-5")
# Any OpenAI-compatible provider (Gemini free tier, Groq, OpenRouter, ...). Takes priority over Claude if set.
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "")
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_MODEL = os.getenv("LLM_MODEL", "")
if LLM_BASE_URL and LLM_API_KEY and LLM_MODEL:
    LLM_PROVIDER = "openai"
elif ANTHROPIC_API_KEY:
    LLM_PROVIDER = "anthropic"
else:
    LLM_PROVIDER = ""
USE_AI = _b("USE_AI", True) and bool(LLM_PROVIDER)
PORT = _i("PORT", 8080)
DASHBOARD_USER = os.getenv("DASHBOARD_USER", "boss")
DASHBOARD_PASSWORD = os.getenv("DASHBOARD_PASSWORD", "")

# ───────── Runtime ─────────
SCAN_SECONDS = _i("SCAN_SECONDS", 30)
WATCHDOG_SECONDS = _i("WATCHDOG_SECONDS", 5)
DB_PATH = os.getenv("DB_PATH") or ("/data/claudebot.db" if os.path.isdir("/data") else "claudebot.db")


def validate():
    """Return a list of problems (empty = OK)."""
    p = []
    if not API_KEY or not API_SECRET:
        p.append("BINANCE_API_KEY / BINANCE_API_SECRET missing")
    if MODE == "LIVE" and CONFIRM_LIVE != "YES_I_ACCEPT_RISK":
        p.append("TESTNET=false needs CONFIRM_LIVE=YES_I_ACCEPT_RISK (real money!)")
    if TP_PCT <= TRAIL_ACTIVATE_PCT:
        p.append("TAKE_PROFIT_PCT must be bigger than TRAIL_ACTIVATE_PCT")
    if not DASHBOARD_PASSWORD:
        print("[warn] DASHBOARD_PASSWORD not set - dashboard is open to anyone with the URL")
    return p
