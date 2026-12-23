#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
runner=mcr.microsoft.com/playwright@sha256:f1e7e01021efd65dd1a2c56064be399f3e4de00fd021ac561325f2bfbb2b837a
work=$(mktemp -d)
id=
cleanup() {
  if [[ -n "$id" ]]; then docker stop -t 1 "$id" >/dev/null; fi
  rm -rf -- "$work"
}
trap cleanup EXIT
cp package*.json test.cjs demo.cjs device.cjs "$work"
docker run --rm --user "$(id -u):$(id -g)" -v "$work:/work" -w /work "$runner" \
  npm ci --cache=/tmp/npm --ignore-scripts --no-audit --no-fund
id=$(docker run --rm -d --network none --read-only --tmpfs /data:uid=10001,mode=0700 \
  --tmpfs /tmp -v "$PWD/web.py:/web.py:ro" -e PYTHONPATH=/app "${1:-multimin-test-app}" python /web.py)
wait_ready() {
  for i in {1..40}; do
    if docker exec "$id" python -c 'import socket; socket.create_connection(("127.0.0.1",8080),1).close()' 2>/dev/null; then return; fi
    sleep 0.5
  done
  docker logs "$id" >&2
  exit 1
}
wait_ready
docker run --rm --network "container:$id" -v "$work:/work:ro" -w /work "$runner" node test.cjs
for engine in chromium webkit; do
  docker stop -t 1 "$id" >/dev/null
  id=$(docker run --rm -d --network none --read-only --tmpfs /data:uid=10001,mode=0700 \
    --tmpfs /tmp -v "$PWD/web.py:/web.py:ro" -e PYTHONPATH=/app -e TEST_TLS=1 "${1:-multimin-test-app}" python /web.py)
  wait_ready
  docker run --rm --network "container:$id" -v "$work:/work:ro" -w /work "$runner" node device.cjs "$engine"
  docker stop -t 1 "$id" >/dev/null
  id=$(docker run --rm -d --network none --read-only --tmpfs /tmp -e DEMO=1 "${1:-multimin-test-app}")
  wait_ready
  docker run --rm --network "container:$id" -v "$work:/work:ro" -w /work "$runner" node demo.cjs "$engine"
done
