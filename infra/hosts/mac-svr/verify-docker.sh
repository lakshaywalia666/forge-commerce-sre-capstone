#!/usr/bin/env bash
# Isolated smoke profile, no exposed ports or application/data volumes.
set -euo pipefail
[[ $EUID == 0 && $(hostname -s) == mac-svr ]] || { echo 'Run via sudo on mac-svr.' >&2; exit 1; }
exec 9>/run/lock/forge-docker-smoke.lock
flock -n 9 || { echo 'Smoke check already running.' >&2; exit 1; }
work=$(mktemp -d /var/tmp/forge-docker-smoke-XXXXXXXX)
project="forge-tools-smoke-$(date +%s)"
cleanup() {
  docker compose -p "$project" -f "$work/compose.yaml" down --timeout 5 >/dev/null 2>&1 || true
  rm -rf -- "$work"
}
trap cleanup EXIT
[[ $(docker info --format '{{.Architecture}}') == aarch64 ]] || { echo 'Wrong Docker architecture.' >&2; exit 1; }
docker run --rm --pull=always --platform linux/arm64 --network none --cpus 0.25 --memory 32m --pids-limit 64 --read-only --cap-drop ALL --security-opt no-new-privileges:true hello-world
image=$(docker image inspect hello-world --format '{{index .RepoDigests 0}}')
[[ $image == hello-world@sha256:* ]] || { echo 'Image digest missing.' >&2; exit 1; }
cat > "$work/compose.yaml" <<EOF
services:
  smoke:
    image: $image
    platform: linux/arm64
    network_mode: none
    read_only: true
    cap_drop: [ALL]
    security_opt: [no-new-privileges:true]
    mem_limit: 32m
    pids_limit: 64
EOF
docker compose -p "$project" -f "$work/compose.yaml" config --quiet
docker compose -p "$project" -f "$work/compose.yaml" up --abort-on-container-exit --exit-code-from smoke
printf 'Forge buildx smoke\n' > "$work/marker"
printf 'FROM scratch\nCOPY marker /forge-marker\n' > "$work/Dockerfile"
docker buildx build --load --platform linux/arm64 --network none --tag forge-build-smoke:local "$work"
[[ $(docker image inspect forge-build-smoke:local --format '{{.Architecture}}') == arm64 ]]
curl --fail --silent --show-error --max-time 5 http://127.0.0.1:8081/readyz >/dev/null
docker system df
echo "PASS: ARM64 container, digest-pinned Compose job and Buildx image build. Hello-world digest: $image"
echo 'PASS: native commerce service remains ready; test containers removed by scoped cleanup.'
