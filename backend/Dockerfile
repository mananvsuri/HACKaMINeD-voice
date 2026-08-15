# API-only image. Use this when the frontend is hosted separately
# (Vercel/Netlify/Render static site). For a single-service deploy that also
# serves the React bundle, build the Dockerfile in the repository root instead.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8000 \
    DATA_DIR=/data

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . ./

# Run as a non-root user, but keep the SQLite directory writable.
RUN useradd --create-home --uid 10001 appuser \
    && mkdir -p "$DATA_DIR" \
    && chown -R appuser:appuser "$DATA_DIR" /app
USER appuser

EXPOSE 8000

CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}"]
