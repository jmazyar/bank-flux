import hashlib
import json
import os
import re
import time
from html import unescape
from html.parser import HTMLParser
from urllib.parse import parse_qs, unquote, urlencode, urljoin, urlsplit
from urllib.request import Request, urlopen
from xml.etree import ElementTree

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
    "AU": ("finder.com.au", "mozo.com.au"), "CA": ("ratehub.ca", "nerdwallet.com", "canrates.ca", "moneysense.ca"), "CH": ("moneyland.ch", "thebanks.eu"),
    "DE": ("finanzfluss.de", "finanztip.de", "thebanks.eu"), "ES": ("helpmycash.com", "thebanks.eu"), "FR": ("moneyvox.fr", "comparabanques.fr", "thebanks.eu"),
    "HK": ("moneysmart.hk",), "IE": ("switcher.ie", "ccpc.ie", "bonkers.ie", "thebanks.eu"), "NZ": ("moneyhub.co.nz", "moneycompare.co.nz", "interest.co.nz"),
    "SG": ("moneysmart.sg", "dollarinterest.com"), "UK": ("moneysavingexpert.com", "moneyweek.com", "finder.com", "thebanks.eu", "banks.guide"), "US": ("nerdwallet.com", "usafinanceguides.org", "cnbc.com"),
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


KEYWORD_TERMS = {
    "AU": ("transaction account fees", "credit cards", "easy access savings accounts", "Australia"),
    "CA": ("chequing account fees", "credit cards", "high interest savings accounts", "Canada"),
    "CH": ("Privatkonto Gebühren", "Kreditkarten", "Sparkonten Zinsen", "Schweiz"),
    "DE": ("Girokonto Gebühren", "Kreditkarten", "Tagesgeld Zinsen", "Deutschland"),
    "ES": ("comisiones cuentas corrientes", "tarjetas de crédito", "cuentas de ahorro", "España"),
    "FR": ("frais comptes courants", "cartes bancaires", "livrets d'épargne", "France"),
    "HK": ("bank account fees", "credit cards", "easy access savings accounts", "Hong Kong"),
    "IE": ("current account fees", "credit cards", "instant access savings accounts", "Ireland"),
    "NZ": ("everyday bank account fees", "credit cards", "on call savings accounts", "New Zealand"),
    "SG": ("bank account fees", "credit cards", "savings accounts", "Singapore"),
    "UK": ("current account fees", "credit cards", "easy access savings accounts", "United Kingdom"),
    "US": ("checking account fees", "credit cards", "high yield savings accounts", "United States"),
}
LOCAL_KEYWORDS = {
    "CA": (("comparatif frais compte-chèques Canada", "comparatif cartes de crédit Canada",
            "comparatif comptes d’épargne à intérêt élevé Canada", "Canada"),),
    "CH": (
        ("comparatif frais comptes privés Suisse", "comparatif cartes de crédit Suisse",
         "comparatif comptes épargne taux Suisse", "Suisse"),
        ("confronto commissioni conti privati Svizzera", "confronto carte di credito Svizzera",
         "confronto conti risparmio tassi Svizzera", "Svizzera"),
    ),
    "HK": (("香港 比較 銀行往來帳戶 收費", "香港 比較 信用卡 年費", "香港 比較 活期儲蓄戶口 利率", "香港"),),
    "SG": (("新加坡 比较 银行往来账户 收费", "新加坡 比较 信用卡 年费", "新加坡 比较 储蓄账户 利率", "新加坡"),),
}


def market_names(country):
    return {KEYWORD_TERMS[country][3], *(terms[3] for terms in LOCAL_KEYWORDS.get(country, ()))}


CATEGORY_PATHS = (
    re.compile(r"check(?:ing)?|chequing|girokonto|privatkonto|comptes?[- ](?:courant|ch[eè]ques?|priv[eé]s?)|cont[io][- ](?:corrente|privat[io])|往來|往来|銀行戶口|银行账户|banques?|cuentas?|bank.accounts?|current.accounts?|everyday|transaction.accounts?", re.I),
    re.compile(r"credit.cards?|kreditkarten?|cartes?|tarjetas?|carte.di.credito|信用卡", re.I),
    re.compile(r"savings|saving.account|tagesgeld|sparkont|livret|ahorro|[eé]pargne|risparmio|儲蓄|储蓄|活期", re.I),
)
KEYLESS_PAGE_BYTES = 512 * 1024
PRODUCT_CATEGORIES = ("checking", "cards", "savings")
_lite_resume_at = 0


