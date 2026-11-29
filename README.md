# Bank Flux

Compare current accounts, credit cards, and easy-access savings in Australia, Canada, France, Germany, Hong Kong, Ireland, New Zealand, Singapore, Spain, Switzerland, the UK, and the US. Filter by fees or card type, estimate savings interest, and open **View details** for provider links and terms.

## Run locally

```sh
docker compose --profile ai up -d --build
```

Open [Bank Flux](http://localhost:8080). The updater uses local Ollama and downloads its model on first start. To run the website alone, use `docker compose up -d --build web`.

## Update offers

Click **Check for updates** to scan all twelve markets. The updater refreshes stale discovery lists and checks product terms against provider documents. Offers with unconfirmed or expired terms are hidden. Individual fields without confirmed values stay blank.

The updater runs daily by default. It reuses checks for up to six hours and refreshes discovery lists after seven days. Offers expire after 48 hours without verification.

Discovery uses official directories for Germany, Hong Kong, and the US, plus configured issuer pages across all twelve markets. Set `BRAVE_SEARCH_API_KEY` to enable additional web searches on update.

## Data and configuration

- `comparisons` stores offers, check history, and cached extractions in `/app/static/ws/data/offers.sqlite`.
- `ws` stores private discovery settings, bank and product lists, and logos under `/app/static/ws`. Startup copies missing defaults from [app/static/ws](app/static/ws). Edit the files in the volume to change live sources.
- `models` stores Ollama’s downloaded models under `/app/static/ws/ollama` in the Ollama container.

The website serves allowlisted logo images. Database files, model files, and discovery settings are private.

Set overrides in your shell, or use `docker compose --env-file app/.env` with your Compose command. See [compose.yaml](compose.yaml) for settings.

Stop with `docker compose stop` or `docker compose --profile ai down`. Offers and cached data survive stopping Docker and starting it again. Running `down -v` or manually removing the volumes deletes that data.
