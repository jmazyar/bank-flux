import os
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent
COUNTRIES = {
    "DE": {"name": "Germany", "currency": "EUR", "flag": "🇩🇪"},
    "UK": {"name": "United Kingdom", "currency": "GBP", "flag": "🇬🇧"},
    "US": {"name": "United States", "currency": "USD", "flag": "🇺🇸"},
    "FR": {"name": "France", "currency": "EUR", "flag": "🇫🇷"},
    "CA": {"name": "Canada", "currency": "CAD", "flag": "🇨🇦"},
}
# Each field has a JSON Schema type. Null represents an unknown or inapplicable value.
FIELDS = {
    "checking": {
        "fee": "number", "monthly_deposit": "number", "min_balance": "number",
        "fee_waiver": "boolean", "debit_cost": "string", "atm": "string",
    },
    "cards": {
        "card_type": "string", "annual_fee": "number", "fx": "number",
        "cash": "string", "apr": "string", "repayment": "string", "rewards": "string",
    },
    "savings": {
        "rate": "number", "ongoing": "number", "promo_months": "number",
        "promo_cap": "number", "withdrawals": "string", "protection": "string",
        "access": "boolean",
    },
}
REQUIRED = {
    "checking": ("fee", "monthly_deposit", "min_balance", "fee_waiver"),
    "cards": ("card_type", "annual_fee"),
    "savings": ("rate", "promo_months", "access"),
}

# Fictional products and terms for exploring the interface without a verified catalog.
DEMO_NAMES = {
    "DE": ("Northbank", "Klarufer", "Mainfeld", "Elbwerk"),
    "UK": ("Mere Bank", "Oakline", "Harborwell", "Westbrook"),
    "US": ("Juniper Bank", "Silver Mesa", "Pine Harbor", "Cedar Valley"),
    "FR": ("Rive Banque", "Maison Claire", "Val Bleu", "Banque Orme"),
    "CA": ("Boreal Bank", "Maple Coast", "Lakebend", "Cobalt Trust"),
}


def demo_offers(country, category):
    for index, bank in enumerate(DEMO_NAMES[country]):
        if category == "checking":
            name = ("Everyday Account", "Free Current Account", "Basic Account", "Digital Account")[index]
            terms = dict(fee=0, monthly_deposit=0, min_balance=0, fee_waiver=False,
                         debit_cost=("Included", "Included", "Virtual included", "Included")[index],
                         atm=("2 free withdrawals / month", "Free in-network", "3 free withdrawals / month", "Free in-network")[index])
        elif category == "cards":
            name = ("Travel Card", "Cashback Card", "Everyday Card", "Plus Card")[index]
            terms = dict(card_type=("credit", "credit", "debit", "charge")[index],
                         annual_fee=(0, 0, 0, 45)[index], fx=(0, 2.5, 0, 1)[index],
                         cash=("3% cash advance", "5% cash advance", "Free in-network", "3% cash advance")[index],
                         apr=("19.9% variable", "22.9% variable", "Not applicable", "Not applicable")[index],
                         repayment=("Minimum or full balance", "Minimum or full balance", "Immediate debit", "Full balance monthly")[index],
                         rewards=("None", "1% cash back", "None", "Travel points")[index])
        else:
            name = ("Instant Saver", "Growth Saver", "Flexible Savings", "Easy Access")[index]
            base = {"DE": 2.4, "UK": 3.4, "US": 3.2, "FR": 2.3, "CA": 2.7}[country]
            terms = dict(rate=round(base + (0.8, 0.5, 0, 0.2)[index], 2),
                         ongoing=round(base + (-0.2, -0.1, 0, 0.2)[index], 2),
                         promo_months=(4, 3, 0, 0)[index], promo_cap=(50000, 25000, None, None)[index],
                         withdrawals=("Anytime", "Anytime", "Anytime", "Next business day")[index],
                         protection="Illustrative", access=True)
        yield dict(bank=bank, name=name, terms=terms)


def eligible(category, terms):
    if category == "checking":
        return all(terms.get(key) == 0 for key in ("fee", "monthly_deposit", "min_balance")) and terms.get("fee_waiver") is False
    return category != "savings" or terms.get("access") is True


def connect():
    database = sqlite3.connect(os.getenv("BANK_FLUX_DB", str(ROOT / "offers.sqlite")), timeout=15)
    database.row_factory = sqlite3.Row
    with database:
        database.executescript("""
            CREATE TABLE IF NOT EXISTS offers (
                id TEXT PRIMARY KEY, country TEXT NOT NULL, category TEXT NOT NULL,
                payload TEXT NOT NULL, verified_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS offers_market ON offers(country, category);
            CREATE TABLE IF NOT EXISTS checks (
                source_id TEXT PRIMARY KEY, digest TEXT, checked_at TEXT NOT NULL,
                status TEXT NOT NULL, detail TEXT
            );
            CREATE TABLE IF NOT EXISTS reviews (
                id INTEGER PRIMARY KEY, source_id TEXT NOT NULL, digest TEXT NOT NULL,
                country TEXT NOT NULL, category TEXT NOT NULL, payload TEXT NOT NULL,
                created_at TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
                UNIQUE(source_id, digest)
            );
        """)
    return database
