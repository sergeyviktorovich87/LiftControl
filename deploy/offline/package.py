"""Package a network-free update for an installed LiftControl server."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import tempfile
import tarfile
import zipfile

ROOT = Path(__file__).resolve().parents[2]
WHEELS = {
    'defusedxml-0.7.1-py2.py3-none-any.whl': 'a352e7e428770286cc899e2542b6cdaedb2b4953ff269a210103ec58f6198a61',
    'et_xmlfile-2.0.0-py3-none-any.whl': '7a91720bc756843502c3b7504c77b8fe44217c85c537d85037f0f536151b2caa',
    'openpyxl-3.1.5-py2.py3-none-any.whl': '5282c12b107bffeef825f4617dc029afaf41d0ea60823bbb665ef3079dc79de2',
    'reportlab-4.4.9-py3-none-any.whl': '68e2d103ae8041a37714e8896ec9b79a1c1e911d68c3bd2ea17546568cf17bfd',
}
FONT_DIR = Path('/usr/share/fonts/truetype/dejavu')


OCI_INDEX = 'application/vnd.oci.image.index.v1+json'
OCI_MANIFEST = 'application/vnd.oci.image.manifest.v1+json'
OCI_CONFIG = 'application/vnd.oci.image.config.v1+json'
DOCKER_INDEX = 'application/vnd.docker.distribution.manifest.list.v2+json'
DOCKER_MANIFEST = 'application/vnd.docker.distribution.manifest.v2+json'
DOCKER_CONFIG = 'application/vnd.docker.container.image.v1+json'
MAX_JSON_BLOB = 1024**2


def exported_config_id(archive, image_id):
    """Bind the classic config ID to the verified OCI descriptor chain."""
    with tarfile.open(archive, 'r:gz') as exported:
        members = {}
        for member in exported:
            if member.name in members:
                raise ValueError('PREBUILT_EXPORT_DUPLICATE_MEMBER')
            members[member.name] = member

        def read(name):
            item = members.get(name)
            if not item or not item.isfile() or not 0 < item.size <= MAX_JSON_BLOB:
                raise ValueError('PREBUILT_EXPORT_JSON_BLOB_INVALID')
            with exported.extractfile(item) as source:
                return source.read(MAX_JSON_BLOB+1)

        def descriptor(row):
            digest, size = row.get('digest'), row.get('size')
            if (not isinstance(digest,str) or not re.fullmatch(r'sha256:[a-f0-9]{64}',digest)
                    or type(size) is not int or not 0 < size <= MAX_JSON_BLOB):
                raise ValueError('PREBUILT_EXPORT_INVALID_DESCRIPTOR')
            payload = read('blobs/sha256/'+digest.split(':',1)[1])
            if len(payload) != size or hashlib.sha256(payload).hexdigest() != digest.split(':',1)[1]:
                raise ValueError('PREBUILT_EXPORT_DESCRIPTOR_MISMATCH')
            return json.loads(payload)

        def single_platform(row, depth=0):
            if depth > 4:
                raise ValueError('PREBUILT_EXPORT_INDEX_DEPTH')
            expected = row.get('platform')
            if expected is not None and (expected.get('os'),expected.get('architecture')) != ('linux','amd64'):
                raise ValueError('PREBUILT_EXPORT_WRONG_PLATFORM')
            body=descriptor(row)
            kind=row.get('mediaType')
            if body.get('schemaVersion') != 2 or body.get('mediaType',kind) != kind:
                raise ValueError('PREBUILT_EXPORT_WRONG_MEDIA')
            if kind in (OCI_INDEX,DOCKER_INDEX):
                children=body['manifests']
                executable=[]; attestations=[]
                for child in children:
                    annotation=child.get('annotations',{})
                    platform=child.get('platform',{})
                    if (annotation.get('vnd.docker.reference.type')=='attestation-manifest'
                            and child.get('mediaType')==OCI_MANIFEST
                            and (platform.get('os'),platform.get('architecture'))==('unknown','unknown')):
                        evidence=descriptor(child)
                        if (evidence.get('schemaVersion')!=2 or not evidence.get('layers') or
                                any(layer.get('mediaType')!='application/vnd.in-toto+json' for layer in evidence['layers'])):
                            raise ValueError('PREBUILT_EXPORT_INVALID_ATTESTATION')
                        attestations.append(annotation.get('vnd.docker.reference.digest'))
                    else:
                        executable.append(child)
                if len(executable)!=1 or any(ref!=executable[0].get('digest') for ref in attestations):
                    raise ValueError('PREBUILT_EXPORT_AMBIGUOUS_INDEX')
                return single_platform(executable[0],depth+1)
            if kind not in (OCI_MANIFEST,DOCKER_MANIFEST):
                raise ValueError('PREBUILT_EXPORT_WRONG_MEDIA')
            config=body['config']
            if config.get('mediaType') not in (OCI_CONFIG,DOCKER_CONFIG):
                raise ValueError('PREBUILT_EXPORT_WRONG_CONFIG_TYPE')
            payload=descriptor(config)
            if (payload.get('os'),payload.get('architecture')) != ('linux','amd64'):
                raise ValueError('PREBUILT_EXPORT_WRONG_PLATFORM')
            return config['digest']

        legacy = json.loads(read('manifest.json'))
        outer = json.loads(read('index.json'))
        rows = outer['manifests']
        if outer.get('schemaVersion')!=2 or len(legacy)!=1 or len(rows)!=1 or rows[0].get('digest')!=image_id:
            raise ValueError('PREBUILT_EXPORT_MANIFEST_MISMATCH')
        config_id = single_platform(rows[0])
        if legacy[0].get('Config') != 'blobs/sha256/'+config_id.split(':',1)[1]:
            raise ValueError('PREBUILT_EXPORT_CONFIG_MISMATCH')
        return config_id


def copy_tree(source, target):
    shutil.copytree(source,target,ignore=shutil.ignore_patterns('__pycache__','*.pyc','*.sqlite3'))


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--commit',required=True)
    parser.add_argument('--output',required=True)
    parser.add_argument('--wheel-dir',type=Path,required=True)
    parser.add_argument('--image-archive', type=Path)
    parser.add_argument('--image-id')
    parser.add_argument('--image-bytes', type=int)
    args=parser.parse_args()
    if args.image_archive and (not re.fullmatch(r'sha256:[0-9a-f]{64}', args.image_id or '') or not args.image_bytes):
        parser.error('A prebuilt archive requires its image ID and size')
    if not re.fullmatch(r'[0-9a-f]{40}',args.commit): raise ValueError('Use an exact source commit')
    web=ROOT/'web/dist'
    if '/static/web/assets/' not in (web/'index.html').read_text():
        raise ValueError('Build web with npm run build -- --base=/static/web/')
    version = re.search(r"^VERSION = '(\d+\.\d+\.\d+)'$", (ROOT/'backend/core/updates.py').read_text(), re.M).group(1)
    for filename, checksum in WHEELS.items():
        if hashlib.sha256((args.wheel_dir / filename).read_bytes()).hexdigest() != checksum:
            raise ValueError(f'Unexpected wheel checksum: {filename}')
    destination=Path(args.output).resolve();destination.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='liftcontrol-offline-update-') as temp:
        package=Path(temp)/f'LiftControl-v{version}-update'
        payload=package/'payload';payload.mkdir(parents=True)
        for folder in ('core','liftcontrol','templates','static'):
            copy_tree(ROOT/'backend'/folder,payload/folder)
        # Keep first-party PWA files, replace only generated Vite assets.
        shutil.rmtree(payload/'static/web/assets',ignore_errors=True)
        shutil.copytree(web/'assets',payload/'static/web/assets')
        shutil.copyfile(web/'index.html',payload/'templates/index.html')
        shutil.copyfile(ROOT/'backend/requirements.txt',payload/'requirements.txt')
        shutil.copyfile(ROOT/'deploy/api/PUBLISH-ANDROID.md',package/'PUBLISH-ANDROID.md')
        (package/'wheels').mkdir()
        for filename in WHEELS:
            shutil.copyfile(args.wheel_dir / filename, package / 'wheels' / filename)
        fonts=payload/'fonts'; fonts.mkdir()
        shutil.copyfile(FONT_DIR/'DejaVuSans.ttf',fonts/'DejaVuSans.ttf')
        shutil.copyfile('/usr/share/doc/fonts-dejavu-core/copyright',fonts/'DejaVu-LICENSE.txt')
        for filename in ('Dockerfile','update-panel.sh','UPDATE.md','compose.media.yaml','compose.uploads.yaml','compose.fcm-updates.yaml','compose.inspections.yaml','compose.backups.yaml','copy-media.py','backup-media.py','liftcontrol-panel-backup.service','liftcontrol-panel-backup.timer','compact-image.py','load-release-image.py','retire-rollback-images.py','check-workers.py','liftcontrol-workers.service','liftcontrol-workers.timer','github-updater.py','install-auto-update.sh','liftcontrol-github-update.service','liftcontrol-github-update.timer','github-update-bridge.py','liftcontrol-github-bridge.service','liftcontrol-github-bridge.timer'):
            shutil.copyfile(ROOT/'deploy/offline'/filename,package/filename)
        for filename in ('access.py','setup-public.sh','renew-public.sh','status-public.sh','rollback-public.sh'):
            shutil.copyfile(ROOT/'deploy/public'/filename,package/filename)
        for filename in ('configure-push.sh','compose.push.yaml','compose.updates.yaml','configure-fcm.py','compose.fcm.yaml','publish-update.py','publish-android.sh'):
            shutil.copyfile(ROOT/'deploy/api'/filename,package/filename)
        shutil.copyfile(ROOT/'docs/GITHUB_UPDATES.md',package/'GITHUB_UPDATES.md')
        (package/'SOURCE_COMMIT.txt').write_text(args.commit+'\n')
        (package/'VERSION.txt').write_text(version+'\n')
        if args.image_archive:
            config_id = exported_config_id(args.image_archive, args.image_id)
            with args.image_archive.open('rb') as stream:
                checksum = hashlib.file_digest(stream, 'sha256').hexdigest()
            (package/'SERVER_IMAGE.json').write_text(json.dumps({
                'sha256': checksum, 'bytes': args.image_archive.stat().st_size,
                'image_id': args.image_id, 'config_id': config_id, 'image_bytes': args.image_bytes,
            }, sort_keys=True) + '\n')
        files=sorted(path for path in package.rglob('*') if path.is_file())
        manifest=''.join(hashlib.sha256(path.read_bytes()).hexdigest()+'  '+path.relative_to(package).as_posix()+'\n' for path in files)
        (package/'PATCH.sha256').write_text(manifest)
        with zipfile.ZipFile(destination,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=9) as archive:
            for path in sorted(package.rglob('*')):
                if not path.is_file(): continue
                info=zipfile.ZipInfo(path.relative_to(package.parent).as_posix(),date_time=(2026,11,8,0,0,0))
                info.compress_type=zipfile.ZIP_DEFLATED
                info.external_attr=(0o100755 if path.suffix=='.sh' else 0o100644)<<16
                archive.writestr(info,path.read_bytes())
    print(destination.name+' '+str(destination.stat().st_size)+' bytes')


if __name__=='__main__': main()
