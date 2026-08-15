# Single-service image: FastAPI serves the API and the compiled React bundle
# from one origin, so there is no cross-origin config and no build-time backend
# URL to manage. Deployable as-is on Render, Railway, Fly.io, Cloud Run, etc.
#
#   docker build -t hackamined .
#   docker run -p 8000:8000 -e GROQ_API_KEY=sk-... hackamined

# ---- Stage 1: build the frontend ----
FROM node:22-slim AS frontend

WORKDIR /app/frontend

COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend/ ./
# Relative base URL: the API is served from the same origin as the UI.
ENV VITE_API_URL=/api
RUN npm run build

# ---- Stage 2: runtime ----
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8000 \
    DATA_DIR=/data

WORKDIR /app

COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ ./

# main.py picks this up automatically and serves it with an SPA fallback.
COPY --from=frontend /app/frontend/dist ./static

RUN useradd --create-home --uid 10001 appuser \
    && mkdir -p "$DATA_DIR" \
    && chown -R appuser:appuser "$DATA_DIR" /app
USER appuser

EXPOSE 8000

CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}"]
