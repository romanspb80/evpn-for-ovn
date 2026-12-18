"""Semantic replay of Kubernetes teardown witnesses; no live commands.

The caller must supply independently pinned D39/D40 binding and setup ownership.
This module is not a source of authorization or a final acceptance decision.
"""
from datetime import datetime
from pathlib import Path, PurePosixPath
import json
import os
import stat
import re

from profiles.kubernetes_multi_vtep import profile as p

PRE = 'k8s-cleanup-pre-destroy.json'
POST = 'k8s-cleanup-post-destroy.json'
BINDING = 'k8s-cleanup-binding.json'
SCHEMA = 'kubernetes-cleanup-witness-v1'


def _time(value):
    p.require(isinstance(value, str), 'missing cleanup timestamp')
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    p.require(parsed.tzinfo is not None, 'cleanup timestamp must be timezone aware')
    return parsed


def _sha(value):
    return p.token(value, r'[0-9a-f]{64}', 'cleanup SHA256')


def _inventory(value):
    p.require(isinstance(value, dict) and set(value) == {'containers','networks','volumes','kindClusters'},
              'invalid cleanup inventory shape')
    for key, rows in value.items():
        p.require(isinstance(rows, list) and all(isinstance(row, str) and row for row in rows) and
                  rows == sorted(set(rows)), 'invalid or duplicate cleanup inventory: '+key)
    p.require(all(re.fullmatch(r'[0-9a-f]{64}',row) for row in value['containers']) and
              all(re.fullmatch(r'[0-9a-f]{64} [^\s]+',row) for row in value['networks']),
              'invalid cleanup inventory identity')
    p.require(len({r.split()[0] for r in value['networks']}) == len(value['networks']) and
              len({r.split()[1] for r in value['networks']}) == len(value['networks']),
              'duplicate cleanup network identity')
    return value


def _binding(value):
    p.require(isinstance(value, dict) and value.get('schema') == 'kubernetes-cleanup-binding-v1' and
              value.get('profileID') == p.PROFILE_ID, 'invalid cleanup binding')
    p.token(value.get('runIdentity'),r'[A-Za-z0-9][A-Za-z0-9._-]{2,63}','cleanup run')
    for key in ('sourceSHA256','authorizationSHA256','baselineSHA256','verificationSHA256'):
        _sha(value.get(key))
    reservation = value['reservation']
    p.require(reservation['runID'] == value['runIdentity'] and reservation['profile'] == p.PROFILE_ID and
              reservation['scope'] == p.PROFILE_ID and reservation['state'] == 'reserved' and
              isinstance(reservation['authorizationOneUseIdentity'],str) and
              bool(reservation['authorizationOneUseIdentity']), 'cleanup reservation mismatch')
    p.require(_time(reservation['reservedAt']) < _time(value['expiresAt']), 'invalid reservation interval')
    boundary = value['boundary']
    p.require(boundary['scope'] == p.PROFILE_ID and boundary['verified'] is True and
              boundary['dockerTarget']['host'] in ('unix:///var/run/docker.sock','unix:///run/docker.sock'),
              'invalid cleanup execution boundary')
    runtime = boundary['runtimeIdentity']
    p.token(runtime['machineID'],r'[0-9a-f]{32}','cleanup machine')
    _sha(runtime['hostIdentity'])
    p.canonical_uuid(runtime['bootIdentity'],'cleanup boot')
    p.token(runtime['dockerDaemonIdentity'],r'[A-Za-z0-9_-]{8,128}','cleanup Docker daemon')
    p.canonical_uuid(boundary['domain']['uuid'],'cleanup domain')
    p.require(isinstance(boundary['authorizationRoot'],str) and
              PurePosixPath(boundary['authorizationRoot']).is_absolute(),'invalid cleanup authorization root')
    return value


