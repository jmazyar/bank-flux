import json
import time
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from catalog import COUNTRIES, FIELDS, ROOT, connect, eligible, seed_reviewed_offers

ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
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

    def offers(self, query):
        country = query.get("country", ["DE"])[0]
        category = query.get("category", ["checking"])[0]
        if country not in COUNTRIES or category not in FIELDS:
            self.send_json({"error": "Invalid country or category"}, 400)
            return
        with closing(connect()) as database:
            rows = database.execute(
                """SELECT offers.payload, offers.verified_at, checks.status AS source_status
                FROM offers LEFT JOIN checks ON checks.source_id = offers.id
                WHERE offers.country = ? AND offers.category = ? ORDER BY offers.id""",
                (country, category),
            ).fetchall()
        offers = []
        for row in rows:
            offer = json.loads(row["payload"])
            if eligible(category, offer["terms"]):
                offers.append(dict(offer, verified_at=row["verified_at"], source_status=row["source_status"]))
        self.send_json({"offers": offers})


if __name__ == "__main__":
    with closing(connect()) as database:
        seed_reviewed_offers(database)
    with ThreadingHTTPServer(("0.0.0.0", 8080), Handler) as server:
        print("Bank Flux is listening on port 8080")
        server.serve_forever()
