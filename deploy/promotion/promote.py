#!/usr/bin/env python3
"""Root-operated, verified patch promotion for the existing Mac Compose profile."""
import argparse
from datetime import datetime, timezone
import fcntl
import grp
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import stat
import subprocess
import sys
import tarfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import digest, inspect_oci, require, safe_file, write_json
from verify import verify_bundle

ROOT = Path('/opt/forge/promotion')
STATE = Path('/var/lib/forge/promotions')


def stack_module():
    sys.path.insert(0, '/opt/forge/bin')
    loader = importlib.machinery.SourceFileLoader('forge_stack', '/opt/forge/bin/container-stack')
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def verify(candidate, plan):
    require(digest(candidate / 'release.json') == plan['release_sha256'], 'Release differs from the independently selected release digest')
    tools = {name: str(ROOT / name) for name in ('cosign', 'opa')}
    return verify_bundle(candidate, ROOT / 'lab.pub', plan['source_sha256'], tools, ROOT / 'artifact.rego', expected_commit=plan.get('expected_commit'))


def settings_hash(stack):
    paths = [stack.SETTINGS, stack.ROOT / 'stack.env', stack.ROOT / 'compose.yaml']
    if stack.config().get('telemetry_enabled'):
        paths += [Path('/etc/forge/observability/compose.yaml')]
    return {str(path): digest(path) for path in paths}


def schema(stack):
    query = "SELECT COALESCE(jsonb_object_agg(version,checksum),'{}'::jsonb) FROM commerce.schema_migrations"
    result = stack.db('psql', '-XAt', '--dbname=forge_commerce', '-U', 'forge_owner', '-c', query, stdout=subprocess.PIPE)
    return json.loads(result.stdout)


def source_schema(candidate):
    files = json.loads((candidate / 'source-manifest.json').read_text())['files']
    prefix = 'internal/commerce/'
    selected = {name[len(prefix):]: checksum for name, checksum in files.items() if name.startswith(prefix + 'migrations/') and name.endswith('.sql')}
    require(bool(selected), 'Source migration inventory is empty')
    return selected


def config_id(archive, platform):
    # inspect_oci verifies every referenced blob before this descriptor is used.
    images = inspect_oci(archive)
    with tarfile.open(archive) as contents:
        manifest = json.load(contents.extractfile('blobs/sha256/' + images[platform]['digest'][7:]))
    return manifest['config']['digest']


