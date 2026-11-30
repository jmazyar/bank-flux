import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from contextlib import closing
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from banks import seed_providers
from workspace import ROOT, initialize_workspace, load_config, workspace
from catalog import COUNTRIES, FIELDS, connect, eligible, payment_fees, seed_verified_offers

FRESHNESS_HOURS = max(1, int(os.getenv("BANK_FLUX_FRESHNESS_HOURS", "48")))

initialize_workspace()
PROVIDERS = load_config("providers.json")

ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/favicon.png": ("favicon.png", "image/png"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
}

IMAGE_TYPES = {"png": "image/png", "ico": "image/x-icon", "jpg": "image/jpeg", "webp": "image/webp"}
for provider in PROVIDERS.values():
    if name := provider.get("logo"):
        asset = Path(name)
        if asset.name == name and asset.suffix.lstrip(".") in IMAGE_TYPES:
            ASSETS["/logos/" + name] = (workspace() / "logos" / asset, IMAGE_TYPES[asset.suffix.lstrip(".")])


def provider_metadata(offer, country):
    provider = PROVIDERS.get(offer["bank"], {})
    source = urlsplit(offer["url"])
    fallback = None if offer.get("verification_source") == "comparison" else f"https://{source.netloc}/"
    home = provider.get("market_homes", {}).get(country) or provider.get("home", fallback)
    if offer["bank"] == "Standard Chartered" and country in ("SG", "HK"):
        home = f"https://www.sc.com/{country.lower()}/"
    logo = provider.get("logo")
    logo_url = f"/logos/{logo}"
    return {"bank_website": home, "bank_logo": logo_url if logo_url in ASSETS else None}


def public_offers(database, country, category):
    rows = database.execute(
        """SELECT offers.id, offers.payload, offers.verified_at,
                   payment_check.status AS payment_status, payment_check.checked_at AS payment_checked_at
        FROM offers LEFT JOIN checks ON checks.source_id = offers.id
        LEFT JOIN checks AS payment_check ON payment_check.source_id = 'payments:' || offers.id
        WHERE offers.country = ? AND offers.category = ?
        AND julianday(offers.verified_at) >= julianday('now') - ? / 24.0
        AND (checks.status IS NULL OR checks.status IN ('verified', 'approved'))
        ORDER BY offers.id""",
        (country, category, FRESHNESS_HOURS),
    ).fetchall()
    offers = []
    cutoff = datetime.now(timezone.utc) - timedelta(hours=FRESHNESS_HOURS)
    for row in rows:
        offer = json.loads(row["payload"])
        offer.pop("confirmation", None)
        researched = offer.pop("column_conditions", None)
        if researched and datetime.fromisoformat(researched["checked_at"]) >= cutoff:
            for field, value in researched["terms"].items():
                if offer["terms"].get(field) is None:
                    offer["terms"][field] = value
                    offer.setdefault("evidence", {})[field] = researched["evidence"][field]
                    offer.setdefault("evidence_urls", {})[field] = researched["urls"][field]
        supplemental = payment_fees().get(row["id"])
        if supplemental and row["payment_status"] in (None, "verified"):
            date = row["payment_checked_at"] or supplemental["verified_at"]
            checked = datetime.fromisoformat(date)
            if checked.tzinfo is None:
                checked = checked.replace(tzinfo=timezone.utc)
            fields = {key: value for key, value in supplemental["terms"].items() if offer["terms"].get(key) is None}
            if fields and checked >= cutoff:
                offer["terms"].update(fields)
                offer["references"] = [*offer.get("references", []),
                                       {"label": "Card payment fees", "url": supplemental["url"]}]
        if eligible(category, offer["terms"]):
            offers.append(dict(offer, **provider_metadata(offer, country), verified_at=row["verified_at"]))
    unique = {}
    for offer in sorted(offers, key=lambda row: row.get("verification_source") == "comparison"):
        bank = offer["bank"].casefold()
        name = offer["name"].casefold()
        name = re.sub(rf"(?:\bfrom\s+)?\b{re.escape(bank)}\b", "", name)
        key = tuple(re.sub(r"[\W_]+", "", field) for field in (bank, name))
        unique.setdefault(key, offer)
    return list(unique.values())


