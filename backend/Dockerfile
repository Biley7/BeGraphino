# BeGraphino Backend Container
# Build context: ./backend (e.g. `docker build -t begraphino-backend ./backend`).
# The source is copied to /app/backend so `backend.main:app` imports from WORKDIR /app;
# backend/fixtures/ (prewarmed compile session) is included and hydrated at startup.
# backend/.dockerignore keeps .env, SQLite files and caches out of the image.

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Create non-root runtime user
RUN groupadd --system begraphino && useradd --system --gid begraphino --create-home begraphino

# Install dependencies first for layer caching
COPY pyproject.toml /app/backend/pyproject.toml
RUN pip install --upgrade pip && pip install /app/backend

# Copy backend source tree (including fixtures/)
COPY . /app/backend/
RUN chown -R begraphino:begraphino /app

USER begraphino

EXPOSE 8000

# Render/Fly inject $PORT; default 8000 for local `docker run -p 8000:8000`.
CMD ["sh", "-c", "uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
