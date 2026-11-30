import json
import sqlite3
from functools import lru_cache

from workspace import ROOT, database_path, load_config
COUNTRIES = {
    "CH": {"name": "Switzerland", "currency": "CHF", "flag": "🇨🇭"},
    "AU": {"name": "Australia", "currency": "AUD", "flag": "🇦🇺"},
    "NZ": {"name": "New Zealand", "currency": "NZD", "flag": "🇳🇿"},
    "ES": {"name": "Spain", "currency": "EUR", "flag": "🇪🇸"},
    "IE": {"name": "Ireland", "currency": "EUR", "flag": "🇮🇪"},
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
        "eu_payment": "string", "local_payment": "string", "foreign_payment": "string",
    },
    "cards": {
        "card_type": "string", "annual_fee": "number", "fx": "number", "eu_payment": "string", "local_payment": "string",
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
    database = sqlite3.connect(database_path(), timeout=15)
    database.row_factory = sqlite3.Row
    with database:
        database.executescript("""
            CREATE TABLE IF NOT EXISTS banks (
                country TEXT NOT NULL, origin TEXT NOT NULL, id TEXT NOT NULL, name TEXT NOT NULL,
                kind TEXT NOT NULL, source_url TEXT NOT NULL, recorded_at TEXT NOT NULL,
                PRIMARY KEY(country, origin, id)
            );
            CREATE TABLE IF NOT EXISTS offers (
                id TEXT PRIMARY KEY, country TEXT NOT NULL, category TEXT NOT NULL,
                payload TEXT NOT NULL, verified_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS offers_market ON offers(country, category);
            CREATE TABLE IF NOT EXISTS checks (
                source_id TEXT PRIMARY KEY, digest TEXT, checked_at TEXT NOT NULL,
                status TEXT NOT NULL, detail TEXT
            );
            CREATE TABLE IF NOT EXISTS extractions (
                cache_key TEXT PRIMARY KEY, payload TEXT NOT NULL, created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS source_work (
                source_id TEXT PRIMARY KEY, version TEXT NOT NULL, status TEXT NOT NULL,
                checked_at TEXT NOT NULL, researched_at TEXT
            );
            CREATE TABLE IF NOT EXISTS blocked_sources (
                url TEXT PRIMARY KEY, status INTEGER NOT NULL, retry_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS refresh_requests (
                country TEXT NOT NULL, category TEXT NOT NULL, requested_at INTEGER NOT NULL,
                completed_at INTEGER, result TEXT,
                PRIMARY KEY(country, category)
            );
        """)
    return database


@lru_cache(maxsize=1)
def payment_fees():
    return {
        offer["id"]: dict(offer["payment_fees"], verified_at=offer["verified_at"])
        for offer in json.loads((ROOT / "verified_offers.json").read_text())
        if "payment_fees" in offer
    }


def seed_verified_offers(database):
    sources = {source["id"]: source for source in load_config("sources.json")}
    verified = json.loads((ROOT / "verified_offers.json").read_text())
    rows = []
    for offer in verified:
        source = sources.get(offer["id"])
        if source is None:
            continue
        payload = {key: value for key, value in offer.items() if key not in ("id", "verified_at", "payment_fees")}
        payload.update({key: source[key] for key in ("bank", "name", "url")})
        rows.append((source["id"], source["country"], source["category"],
                     json.dumps(payload, ensure_ascii=False), offer["verified_at"]))
    # Keep the latest observation already stored for this offer.
    with database:
        database.executemany("""
            INSERT INTO offers (id, country, category, payload, verified_at) VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(id) DO NOTHING
        """, rows)
