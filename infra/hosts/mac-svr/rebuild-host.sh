#!/usr/bin/env bash
# Fresh dedicated VM reconstruction. Existing application volumes are never reset.
set -euo pipefail
umask 027
[[ $EUID == 0 && $(hostname -s) == mac-svr && $(uname -m) == aarch64 ]] || { echo 'Run through sudo on mac-svr ARM64.' >&2; exit 1; }
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
[[ ! -e /etc/forge/containers/settings.json ]] || { echo 'A container profile already exists; use normal maintenance.' >&2; exit 1; }
container_sources="$here/../../../deploy/containers"
if [[ -f "$here/stack.py" ]]; then container_sources="$here"; fi
[[ -r "$container_sources/stack.py" && -r "$container_sources/broker_config.py" && -r "$container_sources/observability_config.py" ]] || { echo 'Missing container helper sources; use the repository tree or a complete flat staging bundle.' >&2; exit 1; }
export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a APT_LISTCHANGES_FRONTEND=none
bash "$here/bootstrap.sh"
bash "$here/install-docker.sh"
apt-get -o DPkg::Lock::Timeout=180 update
apt-get -o DPkg::Lock::Timeout=180 -o Dpkg::Options::=--force-confold --with-new-pkgs --no-remove -y upgrade
apt-get -o DPkg::Lock::Timeout=180 install -y --no-install-recommends \
  build-essential pkg-config libssl-dev libpq-dev python3-venv python3-pip pipx \
  git git-lfs curl wget ca-certificates gnupg jq ripgrep rsync unzip zip xz-utils \
  shellcheck yamllint ansible-lint make htop ncdu sysstat lsof tree acl \
  iproute2 iputils-ping dnsutils tcpdump strace netcat-openbsd nftables conntrack \
  openssl age cosign restic pgbackrest apparmor-utils
usermod -aG docker lw
[[ ! " $(id -nG forge) " =~ ' docker ' ]]
install -o root -g root -m 0755 "$container_sources/stack.py" /opt/forge/bin/container-stack
install -o root -g root -m 0644 "$container_sources/broker_config.py" /opt/forge/bin/broker_config.py
install -o root -g root -m 0644 "$container_sources/observability_config.py" /opt/forge/bin/observability_config.py
install -o root -g root -m 0755 "$here/verify-project-tools.py" /opt/forge/bin/verify-project-tools
python3 "$here/install-project-tools.py" "$here/tools.lock.json"
dpkg --audit
echo 'Fresh host packages, directories, Docker access and locked project CLI profile installed.'
echo 'Application activation and independent backup verification are separate next actions.'
df -h /
