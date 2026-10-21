#!/usr/bin/env python3
"""Install reviewed verifier code and a separately selected public trust anchor."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import tempfile
import urllib.request


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--expected-key', required=True)
    args = parser.parse_args()
    if os.geteuid() != 0 or platform.machine() != 'aarch64':
        raise SystemExit('Install through sudo on the ARM64 Mac Ubuntu server')
    source = Path(__file__).resolve().parents[2]
    public = source / 'ci/trust/lab.pub'
    if sha(public) != args.expected_key:
        raise SystemExit('Public trust anchor differs from the independently selected key digest')
    target = Path('/opt/forge/promotion')
    target.mkdir(mode=0o755, parents=True, exist_ok=True)
    if (target / 'lab.pub').exists() and sha(target / 'lab.pub') != args.expected_key:
        raise SystemExit('Existing trust identity differs; explicit key rotation is required')
    with tempfile.TemporaryDirectory(prefix='forge-promotion-install-') as temporary:
        stage = Path(temporary)
        for name, item in json.loads((source / 'deploy/promotion/tools-arm64.json').read_text()).items():
            urllib.request.urlretrieve(item['url'], stage / name)
            if sha(stage / name) != item['sha256']:
                raise SystemExit('Official tool release digest mismatch: ' + name)
        files = {'common.py': source / 'ci/common.py', 'verify.py': source / 'ci/verify.py', 'artifact.rego': source / 'policies/artifact.rego', 'lab.pub': public, 'promote.py': source / 'deploy/promotion/promote.py', 'tools-arm64.json': source / 'deploy/promotion/tools-arm64.json'}
        files.update({name: stage / name for name in ('cosign', 'opa')})
        for name, origin in files.items():
            destination = target / name
            if destination.is_symlink():
                raise SystemExit('Unexpected installed symlink: ' + name)
            shutil.copyfile(origin, destination)
            os.chown(destination, 0, 0)
            destination.chmod(0o755 if name in ('cosign', 'opa') else 0o644)
    os.chown(target, 0, 0)
    target.chmod(0o755)
    launcher = Path('/opt/forge/bin/promote-release')
    if launcher.is_symlink():
        raise SystemExit('Unexpected launcher symlink')
    launcher.write_text('#!/bin/sh\nexec /usr/bin/python3 -I /opt/forge/promotion/promote.py "$@"\n')
    os.chown(launcher, 0, 0)
    launcher.chmod(0o755)
    print('Installed root-owned verifier, ARM64 tools and enrolled public key. No live deployment performed.')


if __name__ == '__main__':
    main()
