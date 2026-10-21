#!/usr/bin/env bash
# Run the real database suite and application on the Docker host's native CPU.
# All resources have a fresh unique name; no host ports or retained data touched.
set -euo pipefail
umask 077
image=${1:?Supply the built application image tag}
tests=${2:?Supply the matching test image tag}
forge_cache="$HOME/.cache/forge-lab/container-tests"
mkdir -p -- "$forge_cache"
work=$(mktemp -d "$forge_cache/run-XXXXXXXX")
identity="forge-check-$(python3 -c 'import uuid; print(uuid.uuid4().hex[:16])')"
network_created=false
volume_created=false
db_created=false
api_created=false
broker_created=false
broker_volume_created=false
jobs_created=()
cleanup() {
  for job_name in "${jobs_created[@]}"; do docker rm -f "$job_name" >/dev/null 2>&1 || true; done
  if [[ $api_created == true ]]; then docker rm -f "$identity-api" >/dev/null 2>&1 || true; fi
  if [[ $db_created == true ]]; then docker rm -f "$identity-db" >/dev/null 2>&1 || true; fi
  if [[ $broker_created == true ]]; then docker rm -f "$identity-broker" >/dev/null 2>&1 || true; fi
  if [[ $network_created == true ]]; then docker network rm "$identity" >/dev/null 2>&1 || true; fi
  if [[ $volume_created == true ]]; then docker volume rm "$identity-data" >/dev/null 2>&1 || true; fi
  if [[ $broker_volume_created == true ]]; then docker volume rm "$identity-broker-data" >/dev/null 2>&1 || true; fi
  # Keep public test output; delete only these newly generated credential files.
  rm -f -- "$work/owner_password" "$work/owner_url" "$work/app_password" "$work/app_url" "$work/jobs_password" "$work/jobs_url" "$work/relay_url" "$work/worker_url" "$work/broker-definitions.json" "$work/rabbitmq.conf"
}
trap cleanup EXIT
python3 - "$work" <<'PY'
from pathlib import Path
import secrets,sys
root=Path(sys.argv[1]); owner=secrets.token_hex(32); app=secrets.token_hex(32)
for name,value in {'owner_password':owner,'app_password':app,'owner_url':f'postgresql://forge_owner:{owner}@db:5432/forge_commerce?sslmode=disable','app_url':f'postgresql://forge_app:{app}@db:5432/forge_commerce?sslmode=disable'}.items():
 path=root/name;path.write_text(value+'\n');path.chmod(0o400 if name=='owner_password' else 0o444)
# The parent is 0700. Only the explicitly mounted file is readable in a job.
root.chmod(0o700)
PY
python3 - "$work" "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../deploy/containers" && pwd)/broker_config.py" <<'PY'
import importlib.util,sys,secrets
from pathlib import Path
spec=importlib.util.spec_from_file_location('broker_config',sys.argv[2]);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
module.generate(sys.argv[1],root_owned=False)
password=secrets.token_hex(32)
for name,value in {'jobs_password':password,'jobs_url':f'postgresql://forge_jobs:{password}@db:5432/forge_commerce?sslmode=disable'}.items():
 path=Path(sys.argv[1])/name;path.write_text(value+'\n');path.chmod(0o444)
PY
architecture=$(docker info --format '{{.Architecture}}')
printf 'Native Docker architecture: %s\n' "$architecture"
docker image inspect "$image" "$tests" --format '{{.Architecture}} {{.Id}}'
broker_image='rabbitmq:4.4.0-alpine@sha256:8668a6ed4a878a6619213d9d5721dd4983ecb662312fe233816e1d1ff8a96753'
if ! docker image inspect "$broker_image" >/dev/null 2>&1; then
  # This public image needs no account. Isolate the pull from a stale saved
  # registry login, while targeting the same observed local Docker endpoint.
  mkdir -p "$work/public-pull"
  endpoint=${DOCKER_HOST:-$(docker context inspect --format '{{.Endpoints.docker.Host}}')}
  docker --config "$work/public-pull" --host "$endpoint" pull "$broker_image"
