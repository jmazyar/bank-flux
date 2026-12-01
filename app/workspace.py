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


def add_market_defaults(defaults, destination, markets, *, source_ids=None):
    bundled = defaults / "config"
    live = destination / "config"
    added_banks = set()
    files = [("sources.json", "id")]
    if source_ids is None:
        files.append(("issuer-indexes.json", "url"))
    for filename, key in files:
        current = json.loads((live / filename).read_text())
        existing = {item[key]: item for item in current}
        for item in json.loads((bundled / filename).read_text()):
            if item["country"] not in markets or (source_ids is not None and item[key] not in source_ids):
                continue
            added_banks.add(item["bank"])
            if item[key] not in existing:
                current.append(item)
            elif item.get("id") == "ca-tangerine-chequing":
                old = existing[item[key]]
                if old.get("url") == item["url"]:
                    old.setdefault("confirmation", item["confirmation"])
            elif item.get("id") in {"fr-bourso-account", "fr-bourso-welcome"}:
                old = existing[item[key]]
                old_urls = {
                    "fr-bourso-account": "https://www.boursobank.com/banque/compte-bancaire",
                    "fr-bourso-welcome": "https://www.boursobank.com/banque/carte-bancaire-gratuite-welcome",
                }
                if old.get("url") == old_urls[item["id"]] and not old.get("confirmation"):
                    old.update(url=item["url"], confirmation=item["confirmation"])
            elif item.get("id") == "ie-boi-personal-current":
                old = existing[item[key]]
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


