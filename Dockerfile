# Stage 1: build the Angular web interface.
FROM node:22-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

# Stage 2: Python API, which also serves the built web interface.
FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 STATIC_DIR=/app/static

COPY pyproject.toml README.md ./
COPY src ./src
COPY eval ./eval
RUN pip install --no-cache-dir .
COPY --from=web /web/dist/web/browser ./static

RUN useradd --create-home app
USER app

# Render (and most PaaS) set $PORT; default to 8000 locally.
EXPOSE 8000
CMD ["sh", "-c", "uvicorn nl2sql.api:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
