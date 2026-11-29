import hashlib
import json
import os
import re
import time
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.request import Request, urlopen

from discovery import ProductLinks, canonical, issuer_hubs, read_snapshot
from workspace import country_workspace, write_json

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


def searched_products(configured):
    if not search_enabled():
        return []
    known = {(s["country"], s["category"], canonical(s["url"])) for s in configured}
    found = {}
    for country, query in MARKET_QUERIES.items():
        hubs = [hub for hub in issuer_hubs() if hub[0] == country]
        domains = sorted({urlsplit(hub[3]).hostname for hub in hubs})
        if not domains:
            continue
        query += " (" + " OR ".join("site:" + domain for domain in domains) + ")"
        for raw_url in web_search(query, country):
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
