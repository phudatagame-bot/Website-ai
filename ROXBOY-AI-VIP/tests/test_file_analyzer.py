import io, zipfile
from app.services.file_analyzer import analyze_upload, redact_secrets


def test_text_file():
    result = analyze_upload("hello.py", b"print('hi')")
    assert result["kind"] == "text"
    assert "print" in result["content"]
    assert "print" in result["as_text"]


def test_zip_lists_files_without_extracting():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("src/main.py", "print('hello')")
    result = analyze_upload("project.zip", buf.getvalue())
    assert result["kind"] == "zip_project"
    assert result["text_excerpts"][0]["name"] == "src/main.py"
    assert "src/main.py" in result["as_text"]


def test_zip_blocks_traversal():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("../outside.txt", "bad")
    result = analyze_upload("project.zip", buf.getvalue())
    assert any("blocked" in x.get("status", "") for x in result["entries"])


def test_secrets_are_redacted():
    text = 'OPENAI_API_KEY = "sk-abcdefghijklmnopqrstuvwxyz123456"\npassword: hunter2hunter2'
    out = redact_secrets(text)
    assert "sk-abcdef" not in out and "hunter2hunter2" not in out
    assert "[REDACTED]" in out


def test_binary_is_metadata_only():
    result = analyze_upload("app.apk", b"\x00\x01\x02")
    assert result["kind"] == "binary_metadata"
