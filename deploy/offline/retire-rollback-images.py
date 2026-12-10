"""Keep image references for the two newest usable LiftControl rollback points."""
import argparse
from pathlib import Path
import re
import subprocess

POINT = re.compile(r'before-offline-(\d{8}-\d{6})')
SERVICES = 'push-worker|native-push-worker|inspection-reminder-worker'


def points(root):
    for folder in sorted(root.iterdir(), reverse=True):
        match = POINT.fullmatch(folder.name)
        if not match or folder.is_symlink() or not folder.is_dir():
            continue
        required = ('compose.rollback.yaml', 'database.dump', 'database.list',
                    'health.json', 'installed-source.txt')
        if not all((folder / name).is_file() and (folder / name).stat().st_size for name in required):
            continue
        stamp = match[1]
        images = re.findall(r'^    image: (\S+)$', (folder / required[0]).read_text(), re.M)
        allowed = re.compile(r'liftcontrol-api:(?:before-offline-|(?:' + SERVICES + r')-before-update-)' + stamp)
        if images and all(allowed.fullmatch(image) for image in images):
            yield sorted(set(images))


def retire(root):
    preserved = 0
    for images in points(root):
        if preserved < 2:
            result = subprocess.run(['docker', 'image', 'inspect', *images],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if result.returncode == 0:
                preserved += 1
            continue
        for image in images:
            result = subprocess.run(['docker', 'image', 'rm', image], capture_output=True, text=True)
            print('ROLLBACK_IMAGE_RETIRED' if result.returncode == 0 else 'ROLLBACK_IMAGE_RETAINED', image)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    retire(parser.parse_args().root)
