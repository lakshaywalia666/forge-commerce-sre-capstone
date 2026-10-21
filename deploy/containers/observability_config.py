"""Install public telemetry configuration and owned local volumes; no data reset."""
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess

ROOT = Path('/etc/forge/observability')
FILES = ['compose.yaml','collector.yaml','prometheus.yaml','alerts.yaml','tempo.yaml',
         'provisioning/datasources/forge.yaml','provisioning/dashboards/forge.yaml','dashboards/forge.json','dashboards/trace.json']


def install(source):
    source = Path(source).resolve(strict=True)
    if not source.is_relative_to('/srv/forge/workspaces') or not source.is_dir():
        raise RuntimeError('Telemetry configuration must be staged in the project workspace')
    for name in FILES:
        file = source / name
        if not file.is_file() or file.is_symlink() or not file.resolve().is_relative_to(source):
            raise RuntimeError('Missing or invalid public configuration: ' + name)
    # Compose accepts a YAML flow list split at an unquoted comma, but Docker
    # then rejects fragments such as uid=472 as mount destinations. Inspect the
    # resolved shape before stopping any writer or changing protected config.
    resolved=json.loads(subprocess.check_output([
        'docker','compose','--env-file','/etc/forge/containers/stack.env',
        '-f',str(source.parent/'containers/compose.yaml'),'-f',str(source/'compose.yaml'),
        'config','--format','json'],env=dict(os.environ,FORGE_OBS_DIR=str(ROOT))))
    for service in resolved['services'].values():
        if any(not isinstance(mount,str) or not mount.startswith('/') for mount in service.get('tmpfs',[])):
            raise RuntimeError('Invalid temporary mount in resolved Compose configuration')
    ROOT.mkdir(mode=0o755,exist_ok=True)
    ROOT.chmod(0o755)
    for name in ['plugins','alerting']:
        (ROOT/'provisioning'/name).mkdir(mode=0o755,parents=True,exist_ok=True)
        (ROOT/'provisioning'/name).chmod(0o755)
    for name in FILES:
        target = ROOT / name
        target.parent.mkdir(mode=0o755,parents=True,exist_ok=True)
        # Caller may have a restrictive umask; these are public config parents.
        for parent in target.parents:
            if parent == ROOT.parent: break
            parent.chmod(0o755)
        shutil.copyfile(source / name,target)
        target.chmod(0o644)
        os.chown(target,0,0)
    folder = ROOT / 'secrets'
    folder.mkdir(mode=0o700,exist_ok=True)
    folder.chmod(0o700)
    password = folder / 'grafana_admin'
    if not password.exists():
        with open(password,'x',opener=lambda p,f:os.open(p,f,0o400)) as output:
            output.write(secrets.token_hex(32)+'\n')
        os.chown(password,472,472)
    for component,uid in [('prometheus',65534),('tempo',10001),('grafana',472)]:
        name = 'forge-observability-' + component
        found = subprocess.run(['docker','volume','inspect',name],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
        if found.returncode:
            subprocess.run(['docker','volume','create','--label','io.forge.lab.owner=forge-observability',name],check=True,stdout=subprocess.DEVNULL)
        volume=json.loads(subprocess.check_output(['docker','volume','inspect',name]))[0]
        if volume['Driver']!='local' or volume.get('Options') or volume.get('Labels',{}).get('io.forge.lab.owner')!='forge-observability':
            raise RuntimeError('Refusing an unrelated telemetry volume: '+name)
        mount=Path(volume['Mountpoint']).resolve(strict=True)
        if mount!=Path('/var/lib/docker/volumes')/name/'_data':
            raise RuntimeError('Unexpected local volume mountpoint')
        os.chown(mount,uid,uid) # Only the owned volume root; no recursive reset.
