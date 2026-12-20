import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest

loader=importlib.util.spec_from_file_location('release_packager',Path(__file__).resolve().parents[1]/'deploy/offline/package.py')
module=importlib.util.module_from_spec(loader)
loader.loader.exec_module(module)


class OCIExportIdentity(unittest.TestCase):
    def fixture(self, path, *, ambiguous=False, wrong_platform=False, corrupt=False, bad_legacy=False, flat=False):
        files={}
        def blob(kind, body):
            data=json.dumps(body).encode()
            digest=hashlib.sha256(data).hexdigest()
            files['blobs/sha256/'+digest]=data
            return {'mediaType':kind,'digest':'sha256:'+digest,'size':len(data)}
        config=blob(module.OCI_CONFIG,{'os':'linux','architecture':'arm64' if wrong_platform else 'amd64'})
        manifest=blob(module.OCI_MANIFEST,{'schemaVersion':2,'mediaType':module.OCI_MANIFEST,'config':config,'layers':[]})
        manifest['platform']={'os':'linux','architecture':'amd64'}
        evidence=blob(module.OCI_MANIFEST,{'schemaVersion':2,'mediaType':module.OCI_MANIFEST,'layers':[{'mediaType':'application/vnd.in-toto+json'}]})
        evidence.update(platform={'os':'unknown','architecture':'unknown'},annotations={
            'vnd.docker.reference.type':'attestation-manifest','vnd.docker.reference.digest':manifest['digest']})
        root=manifest if flat else blob(module.OCI_INDEX,
            {'schemaVersion':2,'mediaType':module.OCI_INDEX,'manifests':[manifest,manifest if ambiguous else evidence]})
        legacy='blobs/sha256/'+config['digest'].split(':')[1]
        files['manifest.json']=json.dumps([{'Config':'wrong' if bad_legacy else legacy}]).encode()
        files['index.json']=json.dumps({'schemaVersion':2,'manifests':[root]}).encode()
        if corrupt:files[legacy]+=b' '
        with tarfile.open(path,'w:gz') as archive:
            for name,data in files.items():
                member=tarfile.TarInfo(name)
                member.size=len(data)
                archive.addfile(member,io.BytesIO(data))
        return root['digest'],config['digest']

    def test_exact_docker_layout_flat_and_nested_with_attestation(self):
        with tempfile.TemporaryDirectory() as directory:
            for flat in (False,True):
                path=Path(directory)/'image.tar.gz'
                root,config=self.fixture(path,flat=flat)
                self.assertEqual(module.exported_config_id(path,root),config)

    def test_fails_closed_for_other_platform_ambiguous_or_unbound_config(self):
        with tempfile.TemporaryDirectory() as directory:
            for kind in ('ambiguous','wrong_platform','corrupt','bad_legacy'):
                with self.subTest(kind=kind):
                    path=Path(directory)/'image.tar.gz'
                    root,_=self.fixture(path,**{kind:True})
                    with self.assertRaises(ValueError):
                        module.exported_config_id(path,root)
