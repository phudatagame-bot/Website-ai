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


def test_ensure_keys_file_copies_example(tmp_path, monkeypatch):
    (tmp_path / "api_keys.example.py").write_text("API_KEYS = {}\n")
    monkeypatch.setattr(launcher, "ROOT", tmp_path)
    assert launcher.ensure_keys_file() is True
    assert (tmp_path / "api_keys.py").exists()
    assert launcher.ensure_keys_file() is False
