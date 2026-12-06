"""Skill packs (skills/*/SKILL.md) + automatic routing from the user's message."""
import re
from app.config import SKILLS_PATH

# keyword -> skill id (English + Vietnamese). Matching is case-insensitive, whole-token.
KEYWORDS: dict[str, list[str]] = {
    "python": ["python", "pip", "venv", "fastapi", "flask", "django", "asyncio", "pytest", ".py"],
    "debugging": ["bug", "error", "exception", "traceback", "crash", "debug", "lỗi", "không chạy", "sửa lỗi", "báo lỗi"],
    "web_development": ["html", "css", "javascript", "react", "frontend", "backend", "website", "web", "api", "giao diện"],
    "database": ["sql", "sqlite", "postgres", "mysql", "mongodb", "database", "schema", "query", "cơ sở dữ liệu", "csdl"],
    "cpp": ["c++", "cpp", "pointer", "malloc", "segfault", "cmake", "jni"],
    "android": ["android", "kotlin", "gradle", "apk", "manifest", "adb"],
    "cybersecurity": ["security", "vulnerability", "owasp", "xss", "csrf", "injection", "bảo mật", "lỗ hổng", "mã hóa"],
    "reverse_engineering": ["decompile", "disassemble", "smali", "reverse engineering", "dịch ngược", "binary analysis"],
    "prompt_engineering": ["prompt", "system prompt", "llm", "agent", "ai agent", "chatbot"],
    "research": ["research", "compare", "so sánh", "nghiên cứu", "tổng hợp", "nguồn", "report"],
}

_cache: list[dict] | None = None


def load_skills(refresh: bool = False) -> list[dict]:
    global _cache
    if _cache is not None and not refresh:
        return _cache
    result = []
    if SKILLS_PATH.exists():
        for folder in sorted(p for p in SKILLS_PATH.iterdir() if p.is_dir()):
            path = folder / "SKILL.md"
            if path.is_file():
                content = path.read_text(encoding="utf-8", errors="replace")[:12000]
                result.append({
                    "id": folder.name,
                    "name": folder.name.replace("_", " ").title(),
                    "description": content.splitlines()[0].lstrip("# ").strip() if content else folder.name,
                    "content": content,
                })
    _cache = result
    return result


def _has(text: str, kw: str) -> bool:
    return re.search(r"(?<![\w])" + re.escape(kw) + r"(?![\w])", text) is not None


def auto_select(message: str, limit: int = 3) -> list[str]:
    """Pick the best-matching skill ids for a message (highest keyword score first)."""
    text = message.lower()
    available = {s["id"] for s in load_skills()}
    scored = []
    for skill_id, words in KEYWORDS.items():
        if skill_id not in available:
            continue
        score = sum(1 for w in words if _has(text, w))
        if score:
            scored.append((score, skill_id))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [sid for _, sid in scored[:limit]]


def resolve_skill_ids(ids: list[str], message: str, auto: bool = True) -> list[str]:
    available = {s["id"] for s in load_skills()}
    chosen = [i for i in dict.fromkeys(ids) if i in available]
    if auto:
        for sid in auto_select(message):
            if sid not in chosen and len(chosen) < 5:
                chosen.append(sid)
    return chosen


def select_skills(ids: list[str]) -> str:
    available = {s["id"]: s for s in load_skills()}
    chosen = [available[i]["content"] for i in ids if i in available]
    return "\n\n---\n\n".join(chosen)[:24000]