def copy_candidate(source, destination):
    source = source.resolve(strict=True)
    require(source.is_dir(), 'Bundle must be a directory')
    total = 0
    count = 0
    for file in sorted(source.rglob('*')):
        require(not file.is_symlink(), 'Symlinks are forbidden in promotion input')
        if file.is_dir():
            continue
        info = file.stat()
        require(stat.S_ISREG(info.st_mode), 'Only regular bundle files are accepted')
        total += info.st_size
        count += 1
        require(count <= 300 and total <= 300 * 1024 * 1024, 'Promotion input exceeds its size budget')
        relative = file.relative_to(source)
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        # O_NOFOLLOW also rejects a last-component symlink introduced while copying.
        descriptor = os.open(file, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(descriptor, 'rb') as reader, target.open('xb') as output:
            require(stat.S_ISREG(os.fstat(reader.fileno()).st_mode), 'Input changed to a special file')
            remaining = info.st_size
            while remaining:
                block = reader.read(min(remaining, 1024 * 1024))
                require(bool(block), 'Input shortened during copy')
                output.write(block)
                remaining -= len(block)
            require(not reader.read(1), 'Input grew during copy')
        target.chmod(0o600)


def plan_release(args, stack):
    require(stack.config()['phase'] == 'primary', 'Only the existing primary profile can be promoted')
    STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    identity = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + secrets.token_hex(4)
    folder = STATE / identity
    candidate = folder / 'bundle'
    candidate.mkdir(parents=True, mode=0o700)
    plan = {'id': identity, 'source_sha256': args.expected_source, 'release_sha256': args.expected_release, 'expected_commit': args.expected_commit}
    copy_candidate(args.bundle, candidate)
    verify(candidate, plan)
    require(schema(stack) == source_schema(candidate), 'Patch promotion requires exactly the applied migration checksums; schema changes need a separate expand/contract procedure')
    plan.update(previous=stack.config(), settings_hashes=settings_hash(stack), trusted_key_sha256=digest(ROOT / 'lab.pub'), schema=source_schema(candidate), image=config_id(candidate / 'app.oci.tar', 'linux/arm64'), test_image=config_id(candidate / 'tests.oci.tar', 'linux/arm64'), state='planned')
    write_json(folder / 'plan.json', plan)
    print('VERIFIED PLAN:', identity, flush=True)
    print('Release:', plan['release_sha256'], 'ARM64 config:', plan['image'], flush=True)
    print('No running containers or live settings were changed.', flush=True)
    return plan


def patch_transaction(stack, data, plan, checkpoint):
    """Keep the authoritative DB; on failure restore only the previous app images."""
    backup = stack.backup()  # Existing helper also restores the dump to a separate DB.
    try:
        stack.compose('stop', *stack.consumers())
        before = stack.fingerprint()
        checkpoint('deploying', backup=str(backup), before_fingerprint=before)
        selected = dict(data, previous_image=data['image'], image=plan['image'], test_image=plan['test_image'], image_tag='verified-release:' + plan['release_sha256'])
        stack.save(selected)
        require(stack.fingerprint() == before, 'Database changed during the quiesced image selection')
        stack.compose('up', '-d', '--no-deps', '--pull', 'never', '--wait', '--wait-timeout', '180', *stack.consumers())
        stack.ready()
        stack.verify()
        after = stack.fingerprint()
        require(after == before, 'Idle lab database changed during patch verification; retain data and inspect the candidate')
        checkpoint('promoted', after_fingerprint=after, database_restored=False)
    except BaseException:
        # Stop candidate writers before selecting old images. Never restore a DB dump
        # over potentially newer writes, even when application rollback is necessary.
        try:
            stack.compose('stop', *stack.consumers())
            stack.save(data)
            stack.compose('up', '-d', '--no-deps', '--pull', 'never', '--wait', '--wait-timeout', '180', *stack.consumers())
            stack.ready()
            stack.verify()
            checkpoint('rolled-back', database_restored=False)
        except BaseException:
            checkpoint('rollback-needs-repair', database_restored=False)
            raise
        raise


def apply_release(args, stack):
    require(args.plan_id and '/' not in args.plan_id and '..' not in args.plan_id, 'Invalid plan identifier')
    folder = STATE / args.plan_id
    plan_path = safe_file(folder, 'plan.json')
    plan = json.loads(plan_path.read_text())
    require(plan['id'] == args.plan_id and plan['state'] == 'planned', 'Plan has already been attempted or is invalid; create a new reviewed plan')
    require(plan['trusted_key_sha256'] == digest(ROOT / 'lab.pub'), 'Enrolled trust anchor changed after planning')
    verify(folder / 'bundle', plan)
    require(settings_hash(stack) == plan['settings_hashes'] and stack.config() == plan['previous'], 'Live settings changed after planning; refusing stale plan')
    require(schema(stack) == plan['schema'], 'Applied migration history changed after planning')
    for name, expected in (('app.oci.tar', plan['image']), ('tests.oci.tar', plan['test_image'])):
        require(config_id(folder / 'bundle' / name, 'linux/arm64') == expected, 'Planned OCI config identity changed')
        stack.run(['docker', 'image', 'load', '--input', folder / 'bundle' / name])
        require(stack.image_id(expected) == expected, 'Loaded image does not match the verified immutable config ID')

    def checkpoint(state, **values):
        plan.update(values, state=state, updated_at=datetime.now(timezone.utc).isoformat())
        temporary = folder / '.plan-next'
        write_json(temporary, plan)
        temporary.replace(plan_path)

    checkpoint('attempted')
    patch_transaction(stack, plan['previous'], plan, checkpoint)
    receipt = {k: v for k, v in plan.items() if k not in ('previous', 'settings_hashes')}
    evidence = Path('/srv/forge/artifacts') / ('promotion-' + plan['id'] + '.json')
    write_json(evidence, receipt)
    os.chown(evidence, 0, grp.getgrnam('forge-ops').gr_gid)
    evidence.chmod(0o640)
    print('PROMOTED:', plan['id'], 'Evidence:', evidence, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest='action', required=True)
    plan = actions.add_parser('plan')
    plan.add_argument('bundle', type=Path)
    plan.add_argument('--expected-source', required=True)
    plan.add_argument('--expected-release', required=True)
    plan.add_argument('--expected-commit')
    apply = actions.add_parser('apply')
    apply.add_argument('plan_id')
    args = parser.parse_args()
    require(os.geteuid() == 0 and socket.gethostname() == 'mac-svr', 'Run through sudo on mac-svr')
    os.umask(0o077)
    lock = open('/run/lock/forge-container-stack.lock', 'a')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    stack = stack_module()
    if args.action == 'plan':
        plan_release(args, stack)
    else:
        apply_release(args, stack)


if __name__ == '__main__':
    try:
        main()
    except (RuntimeError, KeyError, ValueError, OSError, subprocess.SubprocessError) as error:
        raise SystemExit('PROMOTION DENIED/FAILED: ' + str(error))
