import hashlib
import json
import os
import re
import time
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.request import Request, urlopen

from discovery import ProductLinks, canonical, issuer_hubs, read_snapshot
from workspace import country_workspace, load_config, write_json

SEARCH_ENDPOINT = "https://api.search.brave.com/res/v1/web/search"
MARKET_QUERIES = {
    "AU": "Australia transaction accounts credit cards savings accounts fees interest bank",
    "NZ": "New Zealand everyday accounts credit cards online savings interest fees",
    "ES": "España cuenta corriente tarjeta crédito cuenta ahorro comisiones",
    "CH": "Switzerland Privatkonto Kontogebühren Kreditkarte Jahresgebühr Sparkonto Zinsen Rückzugslimite",
    "IE": "Ireland current account credit cards instant access savings fees rates",
    "DE": "Deutschland Girokonto Kreditkarte Tagesgeld Konditionen",
    "UK": "UK current account credit card easy access savings fees",
    "US": "US checking account credit card savings account rates fees",
    "FR": "France compte courant carte bancaire livret épargne tarifs",
    "CA": "Canada chequing accounts credit card savings fees rates",
    "SG": "Singapore bank account credit card savings fees and charges",
    "HK": "Hong Kong bank account credit card savings key facts fees",
}
REVIEW_SITES = {
    "AU": ("finder.com.au",), "CA": ("ratehub.ca", "nerdwallet.com"), "CH": ("moneyland.ch",),
    "DE": ("finanzfluss.de",), "ES": ("helpmycash.com",), "FR": ("moneyvox.fr",),
    "HK": ("moneysmart.hk",), "IE": ("bonkers.ie",), "NZ": ("moneyhub.co.nz",),
    "SG": ("moneysmart.sg",), "UK": ("moneysavingexpert.com",), "US": ("nerdwallet.com",),
}
CONDITION_LABELS = {
    "fee": "monthly maintenance fee", "monthly_deposit": "monthly deposit", "min_balance": "minimum balance",
    "fee_waiver": "waiver conditions", "debit_cost": "debit card charges", "atm": "cash withdrawal fees",
    "eu_payment": "EUR card purchase fee", "local_payment": "domestic purchase fee",
    "foreign_payment": "foreign currency purchase fee", "fx": "foreign transaction fee",
    "annual_fee": "annual fee", "card_type": "card type", "cash": "cash advance fee",
    "apr": "purchase APR", "repayment": "repayment terms", "rewards": "rewards",
    "rate": "interest rate", "ongoing": "standard rate", "promo_months": "introductory period",
    "promo_cap": "maximum promotional balance", "withdrawals": "withdrawal rules",
    "protection": "deposit protection", "access": "easy access",
}
TARIFF_LINK = re.compile(r"fee|charges|pricing|tariff|key facts|disclosure|conditions|condiciones|konditionen|entgelt|preis|tarif|conditions|taux|rates", re.I)


def search_enabled():
    return bool(os.getenv("BRAVE_SEARCH_API_KEY"))


def web_search(query, country):
    token = os.getenv("BRAVE_SEARCH_API_KEY")
    if not token:
        return []
    key = hashlib.sha256(query.encode()).hexdigest()[:24]
    path = country_workspace(country) / f"search-{key}.json"
    cached = read_snapshot(path) or {}
    if time.time() - cached.get("saved_at", 0) < 86400:
        return cached["results"]
    request = Request(SEARCH_ENDPOINT + "?" + urlencode({"q": query[:550], "count": 8}),
                      headers={"X-Subscription-Token": token, "Accept": "application/json"})
    try:
        with urlopen(request, timeout=15) as response:
            body = json.load(response)
        results = [row["url"] for row in body.get("web", {}).get("results", []) if row.get("url")]
        write_json(path, {"saved_at": int(time.time()), "results": results})
        return results
    except (OSError, ValueError, TypeError) as error:
        print(f"{country} web search unavailable: {error}")
        return []


