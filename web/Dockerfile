# Built from the repository root: docker build -f web/Dockerfile .
FROM node:24-slim AS frontend
WORKDIR /frontend
COPY web/frontend/package.json web/frontend/package-lock.json ./
RUN npm ci
COPY web/frontend/ ./
RUN npm run build

FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.15 /uv /usr/local/bin/uv
WORKDIR /app
COPY web/backend/pyproject.toml web/backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-cache
COPY web/backend/ ./
COPY --from=frontend /frontend/dist ./static
RUN useradd --system app
USER app
# Only the proxy that ends TLS reaches this. Its headers give the app's own https address.
CMD ["sh", "-c", "exec .venv/bin/uvicorn main:create_app --factory --host 0.0.0.0 --port ${PORT:-8000} --forwarded-allow-ips='*'"]
