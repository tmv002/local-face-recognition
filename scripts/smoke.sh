#!/bin/bash
set -euo pipefail
sha256sum -c lfr.zip.sha256
image=ghcr.io/home-assistant/home-assistant@sha256:03c0f60f78b6957be16883a996aca11ba3b8bb9cdde4110e6f926a85cdcb2c6d
dir=$(mktemp -d)
python3 -c 'import sys,zipfile; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])' lfr.zip "$dir"
mkdir -p "$dir/custom_components/lfr_smoke"
cp tests/smoke.py "$dir/custom_components/lfr_smoke/__init__.py"
echo '{"domain":"lfr_smoke","name":"Smoke","version":"1.0.0","dependencies":["camera","image","frontend","panel_custom"]}' > "$dir/custom_components/lfr_smoke/manifest.json"
printf 'homeassistant:\n  name: Test\n  latitude: 0\n  longitude: 0\n  elevation: 0\n  time_zone: UTC\n  unit_system: metric\n  country: US\nlfr_smoke:\n' > "$dir/configuration.yaml"
docker pull "$image"
docker run --rm -i --network none --entrypoint python3 "$image" - < scripts/platform_probe.py | python3 scripts/wheels.py
id=$(docker run -d --network none -v "$dir:/config" --entrypoint python3 "$image" -m homeassistant --config /config)
trap 'docker rm -f "$id" >/dev/null' EXIT
for i in {1..90}; do
  if test -f "$dir/passed"; then echo "HA lifecycle PASS"; exit 0; fi
  sleep 1
done
docker logs "$id" 2>&1 | tail -100
exit 1
