# Gmail Read Later — Cloud Run container

# uv installs the runtime packages; a named stage so Dependabot updates its tag.
FROM ghcr.io/astral-sh/uv:0.13.13 AS uv

FROM python:3.14-slim

WORKDIR /app

# Install exactly what uv.lock records, hashes checked, without the dev
# group. --locked fails the build if uv.lock no longer matches pyproject.toml.
# The venv lives outside /app so `COPY . .` can never overlay it, and uv uses
# the base image's Python rather than downloading one.
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON_DOWNLOADS=never \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-cache
ENV PATH="/opt/venv/bin:$PATH"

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
