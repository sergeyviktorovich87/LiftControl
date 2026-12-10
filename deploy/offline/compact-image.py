"""Bound offline patch depth without exporting a running application container.

Only an immutable image is exported from a fresh, never-started container. Its
image configuration is copied as JSON into a single-layer Docker load archive;
no shell reconstruction of ENV/CMD and no runtime credentials or mounts.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import uuid

RESERVE = 1024 ** 3
MAX_LAYERS = 64


def docker(*args, **kwargs):
    kwargs.setdefault('check', True)
    return subprocess.run(['docker', *args], **kwargs)


def inspect_image(image):
    return json.loads(docker('image', 'inspect', image, capture_output=True, text=True).stdout)[0]


def require_space(paths, required):
    # Docker and containerd may use separate filesystems. Check both, without
    # adding the same requirement twice when they share one filesystem.
    checked = set()
    for path in paths:
        device = path.stat().st_dev
        if device in checked:
            continue
        checked.add(device)
        available = shutil.disk_usage(path).free
        if available < required:
            raise RuntimeError('IMAGE_COMPACTION_SPACE: доступно %.2f ГиБ, нужно %.2f ГиБ на %s; '
                               'рабочий API не остановлен.' % (available / 1024 ** 3, required / 1024 ** 3, path))


def archive_config(source, diff_id):
    created = datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')
    config = {
        'created': created,
        'architecture': source['Architecture'],
        'os': source['Os'],
        'config': source['Config'],
        'rootfs': {'type': 'layers', 'diff_ids': ['sha256:' + diff_id]},
        'history': [{'created': created, 'created_by': 'LiftControl compact ' + source['Id']}],
    }
    for original, key in [('Variant', 'variant'), ('OsVersion', 'os.version'), ('OsFeatures', 'os.features')]:
        if source.get(original):
            config[key] = source[original]
    return json.dumps(config, ensure_ascii=False, separators=(',', ':')).encode()


def write_archive(output, rootfs, config, tag):
    """Stream a Docker save/load archive, keeping only one rootfs copy on disk."""
    config_name = hashlib.sha256(config).hexdigest() + '.json'
    manifest = json.dumps([{'Config': config_name, 'RepoTags': [tag], 'Layers': ['layer.tar']}]).encode()
    with tarfile.open(fileobj=output, mode='w|') as archive:
        for name, content in [(config_name, config), ('manifest.json', manifest)]:
            row = tarfile.TarInfo(name)
            row.mode = 0o600
            row.size = len(content)
            archive.addfile(row, io.BytesIO(content))
        row = tarfile.TarInfo('layer.tar')
        row.mode = 0o600
        row.size = rootfs.stat().st_size
        with rootfs.open('rb') as contents:
            archive.addfile(row, contents)


def load_rootfs(rootfs, config, tag):
    process = subprocess.Popen(['docker', 'image', 'load'], stdin=subprocess.PIPE,
                               stdout=sys.stderr, stderr=sys.stderr)
    try:
        with process.stdin:
            write_archive(process.stdin, rootfs, config, tag)
    except BaseException:
        process.terminate()
        process.wait()
        raise
    if process.wait() != 0:
        raise RuntimeError('IMAGE_COMPACTION_LOAD_FAILED')


def normalized_config(config):
    # Docker drops absent/empty optional fields when decoding a config. Preserve
    # every nonempty field, including ENV order, command arrays and healthchecks.
    return {key: value for key, value in config.items() if value not in (None, '', [], {})}


def compact(image, max_layers=MAX_LAYERS, temp_root=None):
    if max_layers < 1:
        raise ValueError('max_layers must be positive')
    source = inspect_image(image)
    source_id = source['Id']
    if not re.fullmatch(r'sha256:[a-f0-9]{64}', source_id) or source['Os'] != 'linux':
        raise ValueError('IMAGE_COMPACTION_UNSUPPORTED_IMAGE')
    layers = len(source['RootFS']['Layers'])
    print('IMAGE_BUILD_BASE layers=%d limit=%d' % (layers, max_layers), file=sys.stderr, flush=True)
    if layers <= max_layers:
        return source_id
    docker_root = Path(json.loads(docker('info', '--format', '{{json .DockerRootDir}}',
                                       capture_output=True, text=True).stdout))
    if not docker_root.is_dir():
        raise RuntimeError('IMAGE_COMPACTION_REQUIRES_LOCAL_DOCKER')
    stores = [docker_root]
    if Path('/var/lib/containerd').is_dir():
        stores.append(Path('/var/lib/containerd'))
    # /tmp may be a small tmpfs even when the Docker disk has ample free space.
    # Keep this private, short-lived export on Docker's checked local filesystem.
    with tempfile.TemporaryDirectory(prefix='liftcontrol-compact-', dir=temp_root or docker_root) as folder:
        folder = Path(folder)
        require_space([folder, *stores], source['Size'] + RESERVE)
        name = 'liftcontrol-compact-' + uuid.uuid4().hex
        try:
            # No --volumes-from, bind mounts, runtime ENV, network or execution.
            docker('container', 'create', '--name', name, '--network', 'none',
                   '--entrypoint', '/bin/true', source_id, stdout=subprocess.DEVNULL)
            rootfs = folder / 'rootfs.tar'
            with rootfs.open('xb') as exported:
                os.chmod(rootfs, 0o600)
                docker('container', 'export', name, stdout=exported)
        finally:
            # Only our unique, never-started container and its anonymous volumes.
            docker('container', 'rm', '--volumes', name, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, check=False)
        # Account for imported blob + unpacked snapshot while export still exists.
        # Abort before loading and before the installer's API stop if space is low.
        require_space(stores, 2 * rootfs.stat().st_size + RESERVE)
        digest = hashlib.sha256()
        with rootfs.open('rb') as contents:
            for chunk in iter(lambda: contents.read(1024 * 1024), b''):
                digest.update(chunk)
        config = archive_config(source, digest.hexdigest())
        # containerd's image ID need not equal the config digest. Resolve a
        # unique local tag after load instead of assuming classic Docker IDs.
        tag = 'liftcontrol-api:compact-' + uuid.uuid4().hex
        try:
            load_rootfs(rootfs, config, tag)
            result = inspect_image(tag)
            result_id = result['Id']
            if (not re.fullmatch(r'sha256:[a-f0-9]{64}', result_id)
                    or result['RootFS']['Layers'] != ['sha256:' + digest.hexdigest()]
                    or result['Architecture'] != source['Architecture'] or result['Os'] != source['Os']
                    or normalized_config(result['Config']) != normalized_config(source['Config'])):
                raise RuntimeError('IMAGE_COMPACTION_CONFIG_MISMATCH')
        except BaseException:
            docker('image', 'rm', tag, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
            raise
    print('IMAGE_COMPACTED layers=%d->1 source=%s result=%s' % (layers, source_id, result_id),
          file=sys.stderr, flush=True)
    return result_id


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image')
    parser.add_argument('--max-layers', type=int, default=MAX_LAYERS)
    options = parser.parse_args()
    print(compact(options.image, options.max_layers))


if __name__ == '__main__':
    main()
