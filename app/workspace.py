import fcntl
import json
import os
import shutil
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def workspace():
    return Path(os.getenv("BANK_FLUX_WS", str(ROOT / "static/ws")))


ADDED_MARKETS = {"AU", "NZ", "ES", "IE"}


def write_json(path, data):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as temp:
        try:
            json.dump(data, temp, ensure_ascii=False, indent=2)
            temp.write("\n")
            temp.close()
            os.replace(temp.name, path)
        finally:
            Path(temp.name).unlink(missing_ok=True)


def add_market_defaults(defaults, destination, markets, marker_name):
    marker = destination / marker_name
    if marker.exists():
        return
    bundled = defaults / "config"
    live = destination / "config"
    added_banks = set()
    for filename, key in (("sources.json", "id"), ("issuer-indexes.json", "url")):
        current = json.loads((live / filename).read_text())
        existing = {item[key] for item in current}
        for item in json.loads((bundled / filename).read_text()):
            if item["country"] not in markets:
                continue
            added_banks.add(item["bank"])
            if item[key] not in existing:
                current.append(item)
            elif item.get("id") == "ie-boi-personal-current":
                old = next(row for row in current if row.get("id") == item["id"])
                if old.get("confirmation") == ["€6 monthly fee", "card payments in euro", "cash withdrawals in euro"]:
                    old["confirmation"] = item["confirmation"]
        write_json(live / filename, current)
    providers = json.loads((live / "providers.json").read_text())
    for bank, default in json.loads((bundled / "providers.json").read_text()).items():
        if bank not in added_banks:
            continue
        provider = providers.setdefault(bank, default)
        if default.get("market_homes"):
            homes = provider.setdefault("market_homes", {})
            for country, url in default["market_homes"].items():
                if country in markets:
                    homes.setdefault(country, url)
    write_json(live / "providers.json", providers)
    marker.touch()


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

        add_market_defaults(defaults, destination, ADDED_MARKETS, ".markets-au-nz-es-ie-v3")
        add_market_defaults(defaults, destination, {"CH"}, ".markets-ch-v1")


def load_config(filename):
    path = workspace() / "config" / filename
    if not path.is_file():
        initialize_workspace()
    return json.loads(path.read_text())
