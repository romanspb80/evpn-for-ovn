"""Offline replay regressions; synthetic identities, no live authorization."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from evidence import kubernetes_acceptance as a
from profiles.kubernetes_multi_vtep import profile as p
from unit.test_kubernetes_evidence import deployment, RUN
from unit.test_kubernetes_speaker import provider, attestation, peer


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.expected=deployment(); self.workers=self.expected['workers']
        rendered={'workers':{w['name']:{'provider.json':provider(w,self.expected)} for w in self.workers}}
        self.pins=a.setup_pins(expected=self.expected,rendered=rendered,helper_sha256='c'*64,
                              external_id='d'*64,run_identity=RUN)
        self.receipts={}; self.observations={}
        self.recovery={key:{'peer':p.REMOTE_VTEP,'sessionReady':True,'evpnFamilyReady':True}
                       for key in ('speakerBefore','speakerAfter')}
        def add(mode,label,w=None):
            if mode=='frr':
                value={'schema':'kubernetes-owned-frr-query-v1','runIdentity':RUN,'containerID':'d'*64,
                       'label':label,'response':{'routes':{}},'startUnixNS':1,'endUnixNS':2}
            else:
                status=attestation(w,self.pins['providers'][w['name']]); identity=status['SpeakerProcess']
                value={'schema':'kubernetes-authenticated-speaker-query-v1','runIdentity':RUN,'worker':w['name'],
                       'label':label,'mode':mode,'helperSHA256':'c'*64,'beforeStatus':status,'afterStatus':status,
                       'before':identity,'after':identity,'response':peer() if mode=='neighbor' else None}
            self.receipts[f'k8s-speaker-{len(self.receipts)+1:04d}-{mode}.json']=deepcopy(value)
        for label in a.PHASES:
            if label=='recovery-active':
                for _ in range(2):add('neighbor','neighbor',self.workers[0])
            for w in self.workers:
                add('neighbor','neighbor',w);add('rib',label,w)
            add('frr',label)
            self.observations[label]={'label':label}

    def replay(self):
        # Actual receipt validators run; route expectations are covered by the
        # common engine's own tests. The synthetic RIB is intentionally empty.
        def engine(*,label,phase,profile,adapter):
            for key in ('speaker-a','speaker-b'):
                adapter.read_bgp_neighbor(key,p.REMOTE_VTEP);adapter.read_gobgp_rib(key,label)
            adapter.read_frr_rib(label)
            return {'label':label}
        with patch.object(a.core,'execute_common_control_plane_test',side_effect=engine):
            return a.replay_speakers(read_json=self.receipts.__getitem__,receipt_names=list(self.receipts),
                   pins=self.pins,observations=self.observations,recovery=self.recovery)

    def test_exact_sequence_and_pins(self):
        self.assertEqual(self.replay()['speakerQueries'],32)

    def test_missing_or_duplicate_query_sequence(self):
        del self.receipts['k8s-speaker-0001-neighbor.json']
        with self.assertRaisesRegex(ValueError,'query sequence'):self.replay()

    def test_frr_scope_rejected(self):
        self.receipts['k8s-speaker-0005-frr.json']['containerID']='e'*64
        with self.assertRaisesRegex(ValueError,'FRR query identity'):self.replay()

    def test_rebound_phase_rejected(self):
        self.receipts['k8s-speaker-0007-rib.json']['label']='baseline'
        with self.assertRaisesRegex(ValueError,'receipt scope'):self.replay()

    def test_replacement_across_phases_rejected_even_with_matching_pair(self):
        r=self.receipts['k8s-speaker-0006-neighbor.json']
        for k in ('before','after'):r[k]['StartTicks']='999'
        for k in ('beforeStatus','afterStatus'):r[k]['SpeakerProcess']['StartTicks']='999'
        with self.assertRaisesRegex(ValueError,'process changed across phases'):self.replay()

    def test_recovery_witness_drift_rejected(self):
        self.recovery['speakerAfter']['sessionReady']=False
        with self.assertRaisesRegex(ValueError,'recovery speaker witness'):self.replay()

    def test_projection_drift_rejected(self):
        self.observations['active']['label']='wrong'
        with self.assertRaisesRegex(ValueError,'control-plane projection'):self.replay()

    def test_setup_pins_must_bind_expected_nodes(self):
        rendered={'workers':{w['name']:{'provider.json':provider(w,self.expected)} for w in self.workers}}
        rendered['workers'][self.workers[0]['name']]['provider.json']['standalone']['nodeUID']=self.workers[1]['nodeUID']
        with self.assertRaisesRegex(ValueError,'provider pin identity'):
            a.setup_pins(expected=self.expected,rendered=rendered,helper_sha256='c'*64,external_id='d'*64,run_identity=RUN)

    def test_independent_digest_and_file_type(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve(); path=root/'record.json';raw=b'{"a":1}'
            path.write_bytes(raw);path.chmod(0o600);digest=hashlib.sha256(raw).hexdigest()
            self.assertEqual(a._object(a._read(root,path.name,digest)),{'a':1})
            path.write_bytes(b'{"a":2}')
            with self.assertRaisesRegex(ValueError,'digest mismatch'):a._read(root,path.name,digest)
            path.unlink();path.symlink_to(root/'other')
            with self.assertRaisesRegex(ValueError,'noncanonical'):a._read(root,path.name,digest)
            with self.assertRaisesRegex(ValueError,'unsafe replay artifact name'):a._read(root,'../record.json',digest)
        with self.assertRaisesRegex(ValueError,'duplicate replay JSON key'):a._object(b'{"a":1,"a":2}')

    def test_missing_independent_deployment_hash_blocks_before_suite(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError,'missing independent artifact digest'):
                a.replay_functional(Path(tmp).resolve(),pins=self.pins,hashes={},expected_source_snapshot={},expected_artifact_identity={})

    def test_finalization_rejects_mismatched_run_source_before_replay(self):
        with patch.object(a,'replay_functional') as functional, patch.object(a.cleanup,'replay') as clean:
            with self.assertRaisesRegex(ValueError,'source or run differs'):
                a.replay_for_finalization(Path('/unused'),pins=self.pins,hashes={},
                    expected_source_snapshot={'sourceIdentity':{'sourceArchiveSHA256':'1'*64}},
                    expected_artifact_identity={},cleanup_directory=Path('/unused'),
                    binding={'runIdentity':RUN,'sourceSHA256':'2'*64},ownership={},host_before={})
            functional.assert_not_called();clean.assert_not_called()

    def test_finalization_joins_real_cleanup_witnesses_but_does_not_publish_pass(self):
        from unit.test_kubernetes_cleanup_witness import fixture
        from unit.test_kubernetes_owned_runtime import write
        pre,post,binding,ownership,host=fixture()
        pins=deepcopy(self.pins);pins['runIdentity']=binding['runIdentity']
        pins['deployment']['owner']=ownership['imageIdentity']['owner']
        pins['deployment']['agentImage']=ownership['imageIdentity']['reference']
        for w,name in zip(pins['deployment']['workers'],ownership['labIdentity']['kind_nodes'][1:]):w['name']=name
        pins['externalID']=ownership['resources']['containers'][ownership['labIdentity']['cluster']+'-frr']
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            for name,value in {a.cleanup.BINDING:binding,a.cleanup.PRE:pre,a.cleanup.POST:post,
                'k8s-cleanup-ownership.json':ownership,'k8s-inventory-before.json':ownership['before'],
                'k8s-inventory-after.json':post['inventory'],
                'suite-evidence-v1.json':{'generatedAt':ownership['startedAt']}}.items():write(root/name,value)
            digest=hashlib.sha256((root/'suite-evidence-v1.json').read_bytes()).hexdigest()
            args=dict(pins=pins,hashes={'suite-evidence-v1.json':digest},
                expected_source_snapshot={'sourceIdentity':{'sourceArchiveSHA256':binding['sourceSHA256']}},
                expected_artifact_identity={},cleanup_directory=root,binding=binding,ownership=ownership,host_before=host)
            with patch.object(a,'replay_functional',return_value={'functionalContracts':['TSV2-C001'],'finalAcceptance':'INCOMPLETE'}):
                result=a.replay_for_finalization(root,**args)
                self.assertTrue(result['eligibleForFinalization']);self.assertEqual(result['finalAcceptance'],'INCOMPLETE')
                (root/a.cleanup.POST).unlink()
                with self.assertRaises(FileNotFoundError):a.replay_for_finalization(root,**args)
