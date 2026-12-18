#!/usr/bin/env bash
# Run on a native Linux Docker host. Never mount credentials, the Docker socket or real state.
set -euo pipefail
cd "$(dirname "$0")/.."
image=${1:-multimin-test-app}
scanner=aquasec/trivy@sha256:6c905f47039ccead7e05e9c452b9a880e02d5a410d7eb6b70fa71fd9f7f54a36
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
docker compose config -q
PUBLIC_ORIGIN=https://admin.example TRUSTED_PROXY=192.0.2.1 PROXY_NETWORK=fixture \
  docker compose -f compose.yaml -f compose.proxy.yaml config --format json | \
  python3 -c 'import sys,json; assert not json.load(sys.stdin)["services"]["multimin"].get("ports")'
docker build -t "$image" .
test "$(docker image inspect "$image" --format '{{.Config.User}}')" = 10001:10001
mounts=()
for file in test_*.py; do mounts+=(-v "$PWD/$file:/app/$file:ro"); done
docker run --rm --network none --read-only --tmpfs /tmp --cap-drop ALL \
  --security-opt no-new-privileges "${mounts[@]}" "$image" python -m unittest
mapfile -t command < <(docker image inspect "$image" --format '{{json .Config.Cmd}}' | \
  python3 -c 'import sys,json; print(*json.load(sys.stdin),sep="\n")')
docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges \
  --tmpfs /tmp --tmpfs /data:uid=10001,mode=0700 --tmpfs /certs:uid=10001,mode=0700 \
  --tmpfs /run/mm-secrets:uid=10001,mode=0700 -v "$PWD/tests/runtime.py:/app/runtime.py:ro" \
  "$image" python runtime.py "${command[@]}"
docker save "$image" >"$work/image.tar"
docker run --rm -v "$work/image.tar:/image.tar:ro" -v mmphase-db:/root/.cache/trivy "$scanner" \
  image --input /image.tar --scanners vuln,secret --exit-code 1 --severity HIGH,CRITICAL
