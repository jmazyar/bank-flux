import csv
import io
import json
import time
from contextlib import closing
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.request import urlopen

from catalog import COUNTRIES, connect
from discovery import list_max_age
from workspace import load_config

MAX_DOWNLOAD = 8 * 1024 * 1024


class DownloadLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.paths = []

    def handle_starttag(self, tag, attributes):
        if tag != "a":
            return
        href = dict(attributes).get("href")
        if href and urlsplit(href).path.endswith("/blz-aktuell-csv-data.csv"):
            self.paths.append(href)


def download(url):
    with urlopen(url, timeout=25) as response:
        data = response.read(MAX_DOWNLOAD + 1)
    if len(data) > MAX_DOWNLOAD:
        raise ValueError("Directory exceeds the download limit")
    return data


def german_directory():
    index = load_config("registries.json")["DE"]
    links = DownloadLinks()
    links.feed(download(index).decode("utf-8"))
    urls = {urljoin(index, href) for href in links.paths}
    if len(urls) != 1:
        raise ValueError("Could not identify the current Bundesbank CSV")
    url = urls.pop()
    if urlsplit(url).netloc != urlsplit(index).netloc or urlsplit(url).scheme != "https":
        raise ValueError("Unexpected Bundesbank CSV host")
    content = download(url).decode("cp1252")
    records = {}
    for row in csv.DictReader(io.StringIO(content), delimiter=";"):
        if row["Merkmal"] != "1" or row["Änderungskennzeichen"] == "D":
            continue
        name = row["Bezeichnung"].strip()
        if name:
            records[name.casefold()] = (name, "Payment service provider")
    if len(records) < 500:
        raise ValueError("Incomplete Bundesbank directory")
    return records


def hong_kong_directory():
    index = load_config("registries.json")["HK"]
    records = {}
    offset = 0
    for _ in range(20):
        url = index + "?" + urlencode({"lang": "en", "offset": offset})
        page = json.loads(download(url))["result"]["records"]
        if not page:
            break
        for row in page:
            name, kind = row["name"].strip(), row["type"].strip()
            if name and kind != "Local Representative Office":
                records[name.casefold()] = (name, kind)
        offset += len(page)
        if len(page) < 100:
            break
    else:
        raise ValueError("HKMA pagination did not finish")
    if len(records) < 100:
        raise ValueError("Incomplete HKMA directory")
    return records


def us_directory():
    index = load_config("registries.json")["US"]
    records = {}
    offset = 0
    for _ in range(20):
        params = urlencode({"filters": "ACTIVE:1", "fields": "CERT,NAME", "limit": 1000,
                            "offset": offset, "sort_by": "CERT", "sort_order": "ASC"})
        result = json.loads(download(index + "?" + params))
        page = result["data"]
        for item in page:
            row = item["data"]
            records[str(row["CERT"])] = (row["NAME"], "FDIC-insured institution")
        offset += len(page)
        if len(page) < 1000:
            break
    else:
        raise ValueError("FDIC pagination did not finish")
    if len(records) < 1000 or len(records) != result["meta"]["total"]:
        raise ValueError("Incomplete FDIC directory")
    return records


def save_directory(database, country, records):
    timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    index = load_config("registries.json")[country]
    with database:
        database.execute("DELETE FROM banks WHERE country = ? AND origin = 'registry'", (country,))
        database.executemany(
            "INSERT INTO banks VALUES (?, ?, ?, ?, ?, ?, ?)",
            ((country, "registry", key, name, kind, index, timestamp)
             for key, (name, kind) in records.items()),
        )


def seed_providers(database, sources, *, replace=True):
    providers = {}
    for source in sources:
        key = (source["country"], source["bank"].casefold())
        providers.setdefault(key, (source["bank"], source.get("discovery_url", source["url"])))
    timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with database:
        if replace:
            database.execute("DELETE FROM banks WHERE origin = 'catalog'")
        database.executemany(
            """INSERT INTO banks VALUES (?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(country, origin, id) DO NOTHING""",
            ((country, "catalog", key, name, "Product provider", url, timestamp)
             for (country, key), (name, url) in providers.items()),
        )


def sync_directories(database, force=False):
    for country, fetch in (("DE", german_directory), ("HK", hong_kong_directory), ("US", us_directory)):
        last_refresh = database.execute("""
            SELECT MAX(recorded_at) FROM banks WHERE country = ? AND origin = 'registry'
        """, (country,)).fetchone()[0]
        if not force and last_refresh and time.time() - datetime.fromisoformat(last_refresh).timestamp() < list_max_age():
            continue
        try:
            records = fetch()
            save_directory(database, country, records)
            print(f"{country} institution directory: {len(records)} entries")
        except (OSError, ValueError, KeyError, TypeError) as error:
            print(f"{country} institution directory: {error}")


if __name__ == "__main__":
    with closing(connect()) as database:
        seed_providers(database, load_config("sources.json"))
        sync_directories(database, force=True)
