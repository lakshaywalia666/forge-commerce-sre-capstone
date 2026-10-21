#!/usr/bin/env python3
"""Read-only Mac-host smoke test of the real dashboard and Grafana memory budget.

Six bounded batches query the provisioned Prometheus targets over 30 minutes.
This is not a peak-demand or long-duration capacity certification.
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import subprocess
import time
import urllib.request


def runtime():
    raw = json.loads(subprocess.check_output(['docker', 'inspect', 'forge-runtime-grafana-1']))[0]
    relative = next(line.split(':', 2)[2] for line in Path(f"/proc/{raw['State']['Pid']}/cgroup").read_text().splitlines()
                    if line.startswith('0::'))
    group = Path('/sys/fs/cgroup' + relative)
    events = dict(line.split() for line in (group / 'memory.events').read_text().splitlines())
    stats = dict(line.split() for line in (group / 'memory.stat').read_text().splitlines())
    return {'id': raw['Id'], 'restart_count': raw['RestartCount'], 'max_events': int(events['max']),
            'memory_current': int((group / 'memory.current').read_text()), 'memory_peak': int((group / 'memory.peak').read_text()),
            'oom_kill_events': int(events['oom_kill']), 'anon_bytes': int(stats['anon']), 'file_bytes': int(stats['file']),
            'memory_limit': raw['HostConfig']['Memory'], 'nano_cpus': raw['HostConfig']['NanoCpus']}


def get(path):
    with urllib.request.urlopen('http://127.0.0.1:3000' + path, timeout=20) as response:
        return json.load(response)


def main():
    dashboard = get('/api/dashboards/uid/forge-runtime')['dashboard']
    expressions = [target['expr'] for panel in dashboard['panels'] for target in panel.get('targets', []) if target.get('expr')]
    if not 1 <= len(expressions) <= 32:
        raise RuntimeError('Expected a bounded provisioned dashboard query set')
    before, samples, completed = runtime(), [], 0
    for batch in range(6):
        now = int(time.time() * 1000)
        body = {'from': str(now - 1800000), 'to': str(now), 'queries': [
            {'refId': f'Q{i}', 'datasource': {'type': 'prometheus', 'uid': 'forge-prometheus'}, 'expr': expression,
             'range': True, 'instant': False, 'format': 'time_series', 'intervalMs': 5000, 'maxDataPoints': 360}
            for i, expression in enumerate(expressions)]}
        request = urllib.request.Request('http://127.0.0.1:3000/api/ds/query', data=json.dumps(body).encode(),
                                         headers={'Content-Type': 'application/json'})
        with urllib.request.urlopen(request, timeout=30) as response:
            data = json.load(response)
        if len(data['results']) != len(expressions) or any(result.get('error') or result.get('status', 200) >= 400 for result in data['results'].values()):
            raise RuntimeError('A real dashboard query failed')
        completed += len(expressions)
        sample = runtime()
        samples.append(sample)
        if (sample['id'], sample['restart_count'], sample['oom_kill_events']) != (before['id'], before['restart_count'], before['oom_kill_events']):
            raise RuntimeError('Grafana restarted or incurred an OOM kill during the check')
        if get('/api/health')['database'] != 'ok':
            raise RuntimeError('Grafana database health failed')
        if batch < 5:
            time.sleep(15)
    after = runtime()
    if after['memory_limit'] != 768 * 1048576 or after['nano_cpus'] != 1000000000:
        raise RuntimeError('Selected Grafana cgroup budgets are not installed')
    with urllib.request.urlopen('http://127.0.0.1:3000/metrics', timeout=10) as response:
        metrics = response.read().decode()
    match = re.search(r'^go_gc_gomemlimit_bytes\s+(\S+)', metrics, re.MULTILINE)
    if not match or int(float(match.group(1))) != 320 * 1048576:
        raise RuntimeError('The running Go soft memory limit differs')
    with urllib.request.urlopen('http://127.0.0.1:8081/readyz', timeout=5) as response:
        if response.status != 200:
            raise RuntimeError('Business application readiness failed')
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    report = {'checked_at': stamp, 'scope': __doc__, 'queries_passed': completed, 'samples': samples,
              'before': before, 'after': after, 'go_soft_limit_bytes': int(float(match.group(1))), 'application_ready': True,
              'observed_cgroup_peak_mib': round(after['memory_peak'] / 1048576, 2)}
    target = Path('/srv/forge/artifacts') / f'grafana-memory-query-check-{stamp}.json'
    target.write_text(json.dumps(report, indent=2) + '\n')
    print(f"PASS: {completed} dashboard query results; no new OOM/restarts; cgroup peak {report['observed_cgroup_peak_mib']} MiB")
    print('Evidence:', target)


if __name__ == '__main__':
    main()
