"""Independent exact inventory and Kind-bridge ownership for Kubernetes Multi-VTEP.

This component is not the final acceptance writer. It refuses to delete
unrecorded resources and never treats the teardown return code as cleanup proof.
"""
from copy import deepcopy
from datetime import datetime, timezone
import json
import hashlib
import os
import stat
from pathlib import Path
import re

from profiles.kubernetes_multi_vtep import profile as p
from evidence import kubernetes_cleanup as witness
from profiles.kubernetes_multi_vtep.runtime import private_json


def inventory(command):
    """Read exact IDs from Docker and the Kind cluster inventory."""
    def read(*args):
        result=command(*args,timeout=30,check=True)
        p.require(result.returncode==0 and isinstance(result.stdout,str),'inventory query failed')
        lines=sorted(line for line in result.stdout.splitlines() if line.strip())
        p.require(len(lines)==len(set(lines)),'ambiguous inventory')
        return lines
    containers=read('docker','ps','-aq','--no-trunc')
    networks=read('docker','network','ls','--no-trunc','--format','{{.ID}} {{.Name}}')
    volumes=read('docker','volume','ls','-q')
    clusters=read('kind','get','clusters')
    # Kind reports no clusters on stderr in the tested version.
    p.require(all(re.fullmatch(r'[0-9a-f]{64}',x) for x in containers) and all(
        re.fullmatch(r'[0-9a-f]{64} [^\s]+',x) for x in networks),'invalid Docker inventory IDs')
    return {'containers':containers,'networks':networks,'volumes':volumes,'kindClusters':clusters}


def empty_baseline(value):
    p.require(set(value)=={'containers','networks','volumes','kindClusters'} and
              value['containers']==value['volumes']==value['kindClusters']==[] and
              len(value['networks'])==3 and {row.split(' ',1)[1] for row in value['networks']}=={'bridge','host','none'},
              'nonempty or foreign disposable guest inventory')
    return deepcopy(value)


def validate_kind_network(network, *, before, expected_members, started, observed):
    """Pin newly created bridge by ID, driver, exact membership and time window."""
    p.require(isinstance(network,dict) and network.get('Name')=='kind' and network.get('Driver')=='bridge' and
              network.get('Scope')=='local' and isinstance(network.get('Containers'),dict), 'invalid Kind network')
    identity=p.token(network.get('Id'),r'[0-9a-f]{64}','Kind network')
    p.require(set(network['Containers'])==set(expected_members) and
              all(row.split(' ',1)[0]!=identity and row.split(' ',1)[1]!='kind' for row in before['networks']),
              'Kind network ownership or membership differs')
    created=datetime.fromisoformat(network['Created'].replace('Z','+00:00'))
    p.require(started<=created<=observed,'Kind network creation outside owned interval')
    return identity


