import fcntl
import json
import os
import shutil
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def workspace():
    return Path(os.getenv("BANK_FLUX_WS", str(ROOT / "ws")))


def country_workspace(country):
    return workspace() / "countries" / country


def database_path():
    return Path(os.getenv("BANK_FLUX_DB", str(workspace() / "data" / "offers.sqlite")))


LEGACY_MARKERS = (
    ".markets-au-nz-es-ie",
    ".markets-au-nz-es-ie-v2",
    ".markets-au-nz-es-ie-v3",
    ".markets-ch-v1",
)


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as temp:
        try:
            json.dump(data, temp, ensure_ascii=False, indent=2)
            temp.write("\n")
            temp.close()
            os.replace(temp.name, path)
        finally:
            Path(temp.name).unlink(missing_ok=True)


def add_market_defaults(defaults, destination, markets):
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


def initialize_workspace():
    defaults = ROOT / "defaults"
    destination = workspace()
    (destination / "data").mkdir(parents=True, exist_ok=True)
    with (destination / ".initialize.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        for legacy in destination.glob("[A-Z][A-Z]"):
            if legacy.is_dir() and not legacy.is_symlink():
                target = country_workspace(legacy.name)
                if not target.exists():
                    target.parent.mkdir(exist_ok=True)
                    legacy.rename(target)

        existing_config = (destination / "config").is_dir()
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

        version = destination / ".workspace-version"
        if not version.exists():
            markets = set()
            if not (destination / ".markets-au-nz-es-ie-v3").exists():
                markets.update(("AU", "NZ", "ES", "IE"))
            if not (destination / ".markets-ch-v1").exists():
                markets.add("CH")
            if existing_config and markets:
                add_market_defaults(defaults, destination, markets)
            write_json(version, 1)

        for name in (*LEGACY_MARKERS, ".initialized", "data/.initialized"):
            marker = destination / name
            if marker.is_file() and marker.stat().st_size == 0:
                marker.unlink()


def load_config(filename):
    path = workspace() / "config" / filename
    if not path.is_file():
        initialize_workspace()
    return json.loads(path.read_text())