def _ownership(ownership):
    p.require(ownership.get('schema') == 'kubernetes-cleanup-ownership-v1','invalid setup ownership schema')
    before = _inventory(ownership['before'])
    p.require(not (before['containers'] or before['volumes'] or before['kindClusters']) and
              len(before['networks']) == 3 and {row.split()[1] for row in before['networks']} == {'bridge','host','none'},
              'cleanup baseline is not isolated')
    identity = ownership['labIdentity']; cluster = identity['cluster']
    p.token(cluster,r'[a-z0-9][a-z0-9.-]{0,48}','cleanup cluster')
    p.require(identity['owner'] == PurePosixPath(ownership['directory']).name and
              identity['profile'] == 'cni-inventory-frr' and len(identity['kind_nodes']) == 3 and
              set(identity['kind_nodes']) == {cluster+'-control-plane',cluster+'-worker',cluster+'-worker2'},
              'cleanup Kind identity differs')
    resources = ownership['resources']; containers = resources['containers']
    p.require(set(containers) == {*identity['kind_nodes'],cluster+'-frr'} and
              len(set(containers.values())) == 4,'cleanup owned container set differs')
    for cid in containers.values(): _sha(cid)
    _sha(resources['network']); _sha(ownership['kindID'])
    p.require(resources['network'] != ownership['kindID'] and
              not ({resources['network'],ownership['kindID']} & {r.split()[0] for r in before['networks']}),
              'cleanup network identity overlaps baseline')
    _sha(ownership['topologySHA256']); _sha(ownership['kubeconfigSHA256'])
    p.require(_time(ownership['startedAt']) <= _time(ownership['kindCreated']),'invalid Kind creation time')
    return before,identity,containers


def _phase(record, phase, binding, ownership):
    p.require(record.get('schema') == SCHEMA and record.get('phase') == phase and
              record.get('binding') == binding,'cleanup witness run/boundary mismatch')
    p.require(record['labIdentity'] == ownership['labIdentity'] and record['resources'] == ownership['resources'],
              'cleanup witness ownership mismatch')
    timestamp = _time(record['observedAt'])
    p.require(_time(binding['reservation']['reservedAt']) <= _time(ownership['startedAt']) <=
              _time(ownership['kindCreated']) <= timestamp < _time(binding['expiresAt']),
              'cleanup witness outside reserved interval')
    p.require(PurePosixPath(ownership['directory']).is_absolute() and
              PurePosixPath(ownership['directory']).is_relative_to(PurePosixPath(binding['boundary']['authorizationRoot'])),
              'cleanup directory outside authorization root')
    _inventory(record['inventory'])
    return timestamp


def validate_pre(record, *, binding, ownership):
    """Prove pre-destroy resources are exactly the recorded test resources."""
    _binding(binding); before,identity,containers = _ownership(ownership)
    _phase(record,'pre-destroy',binding,ownership)
    p.require(record['labPhase'] == 'ready' and record['lease'] == {'directory':ownership['directory']} and
              record['topologySHA256'] == ownership['topologySHA256'] and
              record['kubeconfigSHA256'] == ownership['kubeconfigSHA256'], 'cleanup topology or lease mismatch')
    actual = record['inventory']
    p.require(actual['containers'] == sorted(containers.values()) and actual['kindClusters'] == [identity['cluster']],
              'unexpected pre-destroy container or cluster inventory')
    network = record['kindNetwork']; members = {containers[n] for n in identity['kind_nodes']}
    p.require(network['Id'] == ownership['kindID'] and network['Name'] == 'kind' and
              network['Driver'] == 'bridge' and network['Scope'] == 'local' and
              network['Created'] == ownership['kindCreated'] and set(network['Containers']) == members,
              'pre-destroy Kind bridge mismatch')
    management = record['managementNetwork']
    p.require(management['Id'] == ownership['resources']['network'] and
              management['Name'] == ownership['managementNetworkName'] and
              isinstance(management['Name'],str) and management['Name'] not in {'kind','bridge','host','none'} and
              isinstance(management['Containers'],dict) and set(management['Containers']) <= set(containers.values()),
              'pre-destroy management bridge mismatch')
    p.require(actual['networks'] == sorted(before['networks'] + [network['Id']+' kind',
              management['Id']+' '+management['Name']]),'unexpected pre-destroy network inventory')
    mounts = record['containerVolumes']
    p.require(set(mounts) == set(containers.values()), 'missing owned container volume observations')
    for names in mounts.values():
        p.require(isinstance(names,list) and all(isinstance(n,str) and n for n in names) and
                  names == sorted(set(names)), 'invalid container volume observations')
    p.require(actual['volumes'] == sorted({name for names in mounts.values() for name in names}),
              'unattributed pre-destroy volumes')
    image = record['image']
    # Containerlab owner is the evidence-directory basename; the image and
    # Kubernetes resource owner is a separate secondary-* identity.
    p.token(image.get('owner'),r'[A-Za-z0-9][A-Za-z0-9._-]{0,62}','run image owner')
    p.require(image['reference'] == 'evpn4ovn/isolated-cni-agent:'+identity['cluster'] and
              image['reference'] in image['tags'] and image['tags'] == sorted(set(image['tags'])), 'cleanup image ownership mismatch')
    p.token(image['id'],r'sha256:[0-9a-f]{64}','cleanup image ID')
    p.require({key:image[key] for key in ('reference','id','owner')} == ownership['imageIdentity'],
              'cleanup image differs from setup pin')
    return True


