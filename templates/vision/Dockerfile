FROM python:3.13.14-slim AS builder
COPY --from=ghcr.io/astral-sh/uv:0.11.22 /uv /bin/uv
ENV UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1
WORKDIR /build
COPY . .
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev --no-editable

FROM python:3.13.14-slim
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    VISION_DATA_DIR=/data \
    VISION_AUTH_MODE=oidc \
    HOME=/app
WORKDIR /app
COPY --from=builder /build/.venv /opt/venv
COPY app.py /app/app.py
RUN mkdir -p /data && chown -R 10001:10001 /app /data
USER 10001:10001
EXPOSE 8501
HEALTHCHECK --interval=15s --timeout=3s --start-period=30s \
    CMD /opt/venv/bin/python -c "from urllib.request import urlopen; urlopen('http://127.0.0.1:8501/_stcore/health', timeout=2)"
CMD ["/opt/venv/bin/python", "-m", "vision_workbench.entrypoint"]
