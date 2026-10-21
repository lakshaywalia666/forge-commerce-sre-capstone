#!/usr/bin/env bash
# Promote a previously uploaded, checksum-verified ARM64 release.
set -euo pipefail
umask 027
[[ $EUID == 0 && $(hostname -s) == mac-svr && $(uname -m) == aarch64 ]] || { echo 'Run via sudo on mac-svr ARM64.' >&2; exit 1; }
python3 - <<'PY'
import json
from pathlib import Path
profile = Path('/etc/forge/containers/settings.json')
if profile.exists() and json.loads(profile.read_text())['phase'] == 'primary':
    raise SystemExit('Native deployment retired: container database is primary. Follow docs/CONTAINERS.md.')
PY
release=${1:-}
[[ $release =~ ^[0-9]{8}T[0-9]{6}Z-[a-f0-9]{12}$ ]] || { echo 'Invalid release identifier.' >&2; exit 1; }
exec 9>/run/lock/forge-deploy.lock
flock -n 9 || { echo 'Another release is being deployed.' >&2; exit 1; }
src="/srv/forge/incoming/$release"
dest="/srv/forge/releases/$release"
[[ -d $src && ! -L $src ]] || { echo 'Upload the release first.' >&2; exit 1; }
if [[ ! -d $dest ]]; then
  temp=$(mktemp -d /srv/forge/releases/.staging-XXXXXXXX)
  trap '[[ -z ${temp:-} ]] || rm -rf -- "$temp"' EXIT
  # Copy before checking so the operator cannot replace files after verification.
  cp -R --no-preserve=ownership -- "$src/." "$temp/"
  python3 - "$temp" <<'PY'
import hashlib, json, os, pathlib, stat, sys
root = pathlib.Path(sys.argv[1])
for file in root.rglob('*'):
    if file.is_symlink() or not (file.is_file() or file.is_dir()):
        raise SystemExit('Release contains a link or special file.')
manifest = json.loads((root / 'manifest.json').read_text())
if manifest['os'] != 'linux' or manifest['arch'] != 'arm64':
    raise SystemExit('Wrong artifact architecture.')
expected = manifest['sha256']
actual = {str(f.relative_to(root)).replace(os.sep, '/') for f in root.rglob('*') if f.is_file() and f.relative_to(root).as_posix() != 'manifest.json'}
if set(expected) != actual or not {'commerce-api', 'commerce-db', 'web/index.html'} <= actual:
    raise SystemExit('Artifact manifest does not match its file set.')
for name, digest in expected.items():
    if pathlib.PurePosixPath(name).is_absolute() or '..' in pathlib.PurePosixPath(name).parts:
        raise SystemExit('Invalid artifact path.')
    if hashlib.sha256((root / name).read_bytes()).hexdigest() != digest:
        raise SystemExit('Artifact checksum mismatch.')
for f in root.rglob('*'):
    os.chmod(f, 0o755 if f.is_dir() or f.name in ('commerce-api', 'commerce-db') else 0o644)
os.chmod(root, 0o755)
PY
  chown -R root:root -- "$temp"
  mv -T -- "$temp" "$dest"
  temp=''
fi
# Database changes are forward-only. A binary rollback cannot undo migrations.
/opt/forge/bin/configure-db "$dest"
previous=$(readlink -f /srv/forge/current || true)
ln -s -- "$dest" /srv/forge/.current-next
mv -Tf -- /srv/forge/.current-next /srv/forge/current
systemctl enable forge-commerce >/dev/null
systemctl restart forge-commerce
ready=false
for _ in $(seq 1 30); do
  if curl --silent --fail --max-time 2 http://127.0.0.1:8081/readyz >/dev/null; then ready=true; break; fi
  sleep 1
done
if [[ $ready != true ]]; then
  echo 'Release readiness failed.' >&2
  if [[ $previous == /srv/forge/releases/* && -x $previous/commerce-api ]]; then
    ln -s -- "$previous" /srv/forge/.current-rollback
    mv -Tf -- /srv/forge/.current-rollback /srv/forge/current
    systemctl restart forge-commerce
    echo 'Previous executable release restored; database migrations were not reversed.' >&2
  else
    systemctl stop forge-commerce
  fi
  exit 1
fi
echo "Ready: $release"
/opt/forge/bin/verify
