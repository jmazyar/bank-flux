# Bank Flux

**[Open the Bank Flux website](https://jmazyar.github.io/bank-flux/)**

Compare current accounts, credit cards, and easy-access savings in Australia, Canada, France, Germany, Hong Kong, Ireland, New Zealand, Singapore, Spain, Switzerland, the UK, and the US. Filter by fees or card type, estimate savings interest, and open **View details** for provider links and terms.

## Run locally

```sh
docker compose --profile ai up -d --build
```

Open [Bank Flux](http://localhost:8080). The updater uses local Ollama and downloads its model on first start. To run the website alone, use `docker compose up -d --build web`.

## Update offers

Click **Check for updates** to scan all twelve markets. The updater refreshes stale discovery lists and checks product terms against provider documents. Offers with unconfirmed or expired terms are hidden. Individual fields without confirmed values stay blank.

The updater runs daily by default. It reuses checks for up to six hours and refreshes discovery lists after seven days. Offers expire after 48 hours without verification.

Discovery uses official directories for Germany, Hong Kong, and the US, plus configured issuer pages across all twelve markets. Set `BRAVE_SEARCH_API_KEY` to enable additional web searches on update. Pages returning HTTP 403 or 429 pause for at least 24 hours. With Brave Search enabled, the updater can use comparison sites to find alternate official documents. Published terms still require evidence from the provider.

## Export to GitHub Pages

With the AI profile running, Bank Flux regenerates the GitHub Pages snapshot after each completed refresh, including daily checks and **Check for updates**. You can also generate a snapshot manually from the latest saved data.

```sh
docker compose run --rm --build export
```

The export includes offers that are current at export time, along with their verification dates. Country selection, filters, sorting, and the savings calculator work on GitHub Pages. The snapshot is saved locally. GitHub Pages updates after you commit and push the generated files.

The export puts `index.html` beside this README and writes the supporting files to `docs/`. Commit `index.html`, `.nojekyll`, and `docs/`. In **Settings → Pages → Deploy from a branch**, select your branch and `/ (root)`.

## Data and configuration

Bank Flux keeps its runtime data in `app/ws/` inside this project. Git ignores the runtime files.

- `app/ws/data/offers.sqlite` stores offers, check history, refresh progress, and cached extractions.
- `app/ws/config/` holds live discovery settings. Startup copies missing defaults from `app/defaults/`. Country-specific bank lists, product lists, and search caches are in `app/ws/countries/<country>/`. Logos are in `app/ws/logos/`.
- `app/ws/ollama/.ollama/` holds downloaded models and Ollama state.

Only allowlisted logo images are served from this folder. If your Linux UID or GID differs from 1000, export `BANK_FLUX_UID=$(id -u)` and `BANK_FLUX_GID=$(id -g)` before starting Compose so it can write to `app/ws/`. See [compose.yaml](compose.yaml) for other settings.

Use `docker compose --profile ai down` to stop the stack. The files stay in `app/ws/`.
