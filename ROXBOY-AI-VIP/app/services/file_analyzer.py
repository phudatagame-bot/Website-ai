"""Safe, static file inspection. Nothing uploaded is ever executed or extracted to disk."""
import io
import re
import zipfile
from pathlib import PurePosixPath

from app.config import MAX_ARCHIVE_ENTRIES, MAX_TEXT_CHARS, MAX_UPLOAD_MB

TEXT_EXTS = {".py", ".js", ".ts", ".tsx", ".jsx", ".java", ".kt", ".kts", ".cpp", ".c", ".h", ".hpp",
             ".cs", ".go", ".rs", ".rb", ".swift", ".vue", ".smali", ".csv", ".properties",
             ".md", ".txt", ".json", ".xml", ".yaml", ".yml", ".toml", ".ini", ".gradle",
             ".php", ".html", ".css", ".sql", ".sh", ".bat", ".ps1", ".log"}

# Redact obvious secrets before any text can be sent to an AI provider.
_SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_\-]{20,}"),
    re.compile(r"AIza[0-9A-Za-z_\-]{30,}"),
    re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S),
    re.compile(r"(?i)\b(api[_-]?key|secret|token|password|passwd)\b(\s*[:=]\s*)(['\"]?)[^\s'\"]{8,}\3"),
]


def redact_secrets(text: str) -> str:
    for pat in _SECRET_PATTERNS[:-1]:
        text = pat.sub("[REDACTED]", text)
    return _SECRET_PATTERNS[-1].sub(lambda m: f"{m.group(1)}{m.group(2)}[REDACTED]", text)


def analyze_upload(filename: str, data: bytes) -> dict:
    name = (filename or "upload").replace("\\", "/").split("/")[-1][:160]
    if len(data) > MAX_UPLOAD_MB * 1024 * 1024:
        raise ValueError(f"File exceeds the {MAX_UPLOAD_MB} MB upload limit.")
    if name.lower().endswith(".zip"):
        result = _analyze_zip(data)
        result["filename"] = name
    else:
        suffix = PurePosixPath(name).suffix.lower()
        if suffix in TEXT_EXTS:
            text = redact_secrets(data.decode("utf-8", errors="replace"))
            result = {"kind": "text", "filename": name, "size": len(data),
                      "content": text[:MAX_TEXT_CHARS], "truncated": len(text) > MAX_TEXT_CHARS}
        else:
            result = {"kind": "binary_metadata", "filename": name, "size": len(data),
                      "note": "Binary content is not executed or disassembled. Upload source text or a report for analysis."}
    result["as_text"] = analysis_to_text(result)
    return result


def analysis_to_text(result: dict, limit: int = 24000) -> str:
    """Flatten an analysis into plain text that can be attached to a chat message."""
    kind = result.get("kind")
    if kind == "text":
        return result.get("content", "")[:limit]
    if kind == "zip_project":
        lines = ["Project structure:"]
        lines += [f"- {e['name']}" + (f" ({e['size']} bytes)" if "size" in e else f" [{e.get('status')}]")
                  for e in result.get("entries", [])[:300]]
        for ex in result.get("text_excerpts", []):
            lines.append(f"\n### {ex['name']}\n{ex['content']}")
        return "\n".join(lines)[:limit]
    return f"{result.get('filename', 'file')}: {result.get('note', 'binary file')}"


def _analyze_zip(data: bytes) -> dict:
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ValueError("Invalid ZIP archive.")
    infos = zf.infolist()
    if len(infos) > MAX_ARCHIVE_ENTRIES:
        raise ValueError(f"Archive has too many entries (limit {MAX_ARCHIVE_ENTRIES}).")
    entries, excerpts = [], []
    total_uncompressed = 0
    for info in infos:
        raw = info.filename.replace("\\", "/")
        path = PurePosixPath(raw)
        if path.is_absolute() or ".." in path.parts:
            entries.append({"name": raw[:200], "status": "blocked unsafe path"})
            continue
        if info.is_dir():
            continue
        total_uncompressed += info.file_size
        if total_uncompressed > 32 * 1024 * 1024:
            entries.append({"name": raw[:200], "status": "stopped at 32 MB expanded-size limit"})
            break
        entries.append({"name": raw[:200], "size": info.file_size})
        if path.suffix.lower() in TEXT_EXTS and len(excerpts) < 20 and info.file_size <= 256000:
            try:
                content = redact_secrets(zf.read(info).decode("utf-8", errors="replace"))
                excerpts.append({"name": raw[:200], "content": content[:3000]})
            except Exception:  # noqa: BLE001
                pass
    return {"kind": "zip_project", "entries": entries[:MAX_ARCHIVE_ENTRIES],
            "text_excerpts": excerpts, "note": "Archive inspected without extracting or executing files."}
