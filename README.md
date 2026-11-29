# Bank Flux

Compare current accounts, credit cards, and easy-access savings in Germany, France, the UK, the US, Canada, Singapore, and Hong Kong. Filter by fees or card type, estimate savings interest, and open **View details** for provider links and terms.

## Run locally

```sh
docker compose --profile ai up -d --build
```

Open [Bank Flux](http://localhost:8080). The updater uses local Ollama and downloads its model on first start. To run the website alone, use `docker compose up -d --build web`.

## Update offers

Click **Check for updates** to scan all seven markets. The updater refreshes stale discovery lists and checks product terms against provider documents. Offers with unconfirmed or expired terms are hidden. Individual fields without confirmed values stay blank.

The updater runs daily by default. It reuses checks for up to six hours and refreshes discovery lists after seven days. Offers expire after 48 hours without verification.

Discovery uses official directories for Germany, Hong Kong, and the US, plus configured issuer pages across all seven markets. Set `BRAVE_SEARCH_API_KEY` to enable additional web searches on update.

## Data and configuration

- `comparisons` stores offers, check history, and cached extractions in `/data/offers.sqlite`.
- `ws` stores private discovery settings, bank and product lists, and logos under `/app/static/ws`. Startup copies missing defaults from [app/static/ws](app/static/ws). Edit the files in the volume to change live sources.
- `models` stores Ollama’s downloaded models.

Set overrides in your shell, or use `docker compose --env-file app/.env` with your Compose command. See [compose.yaml](compose.yaml) for settings.

Stop with `docker compose --profile ai down`. The named volumes keep their data.
