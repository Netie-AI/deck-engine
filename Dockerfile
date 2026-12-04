# syntax=docker/dockerfile:1
# ghcr.io/netie-ai/deck-engine
# Multi-stage, pinned base, non-root, env-only config. No secrets and no .env.
# Publish is a separate CI step and stays off until the repo variable PUBLISH_IMAGE is 1.

ARG PYTHON_IMAGE=python:3.13-slim-bookworm@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3

FROM ${PYTHON_IMAGE} AS build

ENV PYTHONDONTWRITEBYTECODE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_ROOT_USER_ACTION=ignore

WORKDIR /src
COPY requirements.txt .
# pytest is a dev tool. The runtime image does not install it.
RUN grep -Eiv '^pytest([=<>[:space:]]|$)' requirements.txt > /tmp/runtime-requirements.txt \
    && pip wheel --no-cache-dir --wheel-dir /wheels -r /tmp/runtime-requirements.txt

FROM ${PYTHON_IMAGE} AS runtime

# NAS host mounts expect this uid and gid. Override with --build-arg.
ARG APP_UID=1200
ARG APP_GID=1200

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_ROOT_USER_ACTION=ignore \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    DECK_ENGINE_HOST=0.0.0.0 \
    DECK_ENGINE_PORT=8790 \
    DECK_STUDIO_CLI_OFF=1 \
    DECK_ENGINE_ASSETS=/app/assets \
    DECK_ENGINE_CHROMIUM_ARGS="--disable-dev-shm-usage --no-sandbox --disable-gpu" \
    HOME=/home/deck

COPY --from=build /wheels /wheels
COPY --from=build /tmp/runtime-requirements.txt /tmp/runtime-requirements.txt
# libatomic1 has to be present before the Playwright driver (node) will start.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libatomic1 \
    && pip install --no-cache-dir --no-index --find-links=/wheels -r /tmp/runtime-requirements.txt \
    && rm -rf /wheels /tmp/runtime-requirements.txt \
    && python -m playwright install-deps chromium \
    && apt-get install -y --no-install-recommends fontconfig fonts-noto-cjk fonts-liberation \
    && rm -rf /var/lib/apt/lists/* \
    && mkdir -p /ms-playwright \
    && python -m playwright install chromium \
    && chmod -R a+rX /ms-playwright

WORKDIR /app
COPY deck_engine ./deck_engine
COPY assets/README.md ./assets/README.md
COPY docker/entrypoint.sh /entrypoint.sh
COPY docker/fonts.conf /etc/fonts/conf.d/65-deck-engine-cjk.conf

RUN groupadd --gid ${APP_GID} deck \
    && useradd --create-home --uid ${APP_UID} --gid ${APP_GID} --shell /usr/sbin/nologin deck \
    && chown -R ${APP_UID}:${APP_GID} /app /home/deck \
    && chmod 755 /entrypoint.sh \
    && fc-cache -f

USER deck
EXPOSE 8790

HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=3 \
    CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('DECK_ENGINE_PORT','8790')+'/health', timeout=2)"

ENTRYPOINT ["/entrypoint.sh"]
