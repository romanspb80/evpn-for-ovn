"""Join owned Kubernetes ADD/DEL operations to the shared lifecycle engine.

No CLI or setup authority: the caller supplies the already guarded case,
workload runtime, speaker transport and independent provisioning pins.
"""
from copy import deepcopy
import hashlib
import json
import time
from dataclasses import replace

from core import suite_cases as core
from evidence import kubernetes as ev
from profiles.kubernetes_multi_vtep import profile as p
from profiles.kubernetes_multi_vtep.adapter import build_lifecycle_adapter, build_owned_state_adapter
from profiles.kubernetes_multi_vtep.observations import collect_cni_phase
from profiles.kubernetes_multi_vtep.speaker import validate_attestation


class NotConverged(ValueError):
    """An intact observation has not reached the expected phase yet."""


def ready(condition, message):
    if not condition:
        raise NotConverged(message)


def decode_export_journal(raw, domain):
    # Hash the original Go JSON record, not a Python re-serialization.
    prefix = '{"Record":'
    p.require(isinstance(raw, str) and raw.startswith(prefix), 'invalid native export journal envelope')
    def unique(pairs):
        result={}
        for k,v in pairs:
            p.require(k not in result, 'duplicate export journal JSON key')
            result[k]=v
        return result
    record, end = json.JSONDecoder(object_pairs_hook=unique).raw_decode(raw, len(prefix))
    envelope = json.loads(raw, object_pairs_hook=unique)
    p.require(set(envelope) == {'Record', 'SHA256'} and record == envelope['Record'] and
              hashlib.sha256(raw[len(prefix):end].encode()).hexdigest() == envelope['SHA256'],
              'native export journal checksum mismatch')
    p.require(set(domain) == {'InstallationUID','NodeUID','BootID','NetworkNamespace'} and
              all(record['Domain'].get(k) == v for k,v in domain.items()), 'export journal domain mismatch')
    p.token(record['Domain'].get('ConfigDigest'), r'[0-9a-f]{64}', 'export config digest')
    p.require(type(record.get('Version')) is int and record['Version']==1 and
              type(record.get('Sequence')) is int and record['Sequence']>0 and
              'Pending' in record and isinstance(record['State'], dict) and record['State'].get('Version')==2,
              'malformed native export journal')
    return envelope


def validate_export_snapshot(*, status, raw_journal, domain, worker, installation, provider, identities, worker_index):
    """Validate exact phase membership and durable native Owned records.

    `identities` comes from a validated CNI phase, never from an export receipt.
    Unexpected ownership, duplicate paths or malformed evidence are fatal.
    Stale selected identity or pending transaction may converge read-only.
    """
    journal = decode_export_journal(raw_journal, domain)
    p.require(domain['InstallationUID'] == installation and domain['NodeUID'] == worker['nodeUID'] and
              domain['BootID'] == worker['cniDomain']['BootID'], 'setup export domain mismatch')
    result = status['Result']
    p.require(isinstance(result,dict) and result.get('DryRun') is False,
              'invalid exporter result')
    ready(not status.get('Error') and result.get('RecoveryState') == 'RUNNING' and
          result.get('OwnershipUnverified') is False, 'exporter not healthy')
    validate_attestation(status,worker=worker,installation=installation,config=provider)
    record = journal['Record']
    state = record['State']
    ready(record['Pending'] is None, 'export journal transaction pending')
    ready(state.get('InventoryManaged') is True and bool(state.get('InventoryReady')), 'export inventory not ready')
    p.token(state['InventoryReady'],r'[0-9a-f]{64}','export inventory digest')
    p.token(state.get('Incarnation'),r'[0-9a-f]{64}','export recovery incarnation')
    applied = result.get('Applied')
    receipts = state.get('Receipts')
    desired = result.get('Desired')
    p.require('Applied' in result and (applied is None or isinstance(applied,list)) and
              'Receipts' in state and (receipts is None or isinstance(receipts,list)) and
              'Desired' in result and (desired is None or isinstance(desired,list)), 'malformed export receipt lists')
    applied, receipts, desired = applied or [], receipts or [], desired or []
    allowed = {e.mac:e for e in p.ENDPOINTS if e.worker_index == worker_index}
    expected = {p.endpoint_for_role(role).mac: ev.endpoint_projection(identity,role=role)
                for role,identity in identities.items() if p.endpoint_for_role(role).worker_index == worker_index}
    def index(items):
        by_mac = {}; uuids = set()
        for item in items:
            endpoint = item['Endpoint']; mac = endpoint['MACAddress']
            p.require(mac in allowed and mac not in by_mac, 'unexpected or duplicate export endpoint')
            target = allowed[mac]
            for k,v in {'NetworkID':p.NETWORK,'MACAddress':target.mac,'IPAddresses':[target.ip],
                        'VNI':p.VNI,'RouteDistinguisher':worker['vtep']+':'+str(p.VNI),
                        'RouteTargets':[p.RT],'LocalVTEP':worker['vtep'],'NodeName':worker['name'],
                        'Chassis':worker['chassis'],'Advertise':True,'MACOnly':False}.items():
                p.require(endpoint.get(k) == v, 'export endpoint differs from topology: '+k)
            p.token(endpoint.get('Incarnation'),r'[0-9a-f]{64}','export incarnation')
            uid = p.canonical_uuid(item['PathUUID'],'owned path')
            p.require(uid not in uuids,'duplicate export path UUID'); uuids.add(uid)
            by_mac[mac] = item
        return by_mac
    live = index(applied); durable = index([r['Owned'] for r in receipts])
    ready(set(live) == set(durable) == set(expected), 'export membership has not converged')
    ready(live == durable, 'applied and durable ownership have not converged')
    for mac,item in live.items():
        ready(item['Endpoint']['EndpointID'] == expected[mac]['endpointID'] and
              item['Endpoint']['Incarnation'] == expected[mac]['sandboxID'], 'export still refers to previous Pod identity')
    ready(sorted(json.dumps(x,sort_keys=True) for x in desired) ==
          sorted(json.dumps(x['Endpoint'],sort_keys=True) for x in applied), 'desired/applied export mismatch')
    return (core.read_export_route_receipts(status,speaker_id='speaker-'+'ab'[worker_index]),
            core.read_native_ownership_receipts(journal))


