"""Synthetic tests of the actual updater and broker; no host privileges/network."""
from contextlib import ExitStack
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

PATH = Path(__file__).resolve().parents[1]/'deploy/offline/github-update-bridge.py'
spec = importlib.util.spec_from_file_location('bridge', PATH)
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)


class HostApproval(unittest.TestCase):
    def setUp(self):
        stack=self.enterContext(ExitStack())
        directory=Path(stack.enter_context(tempfile.TemporaryDirectory()))
        for obj,attr,value in ((bridge.u,'STATE',directory),(bridge,'CURSOR',directory/'cursor'),
                               (bridge,'STATUS',directory/'status')):
            stack.enter_context(patch.object(obj,attr,value))
        self.boot=stack.enter_context(patch.object(bridge,'boot_id',return_value='boot-a'))
        stack.enter_context(patch.object(bridge.subprocess,'run')).return_value.returncode=0
        self.read_request=bridge.get_request
        self.request=stack.enter_context(patch.object(bridge,'get_request'))
        self.identity={'target':'0.13.121','installed':'0.13.120','digest':'a'*64,
                       'commit':'b'*40,'installed_migrations':'c'*64}
        self.target=self.identity['target']

    def status(self):
        return json.loads(bridge.STATUS.read_text())

    def first(self):
        self.request.return_value={'id':1,'target':self.target,'action':'install'}
        def update(**kw):
            self.assertIsNone(kw['required_candidate'])
            kw['migration_challenge'](self.identity)
            return ('migration_approval',self.target)
        with patch.object(bridge.u,'update',side_effect=update):
            bridge.tick()
        state=self.status()
        self.assertEqual(state['migration_confirm_api'],1)
        self.assertEqual(state['state'],'migration_approval')
        return state['migration_challenge']

    def confirm(self, token, request_id):
        self.request.return_value={'id':request_id,'action':'confirm_migration','target':self.target,
                                   'challenge':hashlib.sha256(token.encode()).hexdigest()}

    def test_consumed_before_apply_and_cannot_replay_after_failure(self):
        first=self.first()
        self.confirm(first['token'],2)
        def fail(**kw):
            self.assertEqual(bridge.get_cursor(),2)
            self.assertNotIn('migration_challenge',self.status())
            self.assertEqual(kw['required_candidate'],self.identity)
            self.assertIsNone(kw['migration_challenge'])
            raise RuntimeError('synthetic installation failure')
        with patch.object(bridge.u,'update',side_effect=fail):
            with self.assertRaises(RuntimeError):bridge.tick()
        self.assertEqual(self.status()['state'],'failed')
        self.confirm(first['token'],3)
        with patch.object(bridge.u,'update') as update:
            bridge.tick()
            update.assert_not_called()
        self.assertEqual(self.status()['state'],'changed')

    def test_restart_expiry_cancel_and_forgery(self):
        for kind in ('restart','expired','forged'):
            with self.subTest(kind=kind):
                self.boot.return_value='boot-a'
                first=self.first()
                self.request.return_value=None  # cancelling browser prompt queues nothing
                with patch.object(bridge.u,'update') as update:
                    bridge.tick()
                    update.assert_not_called()
                self.assertEqual(self.status()['migration_challenge'],first)
                if kind=='restart':
                    self.boot.return_value='boot-b'
                elif kind=='expired':
                    value=self.status()
                    value['migration_challenge']['expires']=0
                    bridge.STATUS.write_text(json.dumps(value))
                self.confirm(first['token'] if kind!='forged' else 'invalid',2)
                with patch.object(bridge.u,'update') as update:
                    bridge.tick()
                    update.assert_not_called()
                self.assertEqual(self.status()['state'],'changed')

    def test_malformed_commands_never_reach_installer(self):
        with patch.object(bridge.u,'api_container',return_value='test-api'), patch.object(bridge.u,'run') as command:
            for request in [{'id':1,'action':'shell','target':self.target},
                            {'id':1,'action':'confirm_migration','target':self.target,'challenge':'bad'},
                            {'id':0,'action':'install','target':self.target}]:
                command.return_value.stdout=json.dumps(request)
                with self.subTest(request=request), self.assertRaises(ValueError):
                    self.read_request(0)
            digest='f'*64
            command.return_value.stdout=json.dumps({'id':1,'action':'confirm_migration','target':self.target,'challenge':digest})
            self.assertEqual(self.read_request(0)['challenge'],digest)

    def test_real_updater_rechecks_tag_and_archive_and_normal_attempt_does_not_apply(self):
        updater=bridge.u
        name=f'LiftControl-v{self.target}-update.zip'
        data=[b'approved synthetic file']
        commit=['b'*40]
        applied=['applied-old']
        installed=['0.13.120']
        commands=[]
        def download(url,path,limit):
            path.write_bytes((hashlib.sha256(data[0]).hexdigest()+'  '+name).encode()
                             if path.name.endswith('.sha256') else data[0])
        def run(args,**kw):
            commands.append(args[0])
            if args[0]=='bash':
                self.assertEqual(len(args),2)
                self.assertEqual(Path(args[1]).name,'update-panel.sh')
                self.assertEqual(kw['env']['LIFTCONTROL_AUTO_EXPECTED_VERSION'],installed[0])
                installed[0]=self.target
        with ExitStack() as stack:
            for name_,kw in {'health':{'side_effect':lambda: installed[0]},
                             'select_release':{'return_value':(self.target,name,{name:100,name+'.sha256':100,name+'.intoto.jsonl':100})},
                             'get_json':{'side_effect':lambda url,*a: {'sha':commit[0]} if '/commits/' in url else {}},
                             'download':{'side_effect':download}, 'run':{'side_effect':run},
                             'extract_checked':{'return_value':updater.STATE},
                             'migration_map':{'return_value':{'new':'abc'}},
                             'applied_migrations':{'side_effect':lambda: applied[0]},
                             'installed_migrations':{'return_value':{'old':'def'}}}.items():
                stack.enter_context(patch.object(updater,name_,**kw))
            candidates=[]
            self.assertEqual(updater.update(migration_challenge=candidates.append),('migration_approval',self.target))
            self.assertEqual(commands,['gh'])
            data[0]=b'different verified synthetic file'
            self.assertEqual(updater.update(required_candidate=candidates[0]),('changed',self.target))
            data[0]=b'approved synthetic file'
            commit[0]='e'*40
            self.assertEqual(updater.update(required_candidate=candidates[0]),('changed',self.target))
            commit[0]='b'*40
            applied[0]='applied-changed-at-same-version'
            self.assertEqual(updater.update(required_candidate=candidates[0]),('changed',self.target))
            self.assertEqual(commands,['gh','gh','gh','gh'])  # no bash installer

            # Real broker tick -> verified updater -> installation boundary.
            applied[0]='applied-old'
            self.request.return_value={'id':1,'target':self.target,'action':'install'}
            bridge.tick()
            self.assertEqual(self.status()['state'],'migration_approval')
            issued=self.status()['migration_challenge']['token']
            self.assertNotIn('bash',commands)
            self.confirm(issued,2)
            bridge.tick()
            self.assertEqual(self.status()['state'],'installed')
            self.assertEqual(bridge.get_cursor(),2)
            self.assertNotIn('migration_challenge',self.status())
            self.assertEqual(commands[-3:],['gh','gh','bash'])
            self.confirm(issued,3)
            bridge.tick()
            self.assertEqual(self.status()['state'],'changed')
            self.assertEqual(commands.count('bash'),1)


if __name__=='__main__':
    unittest.main()
