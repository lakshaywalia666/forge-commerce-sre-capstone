"""Local lab signing: encrypted key/password outside source and build contexts."""
import os
from pathlib import Path
import secrets
import subprocess

from common import digest, require


def initialize(tools, root):
    private = Path.home() / ".local/share/forge-ci/signing"
    private.mkdir(parents=True, exist_ok=True, mode=0o700)
    private.chmod(0o700)
    key, public, password = [private / name for name in ("release.key", "release.pub", "password")]
    present = [p.exists() for p in (key, public, password)]
    require(all(present) or not any(present), "Incomplete signing-key state; inspect without overwriting")
    if not any(present):
        password.write_text(secrets.token_urlsafe(48))
        password.chmod(0o600)
        environment = {"PATH": os.environ["PATH"], "HOME": str(Path.home()), "COSIGN_PASSWORD": password.read_text()}
        subprocess.run([tools["cosign"], "generate-key-pair", "--output-key-prefix", str(private / "release")], env=environment, check=True, capture_output=True, timeout=30)
        key.chmod(0o600)
        public.chmod(0o644)
    trusted = root / "ci/trust/lab.pub"
    trusted.parent.mkdir(parents=True, exist_ok=True)
    if trusted.exists():
        require(digest(trusted) == digest(public), "Trusted public key differs; explicit key rotation is required")
    else:
        trusted.write_bytes(public.read_bytes())
    return key, password, trusted


def sign(tools, manifest, bundle, key, password, environment):
    signing_environment = dict(environment, COSIGN_PASSWORD=Path(password).read_text())
    result = subprocess.run([tools["cosign"], "sign-blob", "--use-signing-config=false", "--yes", "--key", str(key), "--bundle", str(bundle), str(manifest)], env=signing_environment, capture_output=True, text=True, timeout=60)
    require(result.returncode == 0, "Signing failed: " + result.stderr[-1500:])
