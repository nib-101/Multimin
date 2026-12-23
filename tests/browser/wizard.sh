#!/usr/bin/env bash
# Fresh, disposable Compose project. Port 8787 must be unused.
set -euo pipefail
cd "$(dirname "$0")"
export COMPOSE_PROJECT_NAME="mmwizard$(date +%s)$RANDOM"
work=$(mktemp -d)
runner=$(sed -n 's/^runner=//p' run.sh)
image=${1:-multimin-test-app}
cp package*.json wizard.cjs "$work"
sed "s|^  build: \\.$|  image: $image|" ../../compose.yaml > "$work/compose.yaml"
cd "$work"
mkdir certs
cleanup(){
  docker compose --profile setup down -v --remove-orphans >/dev/null 2>&1 || true
  rm -rf -- "$work"
}
trap cleanup EXIT
docker run --rm --user "$(id -u):$(id -g)" -v "$work:/work" -w /work "$runner" npm ci --cache=/tmp/npm --ignore-scripts --no-audit --no-fund
for engine in chromium webkit;do
  (docker compose run --rm --service-ports -T wizard >link && docker compose up -d multimin) &
  job=$!
  for i in {1..60}; do
    if grep -q '^http://' link 2>/dev/null; then break;fi
    sleep .5
  done
  grep -q '^http://' link
  docker run --rm --network host -v "$work:/work:ro" -w /work "$runner" node wizard.cjs "$engine"
  wait "$job"
  if docker compose run --rm -T wizard >/dev/null 2>&1;then exit 1;fi
  docker compose --profile setup down -v
  rm link
done