def comparison_pages(country, query, *, limit):
    domains = REVIEW_SITES.get(country, ())
    if not domains:
        return
    scope = " OR ".join(f"site:{domain}" for domain in domains)
    review_hosts = {host for domain in domains for host in (domain, f"www.{domain}")}
    configured = load_config("comparison-indexes.json").get(country, [])
    searched = web_search(f"{query} ({scope})", country)
    checked = 0
    for url in dict.fromkeys(configured + searched):
        address = urlsplit(url)
        if (address.scheme != "https" or address.username or address.password
                or address.netloc not in review_hosts):
            continue
        if url not in configured:
            if checked == limit:
                break
            checked += 1
        yield url


class ComparisonTable(ProductLinks):
    def __init__(self):
        super().__init__()
        self.row = None
        self.cell = None
        self.rows = []
        self.tables = []
        self.table_depth = 0
        self.table = None
        self.row_spans = False
        self.text = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        super().handle_starttag(tag, attrs)
        if tag in ("script", "style", "svg", "noscript"):
            self.hidden += 1
        if tag == "table":
            self.table_depth += 1
            if self.table_depth == 1:
                self.table = []
            elif self.row is not None:
                self.row_spans = True
        elif tag == "tr" and self.table_depth == 1:
            self.row = []
            self.row_spans = False
        elif tag in ("td", "th") and self.row is not None and self.table_depth == 1:
            self.cell = []
            self.row_spans |= bool({"colspan", "rowspan"} & dict(attrs).keys())

    def handle_data(self, data):
        super().handle_data(data)
        if not self.hidden and len(self.text) < 4000:
            self.text.append(data)
        if self.cell is not None and not self.hidden and self.table_depth == 1:
            self.cell.append(data)

    def handle_endtag(self, tag):
        super().handle_endtag(tag)
        if tag in ("script", "style", "svg", "noscript"):
            self.hidden = max(0, self.hidden - 1)
        if tag == "table" and self.table_depth:
            self.table_depth -= 1
            if not self.table_depth:
                if self.table and len(self.tables) < 30:
                    self.tables.append(self.table)
                self.table = self.row = self.cell = None
        elif tag in ("td", "th") and self.cell is not None and self.table_depth == 1:
            self.row.append(" ".join(" ".join(self.cell).split())[:500])
            self.cell = None
        elif tag == "tr" and self.row is not None and self.table_depth == 1:
            if len(self.row) > 1:
                self.rows.append(" | ".join(self.row)[:1200])
                if not self.row_spans and len(self.table) < 300:
                    self.table.append(self.row)
            self.row = self.cell = None


def comparison_rows(source):
    country = source["country"]
    urls = load_config("comparison-indexes.json").get(country, [])
    name = " ".join(source["name"].casefold().split())
    if not name or len(name) < 5:
        return []
    rows = []
    for url in urls:
        key = hashlib.sha256(url.encode()).hexdigest()[:24]
        path = country_workspace(country) / f"review-links-{key}.json"
        cached = read_snapshot(path) or {}
        if time.time() - cached.get("saved_at", 0) >= 86400:
            continue
        for row in cached.get("rows", []):
            if name in row.casefold() and row not in rows:
                rows.append(row)
                if len(rows) == 3:
                    return rows
    return rows


def comparison_documents(country, query, download_review, *, limit):
    for url in comparison_pages(country, query, limit=limit):
        key = hashlib.sha256(url.encode()).hexdigest()[:24]
        path = country_workspace(country) / f"review-links-{key}.json"
        cached = read_snapshot(path) or {}
        if "tables" not in cached or time.time() - cached.get("saved_at", 0) >= 86400:
            parser = ComparisonTable()
            try:
                parser.feed(download_review(url))
            except (OSError, ValueError):
                continue
            cached = {"saved_at": int(time.time()), "links": [
                (urljoin(url, href), label) for href, label in parser.links
            ], "tables": parser.tables, "rows": parser.rows[:300], "text": " ".join(" ".join(parser.text).split())[:10000]}
            write_json(path, cached)
        yield url, cached


