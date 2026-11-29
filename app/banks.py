import csv
import io
import json
from contextlib import closing
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.request import urlopen

from catalog import COUNTRIES, ROOT, connect

BUNDESBANK = "https://www.bundesbank.de/de/aufgaben/unbarer-zahlungsverkehr/serviceangebot/bankleitzahlen/download-bankleitzahlen-602592"
HKMA = "https://api.hkma.gov.hk/public/bank-svf-info/register-ais-lros"
DIRECTORIES = {"DE": BUNDESBANK, "HK": HKMA}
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
    links = DownloadLinks()
    links.feed(download(BUNDESBANK).decode("utf-8"))
    urls = {urljoin(BUNDESBANK, href) for href in links.paths}
    if len(urls) != 1:
        raise ValueError("Could not identify the current Bundesbank CSV")
    url = urls.pop()
    if urlsplit(url).netloc != urlsplit(BUNDESBANK).netloc or urlsplit(url).scheme != "https":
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
    records = {}
    offset = 0
    for _ in range(20):
        url = HKMA + "?" + urlencode({"lang": "en", "offset": offset})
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


def save_directory(database, country, records):
    timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with database:
        database.execute("DELETE FROM banks WHERE country = ? AND origin = 'registry'", (country,))
        database.executemany(
            "INSERT INTO banks VALUES (?, ?, ?, ?, ?, ?, ?)",
            ((country, "registry", key, name, kind, DIRECTORIES[country], timestamp)
             for key, (name, kind) in records.items()),
        )


def seed_providers(database, sources):
    providers = {}
    for source in sources:
        key = (source["country"], source["bank"].casefold())
        providers.setdefault(key, (source["bank"], source.get("discovery_url", source["url"])))
    timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with database:
        database.execute("DELETE FROM banks WHERE origin = 'catalog'")
        database.executemany(
            "INSERT INTO banks VALUES (?, ?, ?, ?, ?, ?, ?)",
            ((country, "catalog", key, name, "Product provider", url, timestamp)
             for (country, key), (name, url) in providers.items()),
        )


def sync_directories(database):
    for country, fetch in (("DE", german_directory), ("HK", hong_kong_directory)):
        try:
            records = fetch()
            save_directory(database, country, records)
            print(f"{country} institution directory: {len(records)} entries")
        except (OSError, ValueError, KeyError, TypeError) as error:
            print(f"{country} institution directory: {error}")


if __name__ == "__main__":
    with closing(connect()) as database:
        seed_providers(database, json.loads((ROOT / "sources.json").read_text()))
        sync_directories(database)
