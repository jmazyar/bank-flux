import fcntl
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from shutil import copyfile

from catalog import COUNTRIES, FIELDS
from server import ASSETS, public_offers
from workspace import ROOT, database_path, workspace, write_json

PUBLIC_FIELDS = {
    "bank", "bank_logo", "bank_website", "evidence", "evidence_urls", "name",
    "note", "references", "terms", "url", "verified_at", "verification_source",
}


def export(site_root):
    with (workspace() / ".export.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        write_site(site_root)


def write_site(site_root):
    output = site_root / "docs"
    db_url = database_path().resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(db_url, uri=True)) as database:
        database.row_factory = sqlite3.Row
        database.execute("BEGIN")
        offers = {
            country: {
                category: [
                    {key: value for key, value in offer.items() if key in PUBLIC_FIELDS}
                    for offer in public_offers(database, country, category)
                ]
                for category in FIELDS
            }
            for country in COUNTRIES
        }

    output.mkdir(parents=True, exist_ok=True)
    logos = workspace() / "logos"
    count = 0
    for categories in offers.values():
        for rows in categories.values():
            count += len(rows)
            for offer in rows:
                url = offer.get("bank_logo")
                if not url:
                    continue
                source, _ = ASSETS[url]
                if not source.is_file() or source.resolve().parent != logos.resolve():
                    offer["bank_logo"] = None
                    continue
                target = output / "logos" / source.name
                target.parent.mkdir(exist_ok=True)
                copyfile(source, target)
                offer["bank_logo"] = f"./docs/logos/{source.name}"

    static = ROOT / "static"
    for filename in ("app.js", "styles.css", "favicon.png"):
        copyfile(static / filename, output / filename)
    html = (static / "index.html").read_text(encoding="utf-8")
    html = html.replace("<html ", '<html data-mode="snapshot" ', 1)
    html = html.replace('id="refresh-controls">', 'id="refresh-controls" hidden>', 1)
    for filename in ("app.js", "styles.css", "favicon.png"):
        html = html.replace(f'"./{filename}"', f'"./docs/{filename}"')
    (site_root / "index.html").write_text(html, encoding="utf-8")
    (site_root / ".nojekyll").touch()
    write_json(output / "offers.json", {
        "exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "markets": COUNTRIES,
        "offers": offers,
    })
    print(f"Exported {count} current offers across {len(COUNTRIES)} markets.")


if __name__ == "__main__":
    try:
        export(Path("/output"))
    except sqlite3.Error as error:
        raise SystemExit(f"Could not export offers. Start Bank Flux to initialize its database first. {error}")
