FROM python:3.13-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /app

COPY backend/pyproject.toml backend/uv.lock ./

RUN uv sync --frozen --no-dev

COPY backend/app ./app
COPY tests/bench-search /bench

ENV PYTHONPATH=/app

CMD ["/app/.venv/bin/python", "/bench/bench.py"]
