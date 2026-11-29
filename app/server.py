import json
import os
import time
from datetime import datetime, timedelta, timezone
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from banks import seed_providers
from catalog import COUNTRIES, FIELDS, ROOT, connect, eligible, payment_fees, seed_verified_offers

FRESHNESS_HOURS = max(1, int(os.getenv("BANK_FLUX_FRESHNESS_HOURS", "48")))

ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/favicon.png": ("favicon.png", "image/png"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
}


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
            self.respond((ROOT / "static" / filename).read_bytes(), mime)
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
            self.refresh(parse_qs(request.query))
        else:
            self.send_json({"error": "Page not found"}, 404)

    def do_POST(self):
        request = urlsplit(self.path)
        if request.path != "/api/refresh":
            self.send_json({"error": "Page not found"}, 404)
        elif self.headers.get("X-Bank-Flux") != "refresh":
            self.send_json({"error": "Invalid refresh request"}, 400)
        else:
            self.refresh(parse_qs(request.query), enqueue=True)

    def refresh(self, query, enqueue=False):
        country = query.get("country", [""])[0]
        category = query.get("category", [""])[0]
        if country not in COUNTRIES or category not in FIELDS:
            self.send_json({"error": "Invalid country or category"}, 400)
            return
        timestamp = int(time.time())
        with closing(connect()) as database, database:
            if enqueue:
                database.execute("""
                    INSERT INTO refresh_requests (country, category, requested_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(country, category) DO UPDATE
                    SET requested_at = excluded.requested_at, completed_at = NULL, result = NULL
                    WHERE refresh_requests.completed_at <= ?
                """, (country, category, timestamp, timestamp - 900))
            row = database.execute("""
                SELECT requested_at, completed_at, result FROM refresh_requests
                WHERE country = ? AND category = ?
            """, (country, category)).fetchone()
        self.send_json(dict(row) if row else {}, 202 if enqueue and row["completed_at"] is None else 200)

    def banks(self, query):
        country = query.get("country", ["DE"])[0]
        if country not in COUNTRIES:
            self.send_json({"error": "Invalid country"}, 400)
            return
        with closing(connect()) as database:
            rows = database.execute("""
                SELECT name, kind, origin, source_url, recorded_at FROM banks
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
                offers.append(dict(offer, verified_at=row["verified_at"]))
        self.send_json({"offers": offers})


if __name__ == "__main__":
    with closing(connect()) as database:
        seed_providers(database, json.loads((ROOT / "sources.json").read_text()))
        seed_verified_offers(database)
    with ThreadingHTTPServer(("0.0.0.0", 8080), Handler) as server:
        print("Bank Flux is listening on port 8080")
        server.serve_forever()