def comparison_links(country, query, download_review, *, limit):
    for _, page in comparison_documents(country, query, download_review, limit=limit):
        yield from page.get("links", ())


def searched_products(configured, download_review):
    known = {(s["country"], s["category"], canonical(s["url"])) for s in configured}
    found = {}
    all_hubs = issuer_hubs()
    for country, query in MARKET_QUERIES.items():
        hubs = [hub for hub in all_hubs if hub[0] == country]
        domains = sorted({urlsplit(hub[3]).hostname for hub in hubs})
        if not domains:
            continue
        links = [url for url, _ in comparison_links(country, query, download_review, limit=1)]
        issuer_query = query + " (" + " OR ".join("site:" + domain for domain in domains) + ")"
        for raw_url in links + web_search(issuer_query, country):
            url = canonical(raw_url)
            address = urlsplit(url)
            for _, bank, category, index, pattern in hubs:
                if address.scheme != "https" or address.netloc != urlsplit(index).netloc:
                    continue
                if not re.fullmatch(pattern, address.path) or (country, category, url) in known:
                    continue
                slug = address.path.rsplit("/", 1)[-1].removesuffix(".page")
                identifier = hashlib.sha256(f"{country}:{category}:{url}".encode()).hexdigest()[:20]
                found.setdefault((country, category, url), dict(id=f"discovered-{identifier}",
                    country=country, category=category, bank=bank, name=slug.replace("-", " ").title(),
                    url=url, discovery_url=index))
    return list(found.values())


def condition_urls(source, missing, references, download, use_search):
    base = source["url"]
    host = urlsplit(base).netloc
    accepted = {}

    def add(raw, label, trusted=False):
        address = urlsplit(urljoin(base, raw))
        if (address.scheme != "https" or address.netloc != host or canonical(address.geturl()) == canonical(base)
                or not (trusted or TARIFF_LINK.search(f"{address.path} {label}"))):
            return
        accepted[canonical(address.geturl())] = address.geturl().split("#", 1)[0]

    for item in references:
        add(item["url"], item["label"], trusted=True)
    if len(accepted) < 2 and not urlsplit(base).path.lower().endswith(".pdf"):
        try:
            links = ProductLinks()
            links.feed(download(base).decode("utf-8", errors="replace"))
            for href, label in links.links:
                add(href, label)
        except (OSError, ValueError):
            pass
    if use_search and search_enabled():
        labels = " ".join(f'"{CONDITION_LABELS[field]}"' for field in missing if field in CONDITION_LABELS)
        query = f'site:{host} "{source["name"]}" {labels}'
        searched = {}
        for url in web_search(query, source["country"]):
            key = canonical(url)
            add(url, "")
            if key in accepted:
                searched[key] = accepted[key]
        accepted = {**searched, **accepted}
    return list(accepted.values())[:2]


def alternate_condition_urls(source, references, download_review):
    base = source["url"]
    issuer = urlsplit(base).netloc
    seen = {canonical(base)}

    def issuer_url(url):
        address = urlsplit(url)
        if address.scheme != "https" or address.netloc != issuer:
            return None
        key = canonical(url)
        if key in seen:
            return None
        seen.add(key)
        return address._replace(fragment="").geturl()

    for item in references:
        if url := issuer_url(item["url"]):
            yield url
    product = f'{source["bank"]} "{source["name"]}"'
    country = source["country"]
    for candidate in web_search(f'site:{issuer} {product} fees terms rates PDF', country)[:3]:
        if url := issuer_url(candidate):
            yield url

    for href, label in comparison_links(country, product, download_review, limit=2):
        if not (TARIFF_LINK.search(f"{href} {label}") or source["name"].casefold() in label.casefold()):
            continue
        if url := issuer_url(href):
            yield url
