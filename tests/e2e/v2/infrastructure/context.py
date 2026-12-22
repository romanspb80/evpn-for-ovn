#!/usr/bin/env python3
"""Small shared execution-context validation for Standalone Single-VTEP mutations."""

import datetime
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess


class ContextError(RuntimeError):
    pass


def require(condition, message):
    if not condition:
        raise ContextError(message)


def host_id():
    value = Path("/etc/machine-id")
    require(value.is_file() and not value.is_symlink(), "host machine identity is unavailable")
    import hashlib
    return hashlib.sha256(value.read_bytes().strip()).hexdigest()


def boot_id():
    value = Path("/proc/sys/kernel/random/boot_id")
    require(value.is_file(), "boot identity is unavailable")
    return value.read_text().strip()


def docker_daemon_id():
    result = subprocess.run(["docker", "info", "--format", "{{.ID}}"],
                            text=True, capture_output=True, timeout=30)
    require(result.returncode == 0, "Docker daemon identity cannot be inspected")
    require(re.fullmatch(r"[a-zA-Z0-9_-]{8,128}", result.stdout.strip()),
            "Docker daemon identity is ambiguous")
    return result.stdout.strip()


def load_authorization(path, consumed=False, expected_scope="standalone-type2"):
    path = Path(path)
    require(path.is_file() and not path.is_symlink(),
            "authorization must be a private regular file")
    require(path.stat().st_mode & 0o777 == (0o600 if not consumed else 0o600),
            "authorization must be mode 0600")
    require(path.stat().st_uid == os.getuid(),
            "authorization owner is invalid")
    try:
        doc = json.loads(path.read_text())
    except json.JSONDecodeError as error:
        raise ContextError(f"authorization is invalid JSON: {error}") from error
    required = {"runID", "hostIdentity", "bootIdentity", "dockerDaemonIdentity",
                "scope", "expiresAt", "oneUseIdentity", "lease"}
    missing = sorted(required - set(doc))
    require(not missing, "missing authorization fields: " + ",".join(missing))
    require(doc["scope"] == expected_scope, "wrong authorization scope")
    require(isinstance(doc["lease"], str) and doc["lease"],
            "authorization lease is missing")
    require(isinstance(doc["oneUseIdentity"], str) and
            len(doc["oneUseIdentity"]) >= 32,
            "authorization nonce is too short")
    require(doc["hostIdentity"] == host_id(), "host identity mismatch")
    require(doc["bootIdentity"] == boot_id(), "boot identity mismatch")
    require(doc["dockerDaemonIdentity"] == docker_daemon_id(),
            "Docker daemon identity mismatch")
    try:
        expires = datetime.datetime.fromisoformat(doc["expiresAt"].replace("Z", "+00:00"))
    except ValueError as error:
        raise ContextError("authorization expiration is invalid") from error
    require(expires > datetime.datetime.now(datetime.timezone.utc),
            "authorization expired")
    return doc


class ExclusiveLease:
    def __init__(self, evidence, run_id):
        require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{2,63}", run_id),
                "invalid run identity")
        evidence = Path(evidence)
        require(evidence.is_dir() and not evidence.is_symlink(),
                "evidence directory must be private")
        require(evidence.stat().st_mode & 0o777 == 0o700,
                "evidence directory must be mode 0700")
        self.path = evidence / f"{run_id}.lease"
        self.file = self.path.open("a+")
        os.chmod(self.path, 0o600)
        require(os.fstat(self.file.fileno()).st_uid == os.getuid(),
                "lease owner is invalid")
        try:
            fcntl.flock(self.file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise ContextError("exclusive run lease is already held") from error
        self.file.seek(0)
        existing = self.file.read().strip()
        require(not existing or existing == run_id,
                "lease identity differs from active run")
        self.file.seek(0)
        self.file.truncate()
        self.file.write(run_id)
        self.file.flush()

    def close(self):
        fcntl.flock(self.file.fileno(), fcntl.LOCK_UN)
        self.file.close()
