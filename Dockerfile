# The application image, used by the web app, worker, beat, migrations and seeder.
FROM node:22-alpine AS assets
WORKDIR /assets
RUN npm install --no-save --no-audit --no-fund bootstrap@5.3.3 htmx.org@2.0.4 line-awesome@1.3.0 @fontsource/ibm-plex-sans@5.1.0 \
 && mkdir -p vendor/bootstrap/css vendor/bootstrap/js vendor/htmx vendor/line-awesome vendor/plex \
 && cp node_modules/@fontsource/ibm-plex-sans/files/ibm-plex-sans-latin-[456]00-normal.woff2 vendor/plex/ \
 && cp node_modules/bootstrap/dist/css/bootstrap.min.css* vendor/bootstrap/css/ \
 && cp node_modules/bootstrap/dist/js/bootstrap.bundle.min.js* vendor/bootstrap/js/ \
 && cp node_modules/htmx.org/dist/htmx.min.js vendor/htmx/ \
 && cp -r node_modules/line-awesome/dist/line-awesome/css node_modules/line-awesome/dist/line-awesome/fonts vendor/line-awesome/

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN useradd --uid 10001 --no-create-home app

COPY shared /srv/shared
COPY application /srv/application
# Editable installs keep templates, styles and migrations where the code expects them.
RUN pip install -e /srv/shared/ui_kit -e /srv/shared/service_kit -e /srv/shared/ai_kit -e /srv/application
COPY --from=assets /assets/vendor /srv/application/app/vendor

WORKDIR /srv/application
USER app
EXPOSE 8000
CMD ["uvicorn", "--factory", "app.main:build", "--host", "0.0.0.0", "--port", "8000", "--no-server-header"]
