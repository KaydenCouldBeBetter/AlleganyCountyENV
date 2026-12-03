# Production images (Phase 7, docs/session-11-deployment.md), built by compose.production.yml.
# app:   the web app (Gunicorn) and the import worker, one image with different commands.
# caddy: Caddy with the collected static files and deploy/Caddyfile.
# Base images are pinned by digest (checked Dec 2, 2026); update the digest and the comment together.

# python:3.14-slim-trixie, Python 3.14.10 (the version the project is developed and tested on)
FROM docker.io/library/python:3.14-slim-trixie@sha256:f57c4c23b985d95deea5bc5249e2f9c8a512b4cc9d5d3fd31900cbd2f5f0a604 AS app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DJANGO_SETTINGS_MODULE=config.settings

# GeoDjango needs the GDAL, GEOS and PROJ libraries (README, "Set up from a clean checkout").
RUN apt-get update \
 && apt-get upgrade -y \
 && apt-get install -y --no-install-recommends libgdal36 libgeos-c1t64 libproj25 \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
# Every package is pinned with its hashes, and only published wheels are used: nothing is compiled here.
RUN pip install --require-hashes --only-binary=:all: -r requirements.txt \
 && python -m pip uninstall -y pip \
 && rm -rf /usr/local/lib/python3.14/ensurepip

COPY . .
# Static files with hashed names. The settings need production values to load; these exist only during this step,
# and nothing here touches a database or sends mail.
RUN DJANGO_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(50))')" \
    DJANGO_ALLOWED_HOSTS=build DJANGO_SMTP_HOST=build DJANGO_FROM_EMAIL=build@localhost \
    python manage.py collectstatic --noinput --verbosity 0

# Not root, and the code is read-only to it.
RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin app
USER app
EXPOSE 8000
CMD ["gunicorn", "--config", "deploy/gunicorn.conf.py", "config.wsgi"]

# Rebuild the same Caddy release with the patched x/net module (GO-2026-6860).
FROM docker.io/library/caddy:builder-alpine@sha256:29f98311e17e583811355fa62cc080f71d6f3aa19cf09a9e1494d30579f8bebf AS caddy-builder
RUN xcaddy build v2.11.9 --replace golang.org/x/net=golang.org/x/net@v0.62.0 \
    --replace golang.org/x/crypto=golang.org/x/crypto@v0.59.0 \
    --replace go.opentelemetry.io/otel=go.opentelemetry.io/otel@v1.47.0 \
    --replace go.opentelemetry.io/otel/metric=go.opentelemetry.io/otel/metric@v1.47.0 \
    --replace go.opentelemetry.io/otel/trace=go.opentelemetry.io/otel/trace@v1.47.0 \
    --replace go.opentelemetry.io/otel/sdk=go.opentelemetry.io/otel/sdk@v1.47.0 \
    --replace go.opentelemetry.io/otel/sdk/log=go.opentelemetry.io/otel/sdk/log@v1.47.0

# caddy:2-alpine, Caddy 2.11.9
FROM docker.io/library/caddy:2-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0 AS caddy
RUN apk upgrade --no-cache
COPY --from=caddy-builder /usr/bin/caddy /usr/bin/caddy
# Port 8080 needs no capability; file capabilities conflict with cap_drop: ALL.
RUN setcap -r /usr/bin/caddy
COPY --from=app /app/staticfiles /srv/static
COPY deploy/Caddyfile /etc/caddy/Caddyfile
# Not root: it listens on 8080, so it needs no privilege, and keeps nothing (admin off, no certificates here).
ENV XDG_DATA_HOME=/tmp/caddy XDG_CONFIG_HOME=/tmp/caddy
USER 10001
EXPOSE 8080
