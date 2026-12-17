import os
import time  # for debouncing (double read)
from pathlib import Path

from dotenv import load_dotenv
from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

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
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL")

# AI Models & Configuration Settings (Configurable via Environment Variables)
MAIN_MODEL = os.getenv("MAIN_MODEL")
IMAGE_DESCRIBER_MODEL = os.getenv("IMAGE_DESCRIBER_MODEL")
MAX_CONTEXT_TOKENS = int(os.getenv("MAX_CONTEXT_TOKENS", "64000"))
CACHE_TTL_SECONDS = int(os.getenv("CACHE_TTL_SECONDS", "3600"))

# Heartbeat & Monitoring Configuration
HEARTBEAT_URL = os.getenv("HEARTBEAT_URL")

# Discord Channel & UI Configuration
REPORT_CHANNEL = int(os.getenv("REPORT_CHANNEL"))

# Emojis
REPORT_EMOJI = os.getenv("REPORT_EMOJI")
THREE_DOT_EMOJI = os.getenv("THREE_DOT_EMOJI")
RETRY_EMOJI = os.getenv("RETRY_EMOJI")
BACK_EMOJI = os.getenv("BACK_EMOJI")
TWILIGHT_LOADING = os.getenv("TWILIGHT_LOADING")
LOADING_DOT = os.getenv("LOADING_DOT")

# Base Directory & System Prompts
BASE_DIR = Path(__file__).resolve().parent.parent.parent.parent
PROMPT_PATH = BASE_DIR / "prompts" / "prompt.txt"
SYSTEM_PROMPT = "You are Twilight."


class PromptWatcherHandler(FileSystemEventHandler):
    """Listens for operating system file events and triggers a reload."""

    def __init__(self):
        super().__init__()
        self.last_modified = 0

    def on_modified(self, event):
        global SYSTEM_PROMPT

        # Ensure we are only responding to edits on our specific prompt file
        if event.src_path == str(PROMPT_PATH):
            current_time = time.time()

            # Safety Gate: Prevent duplicate double-fire OS triggers within 1 second
            if current_time - self.last_modified < 1.0:
                return

            self.last_modified = current_time
            print("[HOT-RELOAD] prompt.txt modification detected! Updating prompt...")
            try:
                # Read the file once into RAM, then immediately close it
                with open(PROMPT_PATH, "r", encoding="utf-8") as f:
                    SYSTEM_PROMPT = f.read().strip()
                print(
                    f"[HOT-RELOAD] Successfully reloaded! New prompt length: {len(SYSTEM_PROMPT):,} characters."
                )
            except Exception as e:
                print(f"[HOT-RELOAD ERROR] Failed to read prompt file: {e}")


def init_prompt_watcher():
    """Initialises the prompt in memory and boots the background thread listener."""
    global SYSTEM_PROMPT

    # 1. Do the initial boot load so the bot has the prompt ready immediately
    if PROMPT_PATH.exists():
        with open(PROMPT_PATH, "r", encoding="utf-8") as f:
            SYSTEM_PROMPT = f.read().strip()
    else:
        print(f"[INIT] {PROMPT_PATH} not found; using default SYSTEM_PROMPT.")
        SYSTEM_PROMPT = "You are Twilight."

    # 2. Setup the Watchdog observer to run silently on a separate background thread
    handler = PromptWatcherHandler()
    observer = Observer()

    # Watchdog monitors directories, so we point it to the 'prompts' folder
    PROMPT_PATH.parent.mkdir(parents=True, exist_ok=True)
    observer.schedule(handler, path=str(PROMPT_PATH.parent), recursive=False)
    observer.start()
    print("[INIT] Operating system file-watcher started successfully for prompt.txt")
