FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends poppler-utils && rm -rf /var/lib/apt/lists/* \
    && useradd --system --uid 10001 app && install -d -o app /app /data && install -o app /dev/null /data/.initialized
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 BANK_FLUX_DB=/data/offers.sqlite
WORKDIR /app
COPY catalog.py server.py monitor.py banks.py sources.json verified_offers.json ./
COPY static/ static/
USER app
EXPOSE 8080
CMD ["python", "server.py"]
