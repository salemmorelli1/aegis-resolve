FROM python:3.12-slim AS build
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1
WORKDIR /build
COPY pyproject.toml README.md ./
COPY src/ ./src/
RUN python -m venv /opt/venv && /opt/venv/bin/python -m pip install .

FROM python:3.12-slim AS runtime
ENV PATH="/opt/venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 AEGIS_DB=/data/aegis.sqlite3
COPY --from=build /opt/venv /opt/venv
RUN groupadd --gid 10001 aegis && useradd --uid 10001 --gid aegis --no-create-home --shell /usr/sbin/nologin aegis \
    && mkdir -p /data && chown aegis:aegis /data
WORKDIR /app
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=4s --start-period=10s --retries=4 \
  CMD ["python","-c","import urllib.request as u; u.urlopen('http://127.0.0.1:8000/healthz',timeout=3).close()"]
CMD ["uvicorn","aegis_resolve.api.main:app","--host","0.0.0.0","--port","8000"]
