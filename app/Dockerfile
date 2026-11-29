FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends poppler-utils && rm -rf /var/lib/apt/lists/* \
    && useradd --system --uid 10001 app && install -d -o app /app /app/static/ws /app/static/ws/data && install -o app /dev/null /app/static/ws/data/.initialized && install -o app /dev/null /app/static/ws/.initialized
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 BANK_FLUX_DB=/app/static/ws/data/offers.sqlite
WORKDIR /app
COPY catalog.py server.py monitor.py banks.py discovery.py websearch.py workspace.py verified_offers.json ./
COPY static/ static/
COPY static/ws/ workspace-defaults/
USER app
EXPOSE 8080
CMD ["python", "server.py"]
