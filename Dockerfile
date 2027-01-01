# Build stage: install the exact dependency versions from uv.lock into a virtualenv.
FROM python:3.15.3-slim-trixie AS build
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_PYTHON=/usr/local/bin/python3
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# Runtime stage: no uv, just the virtualenv and the app; the app runs as uid 10001 (see docker-entrypoint.sh).
FROM python:3.15.3-slim-trixie
RUN useradd --system --uid 10001 --user-group --home-dir /nonexistent --no-create-home --shell /usr/sbin/nologin mate \
    && mkdir -p /data && chown 10001:10001 /data && chmod 700 /data
# Nothing in the runtime installs packages: the app runs from the virtualenv built by uv. The base image's
# pip vendors setuptools 70.3.0 (CVE-2025-47273, flagged by image scanners), so drop pip and its bundled
# wheel instead of carrying a copy that is never used.
RUN rm -rf /usr/local/lib/python*/site-packages/pip /usr/local/lib/python*/site-packages/pip-*.dist-info \
           /usr/local/lib/python*/ensurepip /usr/local/bin/pip /usr/local/bin/pip3 /usr/local/bin/pip3.*
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
COPY skoda_mate ./skoda_mate
# The release this image is built for (docker-publish.yml passes the tag's version): /health and the dashboard report it,
# even when the release didn't bump skoda_mate/__init__.py. A local build without it reports the source version.
ARG VERSION=""
RUN case "$VERSION" in \
      "") ;; \
      *[!0-9A-Za-z.+-]*) echo "VERSION must look like 1.2.3 (got: $VERSION)" >&2; exit 1 ;; \
      *) printf '%s\n' "$VERSION" > skoda_mate/BUILD_VERSION ;; \
    esac
COPY --chmod=755 docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
ENV PATH=/app/.venv/bin:$PATH PYTHONPATH=/app DB_PATH=/data/skoda_mate.db PYTHONUNBUFFERED=1
VOLUME /data
EXPOSE 8080
HEALTHCHECK CMD python -c "import urllib.request as u;u.urlopen('http://localhost:8080/health')"
ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]
CMD ["uvicorn", "--factory", "skoda_mate.web:app", "--host", "0.0.0.0", "--port", "8080"]
