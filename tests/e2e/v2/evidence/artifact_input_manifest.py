#!/usr/bin/env python3
"""Canonical Standalone Single-VTEP artifact input manifest contract."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Dict, Iterable, List

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "tools" / "e2e"))
import ovn_image


_HEX40_RE = re.compile(r"[0-9a-f]{40}")
_HEX64_RE = re.compile(r"[0-9a-f]{64}")
_SNAPSHOT_ID_RE = re.compile(r"[0-9a-f]{12,64}")
_REFERENCE_RE = re.compile(r"[^:@]+(?:/[^:@]+)*(?::[^@]+)?(?:@sha256:[0-9a-f]{64})?")
_FRR_REFERENCE_RE = re.compile(
    r"quay\.io/frrouting/frr:[A-Za-z0-9_.-]+@sha256:[0-9a-f]{64}\Z"
)


class ManifestError(ValueError):
    """Raised when an artifact input manifest violates the canonical contract."""


def _validate_required_keys(doc: dict, required: Iterable[str], context: str) -> None:
    missing = [key for key in required if key not in doc]
    if missing:
        raise ManifestError(f"{context} is missing required field(s): {', '.join(missing)}")


def _load_json(path: Path) -> dict:
    if not path.is_file() or path.is_symlink():
        raise ManifestError(f"manifest must be a regular non-symlink file: {path}")
    try:
        raw = path.read_text()
    except OSError as error:
        raise ManifestError(f"failed to read manifest {path}: {error}") from error
    try:
        doc = json.loads(raw)
    except json.JSONDecodeError as error:
        raise ManifestError(f"manifest is not valid JSON: {error}") from error
    if not isinstance(doc, dict):
        raise ManifestError("manifest root must be a JSON object")
    return doc


def _require_string(value, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ManifestError(f"{field} must be a non-empty string")
    return value


def _require_hex(value: str, pattern: re.Pattern[str], field: str) -> str:
    text = _require_string(value, field)
    if not pattern.fullmatch(text):
        raise ManifestError(f"{field} must match {pattern.pattern}")
    return text


def _require_reference(value: str, field: str) -> str:
    text = _require_string(value, field)
    if not _REFERENCE_RE.fullmatch(text):
        raise ManifestError(f"{field} is not a valid image reference")
    return text


def _require_frr_reference(value: str, field: str) -> str:
    text = _require_string(value, field)
    if not _FRR_REFERENCE_RE.fullmatch(text):
        raise ManifestError(
            f"{field} must be a digest-pinned FRR reference "
            "(quay.io/frrouting/frr:<tag>@sha256:<64-hex>)"
        )
    return text


def _require_absolute_path(value: str, field: str, *, must_exist: bool) -> str:
    text = _require_string(value, field)
    path = Path(text)
    if not path.is_absolute():
        raise ManifestError(f"{field} must be an absolute path")
    if must_exist and not path.exists():
        raise ManifestError(f"{field} does not exist: {path}")
    return str(path)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(131072), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _validate_sha256_path(path_text: str, sha_text: str, path_field: str, sha_field: str) -> tuple[str, str]:
    path = Path(_require_absolute_path(path_text, path_field, must_exist=True))
    if not path.is_file() or path.is_symlink():
        raise ManifestError(f"{path_field} must be a regular non-symlink file: {path}")
    declared = _require_hex(sha_text, _HEX64_RE, sha_field)
    actual = _sha256_file(path)
    if actual != declared:
        raise ManifestError(f"{sha_field} mismatch for {path_field}: declared={declared} actual={actual}")
    return str(path), declared


def _canonicalize(doc: dict, *, require_paths_exist: bool) -> Dict[str, dict]:
    if doc.get("kind") == "local-input-check-not-runtime-identity":
        raise ManifestError("verification records are not valid artifact input manifests")
    _validate_required_keys(doc, ("source", "ovn", "frr", "nodeAgent", "gobgpd", "gobgp"), "manifest")

    source = doc.get("source")
    ovn = doc.get("ovn")
    frr = doc.get("frr")
    node_agent = doc.get("nodeAgent")
    gobgpd = doc.get("gobgpd")
    gobgp = doc.get("gobgp")
    for key, section in (("source", source), ("ovn", ovn), ("frr", frr),
                         ("nodeAgent", node_agent), ("gobgpd", gobgpd), ("gobgp", gobgp)):
        if not isinstance(section, dict):
            raise ManifestError(f"{key} must be a JSON object")

    _validate_required_keys(source, ("root", "commit", "archiveSHA256"), "source")
    _validate_required_keys(ovn, ("receipt", "receiptSHA256", "reference", "id"), "ovn")
    _validate_required_keys(frr, ("reference",), "frr")
    _validate_required_keys(node_agent, ("path", "sha256"), "nodeAgent")
    _validate_required_keys(gobgpd, ("path", "sha256"), "gobgpd")
    _validate_required_keys(gobgp, ("path", "sha256"), "gobgp")

    if "imageID" in ovn and "id" not in ovn:
        raise ManifestError("ovn.id is required; ovn.imageID is verifier output and is not accepted as input")

    source_root = _require_absolute_path(source["root"], "source.root", must_exist=require_paths_exist)
    source_root_path = Path(source_root)
    if require_paths_exist and not source_root_path.is_dir():
        raise ManifestError(f"source.root must be an existing directory: {source_root}")
    source_commit = _require_hex(source["commit"], _HEX40_RE, "source.commit")
    source_archive = _require_hex(source["archiveSHA256"], _HEX64_RE, "source.archiveSHA256")
    source_kind = source.get("kind")
    source_entry: Dict[str, str] = {
        "root": source_root,
        "commit": source_commit,
        "archiveSHA256": source_archive,
    }
    if source_kind is None:
        if source_commit == source_archive[:40]:
            raise ManifestError(
                "source.commit cannot be an archive SHA-256 prefix; "
                "use source.kind=engineering-source-snapshot-v1 with explicit baseCommit/snapshotIdentity"
            )
    elif source_kind == "committed-source-archive-v1":
        if source_commit == source_archive[:40]:
            raise ManifestError(
                "committed source provenance cannot reuse an archive SHA-256 prefix as commit"
            )
        source_entry["kind"] = source_kind
    elif source_kind == "engineering-source-snapshot-v1":
        base_commit = _require_hex(source.get("baseCommit"), _HEX40_RE, "source.baseCommit")
        snapshot_identity = _require_hex(
            source.get("snapshotIdentity"),
            _SNAPSHOT_ID_RE,
            "source.snapshotIdentity",
        )
        if base_commit != source_commit:
            raise ManifestError("source.baseCommit must equal source.commit for engineering snapshots")
        if snapshot_identity == base_commit:
            raise ManifestError("source.snapshotIdentity must differ from source.baseCommit")
        source_entry["kind"] = source_kind
        source_entry["baseCommit"] = base_commit
        source_entry["snapshotIdentity"] = snapshot_identity
    else:
        raise ManifestError(
            "source.kind must be committed-source-archive-v1 or engineering-source-snapshot-v1"
        )

    ovn_receipt = _require_absolute_path(ovn["receipt"], "ovn.receipt", must_exist=require_paths_exist)
    ovn_receipt_sha = _require_hex(ovn["receiptSHA256"], _HEX64_RE, "ovn.receiptSHA256")
    ovn_reference = _require_reference(ovn["reference"], "ovn.reference")
    ovn_id = _require_string(ovn["id"], "ovn.id")
    try:
        ovn_reference, ovn_id = ovn_image.selection(
            {"EVPN_OVN_IMAGE": ovn_reference, "EVPN_OVN_IMAGE_ID": ovn_id}
        )
    except ValueError as error:
        raise ManifestError(f"ovn identity is invalid: {error}") from error

    if require_paths_exist:
        receipt_path = Path(ovn_receipt)
        if not receipt_path.is_file() or receipt_path.is_symlink():
            raise ManifestError(f"ovn.receipt must be a regular non-symlink file: {ovn_receipt}")
        actual_receipt_sha = _sha256_file(receipt_path)
        if actual_receipt_sha != ovn_receipt_sha:
            raise ManifestError(
                f"ovn.receiptSHA256 mismatch: declared={ovn_receipt_sha} actual={actual_receipt_sha}"
            )

    frr_reference = _require_frr_reference(frr["reference"], "frr.reference")
    node_path, node_sha = _validate_sha256_path(
        node_agent["path"],
        node_agent["sha256"],
        "nodeAgent.path",
        "nodeAgent.sha256",
    ) if require_paths_exist else (
        _require_absolute_path(node_agent["path"], "nodeAgent.path", must_exist=False),
        _require_hex(node_agent["sha256"], _HEX64_RE, "nodeAgent.sha256"),
    )
    gobgpd_path, gobgpd_sha = _validate_sha256_path(
        gobgpd["path"],
        gobgpd["sha256"],
        "gobgpd.path",
        "gobgpd.sha256",
    ) if require_paths_exist else (
        _require_absolute_path(gobgpd["path"], "gobgpd.path", must_exist=False),
        _require_hex(gobgpd["sha256"], _HEX64_RE, "gobgpd.sha256"),
    )
    gobgp_path, gobgp_sha = _validate_sha256_path(
        gobgp["path"],
        gobgp["sha256"],
        "gobgp.path",
        "gobgp.sha256",
    ) if require_paths_exist else (
        _require_absolute_path(gobgp["path"], "gobgp.path", must_exist=False),
        _require_hex(gobgp["sha256"], _HEX64_RE, "gobgp.sha256"),
    )

    return {
        "source": source_entry,
        "ovn": {
            "receipt": ovn_receipt,
            "receiptSHA256": ovn_receipt_sha,
            "reference": ovn_reference,
            "id": ovn_id,
        },
        "frr": {"reference": frr_reference},
        "nodeAgent": {"path": node_path, "sha256": node_sha},
        "gobgpd": {"path": gobgpd_path, "sha256": gobgpd_sha},
        "gobgp": {"path": gobgp_path, "sha256": gobgp_sha},
    }


def load_manifest(path: str | os.PathLike[str], *, require_paths_exist: bool = True) -> Dict[str, dict]:
    return _canonicalize(_load_json(Path(path)), require_paths_exist=require_paths_exist)


def create_manifest_document(**kwargs: str) -> Dict[str, dict]:
    source: Dict[str, str] = {
        "root": kwargs["source_root"],
        "commit": kwargs["source_commit"],
        "archiveSHA256": kwargs["source_archive_sha256"],
    }
    source_kind = kwargs.get("source_kind")
    if source_kind is not None:
        source["kind"] = source_kind
    if source_kind == "engineering-source-snapshot-v1":
        source["baseCommit"] = kwargs["source_base_commit"]
        source["snapshotIdentity"] = kwargs["source_snapshot_identity"]
    doc = {
        "source": source,
        "ovn": {
            "receipt": kwargs["ovn_receipt"],
            "receiptSHA256": kwargs["ovn_receipt_sha256"],
            "reference": kwargs["ovn_reference"],
            "id": kwargs["ovn_id"],
        },
        "frr": {"reference": kwargs["frr_reference"]},
        "nodeAgent": {
            "path": kwargs["node_agent_path"],
            "sha256": kwargs["node_agent_sha256"],
        },
        "gobgpd": {
            "path": kwargs["gobgpd_path"],
            "sha256": kwargs["gobgpd_sha256"],
        },
        "gobgp": {
            "path": kwargs["gobgp_path"],
            "sha256": kwargs["gobgp_sha256"],
        },
    }
    return _canonicalize(doc, require_paths_exist=True)


def write_private_json_exclusive(path: str | os.PathLike[str], doc: dict) -> None:
    output = Path(path)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    fd = os.open(output, flags, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(doc, handle, indent=2, sort_keys=True)
            handle.write("\n")
    except Exception:
        try:
            os.close(fd)
        except OSError:
            pass
        raise


def verifier_args(
    doc: Dict[str, dict],
    verifier_cli: str,
    *,
    approved_gobgpd_sha256: str | None = None,
    approved_gobgp_sha256: str | None = None,
    approved_frr_digest: str | None = None,
) -> List[str]:
    args = [
        sys.executable,
        "-B",
        verifier_cli,
        "--source-root", doc["source"]["root"],
        "--commit", doc["source"]["commit"],
        "--archive-sha256", doc["source"]["archiveSHA256"],
        "--receipt", doc["ovn"]["receipt"],
        "--receipt-sha256", doc["ovn"]["receiptSHA256"],
        "--ovn-reference", doc["ovn"]["reference"],
        "--ovn-id", doc["ovn"]["id"],
        "--frr-reference", doc["frr"]["reference"],
        "--agent", doc["nodeAgent"]["path"],
        "--agent-sha256", doc["nodeAgent"]["sha256"],
        "--gobgpd", doc["gobgpd"]["path"],
        "--gobgpd-sha256", doc["gobgpd"]["sha256"],
        "--gobgp", doc["gobgp"]["path"],
        "--gobgp-sha256", doc["gobgp"]["sha256"],
    ]
    if approved_gobgpd_sha256:
        args += ["--approved-gobgpd-sha256", approved_gobgpd_sha256]
    if approved_gobgp_sha256:
        args += ["--approved-gobgp-sha256", approved_gobgp_sha256]
    if approved_frr_digest:
        args += ["--approved-frr-digest", approved_frr_digest]
    return args


def run_verifier(
    doc: Dict[str, dict],
    verifier_cli: str,
    *,
    env: dict | None = None,
    approved_gobgpd_sha256: str | None = None,
    approved_gobgp_sha256: str | None = None,
    approved_frr_digest: str | None = None,
) -> subprocess.CompletedProcess[str]:
    command = verifier_args(
        doc,
        verifier_cli,
        approved_gobgpd_sha256=approved_gobgpd_sha256,
        approved_gobgp_sha256=approved_gobgp_sha256,
        approved_frr_digest=approved_frr_digest,
    )
    run_env = os.environ.copy()
    run_env["PYTHONDONTWRITEBYTECODE"] = "1"
    if env:
        run_env.update(env)
    return subprocess.run(command, text=True, capture_output=True, env=run_env, check=False)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    create = subparsers.add_parser("create", help="Create a canonical artifact input manifest.")
    create.add_argument("--output", required=True, type=Path)
    create.add_argument("--source-root", required=True)
    create.add_argument("--source-commit", required=True)
    create.add_argument("--source-archive-sha256", required=True)
    create.add_argument(
        "--source-kind",
        choices=("committed-source-archive-v1", "engineering-source-snapshot-v1"),
    )
    create.add_argument("--source-base-commit")
    create.add_argument("--source-snapshot-identity")
    create.add_argument("--ovn-receipt", required=True)
    create.add_argument("--ovn-receipt-sha256", required=True)
    create.add_argument("--ovn-reference", required=True)
    create.add_argument("--ovn-id", required=True)
    create.add_argument("--frr-reference", required=True)
    create.add_argument("--node-agent-path", required=True)
    create.add_argument("--node-agent-sha256", required=True)
    create.add_argument("--gobgpd-path", required=True)
    create.add_argument("--gobgpd-sha256", required=True)
    create.add_argument("--gobgp-path", required=True)
    create.add_argument("--gobgp-sha256", required=True)

    validate = subparsers.add_parser("validate", help="Validate and canonicalize an input manifest.")
    validate.add_argument("--input", required=True, type=Path)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.command == "create":
        doc = create_manifest_document(
            source_root=args.source_root,
            source_commit=args.source_commit,
            source_archive_sha256=args.source_archive_sha256,
            source_kind=args.source_kind,
            source_base_commit=args.source_base_commit,
            source_snapshot_identity=args.source_snapshot_identity,
            ovn_receipt=args.ovn_receipt,
            ovn_receipt_sha256=args.ovn_receipt_sha256,
            ovn_reference=args.ovn_reference,
            ovn_id=args.ovn_id,
            frr_reference=args.frr_reference,
            node_agent_path=args.node_agent_path,
            node_agent_sha256=args.node_agent_sha256,
            gobgpd_path=args.gobgpd_path,
            gobgpd_sha256=args.gobgpd_sha256,
            gobgp_path=args.gobgp_path,
            gobgp_sha256=args.gobgp_sha256,
        )
        write_private_json_exclusive(args.output, doc)
        print(str(args.output))
        return 0
    if args.command == "validate":
        doc = load_manifest(args.input, require_paths_exist=True)
        print(json.dumps(doc, indent=2, sort_keys=True))
        return 0
    parser.error(f"unsupported command {args.command!r}")
    return 2


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except ManifestError as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(1)
