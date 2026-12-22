"""Authenticated read-only speaker transport for the guarded Kubernetes Multi-VTEP runtime.

The caller supplies the same-source helper digest and setup-rendered provider
configuration, not values obtained from the status file under test.  No BGP
mutation or name-only Docker execution is performed here.
"""
from copy import deepcopy
import hashlib
import json
import time
from profiles.kubernetes_multi_vtep import profile as p
from profiles.kubernetes_multi_vtep.rib import parse_native_type2_rib
from infrastructure.standalone_runtime import parse_gobgp_neighbor_state

HELPER = '/opt/evpn/bin/type2rib'
SOCKET = '/run/gobgp/gobgp.sock'
STATUS = '/run/evpn-node-agent/export-status.json'
PROVIDER = '/etc/evpn/provider-attestation/provider.json'


def validate_session(raw, peer):
    p.require(peer == p.REMOTE_VTEP, 'unexpected BGP peer')
    peers = json.loads(raw)
    p.require(isinstance(peers, list) and len(peers) == 1, 'ambiguous BGP session observation')
    item = peers[0]
    for key in ('conf', 'state'):
        obj = item[key]
        p.require(obj.get('neighbor_address') == peer and type(obj.get('peer_asn')) is int and
                  obj['peer_asn'] == p.ASN, 'BGP peer identity mismatch')
    families = item.get('afi_safis')
    p.require(isinstance(families, list), 'missing BGP family state')
    evpn = [x['state'] for x in families if x['state'].get('family') == {'afi':25, 'safi':70}]
    p.require(len(evpn) == 1 and evpn[0].get('enabled') is True, 'EVPN family is not explicitly enabled')
    result = parse_gobgp_neighbor_state(raw, peer)
    p.require(result['evpnFamilyReady'] is True, 'EVPN family not ready')
    # The shared legacy parser reuses its local state variable for AFI/SAFI.
    # Bind ASN to the explicitly checked actual peer state here.
    result['peerASN'] = item['state']['peer_asn']
    return result


def validate_attestation(value, *, worker, installation, config):
    p.require(isinstance(value, dict) and not value.get('Error') and
              isinstance(value.get('Result'), dict) and value['Result'].get('OwnershipUnverified') is False,
              'exporter speaker attestation unavailable')
    speaker = value['SpeakerProcess']; standalone = speaker['standalone']
    p.require(type(speaker.get('PID')) is int and speaker['PID'] > 0 and
              type(speaker.get('UID')) is int and speaker['UID'] == config['expectedUID'] == 0,
              'invalid speaker credentials')
    p.token(speaker.get('StartTicks'), r'[1-9][0-9]*', 'speaker start ticks')
    p.token(speaker.get('PIDNamespace'), r'pid:\[[1-9][0-9]*\]', 'speaker PID namespace')
    p.token(standalone.get('rootMountNamespace'), r'mnt:\[[1-9][0-9]*\]', 'speaker mount namespace')
    p.require(speaker.get('BootID') == worker['cniDomain']['BootID'] and
              standalone.get('installationUID') == config['installationUID'] == installation and
              standalone.get('nodeUID') == config['nodeUID'] == worker['nodeUID'] and
              standalone.get('routerID') == config['routerID'] == worker['vtep'] and
              standalone.get('asn') == config['asn'] == p.ASN, 'speaker installation/Node/boot identity mismatch')
    for key in ('serviceUID','cgroupPath','executablePath','executableSHA256','goBGPConfigSHA256'):
        p.require(standalone.get(key) == config[key], 'speaker provider identity mismatch: '+key)
    p.require(speaker.get('Executable') == config['executablePath'] == '/usr/local/bin/gobgpd' and
              speaker.get('ExecutableSHA256') == config['executableSHA256'], 'speaker executable identity mismatch')
    args = config['arguments']
    p.require(args == ['/usr/local/bin/gobgpd','-f','/etc/evpn/gobgpd.yaml','--api-hosts','unix://'+SOCKET],
              'unexpected speaker argument configuration')
    digest = hashlib.sha256(b''.join(a.encode('utf-8')+b'\0' for a in args)).hexdigest()
    p.require(standalone.get('argumentsSHA256') == digest, 'speaker arguments digest mismatch')
    return deepcopy(speaker)


