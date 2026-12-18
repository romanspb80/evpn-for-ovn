"""Synthetic transport regression, not live BGP or kernel pidfd proof."""
from copy import deepcopy
import hashlib
import json
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from profiles.kubernetes_multi_vtep import speaker as s, profile as p
from unit.test_kubernetes_evidence import deployment, RUN, uid


def response(value, rc=0):
    return SimpleNamespace(returncode=rc,stdout=value if isinstance(value,str) else json.dumps(value))


def peer():
    return [{'conf':{'neighbor_address':p.REMOTE_VTEP,'peer_asn':p.ASN},
             'state':{'neighbor_address':p.REMOTE_VTEP,'peer_asn':p.ASN,'session_state':6},
             'afi_safis':[{'state':{'family':{'afi':25,'safi':70},'enabled':True}}]}]


def provider(worker, expected):
    return {'mode':'standalone','standalone':{'installationUID':expected['installationUID'],
        'nodeUID':worker['nodeUID'],'serviceUID':uid(worker['name']+'-svc'),'expectedUID':0,
        'routerID':worker['vtep'],'asn':p.ASN,'cgroupPath':'/system.slice/evpn-e2e-gobgpd.service',
        'executablePath':'/usr/local/bin/gobgpd','executableSHA256':'a'*64,
        'goBGPConfigPath':'/etc/evpn/gobgpd.yaml','goBGPConfigSHA256':'b'*64,
        'arguments':['/usr/local/bin/gobgpd','-f','/etc/evpn/gobgpd.yaml','--api-hosts','unix://'+s.SOCKET]}}


def attestation(worker, config):
    st={key:config[key] for key in ('installationUID','nodeUID','serviceUID','routerID','asn','cgroupPath',
                                  'executablePath','executableSHA256','goBGPConfigSHA256')}
    st.update(rootMountNamespace='mnt:[123]',argumentsSHA256=hashlib.sha256(b''.join(
        a.encode()+b'\0' for a in config['arguments'])).hexdigest())
    return {'Result':{'OwnershipUnverified':False},'SpeakerProcess':{'PID':123,'UID':0,'StartTicks':'456',
        'BootID':worker['cniDomain']['BootID'],'Executable':config['executablePath'],
        'ExecutableSHA256':config['executableSHA256'],'PIDNamespace':'pid:[123]', 'standalone':st}}


