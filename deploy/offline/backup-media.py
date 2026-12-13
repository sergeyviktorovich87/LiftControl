"""Consistent database + immutable media backup, without pausing dispatch.

Publication writes the complete immutable file before its database transaction
commits. No committed files are removed; copying after pg_dump therefore retains
every file referenced by its database snapshot. Each archived byte is hashed.
"""
import argparse
from datetime import datetime, timezone
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import stat
import time
import tarfile
import tempfile


def sha256(file):
    digest=hashlib.sha256()
    for block in iter(lambda:file.read(1024*1024),b''):digest.update(block)
    return digest.hexdigest()


def archive_files(database, media, output):
    entries=[('database.dump',Path(database))]+[('media/'+p.relative_to(media).as_posix(),p) for p in sorted(Path(media).rglob('*')) if p.is_file()]
    manifest={}
    with tarfile.open(output,'w:gz') as archive:
        for name,path in entries:
            if path.is_symlink():raise ValueError('BACKUP_SYMLINK')
            before=path.stat()
            with path.open('rb') as file:digest=sha256(file)
            archive.add(path,arcname=name,recursive=False)
            after=path.stat()
            if (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):raise ValueError('BACKUP_SOURCE_CHANGED')
            manifest[name]={'size':before.st_size,'sha256':digest}
        data=json.dumps(manifest,sort_keys=True).encode()
        info=tarfile.TarInfo('manifest.json');info.size=len(data);info.mode=0o600
        archive.addfile(info,io.BytesIO(data))
    verify(output)


def verify(path):
    with tarfile.open(path,'r:gz') as archive:
        manifest=json.load(archive.extractfile('manifest.json'))
        if not isinstance(manifest, dict) or not manifest.get('database.dump', {}).get('size'):
            raise ValueError('BACKUP_DATABASE_MISSING')
        for name,item in manifest.items():
            if name.startswith('/') or '..' in Path(name).parts:raise ValueError('BACKUP_PATH')
            member=archive.getmember(name)
            if not member.isfile() or member.size!=item['size']:raise ValueError('BACKUP_MEMBER')
            if sha256(archive.extractfile(member))!=item['sha256']:raise ValueError('BACKUP_HASH')
    return len(manifest)


LOCAL_RETENTION = 7
ARCHIVE_NAME = re.compile(r'liftcontrol-\d{8}-\d{6}\.tar\.gz')


def retire_local_archives(directory):
    archives = sorted(
        path for path in directory.iterdir()
        if ARCHIVE_NAME.fullmatch(path.name) and not path.is_symlink() and path.is_file()
    )
    if len(archives) <= LOCAL_RETENTION:
        return
    keep = archives[-LOCAL_RETENTION:]
    for path in keep:
        verify(path)
    for path in archives[:-LOCAL_RETENTION]:
        path.unlink()
        print('LOCAL_BACKUP_RETIRED', path.name)



ROOT = Path('/opt/liftcontrol')
MEDIA = Path('/srv/liftcontrol-data/media')
BACKUPS = Path('/srv/liftcontrol-data/backups')
REQUEST_REPORT = 'host-backup-request.json'
ARCHIVE_REPORT = 'host-backup-archive.json'


def compose_command(root):
    command = ['docker', 'compose']
    for name in ('compose.yaml', 'compose.api.yaml', 'compose.v04.yaml', 'compose.v05.yaml',
                 'compose.v06.yaml', 'compose.push.yaml', 'compose.public.yaml', 'compose.updates.yaml',
                 'compose.fcm.yaml', 'compose.fcm-updates.yaml', 'compose.media.yaml', 'compose.uploads.yaml',
                 'compose.inspections.yaml', 'compose.backups.yaml'):
        if (root / name).is_file():
            command.extend(['-f', str(root / name)])
    return command


def report_dir(root):
    directory = root / 'updates'
    info = directory.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
        raise ValueError('UNSAFE_BACKUP_REPORT_DIRECTORY')
    return directory


def write_report(directory, name, value):
    with tempfile.NamedTemporaryFile(mode='w', dir=directory, delete=False) as file:
        temporary = Path(file.name)
        try:
            json.dump(value, file)
            file.flush()
            os.fsync(file.fileno())
            os.fchmod(file.fileno(), 0o644)
            os.replace(temporary, directory / name)
        finally:
            temporary.unlink(missing_ok=True)


def create_backup(after_update=False):
    root, media, backups = ROOT, MEDIA, BACKUPS
    backups.mkdir(parents=True, exist_ok=True, mode=0o750)
    if backups.is_symlink() or backups.stat().st_uid != 0:
        raise ValueError('UNSAFE_BACKUP_DIRECTORY')
    os.chown(backups, 0, 10001)
    backups.chmod(0o750)
    # The installer already owns this lock while taking its first full backup.
    with (root / '.panel-update.lock').open('a') as lock:
        if not after_update:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return backup_locked(root, media, backups)


