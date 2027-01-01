FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HUB_PORT=8801

# Install minimal runtime OS libraries (PostgreSQL client libs, healthcheck curl, tzdata)
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    libpq5 \
    tzdata \
    && rm -rf /var/lib/apt/lists/*

# Create unprivileged application user
RUN groupadd --gid 1000 licensehub \
    && useradd --uid 1000 --gid licensehub --shell /usr/sbin/nologin --create-home licensehub

WORKDIR /app

# Install Python dependencies first for better layer caching
COPY requirements/ requirements/
RUN pip install --no-cache-dir -r requirements/prod.txt

# Copy application source (secrets, .env, keys are excluded via .dockerignore)
COPY --chown=licensehub:licensehub manage.py pytest.ini ./
COPY --chown=licensehub:licensehub config/ config/
COPY --chown=licensehub:licensehub apps/ apps/
COPY --chown=licensehub:licensehub templates/ templates/

RUN mkdir -p /app/staticfiles /app/media \
    && chown -R licensehub:licensehub /app/staticfiles /app/media

USER licensehub

EXPOSE 8801

CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8801", "--workers", "3", "--timeout", "60", "--access-logfile", "-", "--error-logfile", "-"]
