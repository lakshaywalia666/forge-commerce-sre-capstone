#!/usr/bin/env bash
# Restore a transferred synthetic backup on this independent Docker host.
# Only this invocation's unique disposable container/volume are removed.
set -euo pipefail
umask 077
backup=${1:?Supply a folder containing database.dump and manifest.json}
image=${2:?Supply the verified application image to rehearse role recreation}
backup=$(realpath -- "$backup")
[[ -f $backup/database.dump && -f $backup/manifest.json ]] || { echo 'Backup files missing.' >&2; exit 1; }
cache="$HOME/.cache/forge-lab/offhost-restore"
mkdir -p -- "$cache"
work=$(mktemp -d "$cache/check-XXXXXXXX")
identity="forge-restore-$(python3 -c 'import uuid;print(uuid.uuid4().hex[:16])')"
volume_created=false
container_created=false
network_created=false
api_created=false
cleanup() {
  if [[ $api_created == true ]]; then docker rm -f "$identity-api" >/dev/null 2>&1 || true; fi
  if [[ $container_created == true ]]; then docker rm -f "$identity" >/dev/null 2>&1 || true; fi
  if [[ $network_created == true ]]; then docker network rm "$identity" >/dev/null 2>&1 || true; fi
  if [[ $volume_created == true ]]; then docker volume rm "$identity-data" >/dev/null 2>&1 || true; fi
  rm -f -- "$work/owner_password" "$work/owner_url" "$work/app_password" "$work/jobs_password" "$work/app_url"
}
trap cleanup EXIT
python3 - "$backup" "$work" <<'PY'
import hashlib,json,secrets,sys
from pathlib import Path
root,work=map(Path,sys.argv[1:])
m=json.loads((root/'manifest.json').read_text())
assert m['format']=='forge-postgres-backup-v1' and m['credentials_included'] is False
assert hashlib.sha256((root/'database.dump').read_bytes()).hexdigest()==m['archive_sha256'],'Transferred backup checksum differs'
owner,app,jobs=[secrets.token_hex(32) for _ in range(3)]
values={'owner_password':owner,'app_password':app,'jobs_password':jobs,'owner_url':f'postgresql://forge_restore:{owner}@db:5432/forge_restore?sslmode=disable','app_url':f'postgresql://forge_app:{app}@db:5432/forge_restore?sslmode=disable'}
for name,value in values.items():
 p=work/name;p.write_text(value+'\n');p.chmod(0o444)
print('PASS: transferred database archive checksum matches')
PY
docker volume create --label io.forge.lab.component=offhost-restore-check "$identity-data" >/dev/null
volume_created=true
docker network create --internal "$identity" >/dev/null
network_created=true
docker create --name "$identity" --network "$identity" --network-alias db --read-only --cap-drop ALL \
  --cap-add CHOWN --cap-add DAC_OVERRIDE --cap-add FOWNER --cap-add SETGID --cap-add SETUID \
  --security-opt no-new-privileges:true --memory 512m --cpus 1 --pids-limit 200 \
  --tmpfs /tmp:rw,noexec,nosuid,size=64m --tmpfs /var/run/postgresql:rw,nosuid,size=16m \
  --mount "type=volume,source=$identity-data,target=/var/lib/postgresql" \
  --mount "type=bind,source=$work/owner_password,target=/run/secrets/owner_password,readonly" \
  --env POSTGRES_USER=forge_restore --env POSTGRES_DB=forge_restore \
  --env POSTGRES_PASSWORD_FILE=/run/secrets/owner_password \
  postgres:18-alpine@sha256:77f585114c32fbca283dc835b0596f4e52b51b4c6662d7810b2f4084f60a1873 \
  postgres -c timezone=UTC >/dev/null
container_created=true
docker start "$identity" >/dev/null
ready=false
for _ in $(seq 1 90); do
  if docker exec "$identity" pg_isready -h 127.0.0.1 -U forge_restore -d forge_restore >/dev/null 2>&1; then ready=true; break; fi
  sleep 1
done
[[ $ready == true ]] || { echo 'Independent restore database did not start.' >&2; exit 1; }
docker exec -i "$identity" pg_restore --exit-on-error --no-owner --no-acl -U forge_restore -d forge_restore < "$backup/database.dump"
docker run --rm --network "$identity" --read-only --cap-drop ALL --security-opt no-new-privileges:true \
  --mount "type=bind,source=$work/owner_url,target=/run/secrets/owner_url,readonly" \
  --mount "type=bind,source=$work/app_password,target=/run/secrets/app_password,readonly" \
  --mount "type=bind,source=$work/jobs_password,target=/run/secrets/jobs_password,readonly" \
  --env COMMERCE_ADMIN_DATABASE_URL_FILE=/run/secrets/owner_url \
  --env COMMERCE_APP_PASSWORD_FILE=/run/secrets/app_password \
  --env COMMERCE_JOBS_PASSWORD_FILE=/run/secrets/jobs_password \
  --entrypoint /commerce-db "$image"
docker create --name "$identity-api" --network "$identity" --read-only --cap-drop ALL \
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
[[ $ready == true ]] || { echo 'Restored API did not become ready with new credentials.' >&2; exit 1; }
python3 - "$identity" "$backup" "$work" <<'PY'
import hashlib,json,subprocess,sys,time
from pathlib import Path
identity,root,work=sys.argv[1],Path(sys.argv[2]),Path(sys.argv[3])
tables=['products','inventory','orders','order_items','order_requests','schema_migrations','payments','outbox_events','payment_inbox','fake_charges']
parts=[]
for table in tables:
 parts.extend(["'"+table+"'",f'(SELECT jsonb_agg(row ORDER BY row::text) FROM (SELECT to_jsonb(t) AS row FROM commerce.{table} t) s)'])
query='SELECT jsonb_build_object('+','.join(parts)+');'
raw=subprocess.check_output(['docker','exec',identity,'psql','-XAt','-U','forge_restore','-d','forge_restore','-c',query],text=True)
data=json.loads(raw)
fingerprint=hashlib.sha256(json.dumps(data,sort_keys=True,separators=(',',':')).encode()).hexdigest()
manifest=json.loads((root/'manifest.json').read_text())
assert fingerprint==manifest['fingerprint'],'Independent restored business/ledger state differs'
report={'source_host':manifest['source_host'],'archive_sha256':manifest['archive_sha256'],'fingerprint':fingerprint,'independent_docker_host_restore':True,'application_ready_with_new_credentials':True,'credentials_included':False,'tables':{name:len(rows or []) for name,rows in data.items()},'checked_at_unix':int(time.time())}
(work/'verified.json').write_text(json.dumps(report,indent=2)+'\n')
print('PASS: transferred archive restored on Gateway; all ten table contents match.')
print('Evidence:',work/'verified.json')
PY
