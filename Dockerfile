FROM python:3.14-alpine@sha256:9d944bbbe74e157fd2489f44c5217fdf29c5edde90a11f1a99626570ae0ce193 AS base
FROM base AS wheels
COPY requirements.lock /tmp/
RUN pip install --no-cache-dir --only-binary=:all: --require-hashes --prefix=/install -r /tmp/requirements.lock

# Keep Alpine package metadata for scanners. The runtime needs no shell or package manager.
FROM base AS runtime
RUN apk --root /runtime --initdb --no-cache --no-scripts \
      --keys-dir /etc/apk/keys --repositories-file /etc/apk/repositories \
      add alpine-release ca-certificates-bundle musl libcrypto3 libssl3 libffi libuuid \
          zlib libbz2 xz-libs zstd-libs \
    && python -m pip uninstall -y pip \
    && rm -rf /usr/local/lib/python3.14/ensurepip /usr/local/lib/python3.14/sqlite3 \
              /usr/local/lib/python3.14/lib-dynload/_sqlite3* \
    && mkdir -m 1777 /runtime/tmp && mkdir -p -m 0700 /runtime/data /runtime/run/mm-secrets \
    && chown 10001:10001 /runtime/data /runtime/run/mm-secrets

FROM scratch
ENV MULTIMIN_BUILD=image PATH=/usr/local/bin PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY --from=runtime /runtime/ /
COPY --from=runtime /usr/local/ /usr/local/
COPY --from=wheels /install/ /usr/local/
WORKDIR /app
COPY static static
COPY wizard.py releases.py backup.py access.py private_store.py setup_credentials.py app.py rpc_limits.py perimeter.py native.py certificates.py telemetry.py maintenance.py notifications.py .
USER 10001:10001
CMD ["gunicorn","--no-control-socket","--threads","12","--workers","1","--bind","0.0.0.0:8080","app:app"]
HEALTHCHECK --interval=30s --timeout=5s --retries=3 CMD ["python","-c","import http.client,sys; c=http.client.HTTPConnection('127.0.0.1',8080,timeout=3); c.request('GET','/healthz'); sys.exit(c.getresponse().status != 200)"]