fi
docker network create --internal "$identity" >/dev/null
network_created=true
docker volume create --label io.forge.lab.component=disposable-acceptance "$identity-data" >/dev/null
volume_created=true
docker volume create --label io.forge.lab.component=disposable-acceptance "$identity-broker-data" >/dev/null
broker_volume_created=true
docker create --name "$identity-broker" --hostname broker --network "$identity" --network-alias broker \
  --memory 768m --cpus 1 --pids-limit 256 \
  --read-only --cap-drop ALL --cap-add CHOWN --cap-add DAC_OVERRIDE --cap-add FOWNER --cap-add SETGID --cap-add SETUID \
  --security-opt no-new-privileges:true \
  --tmpfs /tmp:rw,noexec,nosuid,size=32m,uid=100,gid=101 \
  --tmpfs /var/log/rabbitmq:rw,nosuid,size=16m,uid=100,gid=101 \
  --env RABBITMQ_SERVER_ADDITIONAL_ERL_ARGS='+S 2:2 +A 4' \
  --env RABBITMQ_CTL_ERL_ARGS='+S 1:1 +A 1' \
  --mount "type=volume,source=$identity-broker-data,target=/var/lib/rabbitmq" \
  --mount "type=bind,source=$work/broker-definitions.json,target=/run/secrets/broker-definitions.json,readonly" \
  --mount "type=bind,source=$work/rabbitmq.conf,target=/etc/rabbitmq/rabbitmq.conf,readonly" \
  rabbitmq:4.4.0-alpine@sha256:8668a6ed4a878a6619213d9d5721dd4983ecb662312fe233816e1d1ff8a96753 >/dev/null
broker_created=true
docker start "$identity-broker" >/dev/null
docker create --name "$identity-db" --network "$identity" --network-alias db \
  --memory 512m --cpus 1 --pids-limit 200 \
  --mount "type=volume,source=$identity-data,target=/var/lib/postgresql" \
  --mount "type=bind,source=$work/owner_password,target=/run/secrets/owner_password,readonly" \
  --env POSTGRES_USER=forge_owner --env POSTGRES_DB=forge_commerce \
  --env POSTGRES_PASSWORD_FILE=/run/secrets/owner_password \
  postgres:18-alpine@sha256:77f585114c32fbca283dc835b0596f4e52b51b4c6662d7810b2f4084f60a1873 >/dev/null
db_created=true
docker start "$identity-db" >/dev/null
ready=false
for _ in $(seq 1 90); do
  # The image's temporary initialization server accepts Unix sockets before
  # the network listener is ready. Wait for TCP before starting migrations.
  if docker exec "$identity-db" pg_isready -h 127.0.0.1 -U forge_owner -d forge_commerce >/dev/null 2>&1; then ready=true; break; fi
  sleep 1
done
[[ $ready == true ]] || { echo 'Test database did not start.' >&2; exit 1; }
ready=false
for _ in $(seq 1 60); do
  if docker exec "$identity-broker" rabbitmq-diagnostics -q check_port_connectivity >/dev/null 2>&1; then ready=true; break; fi
  sleep 1
done
[[ $ready == true ]] || { docker logs --tail 40 "$identity-broker"; echo 'Test broker did not start.' >&2; exit 1; }
job=(--rm --network "$identity" --read-only --cap-drop ALL --security-opt no-new-privileges:true --memory 256m --pids-limit 128
  --mount "type=bind,source=$work/owner_url,target=/run/secrets/owner_url,readonly"
  --mount "type=bind,source=$work/app_password,target=/run/secrets/app_password,readonly"
  --mount "type=bind,source=$work/jobs_password,target=/run/secrets/jobs_password,readonly"
  --env COMMERCE_ADMIN_DATABASE_URL_FILE=/run/secrets/owner_url
  --env COMMERCE_APP_PASSWORD_FILE=/run/secrets/app_password
  --env COMMERCE_JOBS_PASSWORD_FILE=/run/secrets/jobs_password)
