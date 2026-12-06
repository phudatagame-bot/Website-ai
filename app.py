#!/usr/bin/env python3
"""
ROXBOY AI VIP - Render-ready launcher.

Trên Render, Gunicorn sẽ gọi trực tiếp `app.main:app`.
File này vẫn có thể dùng để chạy local: `python app.py`
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Phát hiện môi trường Render
IS_RENDER = os.getenv("RENDER") == "true" or os.getenv("RENDER") is not None

if not IS_RENDER:
    # Giữ nguyên logic tiện lợi khi chạy local (cài deps, tạo .env, mở browser...)
    import argparse
    import importlib.util
    import secrets
    import shutil
    import socket
    import subprocess
    import threading
    import time
    import webbrowser

    CORE_MODULES = {"fastapi": "fastapi", "uvicorn": "uvicorn[standard]", "dotenv": "python-dotenv",
                    "httpx": "httpx", "multipart": "python-multipart"}
    PROVIDER_MODULES = {"openai": "openai", "anthropic": "anthropic", "google.genai": "google-genai"}

    def _has_module(name: str) -> bool:
        try:
            return importlib.util.find_spec(name) is not None
        except (ImportError, ValueError):
            return False

    def missing_modules() -> list[str]:
        return [pip for mod, pip in {**CORE_MODULES, **PROVIDER_MODULES}.items() if not _has_module(mod)]

    def ensure_dependencies(auto_install: bool = True) -> None:
        missing = missing_modules()
        if not missing:
            return
        print(f"[setup] Missing packages: {', '.join(missing)}")
        if not auto_install:
            sys.exit("Run: pip install -r requirements.txt   (or start without --no-install)")
        print("[setup] Installing from requirements.txt ...")
        code = subprocess.call([sys.executable, "-m", "pip", "install", "-r", str(ROOT / "requirements.txt")])
        if code != 0:
            sys.exit("pip install failed. Check your internet connection and try again.")

    def ensure_env() -> bool:
        env, example = ROOT / ".env", ROOT / ".env.example"
        if env.exists() or not example.exists():
            return False
        text = example.read_text(encoding="utf-8")
        text = text.replace("replace-with-a-long-random-secret", secrets.token_urlsafe(32))
        env.write_text(text, encoding="utf-8")
        print("[setup] Created .env  ->  open it and add at least one API key.")
        return True

    def ensure_layout() -> None:
        (ROOT / "data").mkdir(exist_ok=True)
        for needed in ("static/index.html", "static/app.js", "static/style.css",
                       "prompts/system_prompt.md", "app/main.py"):
            if not (ROOT / needed).is_file():
                sys.exit(f"Missing project file: {needed}")

    def find_free_port(host: str, port: int, tries: int = 20) -> int:
        for p in range(port, port + tries):
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                if s.connect_ex(("127.0.0.1", p)) != 0:
                    return p
        sys.exit(f"No free port found in {port}-{port + tries - 1}.")

    def list_pages() -> list[str]:
        return sorted(p.name for p in (ROOT / "static").glob("*.html"))

    def open_browser_later(url: str, delay: float = 1.6) -> None:
        threading.Thread(target=lambda: (time.sleep(delay), webbrowser.open(url)), daemon=True).start()

    def banner(host: str, port: int) -> None:
        from dotenv import load_dotenv
        load_dotenv(ROOT / ".env")
        keys = {"OpenAI": "OPENAI_API_KEY", "Claude": "ANTHROPIC_API_KEY", "Gemini": "GEMINI_API_KEY"}
        shown = "localhost" if host in ("127.0.0.1", "0.0.0.0") else host
        print("\n" + "=" * 58)
        print("  ROXBOY AI VIP")
        print("=" * 58)
        print(f"  Dashboard : http://{shown}:{port}")
        print(f"  API docs  : http://{shown}:{port}/docs")
        for page in list_pages():
            if page != "index.html":
                print(f"  Page      : http://{shown}:{port}/{page}")
        for name, var in keys.items():
            print(f"  {name:<8}  : {'READY' if os.getenv(var) else 'no key (edit .env)'}")
        if os.getenv("APP_ACCESS_KEY"):
            print("  Access key: ON (browser will ask for it)")
        print("  Stop      : Ctrl+C")
        print("=" * 58 + "\n")

    def parse_args(argv=None) -> argparse.Namespace:
        ap = argparse.ArgumentParser(description="Start ROXBOY AI VIP")
        ap.add_argument("--host", default=os.getenv("HOST", "127.0.0.1"))
        ap.add_argument("--port", type=int, default=int(os.getenv("PORT", "8000")))
        ap.add_argument("--reload", action="store_true", help="auto-reload on code changes")
        ap.add_argument("--public", action="store_true", help="listen on 0.0.0.0 (LAN/Internet)")
        ap.add_argument("--no-browser", action="store_true")
        ap.add_argument("--no-install", action="store_true", help="do not auto-install missing packages")
        return ap.parse_args(argv)

    def main(argv=None) -> None:
        args = parse_args(argv)
        ensure_layout()
        ensure_dependencies(auto_install=not args.no_install)
        ensure_env()

        host = "0.0.0.0" if args.public else args.host
        port = find_free_port(host, args.port)
        if port != args.port:
            print(f"[setup] Port {args.port} is busy, using {port}.")

        from dotenv import load_dotenv
        load_dotenv(ROOT / ".env")
        if host not in ("127.0.0.1", "localhost") and not os.getenv("APP_ACCESS_KEY"):
            print("[WARNING] Server is reachable from the network but APP_ACCESS_KEY is empty.\n"
                  "          Anyone who can reach it can spend your API credits. Set APP_ACCESS_KEY in .env.\n")

        banner(host, port)
        if not args.no_browser:
            open_browser_later(f"http://localhost:{port}")

        import uvicorn
        uvicorn.run("app.main:app", host=host, port=port, reload=args.reload, log_level="info")

    if __name__ == "__main__":
        try:
            main()
        except KeyboardInterrupt:
            print("\nBye!")
else:
    # Trên Render: Gunicorn sẽ import `app.main:app` trực tiếp.
    # Không cần làm gì thêm trong file này.
    pass