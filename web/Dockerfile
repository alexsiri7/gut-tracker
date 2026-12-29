# Built from the repository root: docker build -f web/Dockerfile .
FROM node:24-slim@sha256:57701ab7c5e907b8a28c043c4ae5dad66156fc2016bc05602f07d688cf2c0202 AS frontend
WORKDIR /frontend
COPY web/frontend/package.json web/frontend/package-lock.json ./
RUN npm ci
COPY web/frontend/ ./
RUN npm run build

FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76
COPY --from=ghcr.io/astral-sh/uv:0.13.15@sha256:9e1afff0fa28872489c48436636abdb8b81f1a7cb4ad2052e73cb28b834f0027 /uv /usr/local/bin/uv
WORKDIR /app
COPY web/backend/pyproject.toml web/backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-cache
COPY web/backend/ ./
COPY --from=frontend /frontend/dist ./static
RUN useradd --system app
USER app
CMD ["sh", "-c", "exec .venv/bin/uvicorn main:create_app --factory --host 0.0.0.0 --port ${PORT:-8000} --no-access-log"]
