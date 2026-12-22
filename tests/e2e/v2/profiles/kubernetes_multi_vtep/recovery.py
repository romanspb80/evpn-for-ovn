"""Owned Kubernetes Node-Agent replacement and shared recovery callbacks.

Only an already reserved, guarded case may invoke these operations. The
DaemonSet recreates the exact UID-deleted Pod; no process signal, speaker
restart, or forwarding-state repair is issued by this module.
"""
from copy import deepcopy
from datetime import datetime
import json
import time

from core import suite_cases as core
from evidence import kubernetes as ev
from infrastructure.kubernetes_inputs import KIND
from profiles.kubernetes_multi_vtep import profile as p
from profiles.kubernetes_multi_vtep.lifecycle import NotConverged, ready, decode_export_journal, verify_route_bindings
from profiles.kubernetes_multi_vtep.observations import collect_cni_phase

BINARY='/usr/local/bin/evpn-node-agent'
CTR='/opt/evpn/bin/ctr'
SOCKET='/run/containerd/containerd.sock'
OWNER='evpn.romanspb80.github.io/installation-uid'


def timestamp(value):
    stamp=datetime.fromisoformat(value.replace('Z','+00:00'))
    p.require(stamp.tzinfo is not None, 'missing observation time zone')
    return stamp.timestamp()


def task_rows(raw):
    rows=raw.strip().splitlines()
    p.require(rows and rows[0].split()==['TASK','PID','STATUS'], 'malformed ctr task header')
    result={}
    for row in rows[1:]:
        fields=row.split()
        p.require(len(fields)==3 and fields[0] not in result, 'malformed or duplicate ctr task row')
        cid=p.token(fields[0],r'[0-9a-f]{64}','containerd task ID')
        pid=p.token(fields[1],r'[0-9]+','containerd PID')
        p.require(fields[2] in ('RUNNING','STOPPED','PAUSED','PAUSING','CREATED','UNKNOWN'), 'unexpected task state')
        result[cid]=(pid,fields[2])
    return result


def process_ticks(raw,pid):
    prefix,sep,suffix=raw.strip().rpartition(') ')
    fields=suffix.split()
    p.require(sep and prefix.startswith(pid+' (') and len(fields)>=20, 'malformed agent proc stat')
    return p.token(fields[19],r'[1-9][0-9]*','agent start ticks'),fields[0]


def pod_identity(pod, *, worker, expected, daemonset):
    meta=pod['metadata'];spec=pod['spec'];status=pod.get('status',{})
    ds=daemonset['metadata']; template=daemonset['spec']['template']['spec']
    uid=p.canonical_uuid(meta['uid'],'agent Pod')
    name=p.token(meta.get('name'),r'[a-z0-9][a-z0-9.-]{0,252}','agent Pod name')
    refs=[r for r in meta.get('ownerReferences',[]) if r.get('controller') is True]
    p.require(meta.get('namespace')==p.NAMESPACE and len(refs)==1 and
              refs[0].get('kind')=='DaemonSet' and refs[0].get('name')=='evpn-node-agent' and
              refs[0].get('uid')==ds['uid'] and spec.get('nodeName')==worker['name'] and
              spec.get('hostPID') is True and spec.get('hostNetwork') is True and
              spec.get('serviceAccountName')==template.get('serviceAccountName'), 'unowned agent Pod')
    wanted=[c for c in template['containers'] if c.get('name')=='agent']
    containers=[c for c in spec['containers'] if c.get('name')=='agent']
    p.require(len(wanted)==len(containers)==1 and all(containers[0].get(k)==wanted[0].get(k) for k in ('image','command','args')) and
              containers[0].get('image')==expected['agentImage'] and containers[0].get('command')==[BINARY], 'agent Pod runtime config drift')
    ready(not meta.get('deletionTimestamp') and status.get('phase')=='Running' and any(
          c.get('type')=='Ready' and c.get('status')=='True' for c in status.get('conditions',[])), 'agent Pod not ready')
    statuses=[s for s in status.get('containerStatuses',[]) if s.get('name')=='agent']
    ready(len(statuses)==1 and statuses[0].get('ready') is True and isinstance(statuses[0].get('state',{}).get('running'),dict),
          'agent container not running')
    container=statuses[0]
    cid=p.token(container.get('containerID'),r'containerd://[0-9a-f]{64}','agent container ID').split('://')[1]
    image=p.token(container.get('imageID'),r'sha256:[0-9a-f]{64}','agent image ID')
    start=container['state']['running']['startedAt'];timestamp(start)
    return {'podName':name,'podUID':uid,'containerID':cid,'imageID':image,'startedAt':start,
            'nodeName':worker['name'],'nodeUID':worker['nodeUID']}


