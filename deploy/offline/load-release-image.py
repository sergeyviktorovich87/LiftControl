"""Load a GitHub-built image identified by the signed update manifest."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

RELEASES = 'https://github.com/sergeyviktorovich87/LiftControl/releases/download'
RESERVE = 1024**3


def metadata(package):
    raw = json.loads((package / 'SERVER_IMAGE.json').read_text())
    if not (re.fullmatch(r'[0-9a-f]{64}', raw['sha256'])
            and re.fullmatch(r'sha256:[0-9a-f]{64}', raw['image_id'])
            and ('config_id' not in raw or isinstance(raw['config_id'],str) and re.fullmatch(r'sha256:[0-9a-f]{64}', raw['config_id']))
            and type(raw['bytes']) is int and 0 < raw['bytes'] <= RESERVE
            and type(raw['image_bytes']) is int and 0 < raw['image_bytes'] <= 2 * RESERVE):
        raise ValueError('PREBUILT_INVALID_MANIFEST')
    return raw


def verify_archive(path, spec):
    if path.stat().st_size != spec['bytes']:
        raise ValueError('PREBUILT_ARCHIVE_HASH_MISMATCH')
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024**2), b''):
            digest.update(block)
    if digest.hexdigest() != spec['sha256']:
        raise ValueError('PREBUILT_ARCHIVE_HASH_MISMATCH')


def require_space(path, required):
    available = shutil.disk_usage(path).free
    if available < required:
        raise OSError(f'PREBUILT_IMAGE_SPACE: {path}: доступно {available / RESERVE:.2f} ГиБ, '
                      f'нужно {required / RESERVE:.2f} ГиБ')


def docker(*args, **kwargs):
    return subprocess.run(['docker', *args], check=True, **kwargs)


def inspect(image_id):
    check = subprocess.run(['docker', 'image', 'inspect', image_id], capture_output=True, text=True)
    return json.loads(check.stdout)[0] if check.returncode == 0 else None


def runtime_image_id(spec):
    if 'config_id' not in spec:
        return spec['image_id']  # existing signed releases retain their strict single ID
    daemon = json.loads(docker('info', '--format', '{{json .}}', capture_output=True, text=True).stdout)
    status = daemon.get('DriverStatus') or []
    containerd = ['driver-type','io.containerd.snapshotter.v1'] in status
    if daemon.get('Driver') == 'overlayfs' and containerd:
        return spec['image_id']
    if daemon.get('Driver') == 'overlay2' and not containerd:
        return spec['config_id']
    raise ValueError('PREBUILT_UNSUPPORTED_DOCKER_STORAGE')


def load(package, version, commit, candidate):
    if not (re.fullmatch(r'\d+\.\d+\.\d+', version) and re.fullmatch(r'[0-9a-f]{40}', commit)):
        raise ValueError('PREBUILT_INVALID_RELEASE')
    spec = metadata(package)
    image_id = runtime_image_id(spec)
    export_tag = f'liftcontrol-api:prebuilt-{commit}'
    filename = f'LiftControl-v{version}-server-image.tar.gz'
    image = inspect(image_id)
    if not image:
        bundled = package / filename
        download_bytes = 0 if bundled.is_file() else spec['bytes']
        require_space(package, download_bytes + RESERVE)
        docker_root = Path(docker('info', '--format', '{{.DockerRootDir}}', capture_output=True, text=True).stdout.strip())
        for store in (docker_root, Path('/var/lib/containerd')):
            if store.is_dir():
                same_disk = store.stat().st_dev == package.stat().st_dev
                require_space(store, spec['image_bytes'] + RESERVE + (download_bytes if same_disk else 0))
        with tempfile.TemporaryDirectory(prefix='.server-image-', dir=package) as directory:
            archive = bundled
            if not bundled.is_file():
                archive = Path(directory) / filename
                subprocess.run([
                    'curl', '--disable', '--ipv4', '--fail', '--silent', '--show-error', '--location',
                    '--max-redirs', '5', '--proto', '=https', '--proto-redir', '=https', '--connect-timeout', '15',
                    '--retry', '2', '--retry-all-errors', '--max-time', '900',
                    '--max-filesize', str(spec['bytes']), '--output', str(archive),
                    f'{RELEASES}/v{version}/{filename}',
                ], check=True)
            verify_archive(archive, spec)
            docker('image', 'load', '--input', str(archive))
            image = inspect(image_id)
    if (not image or image['Id'] != image_id or image['Os'] != 'linux' or image['Architecture'] != 'amd64'
            or image['Config']['User'] != '10001:10001'
            or f'BUILD_COMMIT={commit}' not in image['Config'].get('Env', [])):
        raise ValueError('PREBUILT_IMAGE_IDENTITY_MISMATCH')
    docker('image', 'tag', image_id, candidate)
    if export_tag in (image.get('RepoTags') or []):
        docker('image', 'rm', export_tag)
    print('PREBUILT_IMAGE_READY', image_id)


if __name__ == '__main__':
    load(Path(sys.argv[1]), *sys.argv[2:])
