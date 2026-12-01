# Bank Flux

**[Open the Bank Flux website](https://jmazyar.github.io/bank-flux/)**

Compare current accounts, credit cards, and savings accounts in Australia, Canada, France, Germany, Hong Kong, Ireland, New Zealand, Singapore, Spain, Switzerland, the UK, and the US. Filter by fees or card type, estimate savings interest, and open **View details** for provider links and terms.

## Contents

- [Run locally](#run-locally)
- [Update offers](#update-offers)
  - [Use an NVIDIA GPU](#use-an-nvidia-gpu)
- [Export to GitHub Pages](#export-to-github-pages)
- [Data and configuration](#data-and-configuration)

## Run locally

```sh
# Start the web app, updater, and Ollama
docker compose --profile ai up -d --build

# Stop the stack
docker compose --profile ai down
```

Open [Bank Flux](http://localhost:8080). Deep refresh uses local Ollama and downloads its model the first time it is needed. To run the website alone, use `docker compose up -d --build web`. Stopping the stack does not delete the data in `app/ws/`.

To check container status or follow the service logs:

```sh
docker compose --profile ai ps
docker compose --profile ai logs -f
```

Press `Ctrl+C` to stop following logs; this does not stop the containers.

## Update offers

- **Quick refresh** searches comparison portals in all twelve markets and reads labeled tables directly. It runs daily and uses no AI extraction.
- **Deep refresh** also checks more unfamiliar results and uses AI when a comparison page has no readable table.

Both modes show the comparison source and check date. Unclear fields stay blank. Offer details also link to the bank’s homepage when it is known.

Discovery starts with separate keyword searches for current accounts, credit cards, and savings in each country. If the first query finds no recognized comparison page, it also tries local-language variants where configured, including French in Canada, French and Italian in Switzerland, and Chinese in Hong Kong and Singapore. The updater tries DuckDuckGo Lite and Bing RSS without a key, caches results for 24 hours, and tries up to one unfamiliar result per country in Quick refresh and two in Deep refresh. A new source is remembered locally once it provides a readable table with at least two relevant products and clearly labeled terms. A learned source is retired after two fresh reads without qualifying data. Temporary access failures do not count. If search produces no useful results, it uses configured comparison pages. Set `BRAVE_SEARCH_API_KEY` to use Brave for keyword searches. URLs that return HTTP 403 are skipped on future automatic refreshes. HTTP 429 pauses requests for at least 24 hours, or longer if the site asks. Comparison pages are cached for 24 hours. The updater reuses completed results from cached pages across restarts and waits 30 minutes before retrying failed processing. Offers expire after 48 hours by default. AI calls have a 90-second limit, adjustable with `BANK_FLUX_EXTRACT_TIMEOUT`.

### Use an NVIDIA GPU

Once Docker can access your GPU, start Bank Flux with the NVIDIA override.

```sh
docker compose -f compose.yaml -f app/compose.nvidia.yaml --profile ai up -d --build
```

Check the **PROCESSOR** column in `docker compose exec ollama ollama ps` during a refresh. See the [Ollama Docker GPU guide](https://docs.ollama.com/docker) for host setup.

## Export to GitHub Pages

With the AI profile running, Bank Flux regenerates the GitHub Pages snapshot after each completed refresh, including daily, Quick, and Deep refreshes. You can also generate a snapshot manually from the latest saved data.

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

The files in `app/ws/` are retained when you stop the stack.