class SpeakerTests(unittest.TestCase):
    def setUp(self):
        self.expected=deployment(); self.worker=self.expected['workers'][0]
        self.providers={w['name']:provider(w,self.expected) for w in self.expected['workers']}
        self.rendered={'workers':{n:{'provider.json':value} for n,value in self.providers.items()}}
        self.status=attestation(self.worker,self.providers[self.worker['name']]['standalone'])
        self.case=SimpleNamespace(expected=self.expected,run_identity=RUN,guard=Mock(),_check_expected=Mock(),
                                  worker=Mock(side_effect=self.command),_persist=Mock())
        self.helper='c'*64; self.external=Mock(return_value=response({'routes':{}}));self.raw=peer()
        self.status_reads=0;self.after=None;self.helper_drift=False;self.provider_drift=False;self.rpc_failure=False
        self.query=s.AuthenticatedSpeakerQueries(case=self.case,rendered=self.rendered,helper_sha256=self.helper,
            external=self.external,external_id='d'*64)

    def command(self,node,*args,**kwargs):
        self.assertEqual(node,self.worker['name']); self.assertEqual(kwargs,{'timeout':30,'check':False})
        if args == ('cat',s.PROVIDER):
            value=deepcopy(self.providers[node]);value['standalone']['asn']=64513 if self.provider_drift else p.ASN
            return response(value)
        if args == ('stat','-c','%u:%g:%f',s.HELPER):return response('0:0:81ed\n')
        if args == ('sha256sum',s.HELPER):return response(('e'*64 if self.helper_drift else self.helper)+'  '+s.HELPER)
        if args == ('sha256sum','/etc/evpn/gobgpd.yaml'):return response('b'*64+'  /etc/evpn/gobgpd.yaml')
        if args == ('cat',s.STATUS):
            self.status_reads+=1
            return response(self.after if self.status_reads>1 and self.after is not None else self.status)
        if args == ('readlink','/proc/self/ns/pid'):return response('pid:[123]\n')
        if args[0]==s.HELPER:
            self.assertEqual(args[:9],(s.HELPER,'-socket',s.SOCKET,'-router-id',self.worker['vtep'],'-pid','123','-start-ticks','456'))
            if self.rpc_failure:return response('',1)
            if args[9:]:self.assertEqual(args[9:],('-peer',p.REMOTE_VTEP));return response(self.raw)
            return response('null')
        raise AssertionError(args)

    def test_adapter_real_shape_and_raw_receipt(self):
        cp=self.query.adapter()
        self.assertEqual(cp.read_bgp_neighbor('speaker-a',p.REMOTE_VTEP),{'peer':p.REMOTE_VTEP,'sessionState':6,
            'peerASN':p.ASN,'evpnFamilyReady':True})
        name,data=self.case._persist.call_args.args
        self.assertEqual(name,'k8s-speaker-0001-neighbor.json');self.assertEqual(data['response'],self.raw)
        self.assertEqual(data['before'],data['after']);self.assertEqual(self.status_reads,2)
        self.assertEqual(cp.read_gobgp_rib('speaker-a','baseline'),[])
        self.assertEqual(self.case._persist.call_args.args[0],'k8s-speaker-0002-rib.json')

    def test_replay_rejects_rebound_status_or_session(self):
        self.query.neighbor(self.worker,p.REMOTE_VTEP)
        _, receipt=self.case._persist.call_args.args
        args=dict(worker=self.worker,installation=self.expected['installationUID'],
            config=self.providers[self.worker['name']]['standalone'],run_identity=RUN,
            helper_sha256=self.helper,mode='neighbor',label='neighbor')
        self.assertEqual(s.validate_speaker_receipt(receipt,**args)['peerASN'],p.ASN)
        for change in ('run','helper','status','session','missing-response'):
            bad=deepcopy(receipt)
            if change=='run':bad['runIdentity']='other-run'
            if change=='helper':bad['helperSHA256']='e'*64
            if change=='status':bad['afterStatus']['SpeakerProcess']['StartTicks']='999'
            if change=='session':bad['response'][0]['afi_safis'][0]['state']['enabled']=False
            if change=='missing-response':del bad['response']
            with self.subTest(change=change),self.assertRaises(ValueError):s.validate_speaker_receipt(bad,**args)

    def test_wrong_worker_peer_and_guard(self):
        with self.assertRaises(ValueError):self.query.neighbor(self.worker,'198.18.30.5')
        bad=deepcopy(self.worker);bad['nodeUID']=uid('other')
        with self.assertRaises(ValueError):self.query.rib(bad,'baseline')
        self.case.guard.side_effect=RuntimeError('boundary failed')
        with self.assertRaises(RuntimeError):self.query.rib(self.worker,'baseline')
        self.case.worker.assert_not_called();self.case._persist.assert_not_called()

    def test_helper_provider_drift(self):
        for field in ('helper_drift','provider_drift'):
            setattr(self,field,True)
            with self.assertRaisesRegex(ValueError,'digest mismatch|config changed'):self.query.rib(self.worker,'baseline')
            setattr(self,field,False)
        self.assertFalse(any(c.args[1]==s.HELPER for c in self.case.worker.call_args_list))
        self.case._persist.assert_not_called()

    def test_process_change_and_rpc_failure(self):
        self.after=deepcopy(self.status); self.after['SpeakerProcess']['StartTicks']='999'
        with self.assertRaisesRegex(ValueError,'identity changed'):self.query.rib(self.worker,'baseline')
        self.after=None;self.rpc_failure=True
        with self.assertRaisesRegex(ValueError,'command failed'):self.query.rib(self.worker,'baseline')
        self.case._persist.assert_not_called()

    def test_session_requires_exact_peer_and_enabled_family(self):
        for change in ('disabled','missing','duplicate','wrong-asn','wrong-peer','idle','duplicate-peer'):
            raw=peer()
            if change=='disabled':raw[0]['afi_safis'][0]['state']['enabled']=False
            if change=='missing':del raw[0]['afi_safis'][0]['state']['enabled']
            if change=='duplicate':raw[0]['afi_safis']*=2
            if change=='wrong-asn':raw[0]['state']['peer_asn']=64513
            if change=='wrong-peer':raw[0]['conf']['neighbor_address']='198.18.30.5'
            if change=='idle':raw[0]['state']['session_state']=1
            if change=='duplicate-peer':raw*=2
            with self.subTest(change=change),self.assertRaises(Exception):s.validate_session(json.dumps(raw),p.REMOTE_VTEP)

    def test_status_not_owned(self):
        self.status['Result']['OwnershipUnverified']=True
        with self.assertRaisesRegex(ValueError,'attestation unavailable'):self.query.rib(self.worker,'baseline')
        self.case._persist.assert_not_called()

    def test_frr_uses_exact_container(self):
        self.query.frr('baseline')
        self.external.assert_called_once_with('d'*64,'vtysh','-c','show bgp l2vpn evpn route json',timeout=30,check=False)
        self.assertEqual(self.case._persist.call_args.args[1]['containerID'],'d'*64)

    def test_lifecycle_frr_preserves_raw_rib_then_collects_local_learning(self):
        self.external.return_value=SimpleNamespace(returncode=0,stdout='{"routes":{}}',stderr='')
        self.query.frr('lifecycle-withdrawn')
        self.assertEqual(self.external.call_count,6)
        calls=self.case._persist.call_args_list
        self.assertEqual(calls[0].args[1]['response'],{'routes':{}})
        self.assertLessEqual(calls[0].args[1]['startUnixNS'],calls[0].args[1]['endUnixNS'])
        self.assertIn('external-fixture',calls[1].args[0])
        self.assertEqual(calls[1].args[1]['argv'],['bridge','-j','-s','fdb','show','br','br1000'])
        self.assertTrue(all(c.args[0]=='d'*64 for c in self.external.call_args_list))
        self.assertTrue(all(c.args[1]['returncode']==0 for c in calls[1:]))