class LabCleanup:
    """One reserved attempt's exact cleanup. The caller holds the lab lease."""
    def __init__(self, *, guard, command, lab, runner, persist, cleanup_guard=None, independent_source_sha256=None):
        self.guard,self.command,self.lab,self.runner,self.persist=guard,command,lab,runner,persist
        self.cleanup_guard = cleanup_guard or guard
        guard()
        self.before=empty_baseline(inventory(command))
        self.started=datetime.now(timezone.utc)
        self.kind=None
        self.kind_created=None
        self.lab_identity=None
        self.lab_resources=None
        self.finished=False
        self.independent_source_sha256 = independent_source_sha256
        self.binding = None
        self.ownership_receipt = None
        self.pre_destroy = None
        self.post_destroy = None
        if independent_source_sha256 is not None:
            self.binding = guard.cleanup_attestation(independent_source_sha256)
            persist(witness.BINDING, self.binding)
        self.topology_digest = None
        self.kubeconfig_digest = None
        persist('k8s-inventory-before.json',self.before)

    def _network(self,identity, *, cleanup=False):
        (self.cleanup_guard if cleanup else self.guard)()
        result=self.command('docker','network','inspect',identity,timeout=30,check=True)
        rows=json.loads(result.stdout)
        p.require(isinstance(rows,list) and len(rows)==1,'ambiguous Kind bridge inspection')
        return rows[0]

    def record_kind(self):
        """Invoke immediately after lab.up, before any image transfer."""
        self.guard()
        p.require(self.kind is None,'Kind ownership already bound')
        state=self.lab.load(self.runner.directory)
        p.require(state['phase']=='ready' and state['cluster']==self.runner.cluster and
                  set(state['kind_nodes'])=={self.runner.cluster+'-control-plane',*self.runner.workers},'unexpected Kind setup topology')
        actual=self.lab.verify_owned(state)
        members={actual['containers'][node] for node in state['kind_nodes']}
        network=self._network('kind')
        self.kind=validate_kind_network(network,before=self.before,expected_members=members,started=self.started,
                                       observed=datetime.now(timezone.utc))
        self.kind_created=network['Created']
        self.lab_identity={key:deepcopy(state[key]) for key in ('name','owner','cluster','profile','kind_nodes')}
        self.lab_resources=deepcopy(state['resources'])
        p.require(actual==self.lab_resources,'incomplete initial lab ownership')
        self.topology_digest = self._file_digest('lab.clab.yaml')
        self.kubeconfig_digest = self._file_digest('kubeconfig')
        self.persist('k8s-owned-kind-network.json',network)
        self.ownership_receipt = {
            'schema':'kubernetes-cleanup-ownership-v1','startedAt':self.started.isoformat(),
            'directory':str(Path(self.runner.directory).resolve()), 'before':self.before,
            'kindID':self.kind,'kindCreated':self.kind_created,'labIdentity':self.lab_identity,
            'resources':self.lab_resources,'topologySHA256':self.topology_digest,
            'kubeconfigSHA256':self.kubeconfig_digest}
        if self.binding is not None:
            self.ownership_receipt['managementNetworkName'] = state['network']
            self.ownership_receipt['imageIdentity'] = {'reference':self.runner.image,'id':self.runner.image_id,
                                                        'owner':self.runner.owner}
        self.persist('k8s-cleanup-ownership.json',self.ownership_receipt)
        return self.kind

    def _file_digest(self, name):
        path = Path(self.runner.directory)/name
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as stream:
            info = os.fstat(stream.fileno())
            p.require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid() and
                      not info.st_mode & 0o022 and 0 < info.st_size <= 1024**2,
                      'unsafe cleanup input: '+name)
            raw = stream.read(1024**2+1)
            p.require(len(raw)==info.st_size, 'cleanup input size changed')
        return hashlib.sha256(raw).hexdigest()

    def _verify_teardown_inputs(self):
        p.require(self._file_digest('lab.clab.yaml')==self.topology_digest and
                  self._file_digest('kubeconfig')==self.kubeconfig_digest,
                  'prepared cleanup topology or kubeconfig changed')

    def verify_kind(self):
        self.guard()
        p.require(self.kind is not None,'missing Kind ownership receipt')
        state=self.lab.load(self.runner.directory)
        actual=self.lab.verify_owned(state)
        p.require(state['phase']=='ready' and all(state[key]==value for key,value in self.lab_identity.items()) and
                  state['resources']==self.lab_resources and actual==self.lab_resources,'Kind lifecycle identity differs')
        members={actual['containers'][node] for node in state['kind_nodes']}
        network=self._network(self.kind)
        p.require(network['Created']==self.kind_created and validate_kind_network(network,before=self.before,
                  expected_members=members,started=self.started,observed=datetime.now(timezone.utc))==self.kind,
                  'Kind bridge identity drift')

    def _checked_binding(self):
        value = self.guard.cleanup_attestation(self.independent_source_sha256)
        p.require(value == self.binding, 'cleanup authorization or execution boundary changed')
        return value

    def _witness_base(self, state, phase):
        return {'schema':witness.SCHEMA,'phase':phase,'binding':self._checked_binding(),
                'labIdentity':{key:deepcopy(state[key]) for key in self.lab_identity},
                'resources':deepcopy(state['resources']),'labPhase':state['phase']}

    def _lease(self):
        path = self.lab.STATE_ROOT/'active.json'
        if not path.exists() and not path.is_symlink():
            return None
        return private_json(path)

    def _collect_pre_destroy(self, state):
        record = self._witness_base(state,'pre-destroy')
        record['lease'] = self._lease()
        record['topologySHA256'] = self._file_digest('lab.clab.yaml')
        record['kubeconfigSHA256'] = self._file_digest('kubeconfig')
        record['kindNetwork'] = self._network(self.kind, cleanup=True)
        record['managementNetwork'] = self._network(self.lab_resources['network'], cleanup=True)
        p.require(record['managementNetwork']['Name'] == state['network'], 'management bridge name changed')
        mounts = {}
        for identity in self.lab_resources['containers'].values():
            self.cleanup_guard()
            response = self.command('docker','container','inspect','--format','{{json .Mounts}}',identity,
                                    timeout=30,check=True)
            rows = json.loads(response.stdout)
            p.require(isinstance(rows,list) and all(isinstance(row,dict) and isinstance(row.get('Type'),str)
                                                   for row in rows),'invalid owned container mounts')
            mounts[identity] = sorted({row['Name'] for row in rows if row['Type']=='volume'})
        record['containerVolumes'] = mounts
        self.cleanup_guard()
        image = self.runner.inspect_run_image()
        receipt = private_json(Path(self.runner.image_receipt))
        p.require(self.runner.created_image and image is not None and receipt['owner']==self.runner.owner and
                  receipt['reference']==self.runner.image and receipt['imageID']==self.runner.image_id==image['Id'] and
                  image['Config']['Labels']['evpn.e2e.owner']==self.runner.owner and
                  image['Config']['Labels']['evpn.e2e.reference']==self.runner.image,
                  'run image identity changed before cleanup')
        record['image'] = {'reference':self.runner.image,'id':image['Id'],'owner':self.runner.owner,
                           'tags':sorted(image['RepoTags'])}
        record['inventory'] = inventory(self.command)
        self._checked_binding()
        record['observedAt'] = datetime.now(timezone.utc).isoformat()
        self.persist(witness.PRE,record)
        witness.validate_pre(record,binding=self.binding,ownership=self.ownership_receipt)
        self.pre_destroy = record

    def _collect_post_destroy(self):
        state = self.lab.load(self.runner.directory)
        record = self._witness_base(state,'post-destroy')
        record['lease'] = self._lease()
        record['imageReference'] = self.runner.image
        self.cleanup_guard()
        record['imageAbsent'] = self.runner.inspect_run_image() is None
        tags = {}
        for tag in self.pre_destroy['image']['tags']:
            if tag != self.runner.image:
                self.cleanup_guard()
                response = self.command('docker','image','inspect','--format','{{.Id}}',tag,timeout=30,check=True)
                tags[tag] = response.stdout.strip()
        record['preservedTags'] = tags
        record['hostDataplane'] = private_json(Path(self.runner.directory)/'host-primary-after-experiment.json')
        record['inventory'] = inventory(self.command)
        self._checked_binding()
        record['observedAt'] = datetime.now(timezone.utc).isoformat()
        self.persist(witness.POST,record)
        witness.validate(self.pre_destroy,record,binding=self.binding,ownership=self.ownership_receipt,
                         host_before=self.runner.host_dataplane_before)
        self.post_destroy = record

    def cleanup(self):
        self.cleanup_guard()
        p.require(not self.finished,'cleanup already attempted')
        self.finished=True
        result={'status':'INCOMPLETE','errors':[]}
        try:
            if (Path(self.runner.directory)/'lab.json').exists():
                state=self.lab.load(self.runner.directory)
                p.require(state['cluster']==self.runner.cluster and state['profile']=='cni-inventory-frr',
                          'foreign lab receipt')
                if state['phase'] not in ('reserved','down'):
                    p.require(self.lab_identity is not None and
                              all(state[key]==value for key,value in self.lab_identity.items()) and
                              state['resources']==self.lab_resources, 'unrecorded or changed lab; preserve resources')
                    self._verify_teardown_inputs()
                    actual = self.lab.verify_owned(state)
                    if self.binding is not None:
                        p.require(actual == self.lab_resources, 'pre-destroy owned resources incomplete')
                        self._collect_pre_destroy(state)
                        self.cleanup_guard()
                        p.require(inventory(self.command)==self.pre_destroy['inventory'], 'inventory changed before teardown')
                    # Teardown must not depend on diagnostic collection.
                    self.cleanup_guard(); self.lab.down(self.runner.directory)
            self.cleanup_guard()
            after=inventory(self.command)
            if self.runner.created_image:
                p.require(after['containers']==self.before['containers'],'containers remain; preserve image')
                self.runner.cleanup_run_image()
            if self.kind and after!=self.before:
                expected={**self.before,'networks':sorted(self.before['networks']+[self.kind+' kind'])}
                p.require(after==expected,'unexpected post-teardown inventory; preserve resources')
                network=self._network(self.kind, cleanup=True)
                p.require(network['Created']==self.kind_created and validate_kind_network(network,before=self.before,
                    expected_members=set(),started=self.started,observed=datetime.now(timezone.utc))==self.kind,
                    'retained Kind network is not the recorded empty bridge')
                self.cleanup_guard()
                p.require(inventory(self.command)==expected,'inventory changed before network removal')
                self.command('docker','network','rm',self.kind,timeout=30,check=True)
            self.cleanup_guard()
            after=inventory(self.command)
            self.persist('k8s-inventory-after.json',after)
            p.require(after==self.before,'independent cleanup inventory differs')
            p.require(not (self.lab.STATE_ROOT/'active.json').exists(),'retained Containerlab lease')
            if self.runner.host_dataplane_before is not None:
                self.runner.verify_host_dataplane('host-primary-after-experiment.json')
            if self.binding is not None:
                p.require(self.pre_destroy is not None, 'missing pre-destroy witness; no C010 qualification')
                self._collect_post_destroy()
            result['status']='PASS_DOCKER_KIND_INVENTORY'
            return result
        except Exception as error:
            result['errors'].append(str(error))
            raise
        finally:
            self.persist('k8s-cleanup-observation.json',result)