def validate_process(*, pod, daemonset, node, worker, expected, ctr_info, tasks, proc_stat,
                     executable, executable_hash, boot, agent_sha256):
    identity=pod_identity(pod,worker=worker,expected=expected,daemonset=daemonset)
    meta=node['metadata']
    p.require(meta.get('name')==worker['name'] and meta.get('uid')==worker['nodeUID'] and
              meta.get('labels',{}).get('evpn.e2e/owner')==expected['owner'] and not meta.get('deletionTimestamp'), 'agent Node identity drift')
    cid=identity['containerID']; labels=ctr_info['Labels']
    p.require(ctr_info['ID']==cid and labels.get('io.kubernetes.pod.uid')==identity['podUID'] and
              labels.get('io.kubernetes.pod.name')==identity['podName'] and
              labels.get('io.kubernetes.pod.namespace')==p.NAMESPACE and labels.get('io.kubernetes.container.name')=='agent',
              'containerd agent identity mismatch')
    rows=task_rows(tasks)
    ready(cid in rows and rows[cid][1]=='RUNNING','agent task not running')
    pid=rows[cid][0];p.token(pid,r'[1-9][0-9]*','agent host PID')
    p.require(int(pid)>1,'unsafe agent PID')
    ticks,state=process_ticks(proc_stat,pid)
    ready(state not in ('Z','X','x'),'agent process is not running')
    p.require(executable==BINARY and executable_hash==agent_sha256 and boot==worker['cniDomain']['BootID'], 'agent executable/boot identity mismatch')
    return {**identity,'pid':pid,'startTime':ticks,'executable':executable,'executableSHA256':executable_hash,'bootID':boot}


