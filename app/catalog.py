import json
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
    "SG": {"name": "Singapore", "currency": "SGD", "flag": "🇸🇬"},
    "HK": {"name": "Hong Kong", "currency": "HKD", "flag": "🇭🇰"},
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

def eligible(category, terms):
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
            CREATE TABLE IF NOT EXISTS refresh_requests (
                country TEXT NOT NULL, category TEXT NOT NULL, requested_at INTEGER NOT NULL,
                completed_at INTEGER, result TEXT,
                PRIMARY KEY(country, category)
            );
            CREATE TABLE IF NOT EXISTS reviews (
                id INTEGER PRIMARY KEY, source_id TEXT NOT NULL, digest TEXT NOT NULL,
                country TEXT NOT NULL, category TEXT NOT NULL, payload TEXT NOT NULL,
                created_at TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
                UNIQUE(source_id, digest)
            );
        """)
    return database


def seed_reviewed_offers(database):
    sources = {source["id"]: source for source in json.loads((ROOT / "sources.json").read_text())}
    reviewed = json.loads((ROOT / "reviewed_offers.json").read_text())
    rows = []
    for offer in reviewed:
        source = sources[offer["id"]]
        payload = {key: value for key, value in offer.items() if key not in ("id", "verified_at")}
        payload.update({key: source[key] for key in ("bank", "name", "url")})
        rows.append((source["id"], source["country"], source["category"],
                     json.dumps(payload, ensure_ascii=False), offer["verified_at"]))
    # Preserve changes published through the review workflow, including ineligible offers.
    with database:
        database.executemany("""
            INSERT INTO offers (id, country, category, payload, verified_at) VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(id) DO NOTHING
        """, rows)
