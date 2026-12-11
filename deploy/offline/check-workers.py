"""Reconcile the optional long-running LiftControl workers on the Docker host."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
from urllib.request import urlopen

ROOT = Path('/opt/liftcontrol')
WORKERS = ('push-worker', 'native-push-worker', 'inspection-reminder-worker')
OVERLAYS = ('v05', 'v06', 'push', 'public', 'updates', 'fcm', 'fcm-updates',
            'media', 'uploads', 'inspections')
STATUS_FILE = 'host-worker-status.json'
MIN_UPTIME = 10


def output(command):
    return subprocess.run(command, cwd=ROOT, capture_output=True, check=True,
                          text=True, timeout=25).stdout


def compose_command():
    command = ['docker', 'compose', '-f', 'compose.yaml', '-f', 'compose.api.yaml',
               '-f', 'compose.v04.yaml']
    for overlay in OVERLAYS:
        filename = f'compose.{overlay}.yaml'
        path = ROOT / filename
        if path.is_file() and path.stat().st_size:
            command.extend(('-f', filename))
    return command


def inspect_service(compose, service):
    ids = output([*compose, 'ps', '--all', '--quiet', service]).split()
    if not ids:
        return None
    if len(ids) != 1:
        raise ValueError(f'Unexpected container count for {service}')
    # Only collect runtime state, never the container's environment or credentials.
    fields = '{{json .State}}\t{{.Image}}\t{{.RestartCount}}'
    raw, image, restarts = output(['docker', 'inspect', '--format', fields, ids[0]]).strip().split('\t')
    return ids[0], json.loads(raw), image, int(restarts)


def describe(container, expected_image):
    if container is None:
        return {'state': 'missing'}
    _, state, image, _ = container
    result = {'state': 'stopped', 'exit_code': state['ExitCode'], 'oom': state['OOMKilled']}
    if image != expected_image:
        result['state'] = 'image_mismatch'
    elif state['Restarting']:
        result['state'] = 'restarting'
    elif state['Paused']:
        result['state'] = 'paused'
    elif state['Running']:
        health = state.get('Health', {}).get('Status')
        result['state'] = {'starting': 'starting', 'unhealthy': 'unhealthy'}.get(health, 'running')
    return result


def publish(rows):
    path = ROOT / 'updates' / STATUS_FILE
    with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            ok = bool(rows) and all(row['state'] in ('running', 'disabled') for row in rows.values())
            json.dump({'updated': int(time.time()), 'ok': ok, 'workers': rows}, handle)
            handle.flush()
            temporary.chmod(0o644)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
    return ok


def check(after_update):
    compose = compose_command()
    rows = {}
    try:
        # Keep retries away from an interrupted deployment with an unavailable API.
        with urlopen('http://127.0.0.1:18080/api/health/', timeout=5) as response:
            if json.load(response).get('status') != 'ok':
                raise ValueError('API health check failed')
        api = inspect_service(compose, 'api')
        if api is None or describe(api, api[2])['state'] not in ('running', 'starting'):
            raise ValueError('API container is not ready')
        configured = set(output([*compose, 'config', '--services']).split())
        if after_update and 'inspection-reminder-worker' not in configured:
            raise ValueError('Inspection reminder worker missing in Compose')
        pending = {}
        for worker in WORKERS:
            if worker not in configured:
                rows[worker] = {'state': 'disabled'}
                continue
            try:
                container = inspect_service(compose, worker)
                row = rows[worker] = describe(container, api[2])
                if row['state'] in ('stopped', 'missing', 'image_mismatch') and not after_update:
                    if row['state'] != 'stopped':
                        image = output(['docker', 'image', 'inspect', '--format', '{{.Id}}',
                                        'liftcontrol-api:0.6']).strip()
                        if image != api[2]:
                            row['state'] = 'image_mismatch'
                            continue
                        recreate = '--no-recreate' if container is None else '--force-recreate'
                        output([*compose, 'up', '-d', '--no-deps', '--no-build', '--pull', 'never',
                                recreate, worker])
                    else:
                        output(['docker', 'start', container[0]])
                    print(f'WORKER_RECOVERY_ATTEMPT {worker} {row}', flush=True)
                    container = inspect_service(compose, worker)
                pending[worker] = container
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                rows[worker] = {'state': 'error'}
                print(f'WORKER_CHECK_ERROR {worker} {type(error).__name__}', flush=True)
        if after_update or any(row['state'] in ('missing', 'stopped', 'image_mismatch')
                               for row in rows.values()):
            time.sleep(MIN_UPTIME)
        for worker, before in pending.items():
            try:
                current = inspect_service(compose, worker)
                row = describe(current, api[2])
                if (row['state'] == 'running' and before is not None
                        and (current[0], current[1]['StartedAt'], current[3]) !=
                        (before[0], before[1]['StartedAt'], before[3])):
                    row['state'] = 'restarting'
                rows[worker] = row
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                rows[worker] = {'state': 'error'}
                print(f'WORKER_CHECK_ERROR {worker} {type(error).__name__}', flush=True)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f'WORKER_CHECK_UNAVAILABLE {type(error).__name__}', flush=True)
        rows = {worker: {'state': 'error'} for worker in WORKERS}

    for worker, row in rows.items():
        print(f'WORKER_STATUS {worker} {row}', flush=True)
    return 0 if publish(rows) else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--after-update', action='store_true',
                        help='Verify worker startup while the calling installer owns the update lock.')
    args = parser.parse_args()
    if args.after_update:
        return check(after_update=True)
    with (ROOT / '.panel-update.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print('WORKER_CHECK_DEFERRED_PANEL_UPDATE', flush=True)
            return 0
        return check(after_update=False)


if __name__ == '__main__':
    raise SystemExit(main())
