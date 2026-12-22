"""Owner-supplied inputs to one guarded Kubernetes qualification lifetime.

The runner cannot create or renew an authorization, initialize a campaign, or
select a different VM. The plan is independently pinned by its caller.
"""
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import socket
import stat
import struct

from infrastructure import attempt_budget, context, execution_boundary_gate as boundary
from profiles.kubernetes_multi_vtep import profile as p
from profiles.kubernetes_multi_vtep.runtime import private_bytes

SCHEMA = 'kubernetes-qualification-plan-v1'
START_MIN = 110 * 1024**3
FLOOR = 80 * 1024**3
FIELDS = {'schema', 'runIdentity', 'sourceCommit', 'sourceArchiveSHA256',
          'sourceProvenanceSHA256', 'preparedInputsDirectory', 'preparedInputsReceiptSHA256',
          'executionBoundaryBaseline', 'executionBoundaryBaselineSHA256',
          'independentGuestVerification', 'independentGuestVerificationSHA256',
          'networkBaselineSHA256', 'preparationAuthorizationSHA256', 'authorizationSHA256'}


def canonical(value):
    p.require(isinstance(value, str) and value, 'missing absolute path')
    path = Path(value)
    p.require(path.is_absolute() and path.resolve() == path, 'noncanonical qualification path')
    return path


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def pinned_private(path, sha, maximum=8*1024**2):
    raw = private_bytes(path, maximum)
    p.require(hashlib.sha256(raw).hexdigest() == sha, 'qualification input digest changed: '+path.name)
    return raw


def read_object(raw):
    def unique(pairs):
        value = {}
        for key, item in pairs:
            p.require(key not in value, 'duplicate qualification JSON key: '+key)
            value[key] = item
        return value
    value = json.loads(raw, object_pairs_hook=unique)
    p.require(isinstance(value, dict), 'qualification input must be an object')
    return value


def peerpidfd_check():
    """Actually acquire a peer pidfd; a version check alone is not D31."""
    with _peer_sockets() as pair:
        fd = -1
        try:
            fd = struct.unpack('i', pair[0].getsockopt(socket.SOL_SOCKET, getattr(socket, 'SO_PEERPIDFD', 77), 4))[0]
            p.require(fd >= 0 and os.readlink('/proc/self/fd/'+str(fd)) == 'anon_inode:[pidfd]', 'D31 SO_PEERPIDFD failed')
            os.fstat(fd)
        finally:
            if fd >= 0:
                os.close(fd)


@contextmanager
def _peer_sockets():
    a, b = socket.socketpair()
    try:
        yield a, b
    finally:
        a.close(); b.close()


