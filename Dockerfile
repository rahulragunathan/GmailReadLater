# Gmail Read Later — Cloud Run container
FROM python:3.14-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Run as an unprivileged user, not root
RUN useradd --create-home --uid 1000 appuser && chown -R appuser /app
USER appuser

ENV PYTHONUNBUFFERED=1
# Tells Config what gunicorn binds below, so any container run counts as
# internet-facing and refuses to start without ALLOWED_USER_EMAIL.
ENV HOST=0.0.0.0

# Cloud Run injects PORT (defaults to 8080). Single worker keeps the
# in-memory caches coherent (max-instances=1 does the same across
# instances); threads handle concurrent requests via the per-request
# thread-safe Gmail transport.
CMD exec gunicorn --bind 0.0.0.0:${PORT:-8080} --workers 1 --threads 8 \
    --timeout 120 app:app