class AgentRestartTransport:
    def __init__(self, *, case, operator_observation, agent_sha256, timeout=180, interval=1):
        case.guard();case._check_expected()
        ev.validate_operator_reconciliation(operator_observation,expected=case.expected,run_identity=case.run_identity)
        self.case=case;self.ds=deepcopy(operator_observation['daemonset'])
        self.original={pod['spec']['nodeName']:pod['metadata']['uid'] for pod in operator_observation['pods']}
        p.require(0<timeout<=300 and 0<interval<=5,'invalid agent restart budget')
        self.agent_sha256=p.token(agent_sha256,r'[0-9a-f]{64}','same-source agent digest')
        self.timeout,self.interval=timeout,interval
        self.old=None;self.sibling=None;self.request_time=None;self.new=None;self.sequence=0

    def _guard(self):
        self.case.guard();self.case._check_expected()

    def _kubectl(self,*args,check=True):
        self._guard()
        result=self.case.kubectl(*args,timeout=30,check=check)
        if check:p.require(result.returncode==0 and isinstance(result.stdout,str),'agent API command failed')
        return result

    def _worker(self,node,*args,check=True):
        self._guard()
        result=self.case.worker(node,*args,timeout=30,check=check)
        if check:p.require(result.returncode==0 and isinstance(result.stdout,str),'agent runtime query failed')
        return result

    def _get(self,*args):return json.loads(self._kubectl(*args,'-o','json').stdout)

    def _pods(self):
        ds=self._get('-n',p.NAMESPACE,'get','daemonset','evpn-node-agent')
        meta=ds['metadata']; old=self.ds['metadata']
        p.require(meta.get('uid')==old['uid'] and meta.get('generation')==old['generation'] and
                  meta.get('labels',{}).get(OWNER)==self.case.expected['installationUID'] and
                  not meta.get('deletionTimestamp') and ds['spec']==self.ds['spec'],'DaemonSet identity/configuration drift')
        pods=self._get('-n',p.NAMESPACE,'get','pods','-l','app=evpn-node-agent','--chunk-size=0')['items']
        allowed={w['name'] for w in self.case.expected['workers']}
        p.require(all(pod['spec'].get('nodeName') in allowed for pod in pods),'foreign agent Pod placement')
        p.require(len({pod['spec']['nodeName'] for pod in pods})==len(pods),'ambiguous agent Pod membership')
        return ds,{pod['spec']['nodeName']:pod for pod in pods}

    def _ctr(self,node,*args):
        p.require(self._worker(node,'stat','-c','%u:%g:%f',CTR).stdout.strip()=='0:0:81ed' and
                  self._worker(node,'sha256sum',CTR).stdout.split()==[KIND.binary_sha256,CTR], 'untrusted containerd inspector')
        p.require(self._worker(node,'stat','-c','%u:%f',SOCKET).stdout.strip()=='0:c180','untrusted containerd socket')
        return self._worker(node,CTR,'--address',SOCKET,'--namespace','k8s.io',*args).stdout

    def observe(self,index):
        self._guard();p.require(index in (0,1),'invalid recovery worker index')
        w=self.case.expected['workers'][index];name=w['name'];ds,pods=self._pods()
        ready(name in pods,'agent Pod absent during replacement')
        pod=pods[name];identity=pod_identity(pod,worker=w,expected=self.case.expected,daemonset=ds)
        cid=identity['containerID']
        node=self._get('get','node',name)
        info=json.loads(self._ctr(name,'containers','info',cid));tasks=self._ctr(name,'tasks','list')
        rows=task_rows(tasks);ready(cid in rows and rows[cid][1]=='RUNNING','agent task not yet running')
        pid=rows[cid][0];p.token(pid,r'[1-9][0-9]*','agent host PID');p.require(int(pid)>1,'unsafe agent PID')
        proc=f'/proc/{pid}'
        raw_stat=self._worker(name,'cat',proc+'/stat').stdout
        exe=self._worker(name,'readlink',proc+'/exe').stdout.strip()
        digest=self._worker(name,'sha256sum',proc+'/exe').stdout.split()
        p.require(len(digest)==2 and digest[1]==proc+'/exe','malformed agent executable digest')
        boot=self._worker(name,'cat','/proc/sys/kernel/random/boot_id').stdout.strip()
        raw={'pod':pod,'daemonset':ds,'node':node,'ctr_info':info,'tasks':tasks,'proc_stat':raw_stat,
             'executable':exe,'executable_hash':digest[0],'boot':boot}
        result=validate_process(**raw,worker=w,expected=self.case.expected,agent_sha256=self.agent_sha256)
        ds_after,pods_after=self._pods()
        ready(name in pods_after and pod_identity(pods_after[name],worker=w,expected=self.case.expected,daemonset=ds_after)==identity,
              'agent Pod identity changed during observation')
        p.require(task_rows(self._ctr(name,'tasks','list')).get(cid)==(pid,'RUNNING') and
                  process_ticks(self._worker(name,'cat',proc+'/stat').stdout,pid)[0]==result['startTime'],
                  'agent task identity changed during observation')
        self.sequence+=1
        self.case._persist(f'k8s-agent-process-{self.sequence:04d}-{index}.json',{'runIdentity':self.case.run_identity,
                            'identity':result,'raw':raw})
        return result

    def restart(self,before,sibling):
        self._guard()
        p.require(self.old is None and tuple(self.case.phases)==('before','withdrawn','restored'), 'restart requires restored lifecycle and unused authority')
        p.require(before['podUID']==self.original[before['nodeName']] and sibling['podUID']==self.original[sibling['nodeName']] and
                  self.observe(0)==before and self.observe(1)==sibling,'agent identity changed before restart')
        options={'apiVersion':'v1','kind':'DeleteOptions','preconditions':{'uid':before['podUID']}}
        self.case._persist('k8s-agent-restart-request.json',options)
        self.old,self.sibling=deepcopy(before),deepcopy(sibling)
        self.request_time=time.time()
        response=self._kubectl('delete','--raw',f'/api/v1/namespaces/{p.NAMESPACE}/pods/{before["podName"]}',
                              '-f',str(self.case.directory/'k8s-agent-restart-request.json'),check=False)
        p.require(response.returncode==0,'UID-preconditioned agent DELETE failed; do not retry')
        value=json.loads(response.stdout);self.case._persist('k8s-agent-restart-response.json',value)
        if value.get('kind')=='Pod':
            p.require(value['metadata']['uid']==before['podUID'] and value['metadata']['name']==before['podName'],'agent DELETE returned foreign Pod')
        else:
            details=value.get('details') or {}
            p.require(value.get('kind')=='Status' and value.get('status')=='Success' and
                      details.get('uid',before['podUID'])==before['podUID'] and details.get('name',before['podName'])==before['podName'],
                      'unexpected agent DELETE response')

    def _old_gone(self):
        old=self.old;node=old['nodeName']
        task=task_rows(self._ctr(node,'tasks','list')).get(old['containerID'])
        ready(task is None or task[1]=='STOPPED','old agent task still exists')
        path='/proc/'+old['pid']+'/stat'; result=self._worker(node,'test','-e',path,check=False)
        p.require(result.returncode in (0,1) and not result.stdout and not result.stderr,'old process existence query failed')
        if result.returncode==0:
            ticks,_=process_ticks(self._worker(node,'cat',path).stdout,old['pid'])
            ready(ticks!=old['startTime'],'old agent process still exists')

    def wait(self,before):
        p.require(self.old==before and self.new is None,'invalid replacement wait')
        deadline=time.monotonic()+self.timeout;last='no replacement'
        while time.monotonic()<deadline:
            self._guard()
            try:
                current=self.observe(0)
                ready(current['podUID']!=before['podUID'] and current['containerID']!=before['containerID'], 'old agent still present')
                p.require(current['imageID']==before['imageID'] and current['nodeUID']==before['nodeUID'] and
                          current['bootID']==before['bootID'] and current['pid']!=before['pid'] and
                          int(current['startTime'])>int(before['startTime']) and
                          timestamp(current['startedAt'])>=int(self.request_time),'replacement process identity mismatch')
                self._old_gone()
                p.require(self.observe(1)==self.sibling,'sibling agent changed during replacement')
                self.new=deepcopy(current);self.case._persist('k8s-agent-replacement.json',{'before':before,'after':current,
                   'sibling':self.sibling,'requestTime':self.request_time})
                return current
            except NotConverged as error:last=str(error)
            time.sleep(min(self.interval,max(0,deadline-time.monotonic())))
        raise TimeoutError('agent replacement: '+last)

    def probe(self,identity,index=0):
        p.require(self.observe(index)==identity,'agent changed before peerpidfd probe')
        result=self._kubectl('-n',p.NAMESPACE,'exec',identity['podName'],'-c','agent','--','/usr/local/bin/peerpidfd-probe')
        observed=json.loads(result.stdout)
        p.require(observed.get('operation')=='getsockopt(SOL_SOCKET, SO_PEERPIDFD)' and observed.get('socket')=='AF_UNIX/SOCK_STREAM' and
                  type(observed.get('level')) is int and observed['level']==1 and type(observed.get('option')) is int and observed['option']==77 and type(observed.get('peerPidFD')) is int and
                  observed['peerPidFD']>=0 and observed.get('descriptor')=='anon_inode:[pidfd]','actual agent peerpidfd probe failed')
        p.require(self.observe(index)==identity,'agent changed during peerpidfd probe')
        return observed


