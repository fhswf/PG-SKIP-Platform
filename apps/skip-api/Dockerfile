FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV UV_LINK_MODE=copy

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/
# Helm installiert die App-Charts (applications/provisioner.py); Version wie lokal.
COPY --from=alpine/helm:4.3.1 /usr/bin/helm /usr/local/bin/helm

WORKDIR /app

# Build-Kontext ist die Repo-Wurzel: templates/ wird als Template-Katalog
# eingebaut (/app/templates, Quelle "builtin" im Helm-Chart).
COPY . .
RUN test -n "$(find templates -mindepth 2 -maxdepth 2 -name template.yaml)"

RUN uv sync --frozen --package skip-api

EXPOSE 8000

CMD ["uv", "run", "--frozen", "--package", "skip-api", "skip-api", "--host", "0.0.0.0", "--port", "8000"]
