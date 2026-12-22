#!/usr/bin/env python3
"""Fail-closed standalone execution-boundary and pre-reservation validation."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import stat
import subprocess
from typing import Dict, Iterable

if __package__ in (None, ""):
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from infrastructure import context


_UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\Z")
_MACHINE_ID_RE = re.compile(r"[0-9a-f]{32}\Z")
_HOST_HASH_RE = re.compile(r"[0-9a-f]{64}\Z")
_DAEMON_ID_RE = re.compile(r"[A-Za-z0-9_-]{8,128}\Z")
_MIN_GUEST_FREE_BYTES = 85899345920


class ExecutionBoundaryError(RuntimeError):
    pass


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ExecutionBoundaryError(message)


def _verify_owner_trust_file(path: Path) -> None:
    # Owner installs these files separately from agent-created campaign inputs.
    # This is a cooperative boundary, not protection against unrestricted root.
    _require(path.is_absolute(), "trusted identity path must be absolute")
    for item in (path, *path.parents):
        info = item.lstat()
        _require(not stat.S_ISLNK(info.st_mode), "trusted identity path contains a symlink")
        _require(info.st_uid == 0, "trusted identity path must be root-owned")
        _require(not (info.st_mode & 0o022), "trusted identity path must not be group/world writable")


def _read_private_json(path: Path, label: str) -> Dict[str, object]:
    _require(path.is_file() and not path.is_symlink(), f"{label} must be a regular file")
    _require((path.stat().st_mode & 0o777) == 0o600, f"{label} must be mode 0600")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ExecutionBoundaryError(f"{label} is invalid JSON: {error}") from error
    _require(isinstance(payload, dict), f"{label} root must be a JSON object")
    return payload


def _required_string(payload: Dict[str, object], key: str, label: str) -> str:
    value = payload.get(key)
    _require(isinstance(value, str) and value.strip(), f"{label}.{key} must be a non-empty string")
    return value


def _normalize_socket(value: str) -> str:
    text = value.strip()
    if text == "unix:///var/run/docker.sock":
        return "unix:///var/run/docker.sock"
    if text == "unix:///run/docker.sock":
        return "unix:///run/docker.sock"
    return text


def _load_boundary_baseline(path: Path) -> Dict[str, str | list[str]]:
    payload = _read_private_json(path, "execution boundary baseline")
    schema = _required_string(payload, "schema", "execution boundary baseline")
    _require(schema == "standalone-execution-boundary-baseline-v1", "execution boundary baseline schema mismatch")
    domain = _required_string(payload, "domain", "execution boundary baseline")
    domain_uuid = _required_string(payload, "domainUUID", "execution boundary baseline")
    machine_id = _required_string(payload, "machineID", "execution boundary baseline")
    host_identity = _required_string(payload, "hostIdentity", "execution boundary baseline")
    boot_identity = _required_string(payload, "bootIdentity", "execution boundary baseline")
    docker_daemon_identity = _required_string(payload, "dockerDaemonIdentity", "execution boundary baseline")
    hostname = _required_string(payload, "hostname", "execution boundary baseline")
    virtualization = _required_string(payload, "virtualization", "execution boundary baseline")
    authorization_root = _required_string(payload, "authorizationRoot", "execution boundary baseline")
    docker_context = _required_string(payload, "dockerContext", "execution boundary baseline")
    docker_host = _required_string(payload, "dockerHost", "execution boundary baseline")
    forbidden = payload.get("forbiddenDockerDaemonIdentities", [])
    _require(isinstance(forbidden, list), "execution boundary baseline.forbiddenDockerDaemonIdentities must be a list")
    forbidden_list = []
    for item in forbidden:
        _require(isinstance(item, str) and item.strip(), "execution boundary baseline forbidden daemon identity is invalid")
        forbidden_list.append(item.strip())

    _require(_UUID_RE.fullmatch(domain_uuid) is not None, "execution boundary baseline.domainUUID is invalid")
    _require(_MACHINE_ID_RE.fullmatch(machine_id) is not None, "execution boundary baseline.machineID is invalid")
    _require(_HOST_HASH_RE.fullmatch(host_identity) is not None, "execution boundary baseline.hostIdentity is invalid")
    _require(_DAEMON_ID_RE.fullmatch(docker_daemon_identity) is not None, "execution boundary baseline.dockerDaemonIdentity is invalid")
    _require(_UUID_RE.fullmatch(boot_identity) is not None, "execution boundary baseline.bootIdentity is invalid")
    _require(Path(authorization_root).is_absolute(), "execution boundary baseline.authorizationRoot must be absolute")
    return {
        "domain": domain,
        "domainUUID": domain_uuid,
        "machineID": machine_id,
        "hostIdentity": host_identity,
        "bootIdentity": boot_identity,
        "dockerDaemonIdentity": docker_daemon_identity,
        "hostname": hostname,
        "virtualization": virtualization,
        "authorizationRoot": authorization_root,
        "dockerContext": docker_context,
        "dockerHost": _normalize_socket(docker_host),
        "forbiddenDockerDaemonIdentities": forbidden_list,
    }


def _load_independent_verification(path: Path) -> Dict[str, str]:
    payload = _read_private_json(path, "independent domain-to-guest verification")
    schema = _required_string(payload, "schema", "independent domain-to-guest verification")
    _require(
        schema == "standalone-domain-guest-verification-v1",
        "independent domain-to-guest verification schema mismatch",
    )
    method = _required_string(payload, "verificationMethod", "independent domain-to-guest verification")
    _require(
        method == "libvirt-ssh-independent-v1",
        "independent verification method mismatch (expected libvirt-ssh-independent-v1)",
    )
    required_keys = (
        "domain",
        "domainUUID",
        "machineID",
        "hostIdentity",
        "bootIdentity",
        "dockerDaemonIdentity",
        "hostname",
        "virtualization",
        "authorizationRoot",
        "dockerContext",
        "dockerHost",
    )
    result: Dict[str, str] = {"schema": schema, "verificationMethod": method}
    for key in required_keys:
        result[key] = _required_string(payload, key, "independent domain-to-guest verification")
    _require(_UUID_RE.fullmatch(result["domainUUID"]) is not None, "independent verification domainUUID is invalid")
    _require(_MACHINE_ID_RE.fullmatch(result["machineID"]) is not None, "independent verification machineID is invalid")
    _require(_HOST_HASH_RE.fullmatch(result["hostIdentity"]) is not None, "independent verification hostIdentity is invalid")
    _require(_DAEMON_ID_RE.fullmatch(result["dockerDaemonIdentity"]) is not None, "independent verification dockerDaemonIdentity is invalid")
    _require(_UUID_RE.fullmatch(result["bootIdentity"]) is not None, "independent verification bootIdentity is invalid")
    return result


def _machine_id_raw() -> str:
    path = Path("/etc/machine-id")
    _require(path.is_file() and not path.is_symlink(), "guest machine-id file is unavailable")
    value = path.read_text(encoding="utf-8").strip().lower()
    _require(_MACHINE_ID_RE.fullmatch(value) is not None, "guest machine-id value is invalid")
    return value


def _hostname() -> str:
    value = socket.gethostname().strip()
    _require(bool(value), "guest hostname is unavailable")
    return value


def _virtualization() -> str:
    result = subprocess.run(
        ["systemd-detect-virt"],
        text=True,
        capture_output=True,
        timeout=30,
        check=False,
    )
    value = result.stdout.strip()
    if result.returncode not in (0, 1):
        raise ExecutionBoundaryError("guest virtualization cannot be inspected")
    if result.returncode == 1 and value != "none":
        raise ExecutionBoundaryError("guest virtualization probe returned an unexpected result")
    _require(bool(value), "guest virtualization is unavailable")
    return value


def _docker_target() -> Dict[str, str]:
    _require(not os.environ.get("DOCKER_HOST"), "DOCKER_HOST override is not authorized")
    _require(not os.environ.get("DOCKER_CONTEXT"), "DOCKER_CONTEXT override is not authorized")
    _require(not os.environ.get("DOCKER_CONFIG"), "DOCKER_CONFIG override is not authorized")
    show = subprocess.run(
        ["docker", "context", "show"],
        text=True,
        capture_output=True,
        timeout=30,
        check=False,
    )
    _require(show.returncode == 0, "docker context cannot be inspected")
    context_name = show.stdout.strip()
    _require(bool(context_name), "docker context is empty")
    inspect = subprocess.run(
        ["docker", "context", "inspect", context_name],
        text=True,
        capture_output=True,
        timeout=30,
        check=False,
    )
    _require(inspect.returncode == 0, "docker context endpoint cannot be inspected")
    try:
        payload = json.loads(inspect.stdout)
    except json.JSONDecodeError as error:
        raise ExecutionBoundaryError(f"docker context inspection is malformed: {error}") from error
    _require(isinstance(payload, list) and len(payload) == 1 and isinstance(payload[0], dict), "docker context inspection is ambiguous")
    endpoint = payload[0].get("Endpoints", {}).get("docker", {}).get("Host")
    _require(isinstance(endpoint, str) and endpoint.strip(), "docker context endpoint host is missing")
    return {
        "context": context_name,
        "host": _normalize_socket(endpoint),
    }


def _runtime_identity() -> Dict[str, str]:
    machine_id = _machine_id_raw()
    return {
        "machineID": machine_id,
        "hostIdentity": context.host_id(),
        "bootIdentity": context.boot_id(),
        "dockerDaemonIdentity": context.docker_daemon_id(),
        "hostname": _hostname(),
        "virtualization": _virtualization(),
    }


def verify_execution_boundary(
    *,
    authorization_path: Path,
    baseline_path: Path,
    verification_path: Path,
    expected_scope: str,
    runtime_identity: Dict[str, str] | None = None,
    docker_target: Dict[str, str] | None = None,
    authorization_doc: Dict[str, object] | None = None,
) -> Dict[str, object]:
    baseline = _load_boundary_baseline(baseline_path)
    verification = _load_independent_verification(verification_path)
    if authorization_doc is None:
        authorization_doc = context.load_authorization(
            authorization_path,
            expected_scope=expected_scope,
        )
    runtime = _runtime_identity() if runtime_identity is None else dict(runtime_identity)
    docker = _docker_target() if docker_target is None else dict(docker_target)

    baseline_pairs = (
        "domain",
        "domainUUID",
        "machineID",
        "hostIdentity",
        "bootIdentity",
        "dockerDaemonIdentity",
        "hostname",
        "virtualization",
        "authorizationRoot",
        "dockerContext",
        "dockerHost",
    )
    for key in baseline_pairs:
        _require(
            verification[key] == baseline[key],
            f"independent verification mismatch for {key}",
        )

    authorization_root = Path(str(baseline["authorizationRoot"])).resolve()
    _require(authorization_root.is_dir() and not authorization_root.is_symlink(), "authorization root is missing or unsafe")
    auth_path = authorization_path.resolve()
    _require(str(auth_path).startswith(str(authorization_root) + os.sep), "authorization path is outside approved authorization root")

    expected_host_identity = hashlib.sha256(runtime["machineID"].encode("utf-8")).hexdigest()
    _require(runtime["hostIdentity"] == expected_host_identity, "runtime host identity does not match /etc/machine-id")
    _require(runtime["hostIdentity"] == str(baseline["hostIdentity"]), "runtime host identity differs from approved baseline")
    _require(runtime["bootIdentity"] == str(baseline["bootIdentity"]), "runtime boot identity differs from approved baseline")
    _require(runtime["dockerDaemonIdentity"] == str(baseline["dockerDaemonIdentity"]), "runtime Docker daemon identity differs from approved baseline")
    _require(runtime["hostname"] == str(baseline["hostname"]), "runtime hostname differs from approved baseline")
    _require(runtime["virtualization"] == str(baseline["virtualization"]), "runtime virtualization differs from approved baseline")
    _require(runtime["machineID"] == str(baseline["machineID"]), "runtime machine-id differs from approved baseline")
    _require(runtime["dockerDaemonIdentity"] not in baseline["forbiddenDockerDaemonIdentities"], "runtime Docker daemon identity is explicitly forbidden")

    _require(runtime["virtualization"] in ("qemu", "kvm"), "runtime is not an approved VM type")
    _require(docker["context"] == "default" and docker["host"] in ("unix:///var/run/docker.sock", "unix:///run/docker.sock"), "Docker target must be the local default Unix socket")
    _require(docker["context"] == str(baseline["dockerContext"]), "runtime Docker context differs from approved baseline")
    _require(docker["host"] == str(baseline["dockerHost"]), "runtime Docker host endpoint differs from approved baseline")

    _require(authorization_doc.get("scope") == expected_scope, "authorization scope does not match expected profile scope")
    _require(
        authorization_doc.get("hostIdentity") == baseline["hostIdentity"],
        "authorization host identity differs from approved baseline",
    )
    _require(
        authorization_doc.get("bootIdentity") == baseline["bootIdentity"],
        "authorization boot identity differs from approved baseline",
    )
    _require(
        authorization_doc.get("dockerDaemonIdentity") == baseline["dockerDaemonIdentity"],
        "authorization Docker daemon identity differs from approved baseline",
    )

    return {
        "schema": "standalone-execution-boundary-check-v1",
        "authorizationPath": str(auth_path),
        "approvedBaselinePath": str(baseline_path.resolve()),
        "independentVerificationPath": str(verification_path.resolve()),
        "scope": expected_scope,
        "runtimeIdentity": runtime,
        "dockerTarget": docker,
        "domain": {
            "name": baseline["domain"],
            "uuid": baseline["domainUUID"],
        },
        "authorizationRoot": str(authorization_root),
        "verified": True,
    }


def ensure_guest_free_space(
    *,
    path: Path,
    minimum_bytes: int = _MIN_GUEST_FREE_BYTES,
) -> Dict[str, object]:
    _require(minimum_bytes >= 0, "minimum free bytes must be non-negative")
    _require(path.exists() and not path.is_symlink(), "guest free-space probe path is missing or unsafe")
    minimum_bytes = max(minimum_bytes, _MIN_GUEST_FREE_BYTES)
    stats = os.statvfs(path)
    free_bytes = stats.f_bavail * stats.f_frsize
    _require(
        free_bytes >= minimum_bytes,
        f"insufficient guest free disk space: {free_bytes} < {minimum_bytes}",
    )
    return {
        "schema": "standalone-guest-free-space-check-v1",
        "path": str(path.resolve()),
        "freeBytes": free_bytes,
        "requiredBytes": minimum_bytes,
        "verified": True,
    }


def _write_receipt(path: Path | None, payload: Dict[str, object]) -> None:
    if path is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.chmod(path, 0o600)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    verify = subparsers.add_parser("verify")
    verify.add_argument("--authorization", required=True, type=Path)
    verify.add_argument("--execution-boundary-baseline", required=True, type=Path)
    verify.add_argument("--independent-guest-verification", required=True, type=Path)
    verify.add_argument("--scope", required=True)
    verify.add_argument("--receipt", type=Path)

    disk = subparsers.add_parser("disk")
    disk.add_argument("--path", required=True, type=Path)
    disk.add_argument("--min-bytes", type=int, default=_MIN_GUEST_FREE_BYTES)
    disk.add_argument("--receipt", type=Path)
    return parser


def main(argv: Iterable[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "verify":
            _verify_owner_trust_file(args.execution_boundary_baseline)
            _verify_owner_trust_file(args.independent_guest_verification)
            payload = verify_execution_boundary(
                authorization_path=args.authorization,
                baseline_path=args.execution_boundary_baseline,
                verification_path=args.independent_guest_verification,
                expected_scope=args.scope,
            )
            _write_receipt(args.receipt, payload)
            print(json.dumps(payload, indent=2, sort_keys=True))
            return 0
        if args.command == "disk":
            payload = ensure_guest_free_space(path=args.path, minimum_bytes=args.min_bytes)
            _write_receipt(args.receipt, payload)
            print(json.dumps(payload, indent=2, sort_keys=True))
            return 0
    except (ExecutionBoundaryError, context.ContextError, OSError, subprocess.SubprocessError) as error:
        print(f"execution boundary error: {error}")
        return 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
