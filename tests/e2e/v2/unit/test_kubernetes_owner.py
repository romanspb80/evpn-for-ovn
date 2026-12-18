"""Offline owner-envelope regression; no real SSH, Docker or guest mutations."""
import contextlib
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
import os
import stat
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch, Mock

from infrastructure import kubernetes_owner as o
from profiles.kubernetes_multi_vtep import qualification_plan as qp


def put(path, data):
    path.write_bytes(data);path.chmod(0o600)
    return hashlib.sha256(data).hexdigest()


def js(path, value):
    return put(path,json.dumps(value,sort_keys=True).encode())


def tar(path, entries, *, source=False):
    with tarfile.open(path,'w:' if source else 'w:gz') as stream:
        for name,value in entries:
            if isinstance(value,tarfile.TarInfo):stream.addfile(value);continue
            info=tarfile.TarInfo(name);info.size=len(value);info.mode=0o755 if name.endswith('.sh') else 0o644
            stream.addfile(info,io.BytesIO(value))
    path.chmod(0o600)
    return qp.digest(path)


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=Path(tmp.name)

    def test_private_creation_and_implicit_archive_parents_under_umasks(self):
        archive=self.root/'source.tar'
        tar(archive,[('tests/e2e/v2/run.py',b'fixture'),('tools/e2e/script.sh',b'fixture')],source=True)
        for mask in (0o000,0o002,0o022,0o077,0o777):
            with self.subTest(mask=oct(mask)):
                previous=os.umask(mask)
                try:
                    root=self.root/f'tree-{mask}'
                    o.unpack(archive,root,maximum=o.SOURCE_MAX,source=True)
                    o.write(root/'receipt.json',{'ok':True})
                    with o.private_open(root/'capture.log') as out:out.write(b'original')
                    for path in (root,*root.rglob('*')):
                        mode=stat.S_IMODE(path.stat().st_mode)
                        self.assertEqual(mode,0o700 if path.is_dir() or path.suffix=='.sh' else 0o600,str(path))
                    with self.assertRaises(FileExistsError):
                        with o.private_open(root/'capture.log') as out:out.write(b'overwrite')
                    self.assertEqual((root/'capture.log').read_bytes(),b'original')
                finally:os.umask(previous)

    def test_archive_directories_never_repairs_unsafe_existing_input(self):
        root=self.root/'root';root.mkdir(mode=0o700)
        child=root/'unsafe';child.mkdir(mode=0o700);child.chmod(0o770)
        with self.assertRaises(RuntimeError):o.archive_directories(root,child/'new')
        self.assertEqual(stat.S_IMODE(child.stat().st_mode),0o770)
        self.assertFalse((child/'new').exists())
        alias=root/'alias';alias.symlink_to(child,target_is_directory=True)
        with self.assertRaises(ValueError):o.archive_directories(root,alias/'new')
        self.assertFalse((child/'new').exists())

    def test_committed_archive_excludes_dirty_and_untracked(self):
        repo=self.root/'repo';repo.mkdir()
        subprocess.run(['git','init','-q',str(repo)],check=True)
        put(repo/'script.sh',b'committed');(repo/'script.sh').chmod(0o700)
        subprocess.run(['git','-C',str(repo),'add','script.sh'],check=True)
        subprocess.run(['git','-C',str(repo),'-c','user.name=Unit','-c','user.email=unit@example.invalid','-c','core.hooksPath=/dev/null','commit','-qm','initial'],check=True)
        commit=subprocess.check_output(['git','-C',str(repo),'rev-parse','HEAD'],text=True).strip()
        put(repo/'script.sh',b'dirty');put(repo/'untracked',b'untracked')
        output=self.root/'output';output.mkdir(mode=0o700)
        rec=o.archive_source(repo,commit,output)
        self.assertEqual(rec['archiveSHA256'],qp.digest(output/'source.tar'))
        self.assertEqual(o.unpack(output/'source.tar',self.root/'tree',maximum=o.SOURCE_MAX,source=True),1)
        self.assertEqual((self.root/'tree/script.sh').read_bytes(),b'committed')
        self.assertTrue((self.root/'tree/script.sh').stat().st_mode&0o100)
        self.assertFalse((self.root/'tree/untracked').exists())
        with self.assertRaises(Exception):o.committed_archive(output/'source.tar','a'*40)
        with self.assertRaises(Exception):o.archive_source(repo,commit,output)
        self.assertEqual((repo/'script.sh').read_bytes(),b'dirty')

    def test_unpack_rejects_traversal_links_duplicates_and_bounds(self):
        link=tarfile.TarInfo('linked');link.type=tarfile.SYMTYPE;link.linkname='/etc/passwd'
        hard=tarfile.TarInfo('hard');hard.type=tarfile.LNKTYPE;hard.linkname='file'
        cases=[[('../escape',b'bad')],[('/escape',b'bad')],[('a/.git/x',b'bad')],[('x',b'1'),('x',b'2')],
               [('link',link)],[('hard',hard)],[('x',b'123456789')]]
        for i,entries in enumerate(cases):
            with self.subTest(i=i):
                archive=self.root/f'{i}.tar.gz';tar(archive,entries)
                with patch.object(o,'FILE_MAX',8 if i==6 else o.FILE_MAX):
                    with self.assertRaises(Exception):o.unpack(archive,self.root/f'tree-{i}',maximum=o.EVIDENCE_MAX)
        self.assertFalse((self.root/'escape').exists())

    def test_unpack_never_overwrites_or_uses_symlink_archive(self):
        archive=self.root/'one.tar.gz';tar(archive,[('x',b'1')]);destination=self.root/'tree';destination.mkdir()
        put(destination/'x',b'old')
        with self.assertRaises(Exception):o.unpack(archive,destination,maximum=o.EVIDENCE_MAX)
        self.assertEqual((destination/'x').read_bytes(),b'old')
        alias=self.root/'alias';alias.symlink_to(archive)
        with self.assertRaises(Exception):o.unpack(alias,self.root/'other',maximum=o.EVIDENCE_MAX)

    def test_toolkit_bootstrap_executes_only_exact_archived_tree(self):
        entries=[('tests/e2e/v2/run.py',b'print("VERIFIED")'),
                 ('tests/e2e/v2/infrastructure/kubernetes_owner.py',b'fixture'),
                 ('tools/e2e/build_provenance.py',b'fixture')]
        archive=self.root/'source.tar';tar(archive,entries,source=True)
        manifest=o.toolkit_manifest(archive);root=self.root/'tree';o.unpack(archive,root,maximum=o.SOURCE_MAX,source=True)
        entry=root/'tests/e2e/v2/run.py';argv=[sys.executable,'-I','-B','-c',o.BOOTSTRAP,str(root),str(entry),manifest]
        res=subprocess.run(argv,capture_output=True,text=True,timeout=10);self.assertEqual(res.returncode,0,res.stderr);self.assertEqual(res.stdout.strip(),'VERIFIED')
        put(root/'tools/e2e/build_provenance.py',b'drift')
        res=subprocess.run(argv,capture_output=True,text=True,timeout=10);self.assertNotEqual(res.returncode,0);self.assertNotIn('VERIFIED',res.stdout)
        put(root/'tools/e2e/build_provenance.py',b'fixture');put(root/'tests/e2e/v2/untracked.py',b'extra')
        res=subprocess.run(argv,capture_output=True,text=True,timeout=10);self.assertNotEqual(res.returncode,0);self.assertNotIn('VERIFIED',res.stdout)


class PreparationTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=Path(tmp.name)
        self.plan=Mock();self.plan.work=self.root;self.plan.source=self.root/'source';self.plan.runid='owner-run-01'
        self.plan.input_dir=self.root/'inputs';self.path=self.root/'qualification-plan.json';self.sha='e'*64
        source_sha=tar(self.root/'source.tar',[('script.sh',b'committed')],source=True)
        commit='a'*40;self.rec={'commit':commit,'archiveSHA256':source_sha,'archiveFormat':'tar','archiveCommand':'git archive --format=tar '+commit}
        self.plan.doc={'sourceCommit':commit,'sourceArchiveSHA256':source_sha,'sourceProvenanceSHA256':js(self.root/'source-provenance.json',self.rec),
                       'networkBaselineSHA256':js(self.root/'network-baseline.json',['a bridge','b host','c none'])}
        expiry=(datetime.now(timezone.utc)+timedelta(hours=2)).isoformat()
        self.plan.check_available.return_value=({'verified':True,'domain':{'uuid':'00000000-0000-0000-0000-000000000001'}},{'expiresAt':expiry},{'expiresAt':expiry,'engineeringWindowEndsAt':expiry})

    def prepare(self):
        with patch.object(o,'guest_environment'),patch.object(qp.Plan,'for_preparation',return_value=self.plan), \
             patch.object(qp.Plan,'load',return_value=self.plan),patch.object(o.q,'check_runtime') as runtime, \
             patch.object(o.q.inputs,'verify_prepared',return_value={'inputs':'verified'}),patch.object(o,'committed_archive'):
            result=o.prepare(self.path,self.sha)
            runtime.assert_called_once()
            return result

    def test_prepares_source_but_does_not_reserve_or_initialize(self):
        with patch.object(qp.attempt_budget,'reserve_attempt') as reserve,patch.object(qp.attempt_budget,'initialize_campaign') as init:
            result=self.prepare()
            reserve.assert_not_called();init.assert_not_called()
        self.assertEqual(result['files'],1);self.assertFalse(result['attemptReserved']);self.assertEqual(self.plan.check_available.call_count,2)
        self.assertEqual((self.plan.source/'script.sh').read_bytes(),b'committed')

    def test_unavailable_campaign_stops_before_source_extraction(self):
        self.plan.check_available.side_effect=RuntimeError('used campaign')
        with self.assertRaisesRegex(RuntimeError,'used campaign'):self.prepare()
        self.assertFalse(self.plan.source.exists());self.plan.check_prep.assert_not_called()

    def test_source_provenance_mismatch_stops_before_extraction(self):
        self.plan.doc['sourceProvenanceSHA256']=js(self.root/'source-provenance.json',{**self.rec,'commit':'b'*40})
        with self.assertRaisesRegex(RuntimeError,'committed source archive'):self.prepare()
        self.assertFalse(self.plan.source.exists())

    def receive(self,data):
        with patch.object(o,'guest_environment'),patch.object(qp.Plan,'for_transfer',return_value=self.plan), \
             patch.object(qp.Plan,'for_preparation',return_value=self.plan),patch.object(o.q,'check_runtime'), \
             patch.object(o.q.inputs,'verify_prepared',return_value={'inputs':'verified'}),patch.object(o,'committed_archive'):
            return o.receive_source(self.path,self.sha,io.BytesIO(data))

    def test_transfer_publishes_only_exact_source_bytes_without_reservation(self):
        data=(self.root/'source.tar').read_bytes();(self.root/'source.tar').unlink()
        with patch.object(qp.attempt_budget,'reserve_attempt') as reserve:
            receipt=self.receive(data);reserve.assert_not_called()
        self.assertEqual(receipt['status'],'SOURCE_RECEIVED');self.assertEqual((self.root/'source.tar').read_bytes(),data)
        self.assertFalse((self.root/'.source.tar.partial').exists())

    def test_transfer_digest_failure_preserves_partial_not_source(self):
        (self.root/'source.tar').unlink()
        with self.assertRaises(Exception):self.receive(b'tampered')
        self.assertFalse((self.root/'source.tar').exists());self.assertEqual((self.root/'.source.tar.partial').read_bytes(),b'tampered')


class ExportTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=Path(tmp.name)
        self.evidence=self.root/'owned-evidence';self.evidence.mkdir(mode=0o700);self.runid='owner-run-01'
        self.mandatory=self.evidence/'required-but-not-in-allowlist.dat';sha=put(self.mandatory,b'original bytes')
        self.restart=self.evidence/'restart.json';rsha=js(self.restart,{'original':'restart'})
        self.post=self.evidence/'host-primary-after-experiment.json';psha=js(self.post,{'after':'cleanup'})
        self.anchor={'runIdentity':self.runid,'evidenceDirectory':self.evidence.name,'seal':{'hashes':{self.mandatory.name:sha,self.restart.name:rsha}},
                     'setupHashes':{},'buildHashes':{'directory':{},'root':{}},'cleanupSetupHashes':{}}
        self.ash=js(self.root/o.finalization.ANCHOR,self.anchor)
        self.csh=js(self.root/o.finalization.CLEANUP_SEAL,{'runIdentity':self.runid,'cleanupHashes':{},'hostAfterSHA256':psha})
        self.rsh=js(self.root/o.finalization.FINAL,{'finalAcceptance':'PASS'})
        self.result={'runIdentity':self.runid,'evidenceDirectory':str(self.evidence),'finalAcceptance':'PASS',
                     'finalization':{'anchorSHA256':self.ash,'cleanupSealSHA256':self.csh,'reportSHA256':self.rsh}}
        js(self.root/'v2-live-result.json',self.result);put(self.root/'authorization.json.consumed',b'PRIVATE AUTH');put(self.evidence/'kubeconfig',b'PRIVATE KUBE')

    def test_export_reopens_sealed_files_not_only_patterns_and_omits_auth(self):
        out=io.BytesIO();o.export(self.root,self.runid,out);out.seek(0)
        with tarfile.open(fileobj=out,mode='r:gz') as stream:
            self.assertEqual(stream.extractfile(str(self.mandatory.relative_to(self.root))).read(),b'original bytes')
            self.assertIn(str(self.restart.relative_to(self.root)),stream.getnames())
            self.assertNotIn('authorization.json.consumed',stream.getnames());self.assertNotIn(str((self.evidence/'kubeconfig').relative_to(self.root)),stream.getnames())

    def test_missing_or_changed_required_artifact_rejected(self):
        put(self.mandatory,b'changed')
        with self.assertRaises(Exception):o.export(self.root,self.runid,io.BytesIO())
        self.mandatory.unlink()
        with self.assertRaises(Exception):o.export(self.root,self.runid,io.BytesIO())

    def test_foreign_directory_or_run_rejected(self):
        with self.assertRaises(Exception):o.export(self.root,'different-run',io.BytesIO())
        js(self.root/'v2-live-result.json',{**self.result,'evidenceDirectory':str(self.root.parent)})
        with self.assertRaises(Exception):o.export(self.root,self.runid,io.BytesIO())

    def test_incomplete_execution_preserves_diagnostics_without_pass(self):
        js(self.root/'v2-live-result.json',{**self.result,'finalAcceptance':'INCOMPLETE'})
        out=io.BytesIO();o.export(self.root,self.runid,out);out.seek(0)
        with tarfile.open(fileobj=out,mode='r:gz') as stream:
            self.assertEqual(json.load(stream.extractfile('v2-live-result.json'))['finalAcceptance'],'INCOMPLETE')
            self.assertIn(str(self.restart.relative_to(self.root)),stream.getnames())


class HostTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=Path(tmp.name)
        self.source=self.root/'source.tar';self.source_sha=tar(self.source,[('tests/e2e/v2/run.py',b'fixture')],source=True)
        self.commit='a'*40;self.runid='owner-run-01';self.anchor={'runIdentity':self.runid,'sha256':'b'*64};self.post={'runIdentity':self.runid,'sha256':'c'*64}
        self.report={'runIdentity':self.runid,'finalAcceptance':'PASS','contracts':[{'id':i,'status':'PASSED'} for i in range(17)],
                     'sourceSnapshot':{'sourceIdentity':{'sourceArchiveSHA256':self.source_sha}}}
        report_bytes=json.dumps(self.report).encode()
        self.result={'runIdentity':self.runid,'finalAcceptance':'PASS','errors':[],
                'source':{'kind':'engineering-source-snapshot-v1','archiveSHA256':self.source_sha,'commit':self.commit},
                'finalization':{'anchorSHA256':self.anchor['sha256'],'cleanupSealSHA256':self.post['sha256'],'reportSHA256':hashlib.sha256(report_bytes).hexdigest()}}
        self.archive=self.root/'evidence.tar.gz';self.archive_sha=tar(self.archive,[('v2-live-result.json',json.dumps(self.result).encode()),(o.finalization.FINAL,report_bytes)])
        self.raw='\n'.join(k+json.dumps(v) for k,v in [('V2_FINALIZATION_ANCHOR=',self.anchor),('V2_FINALIZATION_CLEANUP=',self.post),('V2_LIVE_RESULT=',self.result)])+'\n'
        self.console=self.root/'console.log';put(self.console,self.raw.encode())
        self.output=self.root/'output';self.output.mkdir(mode=0o700)

    def replay(self,**changes):
        kw=dict(archive=self.archive,archive_sha=self.archive_sha,source_archive=self.source,source_sha=self.source_sha,commit=self.commit,console=self.console,output=self.output);kw.update(changes)
        return o.replay(**kw)

    def test_replay_calls_isolated_verified_source_and_matches_report(self):
        with patch.object(o.subprocess,'run',return_value=Mock(returncode=0,stdout=json.dumps(self.report),stderr='')) as run:
            self.assertEqual(self.replay()['contracts'],17)
            args=run.call_args.args[0];self.assertIn('-I',args);self.assertIn('--phase',args);self.assertIn('verify',args)
        self.assertEqual(json.loads((self.output/'host-independent-acceptance.json').read_text()),self.report)

    def test_replay_bad_archive_or_source_pin_never_calls_subprocess(self):
        with patch.object(o.subprocess,'run') as run:
            with self.assertRaises(Exception):self.replay(archive_sha='d'*64)
            with self.assertRaises(Exception):self.replay(source_sha='d'*64)
            run.assert_not_called()

    def test_replay_rejects_duplicate_or_rebound_console_marker(self):
        put(self.console,(self.raw+self.raw).encode())
        with patch.object(o.subprocess,'run') as run:
            with self.assertRaises(Exception):self.replay()
            put(self.console,self.raw.replace(self.anchor['sha256'],'d'*64,1).encode())
            with self.assertRaises(Exception):self.replay()
            run.assert_not_called()

    def test_replay_rejects_unequal_verdict(self):
        with patch.object(o.subprocess,'run',return_value=Mock(returncode=0,stdout=json.dumps({**self.report,'finalAcceptance':'INCOMPLETE'}),stderr='')):
            with self.assertRaises(Exception):self.replay()
        self.assertFalse((self.output/'host-independent-acceptance.json').exists())

    def launch(self,*,transfer_rc=0,prepare_rc=0,live_rc=0,copy_rc=0,prepared_changes=None):
        config=self.root/'ssh-config';config_sha=put(config,b'owner-pinned config')
        uuid='00000000-0000-0000-0000-000000000001'
        received={'runIdentity':self.runid,'sourceCommit':self.commit,'sourceArchiveSHA256':self.source_sha,
                  'domainUUID':uuid,'bytes':self.source.stat().st_size,'status':'SOURCE_RECEIVED'}
        prepared={'runIdentity':self.runid,'domainUUID':uuid,'sourceCommit':self.commit,'sourceArchiveSHA256':self.source_sha,
                  'files':1,'planSHA256':'d'*64,'attemptReserved':False,'status':'PREPARED'};prepared.update(prepared_changes or {})
        calls=[]
        def remote(args,**kw):
            calls.append(args)
            if len(calls)==1:kw['stdout'].write(json.dumps(received).encode());return Mock(returncode=transfer_rc)
            if len(calls)==2:kw['stdout'].write(json.dumps(prepared).encode());return Mock(returncode=prepare_rc)
            if len(calls)==3:kw['stdout'].write(self.raw.encode());return Mock(returncode=live_rc)
            if len(calls)==4:kw['stdout'].write(self.archive.read_bytes());return Mock(returncode=copy_rc)
            raise AssertionError('unexpected retry')
        with patch.object(o,'committed_archive'),patch.object(o,'toolkit_manifest',return_value='{}'),patch.object(o,'check_domain'),patch.object(o.subprocess,'run',side_effect=remote), \
             patch.object(o,'replay',return_value={'finalAcceptance':'PASS','contracts':17}) as replay:
            try:
                value=o.launch(config=config,config_sha=config_sha,host='owner-vm',python='/usr/local/bin/python3',
                    toolkit='/trusted/tests/e2e/v2/infrastructure/kubernetes_owner.py',guest_plan='/private/run/qualification-plan.json',
                    plan_sha='d'*64,runid=self.runid,domain_uuid=uuid,domain_sha='e'*64,source_archive=self.source,source_sha=self.source_sha,commit=self.commit,output=self.output)
            finally:self.calls=calls;self.replayed=replay.called
        return value

    def test_launch_calls_prepare_run_export_and_independent_replay_once(self):
        sink=io.StringIO()
        with contextlib.redirect_stderr(sink):
            self.assertEqual(self.launch()['contracts'],17)
        self.assertEqual(len(self.calls),4);self.assertTrue(self.replayed)
        events=[json.loads(line[len('V2_EVENT '):]) for line in sink.getvalue().splitlines() if line.startswith('V2_EVENT ')]
        self.assertEqual([x['eventId'] for x in events], [f'V2.{kind}.{edge}' for kind in ('TRANSFER','PREFLIGHT','RUN','EXPORT','REPLAY') for edge in ('START','END')])
        self.assertTrue(all(x['runIdentity']==self.runid for x in events))
        self.assertEqual(events[-1]['status'],'PASS')
        self.assertIn(' receive-source ',self.calls[0][-1]);self.assertIn(' prepare ',self.calls[1][-1]);self.assertIn('--phase run',self.calls[2][-1]);self.assertIn(' export ',self.calls[3][-1])
        self.assertNotIn('EVPN_E2E_LOCK_FD',self.calls[2][-1]);self.assertTrue((self.output/'v2-live-evidence.tar.gz').exists())

    def test_launch_preparation_failure_never_invokes_live(self):
        with self.assertRaises(Exception):self.launch(prepare_rc=1)
        self.assertEqual(len(self.calls),2);self.assertFalse(self.replayed)

    def test_launch_wrong_preparation_pin_never_invokes_live(self):
        with self.assertRaises(Exception):self.launch(prepared_changes={'sourceArchiveSHA256':'f'*64})
        self.assertEqual(len(self.calls),2);self.assertFalse(self.replayed)

    def test_launch_disconnect_never_retries_or_exports(self):
        sink=io.StringIO()
        with contextlib.redirect_stderr(sink), self.assertRaises(Exception):self.launch(live_rc=255)
        self.assertEqual(len(self.calls),3);self.assertFalse(self.replayed)
        events=[json.loads(line[len('V2_EVENT '):]) for line in sink.getvalue().splitlines() if line.startswith('V2_EVENT ')]
        self.assertEqual(events[-1]['eventId'],'V2.RUN.END')
        self.assertEqual(events[-1]['status'],'ERROR')
        self.assertFalse(any(x['eventId'].startswith(('V2.EXPORT','V2.REPLAY')) for x in events))

    def test_launch_guest_failure_exports_without_pass(self):
        with self.assertRaises(Exception):self.launch(live_rc=1)
        self.assertEqual(len(self.calls),4);self.assertFalse(self.replayed);self.assertTrue((self.output/'v2-live-evidence.tar.gz').exists())

    def test_launch_export_failure_preserves_partial_without_replay(self):
        with self.assertRaises(Exception):self.launch(copy_rc=1)
        self.assertEqual(len(self.calls),4);self.assertFalse(self.replayed);self.assertTrue((self.output/'v2-live-evidence.partial').exists())

    def test_launch_transfer_failure_never_invokes_preparation_or_live(self):
        with self.assertRaises(Exception):self.launch(transfer_rc=1)
        self.assertEqual(len(self.calls),1);self.assertFalse(self.replayed)

    def test_domain_pin_is_read_only_and_rejects_configuration_drift(self):
        uuid='00000000-0000-0000-0000-000000000001';xml=b'<domain/>\n';sha=hashlib.sha256(xml).hexdigest()
        expected=[['domname',uuid],['domuuid','disposable-vm'],['domstate',uuid],['dumpxml',uuid,'--inactive']]
        with patch.object(o.subprocess,'check_output',side_effect=[b'disposable-vm\n',uuid.encode(),b'running',xml]) as call:
            o.check_domain(uuid,sha)
            self.assertEqual([x.args[0][3:] for x in call.call_args_list],expected)
            self.assertTrue(all(x.args[0][:3]==['virsh','-c','qemu:///system'] and x.kwargs['env']['LC_ALL']=='C'
                                for x in call.call_args_list))
        with patch.object(o.subprocess,'check_output',side_effect=[b'disposable-vm',uuid.encode(),b'running',b'changed']):
            with self.assertRaises(Exception):o.check_domain(uuid,sha)

    def test_domain_lookup_rejects_invalid_name_before_reverse_lookup(self):
        uuid='00000000-0000-0000-0000-000000000001'
        for name in (b'',b'--help',b'foo\nbar',b'foo\x00bar'):
            with self.subTest(name=name), patch.object(o.subprocess,'check_output',return_value=name) as call:
                with self.assertRaisesRegex(Exception,'invalid resolved owner domain name'):o.check_domain(uuid,'a'*64)
                self.assertEqual(call.call_count,1)

    def test_domain_lookup_fails_closed_on_identity_or_state_mismatch(self):
        uuid='00000000-0000-0000-0000-000000000001'
        for replies,n in (([b'vm',b'other-uuid'],2),([b'vm',uuid.encode(),b'shut off'],3)):
            with self.subTest(replies=replies), patch.object(o.subprocess,'check_output',side_effect=replies) as call:
                with self.assertRaisesRegex(Exception,'owner domain not running or identity differs'):o.check_domain(uuid,'a'*64)
                self.assertEqual(call.call_count,n)
