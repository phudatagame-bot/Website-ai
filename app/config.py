"""Central configuration. Every value can be overridden from .env."""
from pathlib import Path
from dotenv import load_dotenv
import os

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")


def env_int(name: str, default: int) -> int:
    try:
        return max(1, int(os.getenv(name, default)))
    except (TypeError, ValueError):
        return default


def env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


APP_NAME = os.getenv("APP_NAME", "ROXBOY AI VIP")
APP_VERSION = "2.0.0"
DATABASE_PATH = os.getenv("DATABASE_PATH", "data/roxboy.db")
MAX_UPLOAD_MB = env_int("MAX_UPLOAD_MB", 8)
MAX_ARCHIVE_ENTRIES = env_int("MAX_ARCHIVE_ENTRIES", 500)
MAX_TEXT_CHARS = env_int("MAX_TEXT_CHARS", 30000)
MAX_HISTORY_MESSAGES = env_int("MAX_HISTORY_MESSAGES", 16)
REQUEST_TIMEOUT = env_int("REQUEST_TIMEOUT", 90)
RATE_LIMIT_PER_MIN = env_int("RATE_LIMIT_PER_MIN", 30)

# Optional: protect /api/* with a shared key (sent as header X-Access-Key).
APP_ACCESS_KEY = os.getenv("APP_ACCESS_KEY", "").strip()
# If the chosen provider fails, try the other configured providers.
ALLOW_FALLBACK = env_bool("ALLOW_FALLBACK", True)

SYSTEM_PROMPT_PATH = ROOT / "prompts" / "system_prompt.md"
SKILLS_PATH = ROOT / "skills"
STATIC_PATH = ROOT / "static"
