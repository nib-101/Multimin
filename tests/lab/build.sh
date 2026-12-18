#!/bin/bash
set -eu
cd "$(dirname "$0")"
dir=$(mktemp -d)
trap 'rm -f "$dir"/{Dockerfile,packages.sh,webmin.deb}; rmdir "$dir"' EXIT
cp Dockerfile packages.sh "$dir"
curl -fsSL https://github.com/webmin/webmin/releases/download/2.680/webmin_2.680_all.deb -o "$dir/webmin.deb"
echo "70ef66513dc8fb073f6971f0cb7c26219487aacf5d5ac0da074b047f8f021a17  $dir/webmin.deb" | sha256sum -c -
docker build -t multimin-webmin-fixture "$dir"