class LiteResults(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        attributes = dict(attrs)
        href = attributes.get("href") or ""
        if "result-link" not in (attributes.get("class") or "").split():
            return
        address = urlsplit(urljoin("https://lite.duckduckgo.com/", href))
        if address.hostname in {"duckduckgo.com", "lite.duckduckgo.com"} and address.path == "/l/":
            href = parse_qs(address.query).get("uddg", [""])[0]
        if href:
            self.links.append(href)


def keyless_search(query):
    global _lite_resume_at
    if time.monotonic() >= _lite_resume_at:
        try:
            request = Request("https://lite.duckduckgo.com/lite/?" + urlencode({"q": query}),
                              headers={"User-Agent": "BankFlux/1.0 (public discovery)"})
            with urlopen(request, timeout=5) as response:
                body = response.read(KEYLESS_PAGE_BYTES).decode("utf-8", "replace")
                parser = LiteResults()
                parser.feed(body)
                if parser.links:
                    return parser.links
                if response.status == 202 or "anomaly-modal" in body:
                    _lite_resume_at = time.monotonic() + 3600
        except (OSError, ValueError):
            _lite_resume_at = time.monotonic() + 3600
    rss = "https://www.bing.com/search?" + urlencode({"q": query, "format": "rss"})
    try:
        with urlopen(rss, timeout=5) as response:
            document = ElementTree.fromstring(response.read(KEYLESS_PAGE_BYTES))
        return [link for item in document.findall("./channel/item") if (link := item.findtext("link"))]
    except (OSError, ValueError, ElementTree.ParseError):
        return []


def learned_comparisons(country):
    return read_snapshot(country_workspace(country) / "learned-comparisons.json") or {}


def comparison_hosts(country, learned):
    domains = REVIEW_SITES.get(country, ())
    return {host for domain in domains for host in (domain, f"www.{domain}")} | learned.keys()


def keyword_results(country, query, category_path):
    engine = "brave" if search_enabled() else "keyless"
    key = hashlib.sha256(f"v3:{engine}:{query}".encode()).hexdigest()[:24]
    path = country_workspace(country) / f"keyword-pages-{key}.json"
    cached = read_snapshot(path) or {}
    if time.time() - cached.get("saved_at", 0) < 86400:
        return cached.get("pages", [])
    results = web_search(query, country) if search_enabled() else keyless_search(query)
    candidates = []
    for url in results:
        address = urlsplit(url)
        if (address.scheme != "https" or not address.hostname or address.username or address.password
                or address.netloc.casefold() != address.hostname.casefold()
                or not category_path.search(unquote(address.path))):
            continue
        if address.hostname in {"nerdwallet.com", "www.nerdwallet.com"}:
            canadian = address.path.startswith(("/ca/", "/fr-ca/"))
            if canadian != (country == "CA"):
                continue
        candidates.append(canonical(url))
    pages = list(dict.fromkeys(candidates))
    write_json(path, {"saved_at": int(time.time()), "pages": pages})
    return pages


def keyword_pages(country):
    terms = KEYWORD_TERMS[country]
    template = {"DE": "{phrase} Vergleich {market}", "CH": "{phrase} Vergleich {market}",
                "ES": "comparar {phrase} {market}", "FR": "comparatif {phrase} {market}"}
    template = template.get(country, "compare {phrase} in {market}")
    hosts = comparison_hosts(country, learned_comparisons(country))
    for index, (category, category_path) in enumerate(zip(PRODUCT_CATEGORIES, CATEGORY_PATHS)):
        query = template.format(phrase=terms[index], market=terms[3])
        primary = keyword_results(country, query, category_path)
        local = []
        for phrases in LOCAL_KEYWORDS.get(country, ()):
            if any(urlsplit(url).hostname in hosts for url in primary + local):
                break
            local.extend(keyword_results(country, phrases[index], category_path))
        yield category, list(dict.fromkeys(primary + local))


def keyword_comparison_pages(country, configured, learned):
    hosts = comparison_hosts(country, learned)
    known = {canonical(url) for url in configured}
    discovered = []
    for _, results in keyword_pages(country):
        for url in results:
            if urlsplit(url).hostname in hosts and url not in known:
                known.add(url)
                discovered.append(url)
                break
    return discovered[:2]


def comparison_pages(country, query, *, limit):
    domains = REVIEW_SITES.get(country, ())
    if not domains:
        return
    learned = learned_comparisons(country)
    review_hosts = comparison_hosts(country, learned)
    scope = " OR ".join(f"site:{domain}" for domain in (*domains, *list(learned)[-2:]))
    configured = load_config("comparison-indexes.json").get(country, [])
    configured = [*configured, *list(learned.values())[-2:]]
    market_search = not query or query == MARKET_QUERIES.get(country)
    if market_search:
        pages = keyword_comparison_pages(country, configured, learned) + configured
    else:
        pages = configured + web_search(f"{query} ({scope})", country)[:limit]
    for url in dict.fromkeys(pages):
        address = urlsplit(url)
        if (address.scheme != "https" or address.username or address.password
                or address.netloc not in review_hosts):
            continue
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


THEBANKS_CURRENT_ACCOUNTS = {
    "https://thebanks.eu/compare-banking-products/current-accounts/" + country: currency
    for country, currency in (
        ("United-Kingdom", "GBP"), ("France", "EUR"), ("Germany", "EUR"),
        ("Ireland", "EUR"), ("Spain", "EUR"), ("Switzerland", "CHF"),
    )
}


class TheBanksAccountsTable(ComparisonTable):
    def __init__(self, url, currency):
        super().__init__()
        self.url = url
        self.currency = currency
        self.accounts = [["Provider", "Account", "Monthly fee"]]
        self.bank = None
        self.panel_depth = 0
        self.panel_text = []
        self.table_start = 0

    def handle_starttag(self, tag, attrs):
        super().handle_starttag(tag, attrs)
        if tag != "div":
            return
        classes = (dict(attrs).get("class") or "").split()
        if "prod-details-panel" in classes:
            self.panel_depth = 1
            self.panel_text = []
            self.table_start = len(self.tables)
        elif self.panel_depth:
            self.panel_depth += 1

    def handle_data(self, data):
        super().handle_data(data)
        if self.panel_depth and not self.hidden:
            self.panel_text.append(data)

    def handle_endtag(self, tag):
        followed = tag == "a" and self.href
        super().handle_endtag(tag)
        if followed and self.links:
            href, label = self.links[-1]
            link = urlsplit(urljoin(self.url, href))
            if (link.hostname == "thebanks.eu" and re.fullmatch(r"/banks/\d+", link.path)
                    and link.fragment == "current_accounts" and label):
                self.bank = label
        if tag == "div" and self.panel_depth:
            self.panel_depth -= 1
            if not self.panel_depth:
                self.record_account()

    def record_account(self):
        text = " ".join(" ".join(self.panel_text).split())
        bank, self.bank = self.bank, None
        if not bank or not text.casefold().startswith("customer type personal account opening"):
            return
        match = re.search(r"\bCurrency (.{2,100}?) is a (?:single|multi)-currency account\b", text)
        fees = {row[1] for table in self.tables[self.table_start:] for row in table
                if len(row) == 2 and row[0] == "Monthly Fee" and re.fullmatch(rf"\d+(?:\.\d{{2}})? {self.currency}", row[1])}
        if match and len(fees) == 1:
            fee = fees.pop()
            if bank == "Allied Irish Banks, Plc" and match[1] == "Personal Current Account" and fee == "4.50 EUR":
                return  # The portal still lists AIB's former quarterly fee as monthly.
            self.accounts.append([bank, match[1], fee])


NERDWALLET_US_CHECKING = "https://www.nerdwallet.com/banking/best/online-checking-accounts"
NERDWALLET_CHECKING_PROVIDERS = {
    "SoFi Checking and Savings": "SoFi",
    "Chime® Checking Account": "Chime",
    "Capital One 360 Checking": "Capital One",
    "nbkc Everything Account": "nbkc bank",
    "Upgrade - Rewards Checking Preferred": "Upgrade",
    "American Express Rewards Checking": "American Express",
    "Bask Bank Interest Checking": "Bask Bank",
    "ZYNLO Bank More Spending Account": "ZYNLO Bank",
    "Axos Checking": "Axos Bank",
}


def nerdwallet_checking_table(tables):
    products = [["Provider", "Account", "Monthly fee"]]
    for table in tables:
        headings = table[0]
        if headings[0] != "Bank/institution" or headings.count("Monthly fee") != 1:
            continue
        column = headings.index("Monthly fee")
        for row in table[1:]:
            if len(row) != len(headings):
                continue
            label = re.sub(r"^\d{4} Best Bank ", "", row[0])
            name = re.split(r" Learn more| Read review", label, maxsplit=1)[0]
            if bank := NERDWALLET_CHECKING_PROVIDERS.get(name):
                products.append([bank, name, row[column]])
    return products


BANKS_GUIDE_UK = "https://www.banks.guide/compare/current-accounts"
MONEYVOX_FR_FEES = "https://www.moneyvox.fr/tarif-bancaire/comparatif/frais-tenue-compte-courant.php"


class BanksGuideAccountsTable(ComparisonTable):
    def __init__(self):
        super().__init__()
        self.accounts = [["Provider", "Account", "Monthly fee", "Availability"]]
        self.details = {}
        self.field = None
        self.field_tag = None

    def handle_starttag(self, tag, attrs):
        super().handle_starttag(tag, attrs)
        if self.table_depth != 1:
            return
        attrs = dict(attrs)
        if tag == "tr":
            self.details = {}
        address = urlsplit(attrs.get("href") or "")
        if tag == "a" and address.path.startswith("/compare/current-accounts/"):
            field = "provider"
        elif tag == "span" and "ct-pn" in (attrs.get("class") or "").split():
            field = "product"
        elif tag == "td" and attrs.get("data-label") == "Monthly fee":
            field = "fee"
        elif tag == "td" and attrs.get("data-label") == "Available in":
            field = "availability"
        else:
            return
        self.field, self.field_tag = field, tag
        self.details[field] = []

    def handle_data(self, data):
        super().handle_data(data)
        if self.field and self.table_depth == 1 and not self.hidden:
            self.details[self.field].append(data)

    def handle_endtag(self, tag):
        if tag == self.field_tag:
            self.field = self.field_tag = None
        if tag == "tr" and self.table_depth == 1 and not self.row_spans:
            if all(key in self.details for key in ("provider", "product", "fee")):
                row = [" ".join(" ".join(self.details[key]).split()) for key in ("provider", "product", "fee")]
                if re.fullmatch(r"£\d+(?:\.\d{2})?", row[2]):
                    availability = " ".join(" ".join(self.details.get("availability", [])).split())
                    self.accounts.append([*row, availability])
        super().handle_endtag(tag)


def moneyvox_fee_table(tables):
    products = [["Provider", "Account", "Monthly fee"]]
    for table in tables:
        if table[0][:2] != ["Banque", "Frais de tenue de compte standard"]:
            continue
        for row in table[1:]:
            if len(row) != len(table[0]):
                continue
            bank, fee = row[:2]
            if fee.casefold() == "gratuit":
                products.append([bank, "Standard current account", "Gratuit"])
            elif match := re.fullmatch(r"(\d+(?:[.,]\d{1,2})?)\s*€\s*(?:/mois|par mois)", fee, re.I):
                products.append([bank, "Standard current account", f"{match[1]} €"])
    return products


CARDS_IE = "https://cards.ie/credit-cards"
SAVER_IE = "https://saver.ie"
MONEYCOMPARE_NZ = "https://www.moneycompare.co.nz/compare/accounts-and-cards.transaction-accounts"
INTEREST_NZ = "https://www.interest.co.nz/saving/call-account"
DOLLARINTEREST_SG = "https://dollarinterest.com/credit-cards/best-credit-cards-singapore"


class CardsIrelandTable(ComparisonTable):
    def __init__(self):
        super().__init__()
        self.documents = []
        self.schema = None

    def handle_starttag(self, tag, attrs):
        super().handle_starttag(tag, attrs)
        if tag == "script" and dict(attrs).get("type") == "application/ld+json":
            self.schema = []

    def handle_data(self, data):
        super().handle_data(data)
        if self.schema is not None and len(data) <= 128000:
            self.schema.append(data)

    def handle_endtag(self, tag):
        super().handle_endtag(tag)
        if tag == "script" and self.schema is not None:
            try:
                doc = json.loads("".join(self.schema))
            except ValueError:
                doc = None
            if isinstance(doc, dict):
                self.documents.append(doc)
            self.schema = None

    def product_table(self):
        visible = {}
        for table in self.tables:
            if table[0][0] != "Card" or "Annual fee" not in table[0]:
                continue
            column = table[0].index("Annual fee")
            visible.update((row[0], row[column]) for row in table[1:] if len(row) == len(table[0]))
        products = [["Provider", "Card", "Annual fee"]]
        for doc in self.documents:
            if doc.get("@type") != "ItemList":
                continue
            for entry in doc.get("itemListElement", ()):
                item = entry.get("item", {}) if isinstance(entry, dict) else {}
                if (not isinstance(item, dict) or item.get("@type") != "FinancialProduct"
                        or item.get("category") != "Credit card"):
                    continue
                provider = item.get("provider")
                name = item.get("name")
                bank = provider.get("name") if isinstance(provider, dict) else None
                region = item.get("areaServed")
                if not all(isinstance(value, str) and value for value in (bank, name)):
                    continue
                if isinstance(region, dict) and region.get("name") == "Ireland" and (fee := visible.get(f"{name} {bank}")):
                    products.append([bank, name, fee])
        return products


class SaverIrelandTable(ComparisonTable):
    def __init__(self):
        super().__init__()
        self.accounts = [["Provider", "Account", "AER", "Access"]]
        self.product = None
        self.savings_table = False

    def handle_starttag(self, tag, attrs):
        super().handle_starttag(tag, attrs)
        if self.table_depth != 1:
            return
        if tag == "table":
            self.savings_table = False
        elif tag == "tr":
            self.product = None
        elif tag == "a" and self.row is not None:
            attrs = dict(attrs)
            bank = attrs.get("data-umami-event-provider")
            name = attrs.get("data-umami-event-product")
            if bank and name:
                self.product = bank, name

    def handle_endtag(self, tag):
        if tag == "tr" and self.table_depth == 1 and not self.row_spans and len(self.row or ()) >= 3:
            label, rate, access = self.row[:3]
            if label == "Provider & account" and rate.startswith("AER") and access == "Term / access":
                self.savings_table = True
            elif (self.savings_table and self.product and re.fullmatch(r"\d+(?:\.\d{1,2})?%", rate)
                  and re.search(r"instant access", access, re.I)
                  and not re.search(r"bonus|new customers?|no ongoing|memberships?|rate fixed|monthly limit|"
                                    r"on the first|balances? (?:above|over|of)|12 months|3 months", label, re.I)):
                self.accounts.append([*self.product, rate, access])
        super().handle_endtag(tag)


def interest_nz_table(tables):
    products = [["Provider", "Account", "Interest rate", "Access"]]
    banks = {"ASB", "Co-operative Bank", "Heartland Bank", "Kiwibank"}
    for table in tables:
        if table[0] != ["Institution", "Credit Rating", "Account type", "Minimum deposit $", "Interest rate %"]:
            continue
        institution = ""
        for row in table[1:]:
            if len(row) != 5:
                continue
            institution = row[0] or institution
            if (institution in banks and re.search(r"\bcall\b", row[2], re.I)
                    and row[3] in ("$0", "$1") and re.fullmatch(r"\d+(?:\.\d{1,2})?", row[4])):
                products.append([institution, row[2], row[4] + "%", "On-call account; withdraw anytime"])
    return products


def dollarinterest_card_table(tables):
    products = [["Provider", "Card", "Annual fee"]]
    for table in tables:
        headers = table[0]
        if headers[:2] != ["Card", "Issuer"] or headers.count("Annual fee") != 1:
            continue
        column = headers.index("Annual fee")
        for row in table[1:]:
            if len(row) != len(headers):
                continue
            name, issuer = row[:2]
            fee = row[column]
            if fee == "None":
                products.append([issuer, name, "No annual fee"])
            elif match := re.fullmatch(r"(\$\d+(?:\.\d{2})?), (?:first year|two years) waived", fee):
                products.append([issuer, name, match[1]])
    return products


def moneycompare_accounts(html):
    products = [["Provider", "Account", "Monthly fee"]]
    for card in re.split(r'<div class="plans-single transaction-account">', html)[1:]:
        front = card.split('class="plans-single-footer"', 1)[0]
        provider = re.search(r'<a href="/company/[^"]+"[^>]*>\s*<img[^>]* alt="([^"]+)"', front)
        name = re.search(r'<a href="/plan/[^"]+"[^>]*>\s*([^<]+)</a>', front)
        fee = re.search(r'Account fee\s*</p>\s*<p[^>]*>\s*FREE\s*</p>', front)
        balance = re.search(r'Balance free month\s*</p>\s*<p[^>]*>\s*N/A\s*</p>', front)
        if provider and name and fee and balance:
            products.append([unescape(provider[1]), unescape(name[1].strip()), "$0"])
    return products


def comparison_layout(url):
    address = urlsplit(url)
    if canonical(url) in THEBANKS_CURRENT_ACCOUNTS:
        return "thebanks-current"
    if canonical(url) == NERDWALLET_US_CHECKING:
        return "nerdwallet-us-checking"
    if canonical(url) == BANKS_GUIDE_UK:
        return "banks-guide-uk"
    if canonical(url) == MONEYVOX_FR_FEES:
        return "moneyvox-fr-fees"
    if canonical(url) == CARDS_IE:
        return "cards-ie"
    if canonical(url) == SAVER_IE:
        return "saver-ie"
    if canonical(url) == MONEYCOMPARE_NZ:
        return "moneycompare-nz"
    if canonical(url) == INTEREST_NZ:
        return "interest-nz"
    if canonical(url) == DOLLARINTEREST_SG:
        return "dollarinterest-sg"
    if address.hostname == "www.finder.com" and address.path.rstrip("/") == "/uk/credit-cards/no-annual-fee-credit-cards":
        return "finder-uk"
    if address.hostname == "usafinanceguides.org" and address.path.rstrip("/") == "/compare-credit-cards":
        return "usa-finance-guides"
    return None


class CardComparisonTable(ComparisonTable):
    def __init__(self, layout):
        super().__init__()
        self.layout = layout
        self.cards = [["Provider", "Card", "Annual fee"]]
        self.seen_cards = set()
        self.fee_column = None
        self.column_count = 0
        self.attributes = {}
        self.card_parts = {}
        self.active_part = None

    def handle_starttag(self, tag, attrs):
        super().handle_starttag(tag, attrs)
        if tag == "table" and self.table_depth == 1:
            self.fee_column = None
            self.column_count = 0
        if tag == "tr" and self.table_depth == 1:
            self.attributes = dict(attrs)
            self.card_parts = {"strong": [], "small": []}
            self.active_part = None
        if tag in ("strong", "small") and self.row == [] and self.cell is not None and self.table_depth == 1:
            self.active_part = tag

    def handle_data(self, data):
        super().handle_data(data)
        if self.active_part and self.table_depth == 1 and not self.hidden:
            self.card_parts[self.active_part].append(data)

    def handle_endtag(self, tag):
        if tag == self.active_part or tag in ("td", "th"):
            self.active_part = None
        if tag == "tr" and self.row and self.table_depth == 1 and not self.row_spans:
            self.record_card()
        super().handle_endtag(tag)

    def record_card(self):
        row = self.row
        if self.layout == "finder-uk":
            if row[0] == "Finder Score":
                fee_headers = {"Annual/monthly fee", "Annual/monthly fees"}
                columns = [index + 1 for index, cell in enumerate(row) if cell in fee_headers]
                self.fee_column = columns[0] if len(columns) == 1 else None
                return
            if self.fee_column is None or self.fee_column >= len(row) or row[self.fee_column] != "£0":
                return
            bank = self.attributes.get("data-provider-name") or ""
            name = self.attributes.get("data-product-name") or ""
            fee = row[self.fee_column]
        else:
            if row[:2] == ["Card", "Annual fee"]:
                self.column_count = len(row)
                return
            if len(row) != self.column_count:
                return
            bank = " ".join(" ".join(self.card_parts["small"]).split())
            name = " ".join(" ".join(self.card_parts["strong"]).split())
            fee = row[1]
        if bank and name:
            card = (bank, name, fee)
            if card not in self.seen_cards:
                self.seen_cards.add(card)
                self.cards.append(list(card))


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


def comparison_page(country, url, download_review):
    key = hashlib.sha256(url.encode()).hexdigest()[:24]
    path = country_workspace(country) / f"review-links-{key}.json"
    cached = read_snapshot(path) or {}
    layout = comparison_layout(url)
    if ("tables" in cached and time.time() - cached.get("saved_at", 0) < 86400
            and (not layout or cached.get("layout") == layout)):
        return cached
    if layout == "thebanks-current":
        parser = TheBanksAccountsTable(url, THEBANKS_CURRENT_ACCOUNTS[canonical(url)])
    elif layout == "banks-guide-uk":
        parser = BanksGuideAccountsTable()
    elif layout == "cards-ie":
        parser = CardsIrelandTable()
    elif layout == "saver-ie":
        parser = SaverIrelandTable()
    elif layout in ("finder-uk", "usa-finance-guides"):
        parser = CardComparisonTable(layout)
    else:
        parser = ComparisonTable()
    try:
        html = download_review(url)
        parser.feed(html)
    except (OSError, ValueError):
        return None
    cached = {"saved_at": int(time.time()), "links": [
        (urljoin(url, href), label) for href, label in parser.links
    ], "tables": parser.tables, "rows": parser.rows[:300], "text": " ".join(" ".join(parser.text).split())[:16000]}
    if layout:
        cached["layout"] = layout
        if layout in ("thebanks-current", "banks-guide-uk"):
            table = parser.accounts
        elif layout == "moneyvox-fr-fees":
            table = moneyvox_fee_table(parser.tables)
        elif layout == "nerdwallet-us-checking":
            table = nerdwallet_checking_table(parser.tables)
        elif layout == "saver-ie":
            table = parser.accounts
        elif layout == "cards-ie":
            table = parser.product_table()
        elif layout == "moneycompare-nz":
            table = moneycompare_accounts(html)
        elif layout == "interest-nz":
            table = interest_nz_table(parser.tables)
        elif layout == "dollarinterest-sg":
            table = dollarinterest_card_table(parser.tables)
        else:
            table = parser.cards
        if len(table) > 1:
            cached["tables"].append(table)
    write_json(path, cached)
    return cached


def review_learned_comparisons(country, download_review, qualifies):
    folder = country_workspace(country)
    learned_path = folder / "learned-comparisons.json"
    learned = learned_comparisons(country)
    if not learned:
        return [], set()
    health_path = folder / "comparison-health.json"
    health = read_snapshot(health_path) or {}
    retired = []
    missing = set()
    for host, url in list(learned.items()):
        page = comparison_page(country, url, download_review)
        if page is None:
            continue
        previous = health.get(host, {})
        if previous.get("saved_at") == page["saved_at"]:
            if previous.get("misses"):
                missing.add(url)
            continue
        categories = (previous["category"],) if previous.get("category") else PRODUCT_CATEGORIES
        category = next((name for name in categories if qualifies(page, country, url, name)), None)
        misses = 0 if category else previous.get("misses", 0) + 1
        if misses:
            missing.add(url)
        if misses >= 2:
            del learned[host]
            health.pop(host, None)
            retired.append(url)
            print(f"{country}: retired comparison source {host} after two checks without usable data")
        else:
            health[host] = {
                "category": category or previous.get("category"), "saved_at": page["saved_at"], "misses": misses,
            }
    if retired:
        write_json(learned_path, learned)
    write_json(health_path, health)
    return retired, missing


def learn_comparison_page(country, download_review, qualifies, *, skip_url=None):
    folder = country_workspace(country)
    learned = learned_comparisons(country)
    hosts = comparison_hosts(country, learned)
    trials = folder / "comparison-trials.json"
    timestamp = int(time.time())
    attempted = {url: seen for url, seen in (read_snapshot(trials) or {}).items() if timestamp - seen < 86400}
    for category, urls in keyword_pages(country):
        for url in urls:
            host = urlsplit(url).hostname
            if not host or host in hosts or url in attempted or (skip_url and skip_url(url)):
                continue
            attempted[url] = timestamp
            write_json(trials, attempted)
            page = comparison_page(country, url, download_review)
            if page and qualifies(page, country, url, category):
                learned[host] = url
                write_json(folder / "learned-comparisons.json", learned)
                health_path = folder / "comparison-health.json"
                health = read_snapshot(health_path) or {}
                health[host] = {"category": category, "saved_at": page["saved_at"], "misses": 0}
                write_json(health_path, health)
                print(f"{country}: saved comparison source {host}")
            return


def comparison_documents(country, query, download_review, *, limit):
    for url in comparison_pages(country, query, limit=limit):
        if page := comparison_page(country, url, download_review):
            yield url, page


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
