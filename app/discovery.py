import hashlib
import json
import os
import re
import tempfile
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit

from catalog import COUNTRIES
from workspace import load_config, workspace

def issuer_hubs():
    return [
        (row["country"], row["bank"], row["category"], row["url"], row["product_path"])
        for row in load_config("issuer-indexes.json")
    ]


MAX_NEW_PER_HUB = 8


class ProductLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.href = None
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            attributes = dict(attrs)
            self.href = attributes.get("href")
            label = attributes.get("aria-label") or attributes.get("title")
            self.parts = [label] if label else []

    def handle_data(self, data):
        if self.href:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.href:
            self.links.append((self.href, " ".join(" ".join(self.parts).split())))
            self.href = None


def read_snapshot(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def write_snapshot(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf-8", delete=False) as temp:
        try:
            json.dump(data, temp, ensure_ascii=False, indent=2)
            temp.close()
            os.replace(temp.name, path)
        finally:
            Path(temp.name).unlink(missing_ok=True)


def list_max_age():
    return max(1, int(os.getenv("BANK_FLUX_LIST_MAX_AGE_HOURS", "168"))) * 3600


def discover_hub(hub, known, download):
    country, bank, category, index, pattern = hub
    parser = ProductLinks()
    parser.feed(download(index).decode("utf-8", errors="replace"))
    host = urlsplit(index).netloc
    products = {}
    for href, name in parser.links:
        link = urlsplit(urljoin(index, href))
        path = link.path.rstrip("/")
        if (link.scheme != "https" or link.netloc != host or not re.fullmatch(pattern, path)
                or "%" in path):
            continue
        if not 4 <= len(name) <= 100 or name.casefold() in {"learn more", "apply now", "en savoir plus", "find out more"}:
            name = path.rsplit("/", 1)[-1].removesuffix(".page").replace("-", " ").title()
        url = urlunsplit(("https", host, path, "", ""))
        if (country, category, url) in known:
            continue
        identifier = hashlib.sha256(f"{country}:{category}:{url}".encode()).hexdigest()[:20]
        products.setdefault(url, dict(id=f"discovered-{identifier}", country=country, category=category,
                                      bank=bank, name=name, url=url, discovery_url=index))
    return list(products.values())[:MAX_NEW_PER_HUB]


def canonical(url):
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, parts.path.rstrip("/"), "", ""))


def discover_products(configured, download):
    known = {(row["country"], row["category"], canonical(row["url"])) for row in configured}
    found = []
    for hub in issuer_hubs():
        country, bank, _, index, _ = hub
        index_id = hashlib.sha256(index.encode()).hexdigest()[:10]
        path = workspace() / country / f"products-{index_id}.json"
        cached = read_snapshot(path) or {}
        if time.time() - cached.get("saved_at", 0) >= list_max_age() or cached.get("index") != index:
            try:
                products = discover_hub(hub, known, download)
                cached = {"saved_at": int(time.time()), "index": index, "products": products}
                write_snapshot(path, cached)
                print(f"{country} {bank}: {len(products)} new product links")
            except (OSError, ValueError) as error:
                print(f"{country} product discovery: {error}")
        if time.time() - cached.get("saved_at", 0) < list_max_age():
            found.extend(row for row in cached.get("products", [])
                         if (row["country"], row["category"], canonical(row["url"])) not in known)
    return found


def save_bank_snapshots(database):
    for country in COUNTRIES:
        path = workspace() / country / "banks.json"
        rows = database.execute(
            "SELECT name, kind, origin, source_url, recorded_at FROM banks WHERE country = ? ORDER BY origin, name",
            (country,),
        )
        write_snapshot(path, {"country": country, "banks": [dict(row) for row in rows]})
