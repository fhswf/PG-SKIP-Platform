FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV UV_LINK_MODE=copy

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

WORKDIR /app

COPY . .

RUN uv sync --frozen --package skip-controller

CMD ["uv", "run", "--frozen", "--no-sync", "--package", "skip-controller", \
     "kopf", "run", "-m", "skip_controller.main", "--standalone", "--all-namespaces"]
