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

The updater runs daily by default. Routine checks reuse verified terms for unchanged documents and leave optional fields blank when there is no evidence. Set `BANK_FLUX_DEEP_RESEARCH=1` on the updater to look for missing optional fields during **Check for updates**. It reuses checks for up to six hours and refreshes discovery lists after seven days. Offers expire after 48 hours without verification.

Discovery checks configured comparison pages and issuer pages in all twelve markets, plus official directories in Germany, Hong Kong, and the US. Comparison links are cached for 24 hours. No API key is required. Set `BRAVE_SEARCH_API_KEY` to add broader web search. Pages that return HTTP 403 or 429 pause for at least 24 hours. Comparison sites supply links and candidate terms from readable table rows. Matching credit card fees can be verified without AI when both sources state the fee explicitly. Published terms still require evidence from the provider. Each AI extraction gets 90 seconds by default. Set `BANK_FLUX_EXTRACT_TIMEOUT` to change that limit.

### Use an NVIDIA GPU

Once Docker can access your GPU, start Bank Flux with the NVIDIA override.

```sh
docker compose -f compose.yaml -f app/compose.nvidia.yaml --profile ai up -d --build
```

Check the **PROCESSOR** column in `docker compose exec ollama ollama ps` during a refresh. See the [Ollama Docker GPU guide](https://docs.ollama.com/docker) for host setup.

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