def validate_speaker_receipt(receipt, *, worker, installation, config, run_identity, helper_sha256, mode, label):
    """Reopen the projected RPC and both native statuses against independent pins.

    This is semantic replay, not an independent attestation of the kernel RPC.
    The final runner must register and hash the original evidence at collection.
    """
    p.require(receipt.get('schema') == 'kubernetes-authenticated-speaker-query-v1' and
              receipt.get('runIdentity') == run_identity and receipt.get('worker') == worker['name'] and
              receipt.get('mode') == mode and receipt.get('label') == label and
              receipt.get('helperSHA256') == helper_sha256, 'speaker receipt scope mismatch')
    p.require('response' in receipt, 'missing speaker response')
    before = validate_attestation(receipt['beforeStatus'],worker=worker,installation=installation,config=config)
    after = validate_attestation(receipt['afterStatus'],worker=worker,installation=installation,config=config)
    p.require(before == after == receipt['before'] == receipt['after'], 'speaker receipt identity mismatch')
    raw = json.dumps(receipt['response'])
    if mode == 'neighbor': return validate_session(raw,p.REMOTE_VTEP)
    p.require(mode == 'rib', 'unknown speaker receipt mode')
    return parse_native_type2_rib(raw)


class AuthenticatedSpeakerQueries:
    def __init__(self, *, case, rendered, helper_sha256, external, external_id):
        case.guard(); case._check_expected()
        self.case = case
        self.workers = {w['name']:deepcopy(w) for w in case.expected['workers']}
        p.require(set(rendered['workers']) == set(self.workers), 'setup provider membership mismatch')
        self.providers = {name:deepcopy(rendered['workers'][name]['provider.json']) for name in self.workers}
        for name, provider in self.providers.items():
            p.require(provider.get('mode') == 'standalone' and isinstance(provider.get('standalone'), dict),
                      'unexpected provider mode')
            config = provider['standalone']
            p.require(config['nodeUID'] == self.workers[name]['nodeUID'] and
                      config['routerID'] == self.workers[name]['vtep'] and
                      config['installationUID'] == case.expected['installationUID'], 'setup speaker identity mismatch')
            p.canonical_uuid(config['serviceUID'], 'speaker service')
            for key in ('executableSHA256','goBGPConfigSHA256'):
                p.token(config[key], r'[0-9a-f]{64}', key)
        self.helper_sha256 = p.token(helper_sha256, r'[0-9a-f]{64}', 'same-source helper digest')
        self.external = external
        self.external_id = p.token(external_id, r'[0-9a-f]{64}', 'owned FRR container ID')
        self.sequence = 0

    def _output(self, node, *args):
        self.case.guard(); self.case._check_expected()
        result = self.case.worker(node, *args, timeout=30, check=False)
        p.require(result.returncode == 0 and isinstance(result.stdout, str), 'speaker observation command failed')
        return result.stdout

    def _hash(self, node, path, digest):
        p.require(self._output(node, 'sha256sum', path).split() == [digest,path], 'speaker input digest mismatch: '+path)

    def _observe(self, worker, mode, label):
        name = worker['name']
        p.require(self.workers.get(name) == worker, 'unowned speaker query')
        p.token(label, r'[A-Za-z0-9_-]{1,64}', 'speaker observation label')
        provider = self.providers[name]; config = provider['standalone']
        def read():
            p.require(json.loads(self._output(name,'cat',PROVIDER)) == provider, 'installed provider config changed')
            p.require(self._output(name,'stat','-c','%u:%g:%f',HELPER).strip() == '0:0:81ed',
                      'unsafe helper file identity')
            self._hash(name,HELPER,self.helper_sha256)
            self._hash(name,config['goBGPConfigPath'],config['goBGPConfigSHA256'])
            status = json.loads(self._output(name,'cat',STATUS))
            speaker = validate_attestation(status,worker=worker,installation=self.case.expected['installationUID'],config=config)
            p.require(self._output(name,'readlink','/proc/self/ns/pid').strip() == speaker['PIDNamespace'],
                      'speaker PID namespace mismatch')
            return speaker, status
        before, before_status = read()
        args = [HELPER,'-socket',SOCKET,'-router-id',worker['vtep'],'-pid',str(before['PID']),'-start-ticks',before['StartTicks']]
        if mode == 'neighbor': args += ['-peer',p.REMOTE_VTEP]
        elif mode != 'rib': raise ValueError('unknown speaker query mode')
        raw = self._output(name,*args)
        after, after_status = read()
        p.require(before == after, 'speaker identity changed during observation')
        receipt = {
            'schema':'kubernetes-authenticated-speaker-query-v1','runIdentity':self.case.run_identity,
            'worker':name,'label':label,'mode':mode,'helperSHA256':self.helper_sha256,
            'before':before,'after':after,'beforeStatus':before_status,'afterStatus':after_status,'response':json.loads(raw)}
        validate_speaker_receipt(receipt,worker=worker,installation=self.case.expected['installationUID'],
            config=config,run_identity=self.case.run_identity,helper_sha256=self.helper_sha256,mode=mode,label=label)
        self.sequence += 1
        self.case._persist(f'k8s-speaker-{self.sequence:04d}-{mode}.json',receipt)
        return raw

    def neighbor(self, worker, peer):
        p.require(peer == p.REMOTE_VTEP, 'unexpected BGP peer')
        return self._observe(worker,'neighbor','neighbor')

    def rib(self, worker, label):
        return self._observe(worker,'rib',label)

    def frr(self,label):
        p.token(label,r'[A-Za-z0-9_-]{1,64}','FRR observation label')
        self.case.guard(); self.case._check_expected()
        started=time.time_ns()
        result = self.external(self.external_id,'vtysh','-c','show bgp l2vpn evpn route json',timeout=30,check=False)
        ended=time.time_ns()
        p.require(result.returncode == 0 and isinstance(result.stdout,str), 'FRR RIB query failed')
        raw = json.loads(result.stdout)
        from infrastructure.standalone_runtime import parse_frr_evpn_rib
        parse_frr_evpn_rib(result.stdout)
        self.sequence += 1
        self.case._persist(f'k8s-speaker-{self.sequence:04d}-frr.json',{
            'schema':'kubernetes-owned-frr-query-v1','runIdentity':self.case.run_identity,
            'containerID':self.external_id,'label':label,'response':raw,
            'startUnixNS':started,'endUnixNS':ended})
        if label.startswith('lifecycle-'):
            self.external_fixture_diagnostics(label)
        return result.stdout

    def external_fixture_diagnostics(self,label):
        """Capture local learning and Zebra state immediately after a RIB read.

        Diagnostic commands are read-only and cannot repair or promote a failed
        route assertion. Preserve the authoritative RIB captured before these
        observations, even if a diagnostic command is unsupported.
        """
        commands=(
            ('fdb',('bridge','-j','-s','fdb','show','br','br1000')),
            ('bridge',('ip','-j','-d','link','show','dev','br1000')),
            ('neighbors',('ip','-j','-s','neigh','show','dev','br1000')),
            ('zebra-mac',('vtysh','-c','show evpn mac vni 1000 json')),
            ('zebra-arp',('vtysh','-c','show evpn arp-cache vni 1000 json')),
        )
        for kind,argv in commands:
            started=time.time_ns()
            try:
                self.case.guard();self.case._check_expected()
                r=self.external(self.external_id,*argv,timeout=15,check=False)
                data={'returncode':r.returncode,'stdout':r.stdout,'stderr':r.stderr}
            except Exception as error:
                data={'error':str(error)}
            self.case._persist(f'k8s-external-fixture-{self.sequence:04d}-{label}-{kind}.json',{
                'runIdentity':self.case.run_identity,'containerID':self.external_id,
                'label':label,'argv':list(argv),'startUnixNS':started,'endUnixNS':time.time_ns(),**data})


    def adapter(self):
        from profiles.kubernetes_multi_vtep.adapter import build_control_plane_adapter
        return build_control_plane_adapter(expected=self.case.expected,run_identity=self.case.run_identity,
            guard=self.case.guard,read_neighbor_json=self.neighbor,read_rib_json=self.rib,
            read_frr_json=self.frr,worker=self.case.worker,persist=self.case._persist,rib_decoder=parse_native_type2_rib,neighbor_decoder=validate_session)
