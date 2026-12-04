"""Real Docker compaction, runtime-data isolation and subsequent offline build."""
import argparse
import importlib.util
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
import tarfile
import sys


def run(*args, **kwargs):
    try:
        return subprocess.run(args, check=True, **kwargs)
    except subprocess.CalledProcessError as error:
        # Captured helper diagnostics must remain visible on a failed CI run.
        if error.stdout:
            print(error.stdout, file=sys.stderr)
        if error.stderr:
            print(error.stderr, file=sys.stderr)
        raise


def inspect(image):
    return json.loads(run('docker', 'image', 'inspect', image, capture_output=True, text=True).stdout)[0]


def deep_fixture(compact, source, root):
    """Reproduce the installed 496-layer chain without BuildKit building it."""
    container = run('docker', 'create', '--network', 'none', '--entrypoint', '/bin/true',
                    source['Id'], capture_output=True, text=True).stdout.strip()
    rootfs = root/'fixture-rootfs.tar'
    try:
        with rootfs.open('wb') as output:
            run('docker', 'export', container, stdout=output)
    finally:
        run('docker', 'rm', '-v', container)
    digest = hashlib.sha256()
    with rootfs.open('rb') as contents:
        for chunk in iter(lambda: contents.read(1024 * 1024), b''):
            digest.update(chunk)
    config = json.loads(compact.archive_config(source, digest.hexdigest()))
    layers = []
    for index in range(495):
        stream = io.BytesIO()
        with tarfile.open(fileobj=stream, mode='w') as archive:
            row = tarfile.TarInfo('compact-layer-%d' % index)
            row.size = 1
            archive.addfile(row, io.BytesIO(b'x'))
        raw = stream.getvalue()
        layers.append(raw)
        config['rootfs']['diff_ids'].append('sha256:' + hashlib.sha256(raw).hexdigest())
        config['history'].append({'created_by': 'CI synthetic layer %d' % index})
    raw_config = json.dumps(config, separators=(',', ':')).encode()
    filename = hashlib.sha256(raw_config).hexdigest()+'.json'
    tag = 'liftcontrol-api:compact-deep-fixture'
    names = ['layer.tar'] + ['extra-%d.tar' % index for index in range(len(layers))]
    manifest = json.dumps([{'Config': filename, 'RepoTags': [tag], 'Layers': names}]).encode()
    process = subprocess.Popen(['docker', 'load'], stdin=subprocess.PIPE)
    try:
        with process.stdin, tarfile.open(fileobj=process.stdin, mode='w|') as archive:
            for name, raw in [(filename, raw_config), ('manifest.json', manifest), *zip(names[1:], layers)]:
                row = tarfile.TarInfo(name)
                row.size = len(raw)
                archive.addfile(row, io.BytesIO(raw))
            row = tarfile.TarInfo('layer.tar')
            row.size = rootfs.stat().st_size
            with rootfs.open('rb') as contents:
                archive.addfile(row, contents)
    except BaseException:
        process.terminate()
        process.wait()
        raise
    assert process.wait() == 0
    rootfs.unlink()
    assert len(inspect(tag)['RootFS']['Layers']) == 496
    return tag


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image', required=True)
    parser.add_argument('--package', type=Path, required=True)
    args = parser.parse_args()
    helper = args.package/'compact-image.py'
    spec = importlib.util.spec_from_file_location('compact', helper)
    compact = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(compact)
    fixture = 'liftcontrol-api:compact-fixture'
    flat_tag = 'liftcontrol-api:compact-verified'
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        (root/'Dockerfile').write_text('''ARG BASE_IMAGE
FROM ${BASE_IMAGE}
USER root
RUN mkdir /app/compact-probe && printf 'original fixture\\n' > /app/compact-probe/file && chmod 640 /app/compact-probe/file && ln -s file /app/compact-probe/link && chown -R 10001:10001 /app/compact-probe
USER 10001:10001
''')
        run('docker', 'build', '--build-arg', 'BASE_IMAGE='+args.image, '-t', fixture, str(root))
        container = run('docker', 'run', '-d', '--network', 'none', '-e', 'LIVE_ONLY=not-in-image',
                        '--entrypoint', 'python', fixture, '-c', 'import time; time.sleep(600)',
                        capture_output=True, text=True).stdout.strip()
        try:
            run('docker', 'exec', container, 'python', '-c',
                "from pathlib import Path; Path('/app/compact-probe/live-secret').write_text('runtime-only')")
            source = inspect(fixture)
            deep = deep_fixture(compact, source, root)
            flat_id = run('python3', str(helper), deep,
                          capture_output=True, text=True)
            print(flat_id.stderr, end='')
            flat_id = flat_id.stdout.strip()
            result = inspect(flat_id)
            assert len(result['RootFS']['Layers']) == 1
            assert compact.normalized_config(result['Config']) == compact.normalized_config(source['Config'])
            assert inspect(fixture)['Id'] == source['Id'], 'source tag changed'
            assert json.loads(run('docker', 'inspect', container, capture_output=True, text=True).stdout)[0]['State']['Running']
            probe = """import hashlib,json,os; from pathlib import Path; import gunicorn
p=Path('/app/compact-probe/file'); print(json.dumps({'uid':os.getuid(),'gid':os.getgid(),'cwd':os.getcwd(),'hash':hashlib.sha256(p.read_bytes()).hexdigest(),'mode':p.stat().st_mode,'owner':p.stat().st_uid,'symlink':os.readlink(p.with_name('link')),'runtime_secret':p.with_name('live-secret').exists(),'runtime_env':os.getenv('LIVE_ONLY')}))"""
            before = run('docker', 'run', '--rm', '--network', 'none', '--entrypoint', 'python', fixture,
                         '-c', probe, capture_output=True, text=True).stdout
            after = run('docker', 'run', '--rm', '--network', 'none', '--entrypoint', 'python', flat_id,
                        '-c', probe, capture_output=True, text=True).stdout
            assert json.loads(before) == json.loads(after)
            assert json.loads(after)['runtime_secret'] is False
            assert json.loads(after)['runtime_env'] is None
            assert json.loads(after)['uid'] == 10001
            run('docker', 'run', '--rm', '--network', 'none', '--entrypoint', 'python', flat_id,
                '-c', "from pathlib import Path; assert Path('/compact-layer-494').read_text()=='x'")
            run('docker', 'tag', flat_id, flat_tag)
            run('docker', 'build', '--pull=false', '--network', 'none', '--build-arg', 'BASE_IMAGE='+flat_tag,
                '-t', 'liftcontrol-api:compacted-patch', str(args.package))
            run('docker', 'run', '--rm', '--read-only', '--network', 'none', '--cap-drop', 'ALL',
                '-e', 'DJANGO_DEBUG=True', '--entrypoint', 'python', 'liftcontrol-api:compacted-patch',
                'manage.py', 'check')
            patched = inspect('liftcontrol-api:compacted-patch')
            assert len(patched['RootFS']['Layers']) < 20
            again = run('python3', str(helper), 'liftcontrol-api:compacted-patch',
                        capture_output=True, text=True).stdout.strip()
            assert again == patched['Id'], 'shallow image should be reused'
            print('COMPACTION_RUNTIME_ISOLATION_AND_OFFLINE_BUILD_VERIFIED')
        finally:
            run('docker', 'rm', '-fv', container)


if __name__ == '__main__':
    main()
