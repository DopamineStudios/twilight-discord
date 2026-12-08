import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

# Discord Tokens & Credentials
TOKEN = os.getenv("DISCORD_TOKEN")
DEBUG_MODE = os.getenv("LOGGING_DEBUG_MODE")

if not DEBUG_MODE is None and DEBUG_MODE.lower() == "true":
    LOGGING_DEBUG_MODE = True
else:
    LOGGING_DEBUG_MODE = False

if not TOKEN:
    raise SystemExit("Set DISCORD_TOKEN in .env")

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", None)
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")

# AI Models & Configuration Settings (Configurable via Environment Variables)
MAIN_MODEL = os.getenv("MAIN_MODEL", "gpt-4o")
IMAGE_DESCRIBER_MODEL = os.getenv("IMAGE_DESCRIBER_MODEL", "gpt-4o")
MAX_CONTEXT_TOKENS = int(os.getenv("MAX_CONTEXT_TOKENS", "64000"))
CACHE_TTL_SECONDS = int(os.getenv("CACHE_TTL_SECONDS", "3600"))
MONITOR_PORT = int(os.getenv("MONITOR_PORT", "8080"))

# Discord Channel & UI Configuration
REPORT_CHANNEL = int(os.getenv("REPORT_CHANNEL", "1516324617910878309"))

# Emojis
REPORT_EMOJI = os.getenv("REPORT_EMOJI", "<:ReportEmoji:1516126283778756701>")
THREE_DOT_EMOJI = os.getenv("THREE_DOT_EMOJI", "<:ThreedotEmoji:1516126288182644940>")
RETRY_EMOJI = os.getenv("RETRY_EMOJI", "<:RetryEmoji:1516126285775245352>")
BACK_EMOJI = os.getenv("BACK_EMOJI", "<:BackEmoji:1515286702787395724>")
TWILIGHT_LOADING = os.getenv("TWILIGHT_LOADING", "<a:twilight_loading_icon:1516126476280398014>")
LOADING_DOT = os.getenv("LOADING_DOT", "<a:loadingdot:1516126281719218297>")

# Base directory & System Prompts
BASE_DIR = Path(__file__).resolve().parent
PROMPT_PATH = BASE_DIR / "prompts" / "prompt.txt"
if PROMPT_PATH.exists():
    with open(PROMPT_PATH, "r", encoding="utf-8") as f:
        SYSTEM_PROMPT = f.read().strip()
else:
    SYSTEM_PROMPT = "You are Twilight."
