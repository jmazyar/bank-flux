FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends poppler-utils && rm -rf /var/lib/apt/lists/* \
    && useradd --system --uid 10001 app && install -d -o app /app/ws
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY catalog.py server.py export.py monitor.py banks.py discovery.py websearch.py workspace.py verified_offers.json ./
COPY static/ static/
COPY defaults/ defaults/
USER app
EXPOSE 8080
CMD ["python", "server.py"]
