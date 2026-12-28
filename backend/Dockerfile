# BeGraphino Backend Container
# Build context: ./backend (e.g. `docker build -t begraphino-backend ./backend`)
# Note: This container becomes runnable after Kiro implements `backend/main.py`
# and the core/runtime/compiler/workloads/api modules.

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

# Copy backend source tree (becomes executable once Kiro implements backend/main.py)
COPY . /app/backend/
RUN chown -R begraphino:begraphino /app

USER begraphino

EXPOSE 8000

CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