def add_comparison_defaults(destination, country, urls, *, prepend=False):
    path = destination / "config" / "comparison-indexes.json"
    comparison = json.loads(path.read_text())
    current = comparison.setdefault(country, [])
    added = [url for url in urls if url not in current]
    if added:
        comparison[country] = added + current if prepend else current + added
        write_json(path, comparison)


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
        current_version = json.loads(version.read_text()) if version.exists() else 0
        if current_version < 1:
            markets = set()
            if not (destination / ".markets-au-nz-es-ie-v3").exists():
                markets.update(("AU", "NZ", "ES", "IE"))
            if not (destination / ".markets-ch-v1").exists():
                markets.add("CH")
            if existing_config and markets:
                add_market_defaults(defaults, destination, markets)
        if current_version < 2:
            if existing_config:
                add_market_defaults(defaults, destination, {"AU"}, source_ids={
                    "au-nab-classic", "au-anz-access-advantage", "au-anz-plus-everyday", "au-westpac-choice",
                })
        if current_version < 3:
            if existing_config:
                add_market_defaults(defaults, destination, {"CA"}, source_ids={
                    "ca-tangerine-chequing", "ca-simplii-no-fee", "ca-national-bank-minimalist", "ca-scotiabank-basic",
                })
                add_comparison_defaults(destination, "CA", [
                    "https://www.nerdwallet.com/ca/p/best/banking/best-chequing-accounts",
                ])
        if current_version < 4:
            if existing_config:
                add_market_defaults(defaults, destination, {"IE"}, source_ids={
                    "ie-aib-personal-current", "ie-ptsb-explore", "ie-an-post-current", "ie-revolut-standard",
                })
                bundled = json.loads((defaults / "config" / "comparison-indexes.json").read_text())
                add_comparison_defaults(destination, "IE", bundled["IE"][:2], prepend=True)
        if current_version < 5:
            if existing_config:
                add_market_defaults(defaults, destination, {"ES", "FR"}, source_ids={
                    "es-bankinter-digital", "es-bankinter-credit-nomina", "es-pibank-remunerada", "es-renault-contigo",
                    "fr-bourso-account", "fr-bourso-welcome", "fr-amex-blue", "fr-hello-livret-plus",
                    "fr-fortuneo-livret-plus",
                })
        if current_version < 6:
            if existing_config:
                add_market_defaults(defaults, destination, {"AU", "CA"}, source_ids={
                    "au-amp-go-save", "ca-oaken-savings", "ca-saven-hisa",
                })
                add_comparison_defaults(destination, "AU", [
                    "https://www.mozo.com.au/credit-cards", "https://www.mozo.com.au/savings-accounts",
                ])
                add_comparison_defaults(destination, "CA", [
                    "https://canrates.ca/credit-cards",
                    "https://www.moneysense.ca/save/best-high-interest-savings-accounts-canada/",
                ])
        if current_version < 7:
            if existing_config:
                add_market_defaults(defaults, destination, {"FR", "UK", "US"}, source_ids={
                    "fr-fortuneo-fosfo", "fr-bforbank-bforbasic", "uk-amex-everyday", "uk-amex-ba-credit",
                    "uk-cahoot-simple", "uk-charter-easy", "us-amex-bevy", "us-amex-schwab",
                    "us-amex-hysa", "us-marcus-hysa",
                })
                add_comparison_defaults(destination, "FR", [
                    "https://www.comparabanques.fr/index.php/carte-bancaire",
                ])
                add_comparison_defaults(destination, "UK", [
                    "https://moneyweek.com/personal-finance/credit-cards/which-american-express-card-is-best",
                    "https://moneyweek.com/personal-finance/savings/605506/best-easy-access-accounts",
                ])
                add_comparison_defaults(destination, "US", [
                    "https://usafinanceguides.org/compare-credit-cards/",
                    "https://www.cnbc.com/select/best-high-yield-savings-accounts-by-big-banks/",
                ])
        if current_version < 8:
            if existing_config:
                add_comparison_defaults(destination, "UK", [
                    "https://www.finder.com/uk/credit-cards/no-annual-fee-credit-cards",
                ])
        if current_version < 9:
            if existing_config:
                add_comparison_defaults(destination, "UK", [
                    "https://thebanks.eu/compare-banking-products/current-accounts/United-Kingdom",
                ])
        if current_version < 10:
            if existing_config:
                for country, name in (("FR", "France"), ("DE", "Germany"), ("IE", "Ireland"),
                                      ("ES", "Spain"), ("CH", "Switzerland")):
                    add_comparison_defaults(destination, country, [
                        f"https://thebanks.eu/compare-banking-products/current-accounts/{name}",
                    ])
                add_comparison_defaults(destination, "US", [
                    "https://www.nerdwallet.com/banking/best/online-checking-accounts",
                ])
        if current_version < 11:
            if existing_config:
                add_comparison_defaults(destination, "UK", [
                    "https://www.banks.guide/compare/current-accounts/",
                ])
                add_comparison_defaults(destination, "FR", [
                    "https://www.moneyvox.fr/tarif-bancaire/comparatif/frais-tenue-compte-courant.php",
                ])
                path = destination / "config" / "providers.json"
                providers = json.loads(path.read_text())
                bundled = json.loads((defaults / "config" / "providers.json").read_text())
                for bank, entry in bundled.items():
                    if entry.get("logo"):
                        providers.setdefault(bank, {}).setdefault("logo", entry["logo"])
                write_json(path, providers)
        if current_version < 12:
            if existing_config:
                add_comparison_defaults(destination, "IE", [
                    "https://cards.ie/credit-cards/", "https://saver.ie/",
                ])
                add_comparison_defaults(destination, "NZ", [
                    "https://www.interest.co.nz/saving/call-account",
                    "https://www.moneycompare.co.nz/compare/accounts-and-cards.transaction-accounts",
                    "https://www.moneyhub.co.nz/compare-best-bank-accounts.html",
                    "https://www.moneyhub.co.nz/best-savings-accounts.html",
                ])
                add_comparison_defaults(destination, "SG", [
                    "https://dollarinterest.com/credit-cards/best-credit-cards-singapore",
                ])
                path = destination / "config" / "providers.json"
                providers = json.loads(path.read_text())
                bundled = json.loads((defaults / "config" / "providers.json").read_text())
                for bank, entry in bundled.items():
                    provider = providers.setdefault(bank, {})
                    if entry.get("home"):
                        provider.setdefault("home", entry["home"])
                    if entry.get("market_homes"):
                        homes = provider.setdefault("market_homes", {})
                        for country, home in entry["market_homes"].items():
                            homes.setdefault(country, home)
                write_json(path, providers)
            write_json(version, 12)

        for name in (*LEGACY_MARKERS, ".initialized", "data/.initialized"):
            marker = destination / name
            if marker.is_file() and marker.stat().st_size == 0:
                marker.unlink()


def load_config(filename):
    path = workspace() / "config" / filename
    if not path.is_file():
        initialize_workspace()
    return json.loads(path.read_text())
