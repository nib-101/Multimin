#!/usr/bin/env bash
# Package an already verified local image. No registry login or push.
set -euo pipefail
cd "$(dirname "$0")/.."
image=${1:?Supply the tested local image}
dest=${2:?Supply a new absolute output directory}
[[ "$dest" == /* && -z "$(git status --porcelain --untracked-files=no)" ]]
revision=$(git rev-parse HEAD)
scanner=$(sed -n 's/^scanner=//p' tests/verify.sh)
[[ "$scanner" =~ ^aquasec/trivy@sha256:[a-f0-9]{64}$ ]]
id=$(docker image inspect --format '{{.Id}}' "$image")
arch=$(docker image inspect --format '{{.Architecture}}' "$id")
case "$arch" in amd64|arm64) ;; *) exit 1 ;; esac
mkdir -m 700 "$dest"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
python3 tools/export.py "$work/source"
docker run --rm --network none -v "$work/source:/source:ro" "$scanner" \
  fs --scanners secret --exit-code 1 /source
docker save "$id" >"$work/image.tar"
docker run --rm --network none -v "$work/image.tar:/image.tar:ro" "$scanner" \
  image --input /image.tar --format cyclonedx >"$dest/sbom.json"
python3 -c 'import json,sys; assert json.load(open(sys.argv[1]))["components"]' "$dest/sbom.json"
gzip -n -c "$work/image.tar" >"$dest/image.tar.gz"
cd "$dest"
printf 'revision=%s\nplatform=linux/%s\nlocal_image_id=%s\nscanner=%s\n' "$revision" "$arch" "$id" "$scanner" >build.txt
sha256sum build.txt sbom.json image.tar.gz >SHA256SUMS
sha256sum -c SHA256SUMS
