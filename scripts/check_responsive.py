"""Exercise the production build against disposable FastAPI data and a local Chrome."""
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import uvicorn

ROOT = Path(__file__).resolve().parents[1]


def main():
    if not (ROOT / "frontend/dist/index.html").is_file():
        raise SystemExit("Run npm run build --prefix frontend first")
    with tempfile.TemporaryDirectory(prefix="uth-ui-") as directory, socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = str(sock.getsockname()[1])
        env = os.environ.copy()
        password = secrets.token_hex(20)
        # Keep all deployment configuration, including backend/.env, out of this process.
        os.environ.clear()
        os.environ.update({k: v for k, v in env.items() if k.upper() in {
            "PATH", "TEMP", "TMP", "HOME", "USERPROFILE", "SYSTEMROOT", "WINDIR",
            # Playwright resolves Chrome relative to SystemDrive on Windows.
            "SYSTEMDRIVE", "LOCALAPPDATA", "APPDATA", "PROGRAMFILES", "PROGRAMFILES(X86)",
        }})
        os.environ.update(
            DATA_DIR=directory, PYTHON_DOTENV_DISABLED="1", LLM_PROVIDER="none",
            ENABLE_VECTORS="false", ALLOWED_ORIGINS=f"http://127.0.0.1:{port}",
        )
        sys.path.insert(0, str(ROOT / "backend"))
        from app.api.auth import password_hash
        from app.database.connection import Store
        from app.main import create_app

        store = Store(Path(directory) / "library.sqlite3")
        with store.connect() as db:
            db.execute(
                "INSERT INTO users(email, name, password_hash, role, active) VALUES (?, ?, ?, 'admin', 1)",
                ("admin@example.test", "Quản trị thử nghiệm", password_hash.hash(password)),
            )
        server = uvicorn.Server(uvicorn.Config(create_app(), log_level="warning"))
        worker = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        worker.start()
        try:
            deadline = time.monotonic() + 30
            while not server.started:
                if not worker.is_alive() or time.monotonic() >= deadline:
                    raise RuntimeError("FastAPI failed to start")
                time.sleep(0.05)
            output = Path(tempfile.mkdtemp(prefix="screens-", dir=ROOT / "tmp"))
            print(f"Screenshots: {output}", flush=True)
            for test in ("responsive", "study", "auth"):
                subprocess.run(
                    ["node", f"frontend/{test}-smoke.mjs"], cwd=ROOT, check=True, timeout=180,
                    env={**os.environ, "UI_SMOKE_CHROMIUM": env.get("UI_SMOKE_CHROMIUM", ""),
                         "UI_SMOKE_PORT": port, "UI_SMOKE_DIR": str(output),
                         "UI_SMOKE_PASSWORD": password if test == "responsive" else ""},
                )
        finally:
            server.should_exit = True
            worker.join(timeout=10)
            os.environ.update(env)


if __name__ == "__main__":
    (ROOT / "tmp").mkdir(exist_ok=True)
    main()
