import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("launcher", Path(__file__).resolve().parents[1] / "app.py")
launcher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(launcher)


def test_find_free_port_returns_int():
    assert isinstance(launcher.find_free_port("127.0.0.1", 18000), int)


def test_pages_include_index():
    assert "index.html" in launcher.list_pages()


def test_args_defaults_and_public():
    a = launcher.parse_args([])
    assert a.port == 8000 and not a.public
    assert launcher.parse_args(["--public", "--no-browser"]).public


def test_ensure_env_creates_file_with_random_secret(tmp_path, monkeypatch):
    (tmp_path / ".env.example").write_text("APP_SECRET=replace-with-a-long-random-secret\n")
    monkeypatch.setattr(launcher, "ROOT", tmp_path)
    assert launcher.ensure_env() is True
    text = (tmp_path / ".env").read_text()
    assert "replace-with" not in text
    assert launcher.ensure_env() is False
