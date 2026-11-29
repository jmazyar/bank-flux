# Bank Flux

Bank Flux compares current accounts, credit, charge and debit cards, and easy-access savings across Germany, the UK, the US, France, Canada, Singapore and Hong Kong. Use the checkboxes to filter by monthly fee, card type or fee-free purchases. The first purchase column shows euro transactions in the EU/EEA for Germany and France, and domestic transactions in the local currency elsewhere. Foreign-currency purchases have their own column. Displayed fees are standard charges before waivers. The savings calculator estimates interest before tax.

## Run with Docker Compose

```sh
docker compose --profile ai up -d --build
```

Open [http://localhost:8080](http://localhost:8080). The bundled catalog contains offers verified against provider documents on 29 November 2026. Each live row links to its source and shows when it was last verified. Select **Check for updates** to queue another check for the active country and category.

The updater checks configured providers on startup and every 24 hours by default. Where a source has explicit confirmation excerpts, the worker verifies the existing terms against that text. For other sources it uses local Ollama to extract offer terms and validates the supporting excerpts and required numbers before publication. Updates are published automatically when the check succeeds. Unconfirmed offers are hidden, and records are excluded after 48 hours without verification by default. The calculator uses currently verified rows only.

The [provider list](app/sources.json) is editable. Add official product pages or fee documents to expand coverage, and keep each source ID stable. The updater reads HTML and text-based PDFs. Script-only pages, blocked requests, scanned PDFs and ambiguous documents can leave gaps. Keep the AI profile running for ongoing checks. The first start downloads the model. A web-only start is available with `docker compose up -d --build web`.

```sh
docker compose exec web python monitor.py status
docker compose exec updater python monitor.py scan --source de-n26-standard
```

## Bank directory and product discovery

The updater saves a country’s institution directory before the scheduled product scan. Germany uses the Bundesbank’s current routing-code CSV and Hong Kong uses the HKMA register of authorized institutions. The other markets currently list product providers saved from the source catalog. Directory entries do not imply that an institution offers a retail product. Browse the saved records at [the bank directory API](http://localhost:8080/api/banks?country=DE).

Comparison sites such as Finanzfluss help identify products to add to `app/sources.json`. The product source points to the issuer’s page or tariff for fee checks. The updater rechecks configured documents and does not search the open web for new products. To refresh only the institution lists, run `docker compose exec web python banks.py`.

## Data storage

Bank directory entries, offers, source check results and refresh requests are stored in SQLite at `/data/offers.sqlite` in Docker's `bank-flux_comparisons` volume. The database survives rebuilds and normal stops. The bundled [verified offers](app/verified_offers.json) seed missing records at startup using their original verification dates. The model cache is stored in a separate Docker volume. Calculator inputs stay in the browser.

| Setting | Default |
| --- | --- |
| `BANK_FLUX_BIND` | `127.0.0.1` |
| `BANK_FLUX_PORT` | `8080` |
| `BANK_FLUX_MODEL` | `qwen2.5:3b` |
| `BANK_FLUX_INTERVAL` | `86400` seconds |
| `BANK_FLUX_FRESHNESS_HOURS` | `48` hours |

Set overrides in your shell or save them in `app/.env` and use `docker compose --env-file app/.env`. Stop the app with `docker compose --profile ai down`. Named volumes survive a normal stop.
