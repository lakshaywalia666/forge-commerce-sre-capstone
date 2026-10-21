#!/usr/bin/env python3
"""Exercise Git byte binding, promotion staleness and same-DB app rollback."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import digest, write_json
from git_source import capture, git

spec = importlib.util.spec_from_file_location('promotion', Path(__file__).resolve().parents[1] / 'deploy/promotion/promote.py')
promotion = importlib.util.module_from_spec(spec)
spec.loader.exec_module(promotion)


class GitBinding(unittest.TestCase):
    def test_exact_commit_and_rejections(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            git(root, 'init', '-q')
            git(root, 'config', 'user.name', 'Forge CI test')
            git(root, 'config', 'user.email', 'ci@example.invalid')
            (root / 'source.txt').write_text('tracked source\n')
            git(root, 'add', 'source.txt')
            git(root, 'commit', '-qm', 'Synthetic fixture')
            commit = git(root, 'rev-parse', 'HEAD').decode().strip()
            manifest = {'files': {'source.txt': digest(root / 'source.txt')}, 'sha256': 'a' * 64}
            self.assertEqual(capture(root, commit, root, manifest)['commit'], commit)
            with self.assertRaisesRegex(RuntimeError, 'triggering Git commit'):
                capture(root, '0' * 40, root, manifest)
            (root / 'source.txt').write_text('changed working copy\n')
            with self.assertRaisesRegex(RuntimeError, 'clean checkout'):
                capture(root, commit, root, manifest)
            git(root, 'checkout', '--', 'source.txt')
            with tempfile.TemporaryDirectory() as changed:
                (Path(changed) / 'source.txt').write_text('changed snapshot\n')
                with self.assertRaisesRegex(RuntimeError, 'differ from the Git object'):
                    capture(root, commit, Path(changed), manifest)
            (root / 'untracked.txt').write_text('uncommitted build input\n')
            with self.assertRaisesRegex(RuntimeError, 'clean checkout'):
                capture(root, commit, root, manifest)


class FakeStack:
    def __init__(self, failure=None):
        self.data = {'image': 'old-app', 'test_image': 'old-tests'}
        self.calls = []
        self.failure = failure
        self.stopped = False

    def backup(self):
        self.calls.append(('backup-and-separate-restore',))
        return '/verified-synthetic.dump'

    def consumers(self):
        return ['api', 'relay', 'worker']

    def compose(self, *args):
        self.calls.append(args)
        if args[0] == 'stop':
            self.stopped = True
        elif args[0] == 'up':
            self.stopped = False
            if self.failure == 'health' and self.data['image'] == 'new-app':
                raise RuntimeError('candidate failed real Compose health wait')

    def fingerprint(self):
        if self.failure == 'fingerprint-read' and self.stopped:
            self.failure = None
            raise RuntimeError('synthetic database read failure')
        return 'unchanged-business-database'

    def save(self, data):
        self.calls.append(('save', data['image']))
        self.data = dict(data)

    def ready(self):
        self.calls.append(('ready', self.data['image']))

    def verify(self):
        self.calls.append(('verify', self.data['image']))


class PromotionControl(unittest.TestCase):
    plan = {'image': 'new-app', 'test_image': 'new-tests', 'release_sha256': 'a' * 64}

    def test_success_preserves_database(self):
        stack = FakeStack()
        states = []
        promotion.patch_transaction(stack, dict(stack.data), self.plan, lambda state, **values: states.append((state, values)))
        self.assertEqual(stack.data['image'], 'new-app')
        self.assertEqual(states[-1][0], 'promoted')
        self.assertFalse(states[-1][1]['database_restored'])

    def test_candidate_health_failure_restores_only_app_images(self):
        stack = FakeStack('health')
        states = []
        with self.assertRaisesRegex(RuntimeError, 'health wait'):
            promotion.patch_transaction(stack, dict(stack.data), self.plan, lambda state, **values: states.append((state, values)))
        self.assertEqual(stack.data['image'], 'old-app')
        self.assertEqual(states[-1][0], 'rolled-back')
        self.assertFalse(states[-1][1]['database_restored'])
        self.assertFalse(stack.stopped)
        self.assertLess(stack.calls.index(('stop', 'api', 'relay', 'worker'), 2), stack.calls.index(('save', 'old-app')))

    def test_read_failure_after_stop_resumes_previous_app(self):
        stack = FakeStack('fingerprint-read')
        with self.assertRaisesRegex(RuntimeError, 'database read'):
            promotion.patch_transaction(stack, dict(stack.data), self.plan, lambda *args, **kwargs: None)
        self.assertEqual(stack.data['image'], 'old-app')
        self.assertFalse(stack.stopped)

    def test_stale_plan_is_denied_before_image_load(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory) / 'test-plan'
            folder.mkdir()
            write_json(folder / 'plan.json', {'id': 'test-plan', 'state': 'planned', 'trusted_key_sha256': 'key', 'settings_hashes': {'old': 'configuration'}, 'previous': {}})
            stack = SimpleNamespace(config=lambda: {'image': 'different-now'}, run=lambda *a: self.fail('stale plan loaded an image'))
            with patch.object(promotion, 'STATE', Path(directory)), patch.object(promotion, 'digest', return_value='key'), patch.object(promotion, 'verify'), patch.object(promotion, 'settings_hash', return_value={'changed': 'configuration'}):
                with self.assertRaisesRegex(RuntimeError, 'stale plan'):
                    promotion.apply_release(SimpleNamespace(plan_id='test-plan'), stack)

    def test_candidate_rejects_symlinks(self):
        with tempfile.TemporaryDirectory() as directory:
            source, target = Path(directory) / 'input', Path(directory) / 'target'
            source.mkdir()
            target.mkdir()
            (source / 'link').symlink_to('/etc/passwd')
            with self.assertRaisesRegex(RuntimeError, 'Symlinks'):
                promotion.copy_candidate(source, target)


if __name__ == '__main__':
    unittest.main(verbosity=2)
