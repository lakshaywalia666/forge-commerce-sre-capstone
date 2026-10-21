#!/usr/bin/env bash
# Planned maintenance for the dedicated Forge Ubuntu ARM64 VM.
set -euo pipefail
umask 027
[[ $EUID == 0 && $(hostname -s) == mac-svr && $(uname -m) == aarch64 ]] || { echo 'Run through sudo on mac-svr ARM64.' >&2; exit 1; }
exec 9>/run/lock/forge-maintenance.lock
flock -n 9 || { echo 'Maintenance already running.' >&2; exit 1; }
stamp=$(date -u +%Y%m%dT%H%M%SZ)
archive="/var/backups/forge/maintenance/$stamp"
install -d -o root -g root -m 0700 "$archive"
dpkg-query -W -f='${binary:Package}=${Version}\n' > "$archive/packages-before.txt"
tar -C / -czf "$archive/host-config-before.tar.gz" etc/ssh etc/netplan etc/apt etc/docker etc/forge etc/systemd/system/forge-commerce.service
chmod 0600 "$archive/host-config-before.tar.gz" "$archive/packages-before.txt"
/opt/forge/bin/backup-restore

export DEBIAN_FRONTEND=noninteractive
export NEEDRESTART_MODE=a
export APT_LISTCHANGES_FRONTEND=none
apt-get -o DPkg::Lock::Timeout=180 update
# Keep the Ubuntu release and prevent package removals; preserve old kernels.
apt-get -o DPkg::Lock::Timeout=180 -o Dpkg::Options::=--force-confold --with-new-pkgs --no-remove -y upgrade
apt-get -o DPkg::Lock::Timeout=180 -o Dpkg::Options::=--force-confold install -y --no-install-recommends \
  build-essential pkg-config libssl-dev libpq-dev python3-venv python3-pip pipx \
  git git-lfs curl wget ca-certificates gnupg jq ripgrep rsync unzip zip xz-utils \
  shellcheck yamllint ansible-lint make htop ncdu sysstat lsof tree acl \
  iproute2 iputils-ping dnsutils tcpdump strace netcat-openbsd nftables conntrack \
  openssl age cosign restic pgbackrest apparmor-utils

# Explicit user request: operator access to the rootful Docker Unix socket.
# Do not broaden sudoers or grant the application account Docker membership.
usermod -aG docker lw
[[ ! " $(id -nG forge) " =~ ' docker ' ]]
systemctl enable --now docker containerd
dpkg-query -W -f='${binary:Package}=${Version}\n' > "$archive/packages-after.txt"
for package in docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin; do
  dpkg-query -W -f='${binary:Package}=${Version}\n' "$package"
done > /etc/forge/docker-packages.txt
chmod 0644 /etc/forge/docker-packages.txt
dpkg --audit
/opt/forge/bin/verify
printf 'Ubuntu maintenance complete at %s\n' "$(date -u +%FT%TZ)"
if [[ -f /var/run/reboot-required ]]; then
  echo 'REBOOT_REQUIRED'
  cat /var/run/reboot-required
else
  echo 'NO_REBOOT_REQUIRED'
fi
echo "Protected pre-update configuration and package inventory: $archive"