class RecoveryRuntime:
    """Use the common restart case; bind native process, export, CNI and traffic evidence."""
    def __init__(self, *, lifecycle, agents, rendered):
        self.lifecycle,self.agents=lifecycle,agents;self.case=lifecycle.case
        p.require(agents.case is self.case and set(rendered['workers'])=={w['name'] for w in self.case.expected['workers']},'invalid recovery runtime binding')
        self.configs={n:deepcopy(v['export.json']) for n,v in rendered['workers'].items()}
        self.before=None;self.after=None;self.export_before=None;self.import_before=None
        self.sibling_before=None;self.witness_before=None;self.witness_after=None

    def _worker_json(self,index,path):
        w=self.case.expected['workers'][index]
        result=self.case.worker(w['name'],'cat',path,timeout=30,check=True)
        p.require(result.returncode==0 and isinstance(result.stdout,str),'recovery worker observation failed')
        value=json.loads(result.stdout);p.require(isinstance(value,dict),'malformed recovery JSON');return value

    def read_process_identity(self):
        p.require(self.before is None and self.lifecycle.phase()=='restored','recovery requires restored CNI phase')
        self.before=self.agents.observe(0);return deepcopy(self.before)

    def runtime_attestation(self):
        identity=self.after or self.before
        p.require(identity is not None,'missing recovery process identity')
        w=self.case.expected['workers'][0]
        config=self._worker_json(0,'/run/evpn-node-agent/export.json')
        p.require(config==self.configs[w['name']] and config['Enabled'] is True and config['DryRun'] is False and
                  config['LocalChassis']==w['chassis'] and config['NodeName']==w['name'] and config['RouterID']==w['vtep'],
                  'recovery exporter configuration drift')
        domain=config['Recovery']['Domain'];networks=config['Networks']
        p.require(domain['InstallationUID']==self.case.expected['installationUID'] and domain['NodeUID']==w['nodeUID'] and
                  len(networks)==1 and networks[0]['NetworkID']==p.NETWORK and networks[0]['Enabled'] is True and
                  networks[0]['VNI']==p.VNI,'recovery runtime network identity mismatch')
        probe=self.agents.probe(identity)
        payload={'peerPIDFDReady':True,'peerPIDFDProbe':probe,'processPID':identity['pid'],'processStartTime':identity['startTime'],
                 'binaryPath':identity['executable'],'runtimeLocalChassis':config['LocalChassis'],'runtimeNetworkID':networks[0]['NetworkID'],
                 'runtimeNodeUID':domain['NodeUID'],'runtimeInstallationUID':domain['InstallationUID']}
        self.case._persist('k8s-recovery-runtime-'+('after' if self.after else 'before')+'.json',{'config':config,'process':identity,'attestation':payload})
        return payload

    def speaker_state(self):
        session=self.lifecycle.speaker.adapter().read_bgp_neighbor('speaker-a',p.REMOTE_VTEP)
        return {'peer':session['peer'],'sessionReady':str(session['sessionState']).upper() in ('6','SESSION_STATE_ESTABLISHED'),
                'evpnFamilyReady':session['evpnFamilyReady']}

    def ownership_state(self):
        self.lifecycle.export_state();name=self.case.expected['workers'][0]['name'];raw=self.lifecycle.last_native[name]
        journal=decode_export_journal(raw['journalRaw'],self.lifecycle.domains[name])
        ownership=core.read_native_recovery_ownership(journal,allowed_macs={e.mac for e in p.ENDPOINTS if e.worker_index==0})
        if self.after is None:
            p.require(self.export_before is None,'duplicate recovery baseline export')
            self.export_before=deepcopy(raw['status'])
        return ownership

    def import_state(self):
        value=self._worker_json(0,'/run/evpn-node-agent/import-status.json');core._healthy_import_status_time(value)
        if self.after is None:
            p.require(self.import_before is None,'duplicate recovery baseline import');self.import_before=deepcopy(value)
        return value

    def sibling_witnesses(self):
        identity=self.agents.observe(1);status=self._worker_json(1,'/run/evpn-node-agent/import-status.json')
        core._healthy_import_status_time(status)
        if self.after is None:self.sibling_before=deepcopy(identity)
        else:p.require(identity==self.sibling_before,'sibling process changed')
        return {'siblingPid':identity['pid'],'siblingRunning':True,'siblingProcess':identity,'siblingImportStatus':status}

    def unrelated_witnesses(self):
        raw=collect_cni_phase(expected=self.case.expected,run_identity=self.case.run_identity,kubectl=self.case.kubectl,
                              worker=self.case.worker,runtime=self.case.runtime)
        identities=ev.validate_cni_phase(raw,expected=self.case.expected,run_identity=self.case.run_identity,phase='restored')
        self.case.check_bound_pod_uids('recovery',identities)
        result=ev.recovery_witnesses(self.case.phases['restored'],raw,expected=self.case.expected,run_identity=self.case.run_identity)
        self.case._persist('k8s-recovery-witness-'+('after' if self.after else 'before')+'.json',raw)
        if self.after is None:self.witness_before=deepcopy(result)
        else:p.require(result==self.witness_after==self.witness_before,'recovery CNI witnesses changed')
        return result

    def restart(self):
        p.require(all(x is not None for x in (self.before,self.export_before,self.import_before,self.sibling_before,self.witness_before)),'incomplete recovery baseline')
        self.agents.restart(self.before,self.sibling_before)

    def wait(self,before):
        identity=self.agents.wait(before)
        launch=timestamp(identity['startedAt'])
        p.require(timestamp(self.export_before['Time'])<=launch and core._healthy_import_status_time(self.import_before)<=launch,
                  'replacement launch does not follow baseline observations')
        # Require new publications even after the replacement has been
        # independently observed, not just a stale file newer than DELETE.
        cutoff=time.time(); deadline=time.monotonic()+self.agents.timeout
        last='no fresh status'
        while time.monotonic()<deadline:
            self.case.guard();self.case._check_expected()
            self.lifecycle.export_state(deadline=deadline);name=self.case.expected['workers'][0]['name']
            exported=self.lifecycle.last_native[name]['status'];imported=self._worker_json(0,'/run/evpn-node-agent/import-status.json')
            if timestamp(exported['Time'])>=cutoff and core.fresh_import_status_ready(imported,self.import_before,launch) and timestamp(imported['Time'])>=cutoff:
                core.require_restarted_import_state(self.import_before,imported,launch_time=launch)
                p.require(exported['SpeakerProcess']==self.export_before['SpeakerProcess'] and
                          sorted(map(core._canonical,exported['Result']['Applied']))==sorted(map(core._canonical,self.export_before['Result']['Applied'])),
                          'exporter/speaker ownership changed after restart')
                p.require(self.agents.observe(0)==identity and self.agents.observe(1)==self.sibling_before,'agent process changed during recovery')
                self.after=deepcopy(identity)
                return {**identity,'exportStatusBefore':deepcopy(self.export_before),'exportStatusAfter':deepcopy(exported),'exportLaunchTime':launch}
            last='waiting for fresh export/import publications';time.sleep(min(self.agents.interval,max(0,deadline-time.monotonic())))
        raise TimeoutError('recovery publications: '+last)

    def control_plane(self,phase):
        p.require(self.after is not None and phase=='active','invalid recovery control-plane phase')
        routes,_=self.lifecycle.export_state()
        result=core.execute_common_control_plane_test(label='recovery-active',phase=phase,profile=p.build_control_plane_profile(),adapter=self.lifecycle.speaker.adapter())
        verify_route_bindings(result,routes,withdrawn=False);return result

    def forwarding(self):
        p.require(self.after is not None and self.witness_after is None,'invalid recovery forwarding phase')
        self.witness_after=self.case.capture_recovery_cni()
        p.require(self.witness_after==self.witness_before,'recovery CNI state changed')
        transport=self.lifecycle.transport
        result=self.case.execute_forwarding_phase('recovery-active',ownership=transport.ownership,
               external_container=transport.runner.frr,external=transport.external)
        return core.phase_forwarding_observations(result)

    def adapter(self):
        return core.RecoveryPrimitiveAdapter(self.read_process_identity,self.runtime_attestation,self.speaker_state,
            self.ownership_state,self.import_state,self.control_plane,self.forwarding,self.sibling_witnesses,
            self.unrelated_witnesses,self.restart,self.wait,self.case._persist)
