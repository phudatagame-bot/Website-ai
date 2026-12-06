"""Central configuration. Every value can be set in api_keys.py or environment variables."""
from pathlib import Path
import importlib.util
import json
import os

ROOT = Path(__file__).resolve().parents[1]

# Keys live in api_keys.py (edit it directly). Changes made in the web UI go to a JSON override file.
KEYS_PY = ROOT / "api_keys.py"
OVERRIDES = ROOT / "data" / "api_overrides.json"
_mtimes: dict[str, float | None] = {}
_error = ""


def _read_keys_py() -> dict[str, str]:
    global _error
    if not KEYS_PY.is_file():
        return {}
    try:
        spec = importlib.util.spec_from_file_location("_roxboy_api_keys", KEYS_PY)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    except Exception as exc:  # noqa: BLE001 - user-edited file, report instead of crashing
        _error = f"api_keys.py error: {type(exc).__name__}: {exc}"
        return {}
    out: dict[str, str] = {}
    for group in ("API_KEYS", "MODELS"):
        for k, v in (getattr(mod, group, None) or {}).items():
            out[str(k)] = str(v).strip()
    access = str(getattr(mod, "APP_ACCESS_KEY", "") or "").strip()
    if access:
        out["APP_ACCESS_KEY"] = access
    return out


def _read_overrides() -> dict[str, str]:
    try:
        data = json.loads(OVERRIDES.read_text(encoding="utf-8"))
        return {str(k): str(v).strip() for k, v in data.items()} if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _mtime(path: Path) -> float | None:
    try:
        return path.stat().st_mtime
    except OSError:
        return None


def reload_env(force: bool = False) -> None:
    """Apply api_keys.py, then UI overrides, to os.environ when either file changed."""
    global _error
    now = {"k": _mtime(KEYS_PY), "o": _mtime(OVERRIDES)}
    if not force and now == _mtimes:
        return
    _mtimes.clear()
    _mtimes.update(now)
    _error = ""
    for k, v in _read_keys_py().items():
        if v:
            os.environ[k] = v
    for k, v in _read_overrides().items():  # an empty override means "key removed in the UI"
        if v:
            os.environ[k] = v
        else:
            os.environ.pop(k, None)


def describe_env() -> str:
    """Human-readable hint for 'why are my keys not found?'."""
    names = ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY")
    have = [n for n in names if os.getenv(n)]
    msg = (f"Keys file: {KEYS_PY} ({'found' if KEYS_PY.exists() else 'NOT FOUND'}). "
           f"Keys detected: {', '.join(have) if have else 'none'}.")
    return msg + (" " + _error if _error else "")


reload_env(force=True)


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