def verify_route_bindings(control, routes, *, withdrawn):
    """Correlate actual local GoBGP and FRR observations with native receipts."""
    ribs = control['gobgpRibBySpeaker']; frr = control['frrRib']
    for receipt in routes:
        ep = receipt['endpoint']; speaker = receipt['speakerID']
        index = 'ab'.index(speaker[-1]); vtep = p.WORKER_VTEPS[index]
        local = [r for r in ribs[speaker] if r.get('mac') == ep['mac'] and r.get('ip') == ep['ip']]
        p.require(len(local) == 1 and local[0].get('local') is True and
                  local[0].get('pathUUID') in ('',receipt['pathUUID']), 'local RIB ownership mismatch')
        remote = [r for r in frr if r.get('mac') == ep['mac'] and r.get('ip') == ep['ip']]
        p.require(len(remote) == 1 and remote[0].get('peer') == vtep and
                  any(h.get('ip') == vtep for h in remote[0]['nexthops']), 'FRR worker route identity mismatch')
    if withdrawn:
        selected = p.endpoint_for_role('a')
        p.require(not any(r.get('mac') == selected.mac for rib in [*ribs.values(),frr] for r in rib),
                  'withdrawn MAC still present in GoBGP or FRR RIB')
    return {'a-endpoint': True} if withdrawn else {}


