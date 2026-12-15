# One image, two jobs. The web app and the worker run the same code with
# different commands, so there is only ever one image to build and one set of
# dependencies to keep straight.
#
# Two stages: the builder installs dependencies, the runtime copies the
# finished virtualenv across. Build tools stay out of the final image, which
# keeps it small -- it matters on a laptop.

# ---------------------------------------------------------------------------
# Stage 1: build the virtualenv
# ---------------------------------------------------------------------------
FROM python:3.12-slim AS builder

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

# Most of our dependencies ship prebuilt wheels. gcc is here for the ones that
# occasionally do not on a slim base, and it does not reach the final image.
RUN apt-get update \
    && apt-get install -y --no-install-recommends gcc libpq-dev \
    && rm -rf /var/lib/apt/lists/*

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Dependencies are installed from pyproject.toml alone, before the source is
# copied. Docker then caches this layer, so editing a Python file rebuilds in
# seconds instead of reinstalling everything.
WORKDIR /build
COPY pyproject.toml ./
RUN mkdir -p app && touch app/__init__.py README.md \
    && pip install --upgrade pip \
    && pip install .

# ---------------------------------------------------------------------------
# Stage 2: the image that actually runs
# ---------------------------------------------------------------------------
FROM python:3.12-slim AS runtime

# tzdata: without it, zoneinfo cannot find Asia/Karachi and every scheduled
# job and every displayed time is wrong.
RUN apt-get update \
    && apt-get install -y --no-install-recommends tzdata \
    && rm -rf /var/lib/apt/lists/*

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

COPY --from=builder /opt/venv /opt/venv

# Run as a normal user, not root. If anything we fetch from the internet ever
# gets a foothold, it should not own the container.
RUN useradd --create-home --uid 1000 marketgrind
WORKDIR /srv/marketgrind

COPY --chown=marketgrind:marketgrind alembic.ini pyproject.toml ./
COPY --chown=marketgrind:marketgrind alembic ./alembic
COPY --chown=marketgrind:marketgrind app ./app
# The source list. The collector reads config/sources.yaml at runtime, so
# without this the worker starts, finds no sources, and collects nothing --
# with no error, because an empty list is not an error.
COPY --chown=marketgrind:marketgrind config ./config

USER marketgrind

EXPOSE 8000

# Default command is the web app; docker-compose overrides it for the worker.
# --proxy-headers: the reverse proxy in front of this container is the only
# thing that reaches it, and it writes the real client address and scheme
# into X-Forwarded-*; without this every sign-in attempt looks like it came
# from the proxy, and the throttle in app/ratelimit.py counts them all as one.
# --forwarded-allow-ips="*" is safe only because the port is not published
# beyond the proxy (see docker-compose.yml).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
