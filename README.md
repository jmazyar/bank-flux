# Bank Flux

Bank Flux compares current accounts, credit, charge and debit cards, and easy-access savings across Germany, the UK, the US, France, Canada, Singapore and Hong Kong. Each comparison has its own table, with search, category-specific sorting and local-currency amounts. The savings table estimates interest for a chosen balance and period.

## Run with Docker Compose

```sh
docker compose up -d --build
```

Open [http://localhost:8080](http://localhost:8080). The catalog starts with 34 real offers across all seven markets, checked against provider terms on 29 November 2026. Each offer includes its provider source and verification date. Select **Check for updates** to queue a fresh check for the active country and category. The AI updater processes the queue when running. While a check is pending, the calculator uses the latest reviewed rates.

## Data storage

Published offers, source check results, AI review proposals and queued refresh requests are stored in SQLite at `/data/offers.sqlite` in the Docker `comparisons` volume. With the default project name, Docker calls that volume `bank-flux_comparisons`. It survives rebuilds and normal stops. The bundled `app/reviewed_offers.json` file seeds missing records at startup. Existing records in SQLite take precedence. The provider list is in `app/sources.json`. Savings calculator inputs stay in the browser while the page is open.

## Enable scheduled AI checks

```sh
docker compose --profile ai up -d --build
docker compose logs -f updater
```

Compose runs the web server, updater and an internal Ollama service. The updater downloads the configured model on first startup and checks each source on startup and every 24 hours by default. The first model download is required for AI checks. SQLite offers, review history and the model cache persist in Compose volumes. No hosted API key is required.

The editable [sources.json](app/sources.json) contains starter provider documents for each country and category, including the sources for reviewed offers in all seven markets. Add provider URLs to broaden coverage. Keep each source ID unique and stable. The worker reads text from HTML and text-based PDFs. JavaScript-only pages, blocked pages and scanned PDFs may require a different provider document. The monitor checks configured URLs and does not discover providers.

The model proposes structured terms with a verbatim supporting excerpt for each value. The worker validates the schema, required fields and existence of each excerpt. New offers and changed proposals require a reviewer to confirm that the excerpt supports the proposed value and that the complete provider terms apply to the named product. Unchanged approved documents can refresh the verification date automatically. Failed checks and pending changes leave the last reviewed offer visible with its check status in **View details**.

```sh
docker compose exec web python monitor.py status
docker compose exec web python monitor.py queue
docker compose exec web python monitor.py approve 1
docker compose exec web python monitor.py reject 2
```

The current-account table includes all reviewed offers by default. Filter by no monthly fee, a waivable fee or a fixed fee. Displayed fees are standard charges before waivers. An approved savings account appears only when the provider confirms easy access. For a targeted check, start the AI profile and run:

```sh
docker compose exec updater python monitor.py scan --source de-n26-standard
```

| Setting | Default |
| --- | --- |
| `BANK_FLUX_BIND` | `127.0.0.1` |
| `BANK_FLUX_PORT` | `8080` |
| `BANK_FLUX_MODEL` | `qwen2.5:3b` |
| `BANK_FLUX_INTERVAL` | `86400` seconds |

Set overrides in your shell or save them in `app/.env` and use `docker compose --env-file app/.env`. Stop the app with `docker compose --profile ai down`. Named volumes survive a normal stop.