docker run "${job[@]}" --entrypoint /commerce-db "$image"
docker run "${job[@]}" --tmpfs /tmp:rw,noexec,nosuid,size=32m,uid=10001,gid=10001 \
  --mount "type=bind,source=$work/relay_url,target=/run/secrets/relay_url,readonly" \
  --mount "type=bind,source=$work/worker_url,target=/run/secrets/worker_url,readonly" \
  --env COMMERCE_TEST_RELAY_URL_FILE=/run/secrets/relay_url \
  --env COMMERCE_TEST_WORKER_URL_FILE=/run/secrets/worker_url "$tests" | tee "$work/acceptance.txt"
# At-least-once dead-letter transfer is asynchronous. Wait for its retained
# result rather than treating the consumer's successful reject as completion.
for _ in $(seq 1 20); do
  docker exec "$identity-broker" rabbitmqctl -q list_queues -p forge name messages_ready > "$work/queues.txt"
  if python3 -c 'import sys; rows=[line.split() for line in open(sys.argv[1])];sys.exit(0 if ["forge.payments.dead","1"] in rows and ["forge.payments","0"] in rows else 1)' "$work/queues.txt"; then break; fi
  sleep 1
done
cat "$work/queues.txt"
python3 - "$work/queues.txt" <<'PY'
import sys
rows=[line.split() for line in open(sys.argv[1])]
assert ['forge.payments.dead','1'] in rows,'Poison message was not retained in the dead-letter queue'
assert ['forge.payments','0'] in rows,'Unexpected main-queue backlog after acceptance'
print('PASS: poison retained in DLQ; main queue drained.')
PY
docker create --name "$identity-api" --network "$identity" --network-alias api --read-only --cap-drop ALL \
  --security-opt no-new-privileges:true --memory 256m --pids-limit 128 \
  --mount "type=bind,source=$work/app_url,target=/run/secrets/app_url,readonly" \
  --env COMMERCE_DATABASE_URL_FILE=/run/secrets/app_url "$image" >/dev/null
api_created=true
docker start "$identity-api" >/dev/null
ready=false
for _ in $(seq 1 60); do
  if docker exec "$identity-api" /commerce-healthcheck; then ready=true; break; fi
  sleep 1
done
[[ $ready == true ]] || { echo 'Native application did not become ready.' >&2; exit 1; }
for mode in relay worker; do
  docker create --name "$identity-$mode" --network "$identity" --read-only --cap-drop ALL \
    --security-opt no-new-privileges:true --memory 128m --pids-limit 64 \
    --mount "type=bind,source=$work/jobs_url,target=/run/secrets/jobs_url,readonly" \
    --mount "type=bind,source=$work/${mode}_url,target=/run/secrets/broker_url,readonly" \
    --env COMMERCE_DATABASE_URL_FILE=/run/secrets/jobs_url \
    --env COMMERCE_BROKER_URL_FILE=/run/secrets/broker_url \
    --entrypoint /commerce-jobs "$image" "$mode" >/dev/null
  jobs_created+=("$identity-$mode")
  docker start "$identity-$mode" >/dev/null
done
live_check() {
  docker run "${job[@]}" --env "COMMERCE_LIVE_ACCEPTANCE=$1" \
    --entrypoint /commerce.test "$tests" -test.v -test.run '^TestRuntimePaymentRecovery$' -test.timeout=70s | tee -a "$work/runtime.txt"
}
docker stop "$identity-broker" >/dev/null
live_check broker_offline
docker start "$identity-broker" >/dev/null
live_check broker_returned
docker stop "$identity-worker" >/dev/null
live_check worker_offline
# Durable queue survives broker restart while the consumer is stopped.
docker restart "$identity-broker" >/dev/null
docker start "$identity-worker" >/dev/null
live_check worker_returned
live_check retry_outcomes
printf 'PASS: application, migrations and full isolated database acceptance on %s, with no published host ports.\nEvidence: %s\n' "$architecture" "$work/acceptance.txt"