@dataclass(frozen=True)
class Plan:
    path: Path
    sha256: str
    doc: dict

    @property
    def work(self):
        return self.path.parent

    @property
    def source(self):
        return self.work / 'source'

    @property
    def prep(self):
        return self.work / 'artifact-preparation-boundary.json'

    @property
    def auth(self):
        return self.work / 'authorization.json'

    @property
    def baseline(self):
        return canonical(self.doc['executionBoundaryBaseline'])

    @property
    def verification(self):
        return canonical(self.doc['independentGuestVerification'])

    @property
    def input_dir(self):
        return canonical(self.doc['preparedInputsDirectory'])

    @property
    def runid(self):
        return self.doc['runIdentity']

    @classmethod
    def load(cls, path, sha, source_root):
        value = cls._read(path, sha)
        p.require(value.source == source_root and value.source.resolve() == value.source and value.source.is_dir() and
                  not os.path.lexists(value.source/'.git'), 'run only from the prepared source archive')
        return value

    @classmethod
    def for_preparation(cls, path, sha):
        value = cls._read(path, sha)
        p.require(not os.path.lexists(value.source), 'source destination already exists')
        return value

    @classmethod
    def for_transfer(cls, path, sha):
        value = cls._read(path, sha, archive_required=False)
        p.require(not any(os.path.lexists(x) for x in (value.source,value.work/'source.tar',
                                                      value.work/'.source.tar.partial')),
                  'source transfer destination already exists')
        return value

    @classmethod
    def _read(cls, path, sha, *, archive_required=True):
        path = canonical(str(path))
        p.token(sha, r'[0-9a-f]{64}', 'qualification plan SHA256')
        doc = read_object(pinned_private(path, sha, 65536))
        p.require(path.name == 'qualification-plan.json' and set(doc) == FIELDS and doc['schema'] == SCHEMA,
                  'unexpected qualification plan fields or filename')
        p.token(doc['sourceCommit'], r'[0-9a-f]{40}', 'source commit')
        p.token(doc['runIdentity'], r'[A-Za-z0-9][A-Za-z0-9._-]{2,63}', 'run identity')
        for name in FIELDS:
            if name.endswith('SHA256'):
                p.token(doc[name], r'[0-9a-f]{64}', name)
        value = cls(path, sha, doc)
        info = value.work.lstat()
        p.require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o700,
                  'qualification workspace must be private')
        for name in ('authorization.json.consumed', 'v2-live-result.json', 'ovn-build-receipt.json',
                     'inventory-before.json', 'k8s-finalization-anchor.json', 'k8s-finalization-cleanup-seal.json'):
            p.require(not os.path.lexists(value.work/name), 'qualification workspace already used: '+name)
        # Validate all owner-supplied file pins before external runtime commands.
        value.verify_static(archive_required=archive_required)
        return value

    def verify_static(self, *, archive_required=True):
        p.require(read_object(pinned_private(self.path, self.sha256, 65536)) == self.doc, 'qualification plan changed')
        for path, key in ((self.baseline,'executionBoundaryBaselineSHA256'),
                          (self.verification,'independentGuestVerificationSHA256')):
            boundary._verify_owner_trust_file(path)
            p.require(path.lstat().st_nlink == 1, 'trusted file must have one link')
            pinned_private(path, self.doc[key], 65536)
        for path, key in ((self.prep,'preparationAuthorizationSHA256'), (self.auth,'authorizationSHA256'),
                          (self.work/'source-provenance.json','sourceProvenanceSHA256'),
                          (self.work/'network-baseline.json','networkBaselineSHA256'),
                          (self.input_dir/'pinned-inputs.json','preparedInputsReceiptSHA256')):
            pinned_private(path, self.doc[key], 1024**2)
        if archive_required:
            archive = self.work/'source.tar'
            info = archive.lstat()
            p.require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid() and not info.st_mode & 0o022 and
                      digest(archive) == self.doc['sourceArchiveSHA256'], 'source archive identity changed')

    def check_boundary(self, auth):
        # The owner pins are checked again before every preparation operation.
        p.require(auth in (self.prep, self.auth), 'unrecognized qualification authorization')
        pinned_private(auth, self.doc['preparationAuthorizationSHA256' if auth == self.prep else 'authorizationSHA256'], 65536)
        for path, key in ((self.baseline,'executionBoundaryBaselineSHA256'),
                          (self.verification,'independentGuestVerificationSHA256')):
            boundary._verify_owner_trust_file(path)
            pinned_private(path,self.doc[key],65536)
        checked = boundary.verify_execution_boundary(authorization_path=auth, baseline_path=self.baseline,
                    verification_path=self.verification, expected_scope=p.PROFILE_ID)
        p.require(self.work.parent == Path(checked['authorizationRoot']), 'workspace outside owner D40 root')
        p.require(Path('/sys/class/dmi/id/product_uuid').read_text().strip().lower() == checked['domain']['uuid'],
                  'guest DMI UUID differs from independently attested VM')
        return checked

    def check_available(self):
        checked = self.check_boundary(self.auth)
        doc = context.load_authorization(self.auth, expected_scope=p.PROFILE_ID)
        prep_doc = read_object(pinned_private(self.prep, self.doc['preparationAuthorizationSHA256'],65536))
        p.require(doc['oneUseIdentity'] != prep_doc.get('oneUseIdentity'), 'preparation and live authorization must be distinct')
        policy = attempt_budget._policy(doc, p.PROFILE_ID)
        p.require(doc['runID'] == self.runid and doc['lease'] == str(self.work/(self.runid+'.lease')) and
                  policy['ledgerPath'] == str(self.work/'attempt-ledger.json') and policy['maxAttempts'] == 1 and
                  policy['authorizedProfiles'] == policy['permittedScopes'] == [p.PROFILE_ID] and
                  policy['minFreeBytes'] >= START_MIN and 'engineeringWindowEndsAt' in policy,
                  'qualification authorization does not bind this one-attempt workspace')
        available = attempt_budget.verify_available_attempt(authorization_path=self.auth, run_id=self.runid,
                        profile=p.PROFILE_ID, workspace_path=self.work)
        p.require(available['maxAttempts'] == available['remainingAttempts'] == 1 and available['consumedAttempts'] == 0,
                  'one unused owner attempt required')
        return checked, doc, policy

    def check_prep(self):
        checked = self.check_boundary(self.prep)
        doc = context.load_authorization(self.prep, expected_scope=p.PROFILE_ID)
        p.require(doc['runID'] == self.runid+'-prep' and doc['lease'] == str(self.work/(self.runid+'-prep.lease')),
                  'preparation authorization does not bind this workspace')
        boundary.ensure_guest_free_space(path=self.work, minimum_bytes=FLOOR)
        return checked

    def read_inputs(self, observed):
        recorded = read_object(pinned_private(self.input_dir/'pinned-inputs.json', self.doc['preparedInputsReceiptSHA256']))
        p.require(set(recorded) == set(observed) and all(recorded[k] == observed[k] for k in recorded if k != 'freeBytes'),
                  'pinned prepared input observations changed')
        return observed


def alarm_budget(policy, doc, now=None):
    """Keep the bounded Kubernetes Multi-VTEP qualification lifetime and reserve at least a 15-minute cleanup tail."""
    now = now or datetime.now(timezone.utc)
    end = attempt_budget._parse_utc(policy['engineeringWindowEndsAt'], 'engineering window')
    expires = min(attempt_budget._parse_utc(policy['expiresAt'], 'campaign expiry'),
                  attempt_budget._parse_utc(doc['expiresAt'], 'authorization expiry'))
    seconds = min(104*60, int((end-now).total_seconds())-10, int((expires-now).total_seconds())-15*60)
    p.require(seconds >= 1, 'insufficient authorization time for execution and cleanup')
    return seconds
