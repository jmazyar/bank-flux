import fcntl
import json
import os
import shutil
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def workspace():
    return Path(os.getenv("BANK_FLUX_WS", str(ROOT / "static/ws")))


def initialize_workspace():
    defaults = ROOT / "workspace-defaults"
    if not defaults.is_dir():
        return
    destination = workspace()
    destination.mkdir(parents=True, exist_ok=True)
    with (destination / ".initialize.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        for original in defaults.rglob("*"):
            if not original.is_file():
                continue
            path = destination / original.relative_to(defaults)
            if path.exists():
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
                try:
                    with original.open("rb") as source:
                        shutil.copyfileobj(source, temporary)
                    temporary.close()
                    os.replace(temporary.name, path)
                finally:
                    Path(temporary.name).unlink(missing_ok=True)


def load_config(filename):
    path = workspace() / "config" / filename
    if not path.is_file():
        initialize_workspace()
    return json.loads(path.read_text())
