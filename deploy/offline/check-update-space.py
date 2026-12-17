"""Estimate update space on the filesystems that will actually hold the data."""
import argparse
from pathlib import Path
import shutil

RESERVE = 1024**3


def filesystem_budgets(source, media, rollback, archives, database_bytes):
    media_bytes = sum(path.stat().st_size for path in source.rglob('*') if path.is_file())
    planned = [
        (rollback, database_bytes),
        (archives, media_bytes * 2 + database_bytes * 2),
    ]
    if source.resolve() != media.resolve():
        planned.append((media, media_bytes * 3))
    elif media.stat().st_dev != archives.stat().st_dev:
        # Legacy attachments can be registered in place even when archives
        # are written to another disk. Leave space on the media disk as well.
        planned.append((media, media_bytes))

    devices = {}
    for path, required in planned:
        devices.setdefault(path.stat().st_dev, []).append((path, required))
    for parts in devices.values():
        paths = [path for path, _ in parts]
        yield paths, RESERVE + sum(required for _, required in parts)


def check(source, media, rollback, archives, database_bytes):
    shortages = []
    for paths, required in filesystem_budgets(source, media, rollback, archives, database_bytes):
        available = shutil.disk_usage(paths[0]).free
        locations = ', '.join(map(str, paths))
        print(f'UPDATE_SPACE {locations}: свободно {available / RESERVE:.2f} ГиБ, '
              f'нужно {required / RESERVE:.2f} ГиБ', flush=True)
        if available < required:
            shortages.append(locations)
    if shortages:
        raise SystemExit('UPDATE_SPACE_LOW: недостаточно места, службы продолжают работать. '
                         + '; '.join(shortages))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('source', 'media', 'rollback', 'archives'):
        parser.add_argument(name, type=Path)
    parser.add_argument('database_bytes', type=int)
    args = parser.parse_args()
    if args.database_bytes <= 0 or not all(path.is_dir() for path in
            (args.source, args.media, args.rollback, args.archives)):
        parser.error('Нужны существующие каталоги и размер действующей базы.')
    check(args.source, args.media, args.rollback, args.archives, args.database_bytes)