def validate(pre, post, *, binding, ownership, host_before):
    """Read-only C010 candidate verification; requires real pre/post witnesses."""
    validate_pre(pre,binding=binding,ownership=ownership)
    before,_,_ = _ownership(ownership)
    timestamp = _phase(post,'post-destroy',binding,ownership)
    p.require(_time(pre['observedAt']) <= timestamp and post['labPhase'] == 'down' and
              post['lease'] is None and post['inventory'] == before,'cleanup not complete or inventory changed')
    p.require(post['imageReference'] == pre['image']['reference'] and post['imageAbsent'] is True and
              post['preservedTags'] == {tag:pre['image']['id'] for tag in pre['image']['tags'] if tag != pre['image']['reference']},
              'cleanup image reference remains or shared tags changed')
    p.require(host_before == {'processes':[],'hostProcesses':[],'sockets':[],'ovsLinks':{}} and
              post['hostDataplane'] == host_before,'guest host OVN/OVS inventory not preserved')
    return {'runIdentity':binding['runIdentity'],'profileScope':p.PROFILE_ID,
            'ownedResourceIdentityVerified':True,'preparedTopologyIdentityVerified':True,
            'dockerDaemonIdentityVerified':True,'preDestroyOwnedInventoryExact':True,
            'postDestroyOwnedInventoryAbsent':True,'inventoryCommandFailures':[]}


def _read(path):
    p.require(path.is_absolute() and path.resolve() == path,'noncanonical cleanup artifact')
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd,'rb') as stream:
        info = os.fstat(stream.fileno())
        p.require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid() and
                  not info.st_mode & 0o022 and 0 < info.st_size <= 8*1024**2,'unsafe cleanup artifact')
        raw = stream.read(8*1024**2+1)
        p.require(len(raw) == info.st_size,'cleanup artifact size changed')
    def unique(pairs):
        value = {}
        for key,item in pairs:
            p.require(key not in value,'duplicate cleanup JSON key')
            value[key] = item
        return value
    value = json.loads(raw,object_pairs_hook=unique)
    p.require(isinstance(value,dict),'cleanup artifact must be a JSON object')
    return value


def replay(directory, *, binding, ownership, host_before):
    """Reopen all required records; expectations must come from the trusted caller.

    This is not a mechanism to reconstruct a missing witness, and it does not
    authenticate a self-supplied set of trust/ownership pins. The finalizer must
    obtain those independently from the verified campaign and setup records.
    """
    directory = Path(directory)
    p.require(directory.is_absolute() and directory.resolve() == directory,'noncanonical cleanup evidence directory')
    p.require(_read(directory/BINDING) == binding and
              _read(directory/'k8s-cleanup-ownership.json') == ownership and
              _read(directory/'k8s-inventory-before.json') == ownership['before'],
              'persisted cleanup setup pins differ')
    pre = _read(directory/PRE); post = _read(directory/POST)
    p.require(_read(directory/'k8s-inventory-after.json') == post['inventory'],
              'persisted cleanup inventory differs')
    return validate(pre,post,binding=binding,ownership=ownership,host_before=host_before)