class LifecycleRuntime:
    def __init__(self, *, case, workloads, speaker, transport, export_domains, timeout=180, interval=1):
        p.require(workloads.case is case and speaker.case is case and 0 < timeout <= 300 and 0 < interval <= 5,
                  'invalid lifecycle runtime binding')
        case.guard(); case._check_expected()
        self.case,self.workloads,self.speaker,self.transport = case,workloads,speaker,transport
        self.domains = deepcopy(export_domains)
        p.require(set(self.domains) == {w['name'] for w in case.expected['workers']}, 'missing export domain pins')
        self.timeout,self.interval=timeout,interval
        self.sequence=0
        self.phase_routes={}
        self.phase_ownership={}
        self.journal_lineage={}

    def _guard(self):
        self.case.guard(); self.case._check_expected()

    def phase(self):
        self._guard()
        p.require(bool(self.case.identities), 'missing CNI phase identity')
        return next(reversed(self.case.identities))

    def export_state(self, *, deadline=None):
        phase = self.phase()
        # Do not reuse stale receipts. Each callback reads both workers again.
        deadline=min(time.monotonic()+self.timeout, deadline if deadline is not None else float("inf"))
        last='no export observation'
        while time.monotonic()<deadline:
            self._guard(); raw={}; routes=[]; ownership=[]
            try:
                for index,w in enumerate(self.case.expected['workers']):
                    node=w['name']
                    def read(path):
                        out=self.case.worker(node,'cat',path,timeout=30,check=True)
                        p.require(out.returncode==0 and isinstance(out.stdout,str),'export observation failed')
                        return out.stdout
                    status=json.loads(read('/run/evpn-node-agent/export-status.json'))
                    journal=read('/var/lib/evpn-worker/export/journal.json')
                    r,o=validate_export_snapshot(status=status,raw_journal=journal,domain=self.domains[node],
                          worker=w,installation=self.case.expected['installationUID'],
                          provider=self.speaker.providers[node]['standalone'],identities=self.case.identities[phase],worker_index=index)
                    routes.extend(r); ownership.extend(o)
                    record=decode_export_journal(journal,self.domains[node])['Record']
                    prior=self.journal_lineage.get(node)
                    if prior is not None:
                        p.require(record['Domain']==prior['Domain'] and record['State'].get('Incarnation')==prior['State'].get('Incarnation') and
                                  record['Sequence']>=prior['Sequence'], 'export journal lineage changed or regressed')
                        p.require(record['Sequence']!=prior['Sequence'] or record==prior, 'export journal changed without sequence advance')
                    raw[node]={'status':status,'journalRaw':journal}
            except NotConverged as error:
                last=str(error)
                time.sleep(min(self.interval,max(0,deadline-time.monotonic())))
                continue
            routes.sort(key=lambda r:r['pathUUID']); ownership.sort(key=lambda r:r['pathUUID'])
            core._collect_owned_path_ids(ownership)
            core._normalize_route_receipts(routes)
            p.require({r['pathUUID'] for r in routes} == {o['pathUUID'] for o in ownership}, 'export ownership differs across workers')
            self.sequence+=1
            self.case._persist(f'k8s-export-{self.sequence:04d}-{phase}.json',{'runIdentity':self.case.run_identity,
                  'phase':phase,'workers':raw})
            if phase in self.phase_routes:
                p.require(self.phase_routes[phase] == routes and self.phase_ownership[phase] == ownership,
                          'export identity drift within lifecycle phase')
            self.phase_routes[phase]=deepcopy(routes); self.phase_ownership[phase]=deepcopy(ownership)
            self.journal_lineage={n:decode_export_journal(v["journalRaw"],self.domains[n])["Record"] for n,v in raw.items()}
            self.last_native=deepcopy(raw)
            return routes,ownership
        raise TimeoutError('export convergence: '+last)

    def read_route_receipts(self):
        return self.export_state()[0]

    def read_ownership_receipts(self):
        return self.export_state()[1]

    def control_plane(self, phase):
        current=self.phase()
        withdrawn=current=='withdrawn'
        p.require(phase == ('withdrawn' if withdrawn else 'active'), 'control-plane lifecycle phase mismatch')
        routes,_=self.export_state()
        # Preserve the common validator. Its raw per-query speaker evidence is
        # produced by the authenticated adapter, not derived from receipts.
        result=core.execute_common_control_plane_test(label='lifecycle-'+current,phase=phase,
                  profile=p.build_control_plane_profile(),adapter=self.speaker.adapter())
        result['routeAbsenceChecks']=verify_route_bindings(result,routes,withdrawn=withdrawn)
        self.case._persist('k8s-lifecycle-control-'+current+'.json',result)
        return result

    def kernel_diagnostics(self, label):
        """Record native state at DEL boundaries; never use it to promote a case."""
        p.require(label in ('pre-del', 'post-del', 'withdrawn-failure', 'restored-failure'),
                  'invalid kernel diagnostic label')
        case = self.case
        # Query the previously failing second worker first on failure.
        workers = case.expected['workers']
        if label.endswith('-failure'):
            workers = list(reversed(workers))
        commands = (
            ('fdb-first', ('bridge', '-j', 'fdb', 'show', 'dev', 'evpnvx1000')),
            ('vxlan', ('ip', '-j', '-d', 'link', 'show', 'dev', 'evpnvx1000')),
            ('bridge', ('ip', '-j', '-d', 'link', 'show', 'dev', 'evpnbr1000')),
            ('neighbors', ('ip', '-j', 'neigh', 'show', 'dev', 'evpnbr1000')),
            ('import-status', ('cat', '/run/evpn-node-agent/import-status.json')),
            ('import-journal', ('cat', '/var/lib/evpn-worker/import/receipts-v1/journal.json')),
            ('fdb-last', ('bridge', '-j', 'fdb', 'show', 'dev', 'evpnvx1000')),
        )
        for worker in workers:
            node = worker['name']
            for kind, argv in commands:
                self._guard()
                started = time.time_ns()
                result = case.worker(node, *argv, timeout=15, check=False)
                case._persist(f'k8s-kernel-{label}-{node}-{kind}.json', {
                    'runIdentity': case.run_identity, 'label': label, 'node': node,
                    'argv': list(argv), 'startUnixNS': started, 'endUnixNS': time.time_ns(),
                    'returncode': result.returncode, 'stdout': result.stdout, 'stderr': result.stderr})

    def owned_state(self, phase):
        current=self.phase()
        p.require(phase == ('withdrawn' if current=='withdrawn' else 'active'), 'owned-state lifecycle phase mismatch')
        # The external import contracts remain active during local CNI DEL.
        # Re-read native owned state rather than fabricate a withdrawn PASS.
        try:
            observation=core.execute_common_owned_state_test(label='lifecycle-owned-'+current,phase='active',
                      profile=p.build_owned_state_profile(self.case.expected,run_identity=self.case.run_identity),
                      adapter=build_owned_state_adapter(self.case,persist=self.case._persist,diagnostic_label=current))
        except Exception as error:
            # Keep the original assertion even if a subsequent sample recovers.
            # Diagnostic failures must not replace the first failure either.
            try:
                self.kernel_diagnostics(current+'-failure')
            except Exception as diagnostic_error:
                print('Kubernetes kernel diagnostics incomplete: '+str(diagnostic_error), flush=True)
            raise
        if phase=='withdrawn':
            return {'phase':phase,'externalOwnedState':observation,'cniWitnesses':self.witnesses()}
        return observation

    def forwarding(self, phase):
        p.require(self.phase() == ('withdrawn' if phase=='withdrawn' else 'restored'), 'forwarding lifecycle phase mismatch')
        label='lifecycle-'+phase
        result=self.case.execute_forwarding_phase(label,ownership=self.transport.ownership,
               external_container=self.transport.runner.frr,external=self.transport.external)
        return core.phase_forwarding_observations(result)

    def witnesses(self):
        phase=self.phase(); case=self.case
        raw=collect_cni_phase(expected=case.expected,run_identity=case.run_identity,kubectl=case.kubectl,
                              worker=case.worker,runtime=case.runtime)
        identities=ev.validate_cni_phase(raw,expected=case.expected,run_identity=case.run_identity,phase=phase)
        case.check_bound_pod_uids(phase,identities)
        if phase=='withdrawn':
            ev.validate_cni_withdrawal(case.phases['before'],raw,expected=case.expected,run_identity=case.run_identity)
        result={'survivorCNI':ev.endpoint_projection(identities['survivor-a'],role='survivor-a'),
                'siblingCNI':ev.endpoint_projection(identities['b'],role='b')}
        self.sequence+=1
        case._persist(f'k8s-cni-witness-{self.sequence:04d}-{phase}.json',raw)
        return result

    def adapter(self):
        base=build_lifecycle_adapter(self.case,delete_pod=self.workloads.delete_pod,get_nad=self.workloads.get_nad,
              create_pod=self.workloads.create_pod,await_phase=self.workloads.await_phase,
              read_route_receipts=self.read_route_receipts,read_ownership_receipts=self.read_ownership_receipts,
              read_control_plane=self.control_plane,read_owned_state=self.owned_state,
              read_forwarding=self.forwarding,persist=self.case._persist)
        def withdraw_with_diagnostics(revision):
            self.kernel_diagnostics('pre-del')
            # Measure the identical survivor paths BEFORE mutation, with native
            # packet attribution and independent replay. No delete on failure.
            p.require(self.phase() == 'before', 'survivor precondition requires initial CNI phase')
            evidence = self.case.execute_forwarding_phase('lifecycle-before',
                ownership=self.transport.ownership, external_container=self.transport.runner.frr,
                external=self.transport.external)
            self.case._persist('k8s-survivor-before-del.json', evidence)
            base.remove_selected_endpoint(revision)
            self.kernel_diagnostics('post-del')
        return replace(base,read_unrelated_witnesses=self.witnesses,
                       remove_selected_endpoint=withdraw_with_diagnostics)
