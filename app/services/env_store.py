"""Read/replace provider API keys at runtime. UI changes persist to data/api_overrides.json."""
import json
import os
import re
from pathlib import Path

from app import config

FIELDS = {
    "openai": ("OPENAI_API_KEY", "OPENAI_MODEL"),
    "claude": ("ANTHROPIC_API_KEY", "ANTHROPIC_MODEL"),
    "gemini": ("GEMINI_API_KEY", "GEMINI_MODEL"),
}
KEY_RE = re.compile(r"^[A-Za-z0-9_\-\.~]{8,400}$")
MODEL_RE = re.compile(r"^[A-Za-z0-9_\-\.:/]{1,120}$")


def mask(value: str) -> str:
    return "" if not value else "\u2022" * 8 + value[-4:]


def status() -> list[dict]:
    out = []
    for provider, (key_var, model_var) in FIELDS.items():
        key = os.getenv(key_var, "")
        out.append({"id": provider, "configured": bool(key), "key_hint": mask(key),
                    "model": os.getenv(model_var, "")})
    return out


def update(provider: str, key: str | None = None, model: str | None = None,
           clear: bool = False, path: Path | None = None) -> None:
    path = path or config.OVERRIDES
    if provider not in FIELDS:
        raise ValueError("Unknown provider.")
    key_var, model_var = FIELDS[provider]
    updates: dict[str, str] = {}
    if clear:
        updates[key_var] = ""
    elif key and key.strip():
        k = key.strip()
        if not KEY_RE.match(k):
            raise ValueError("API key has invalid characters or length.")
        updates[key_var] = k
    if model and model.strip():
        m = model.strip()
        if not MODEL_RE.match(m):
            raise ValueError("Model name has invalid characters.")
        updates[model_var] = m
    if not updates:
        raise ValueError("Nothing to update.")
    try:
        current = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(current, dict):
            current = {}
    except (OSError, ValueError):
        current = {}
    current.update(updates)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(current, indent=2), encoding="utf-8")
    for k, v in updates.items():
        if v:
            os.environ[k] = v
        else:
            os.environ.pop(k, None)
