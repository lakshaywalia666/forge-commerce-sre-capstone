#!/usr/bin/env bash
# Ubuntu ARM64 host baseline. Run from an inspected, staged directory via sudo.
set -euo pipefail
umask 027
[[ $EUID == 0 ]] || { echo 'Run through sudo.' >&2; exit 1; }
[[ $(uname -m) == aarch64 && $(hostname -s) == mac-svr ]] || { echo 'Wrong target; expected mac-svr ARM64.' >&2; exit 1; }
getent passwd lw >/dev/null
exec 9>/run/lock/forge-bootstrap.lock
flock -n 9 || { echo 'Bootstrap already running.' >&2; exit 1; }
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)

getent group forge-ops >/dev/null || groupadd --system forge-ops
getent group forge >/dev/null || groupadd --system forge
if ! id forge >/dev/null 2>&1; then
  useradd --system --gid forge --home-dir /var/lib/forge/app --no-create-home --shell /usr/sbin/nologin forge
fi
[[ $(id -u forge) -lt 1000 && $(getent passwd forge | cut -d: -f7) == /usr/sbin/nologin ]] || { echo 'Unexpected forge account; refusing to adopt.' >&2; exit 1; }
usermod -aG forge-ops lw

# Explicit paths only: never recursively chown existing data.
install -d -o root -g root -m 0755 /srv/forge /srv/forge/releases /var/lib/forge /opt/forge /opt/forge/bin
install -d -o lw -g forge-ops -m 2750 /srv/forge/workspaces /srv/forge/incoming /srv/forge/artifacts /srv/forge/runbooks
install -d -o root -g forge-ops -m 0750 /etc/forge
install -d -o root -g root -m 0700 /etc/forge/env /var/backups/forge
install -d -o forge -g forge -m 0750 /var/lib/forge/app /var/cache/forge
install -d -o forge -g adm -m 2750 /var/log/forge /var/log/forge/app
install -d -o root -g root -m 0755 /etc/systemd/journald.conf.d /etc/ssh/sshd_config.d

stamp=$(date -u +%Y%m%dT%H%M%SZ)
install -d -o root -g root -m 0700 "/var/backups/forge/bootstrap/$stamp"
save_config() {
  local file=$1
  if [[ -f $file ]]; then
    cp --preserve=mode,ownership,timestamps -- "$file" "/var/backups/forge/bootstrap/$stamp/$(basename "$file")"
  fi
}
save_config /etc/ssh/sshd_config.d/00-forge-baseline.conf
cat > /etc/ssh/sshd_config.d/00-forge-baseline.conf <<'EOF'
# Password login remains available for console/key recovery at this stage.
PermitRootLogin no
PubkeyAuthentication yes
X11Forwarding no
MaxAuthTries 3
LoginGraceTime 30
EOF
chmod 0644 /etc/ssh/sshd_config.d/00-forge-baseline.conf
if ! /usr/sbin/sshd -t; then
  old="/var/backups/forge/bootstrap/$stamp/00-forge-baseline.conf"
  if [[ -f $old ]]; then cp -- "$old" /etc/ssh/sshd_config.d/00-forge-baseline.conf; else rm -- /etc/ssh/sshd_config.d/00-forge-baseline.conf; fi
  echo 'SSH validation failed; previous drop-in restored.' >&2
  exit 1
fi
systemctl reload ssh
save_config /etc/systemd/journald.conf.d/50-forge-lab.conf
cat > /etc/systemd/journald.conf.d/50-forge-lab.conf <<'EOF'
[Journal]
SystemMaxUse=256M
RuntimeMaxUse=64M
MaxRetentionSec=7day
Compress=yes
EOF
chmod 0644 /etc/systemd/journald.conf.d/50-forge-lab.conf
systemctl restart systemd-journald
printf 'd /run/forge 0750 forge forge -\n' > /etc/tmpfiles.d/forge.conf
chmod 0644 /etc/tmpfiles.d/forge.conf
systemd-tmpfiles --create /etc/tmpfiles.d/forge.conf

# This profile uses Ubuntu's native PostgreSQL 18 cluster, not Docker/K3s yet.
export DEBIAN_FRONTEND=noninteractive
apt-get -o DPkg::Lock::Timeout=120 update -qq
apt-get -o DPkg::Lock::Timeout=120 install -y --no-install-recommends ca-certificates curl git jq rsync unzip tree acl lsof dnsutils shellcheck postgresql-18 postgresql-client-18
systemctl enable --now postgresql@18-main
[[ $(runuser -u postgres -- psql -XAtqc 'SHOW listen_addresses') == localhost ]] || { echo 'Expected PostgreSQL to listen on localhost only; inspect before deployment.' >&2; exit 1; }

install -o root -g root -m 0755 "$here/deploy.sh" /opt/forge/bin/deploy
install -o root -g root -m 0755 "$here/configure-db.py" /opt/forge/bin/configure-db
install -o root -g root -m 0755 "$here/verify.py" /opt/forge/bin/verify
install -o root -g root -m 0755 "$here/backup-restore.py" /opt/forge/bin/backup-restore
install -o root -g root -m 0755 "$here/exercise.py" /opt/forge/bin/exercise
install -o root -g root -m 0644 "$here/forge-commerce.service" /etc/systemd/system/forge-commerce.service
systemctl daemon-reload
echo 'Forge host baseline ready. No LAN, Tailscale, disk layout or user password changes.'
echo 'PostgreSQL data remains in /var/lib/postgresql/18/main; do not move a running database.'
df -h /
vgs --noheadings -o vg_name,vg_size,vg_free 9>&-