def backup_locked(root, media, backups):
    command = compose_command(root)
    media_bytes=sum(p.stat().st_size for p in media.rglob('*') if p.is_file())
    database_bytes=int(subprocess.check_output(command+['exec','-T','db','psql','-U','postgres','-d','liftcontrol','-Atc','SELECT pg_database_size(current_database())'],cwd=root,text=True).strip())
    # Stop creating archives before they could consume the application's last
    # gigabyte. Original media and previous backups are never purged implicitly.
    if shutil.disk_usage(backups).free < media_bytes*2+database_bytes*2+1024**3:
        raise ValueError('BACKUP_SPACE_LOW: free space or configure archive retention')
    stamp=datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')
    target=backups/f'liftcontrol-{stamp}.tar.gz'
    with tempfile.TemporaryDirectory(prefix='.backup-',dir=backups) as temporary:
        database=Path(temporary)/'database.dump'
        with database.open('wb') as file:
            subprocess.run(command+['exec','-T','db','pg_dump','-U','postgres','-d','liftcontrol','-Fc'],stdout=file,check=True,cwd=root)
        with database.open('rb') as file:
            subprocess.run(command+['exec','-T','db','pg_restore','--list'],stdin=file,stdout=subprocess.DEVNULL,check=True,cwd=root)
        output = Path(temporary) / 'backup.tar.gz'
        archive_files(database, media, output)
        os.chown(output, 0, 10001)
        output.chmod(0o640)
        os.replace(output, target)
    write_report(report_dir(root), ARCHIVE_REPORT, {
        'name': target.name, 'updated': int(time.time()), 'bytes': target.stat().st_size,
    })
    config=root/'backup-remote.txt'
    remote=config.read_text().strip() if config.exists() else ''
    if remote:
        if not re.fullmatch(r'[A-Za-z0-9_.-]+@[A-Za-z0-9_.-]+:/[A-Za-z0-9_./-]+',remote):raise ValueError('Invalid remote destination')
        subprocess.run(['scp','-p','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes',str(target),remote.rstrip('/')+'/'],check=True,timeout=600)
        host,directory=remote.split(':',1)
        remote_hash=subprocess.check_output(['ssh','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes',host,'sha256sum',directory.rstrip('/')+'/'+target.name],timeout=60,text=True).split()[0]
        with target.open('rb') as file:local_hash=sha256(file)
        if remote_hash!=local_hash:raise ValueError('REMOTE_BACKUP_HASH_MISMATCH')
        print('LOCAL_AND_OFFSITE_BACKUP_VERIFIED',target.name)
    else:
        print('LOCAL_BACKUP_VERIFIED; OFFSITE_NOT_CONFIGURED',target.name)
    try:
        # Keep the backup usable even when an older retained archive is corrupt.
        # When configured, the new offsite copy was verified before rotation.
        retire_local_archives(backups)
    except (OSError, EOFError, ValueError, TypeError, AttributeError, KeyError, tarfile.TarError) as error:
        print('LOCAL_BACKUP_RETENTION_FAILED',type(error).__name__,flush=True)


def panel_tick():
    directory = report_dir(ROOT)
    with (ROOT / '.panel-backup.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        try:
            last = json.loads((directory / REQUEST_REPORT).read_text())
        except FileNotFoundError:
            last = {'request_id': 0, 'state': 'idle'}
        cursor = last['request_id']
        state = 'failed' if last['state'] == 'running' else last['state']
        result = subprocess.run(compose_command(ROOT) + [
            'exec', '-T', 'api', 'python', 'manage.py', 'pending_system_backup', '--after', str(cursor),
        ], cwd=ROOT, capture_output=True, text=True, timeout=30, check=True)
        request_id = json.loads(result.stdout)
        if request_id is None:
            write_report(directory, REQUEST_REPORT, {'request_id': cursor, 'state': state, 'updated': int(time.time())})
            return
        if type(request_id) is not int or request_id <= cursor:
            raise ValueError('INVALID_BACKUP_REQUEST')
        with (ROOT / '.panel-update.lock').open('a') as backup_lock:
            try:
                fcntl.flock(backup_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                write_report(directory, REQUEST_REPORT, {'request_id': cursor, 'state': state,
                                                         'updated': int(time.time())})
                return
            write_report(directory, REQUEST_REPORT, {'request_id': request_id, 'state': 'running',
                                                     'updated': int(time.time())})
            state = 'failed'
            try:
                create_backup(after_update=True)
                state = 'completed'
            finally:
                write_report(directory, REQUEST_REPORT, {'request_id': request_id, 'state': state,
                                                         'updated': int(time.time())})


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--verify')
    mode.add_argument('--after-update', action='store_true')
    mode.add_argument('--panel', action='store_true')
    options = parser.parse_args()
    if options.verify:
        print('BACKUP_VERIFIED', verify(options.verify))
        return
    if os.geteuid() != 0:
        raise ValueError('Run with sudo')
    if options.panel:
        panel_tick()
    else:
        create_backup(options.after_update)


if __name__ == '__main__':
    main()
