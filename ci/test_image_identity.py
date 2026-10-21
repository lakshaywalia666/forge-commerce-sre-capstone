#!/usr/bin/env python3
"""Check actual loaded Docker identities against verified native OCI config data."""
import json
from pathlib import Path
import platform
import subprocess
import sys

from common import oci_identity, require, verify_loaded_image


def main():
    arch = {'x86_64': 'amd64', 'aarch64': 'arm64'}[platform.machine()]
    for name in sys.argv[1:]:
        expected = oci_identity(Path(name), 'linux/' + arch)
        loaded = json.loads(subprocess.check_output(['docker', 'image', 'inspect', expected['index']]))[0]
        verify_loaded_image(loaded, expected)
        print('PASS:', arch, 'Docker index', expected['index'], 'platform manifest', expected['manifest'], 'config', expected['config'])
        for field in ('index', 'architecture', 'diff_ids'):
            wrong = dict(expected)
            wrong[field] = [] if field == 'diff_ids' else 'wrong'
            try:
                verify_loaded_image(loaded, wrong)
            except RuntimeError:
                pass
            else:
                raise RuntimeError('Loaded-image mismatch was accepted: ' + field)
    require(len(sys.argv) == 3, 'Supply runtime and test OCI archives')


if __name__ == '__main__':
    main()
