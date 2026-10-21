#!/usr/bin/env bash
# Official Docker stable apt packages for this dedicated Ubuntu ARM64 VM.
set -euo pipefail
umask 027
[[ $EUID == 0 && $(hostname -s) == mac-svr && $(uname -m) == aarch64 ]] || { echo 'Run via sudo on mac-svr ARM64.' >&2; exit 1; }
# shellcheck source=/dev/null
source /etc/os-release
[[ $ID == ubuntu && $VERSION_ID == 26.04 ]] || { echo 'Review the supported OS before installing.' >&2; exit 1; }
exec 9>/run/lock/forge-tools.lock
flock -n 9 || { echo 'Another tool installation is running.' >&2; exit 1; }
for package in docker.io docker-compose docker-compose-v2 docker-buildx podman-docker containerd runc; do
  if [[ $(dpkg-query -W -f='${db:Status-Status}' "$package" 2>/dev/null || true) == installed ]]; then
    echo "Existing conflicting package $package; refusing automatic removal." >&2
    exit 1
  fi
done
install -d -o root -g root -m 0755 /etc/apt/keyrings /etc/docker
install -d -o root -g forge-ops -m 0750 /etc/forge
key=$(mktemp)
trap 'rm -f -- "$key"' EXIT
curl --proto '=https' --tlsv1.2 --fail --silent --show-error --location https://download.docker.com/linux/ubuntu/gpg -o "$key"
install -o root -g root -m 0644 "$key" /etc/apt/keyrings/docker.asc
source_file=$(mktemp)
cat > "$source_file" <<EOF
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: ${UBUNTU_CODENAME:-$VERSION_CODENAME}
Components: stable
Architectures: $(dpkg --print-architecture)
Signed-By: /etc/apt/keyrings/docker.asc
EOF
if [[ -f /etc/apt/sources.list.d/docker.sources ]] && ! cmp -s "$source_file" /etc/apt/sources.list.d/docker.sources; then
  rm -f -- "$source_file"
  echo 'Different Docker repository already configured; inspect before changing it.' >&2
  exit 1
fi
install -o root -g root -m 0644 "$source_file" /etc/apt/sources.list.d/docker.sources
rm -f -- "$source_file"

# Bound per-container logs before the daemon first starts. Do not overwrite an
# existing daemon's unrelated configuration. No TCP socket or docker-group grant.
if [[ ! -e /etc/docker/daemon.json ]]; then
  cat > /etc/docker/daemon.json <<'EOF'
{
  "log-driver": "local",
  "log-opts": { "max-size": "10m", "max-file": "3" },
  "live-restore": true
}
EOF
  chmod 0644 /etc/docker/daemon.json
fi
export DEBIAN_FRONTEND=noninteractive
apt-get -o DPkg::Lock::Timeout=120 update -qq
packages=(docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin)
pins=()
if [[ -f /etc/forge/docker-packages.txt ]]; then
  mapfile -t pins < /etc/forge/docker-packages.txt
  [[ ${#pins[@]} == 5 ]] || { echo 'Unexpected Docker package lock.' >&2; exit 1; }
  for index in "${!packages[@]}"; do
    [[ ${pins[$index]} == "${packages[$index]}="* && ${pins[$index]} != *' '* ]] || { echo 'Invalid Docker package lock.' >&2; exit 1; }
  done
else
  for package in "${packages[@]}"; do
    candidate=$(apt-cache policy "$package" | awk '/Candidate:/ {print $2}')
    [[ -n $candidate && $candidate != '(none)' ]] || { echo "No supported package candidate: $package" >&2; exit 1; }
    pins+=("$package=$candidate")
  done
fi
apt-get -o DPkg::Lock::Timeout=120 install -y --no-install-recommends "${pins[@]}" make ansible-core
printf '%s\n' "${pins[@]}" > /etc/forge/docker-packages.txt
chmod 0644 /etc/forge/docker-packages.txt
dockerd --validate --config-file=/etc/docker/daemon.json
systemctl enable --now docker
docker version --format 'Docker client {{.Client.Version}}; server {{.Server.Version}}; server architecture {{.Server.Arch}}'
docker compose version
docker buildx version
ansible --version | sed -n '1p'
make --version | sed -n '1p'
case " $(id -nG lw) " in
  *' docker '*) echo 'lw already has explicitly granted Docker group access; reconnect SSH to refresh membership.' ;;
  *) echo 'Use sudo docker. This installer does not grant Docker group membership.' ;;
esac
echo 'Selected Docker apt versions are recorded in /etc/forge/docker-packages.txt; review security upgrades explicitly.'
