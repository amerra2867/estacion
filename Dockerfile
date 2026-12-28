# syntax=docker/dockerfile:1
# Estacion bar container — stdlib-only runtime, packaged wheel install.
FROM python:3.12-slim AS build
WORKDIR /src
COPY pyproject.toml README.md LICENSE ./
COPY estacion ./estacion
COPY scripts ./scripts
RUN pip wheel --no-cache-dir --no-deps --wheel-dir /wheels .

FROM python:3.12-slim
LABEL org.opencontainers.image.title="estacion-bar" \
      org.opencontainers.image.licenses="MIT"
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080 \
    ESTACION_DATA_DIR=/data \
    ESTACION_BIND_HOST=0.0.0.0
RUN groupadd --system --gid 10001 estacion \
    && useradd --system --uid 10001 --gid estacion --home-dir /data --shell /usr/sbin/nologin estacion \
    && mkdir -p /data \
    && chown estacion:estacion /data
COPY --from=build /wheels/*.whl /tmp/
RUN pip install --no-cache-dir /tmp/*.whl && rm -f /tmp/*.whl
USER estacion
WORKDIR /data
VOLUME ["/data"]
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/health' % os.environ.get('PORT', '8080'), timeout=3)"
ENTRYPOINT ["estacion"]