class Handler(BaseHTTPRequestHandler):
    def respond(self, body, content_type, status=200):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, payload, status=200):
        self.respond(json.dumps(payload, allow_nan=False).encode(), "application/json", status)

    def do_GET(self):
        request = urlsplit(self.path)
        if request.path in ASSETS:
            filename, mime = ASSETS[request.path]
            asset = ROOT / "static" / filename
            try:
                if request.path.startswith("/logos/") and asset.resolve().parent != (workspace() / "logos").resolve():
                    raise FileNotFoundError
                body = asset.read_bytes()
            except OSError:
                self.send_json({"error": "Page not found"}, 404)
            else:
                self.respond(body, mime)
        elif request.path == "/api/health":
            with closing(connect()) as database:
                database.execute("SELECT 1 FROM offers")
            self.send_json({"status": "ok"})
        elif request.path == "/api/markets":
            self.send_json(COUNTRIES)
        elif request.path == "/api/banks":
            self.banks(parse_qs(request.query))
        elif request.path == "/api/offers":
            self.offers(parse_qs(request.query))
        elif request.path == "/api/refresh":
            self.refresh()
        else:
            self.send_json({"error": "Page not found"}, 404)

    def do_POST(self):
        request = urlsplit(self.path)
        if request.path != "/api/refresh":
            self.send_json({"error": "Page not found"}, 404)
        elif self.headers.get("X-Bank-Flux") != "refresh":
            self.send_json({"error": "Invalid refresh request"}, 400)
        else:
            mode = parse_qs(request.query).get("mode", ["quick"])[0]
            if mode not in {"quick", "deep"}:
                self.send_json({"error": "Invalid refresh mode"}, 400)
                return
            self.refresh(enqueue=True, mode=mode)

    def refresh(self, enqueue=False, mode="quick"):
        timestamp = int(time.time())
        with closing(connect()) as database, database:
            if enqueue:
                database.execute("""
                    INSERT INTO refresh_requests (country, category, requested_at, result)
                    VALUES ('ALL', 'all', ?, ?)
                    ON CONFLICT(country, category) DO UPDATE
                    SET requested_at = excluded.requested_at, completed_at = NULL, result = excluded.result
                    WHERE refresh_requests.completed_at IS NOT NULL AND (
                        refresh_requests.completed_at <= ?
                        OR COALESCE(json_extract(refresh_requests.result, '$.mode'), 'quick') != ?
                    )
                """, (timestamp, json.dumps({"mode": mode}), timestamp - 900, mode))
            row = database.execute("""
                SELECT requested_at, completed_at, result FROM refresh_requests
                WHERE country = 'ALL' AND category = 'all'
            """).fetchone()
        self.send_json(dict(row) if row else {}, 202 if enqueue and row["completed_at"] is None else 200)

    def banks(self, query):
        country = query.get("country", ["DE"])[0]
        if country not in COUNTRIES:
            self.send_json({"error": "Invalid country"}, 400)
            return
        with closing(connect()) as database:
            rows = database.execute("""
                SELECT name, kind, origin, recorded_at FROM banks
                WHERE country = ? ORDER BY origin DESC, name COLLATE NOCASE
            """, (country,)).fetchall()
        self.send_json({"country": country, "institutions": [dict(row) for row in rows]})

    def offers(self, query):
        country = query.get("country", ["DE"])[0]
        category = query.get("category", ["checking"])[0]
        if country not in COUNTRIES or category not in FIELDS:
            self.send_json({"error": "Invalid country or category"}, 400)
            return
        with closing(connect()) as database:
            self.send_json({"offers": public_offers(database, country, category)})


if __name__ == "__main__":
    with closing(connect()) as database:
        seed_providers(database, load_config("sources.json"), replace=False)
        seed_verified_offers(database)
    with ThreadingHTTPServer(("0.0.0.0", 8080), Handler) as server:
        print("Bank Flux is listening on port 8080")
        server.serve_forever()
