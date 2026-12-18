#!/usr/bin/env python3
"""Verify Standalone Single-VTEP source and local artifact pins without launching a lab.

This is not host authorization, Docker runtime verification or qualification.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build_provenance
import ovn_image


SHA256 = re.compile(r"[0-9a-f]{64}\Z")
COMMIT = re.compile(r"[0-9a-f]{40}\Z")
FRR_REFERENCE = re.compile(
    r"quay\.io/frrouting/frr:[A-Za-z0-9_.-]+@sha256:[0-9a-f]{64}\Z"
)
FRR_DIGEST = re.compile(r".+@sha256:([0-9a-f]{64})\Z")

# D34 is the independent pin policy, not one immutable version for all time.
# The historical pair remains available for explicitly selected bundle checks.
HISTORICAL_STANDALONE_RUNTIME_BASELINE_ID = "standalone-runtime-baseline-d34-v2"
HISTORICAL_GOBGPD_SHA256 = "ab1e08fc2ad787eeb5f6f98d42a7a4aca5c7be17ebf9359fb5fc36594b8dd35c"
HISTORICAL_GOBGP_SHA256 = "5ab0e0cd921115226893497e221cdd7a896b2cae068870f4709fba878e838aec"

# Official GoBGP v4.12.0, linux/amd64. Selected inputs for new qualification,
# not a statement that this runtime has already passed live tests.
STANDALONE_RUNTIME_BASELINE_ID = "standalone-runtime-baseline-gobgp-v4.12.0-v1"
APPROVED_GOBGPD_SHA256 = "cb0cf8fcc7876f3194f5e20af976276581f8e2fad32b33e83039235b03efd898"
APPROVED_GOBGP_SHA256 = "5b7f14a7c4f70ccb77f2e253ee95e002f30f2c94aa819b3251b9d34be618792c"
APPROVED_FRR_DIGEST = "e995beaa50fdc9edb35eadcfefa29b7f062cc06f2b812613789b68fa541554d2"
EXPLICIT_OVERRIDE_BASELINE_ID = "standalone-runtime-explicit-digest-override-v1"


def checked_file(path, expected, *, executable=False):
    if not SHA256.fullmatch(expected):
        raise ValueError(f"{path}: expected SHA-256 must be 64 lowercase hex characters")
    path = Path(path)
    if not path.is_absolute() or path.resolve(strict=True) != path:
        raise ValueError(f"{path}: use an absolute path without symlinks")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        before = os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode):
            raise ValueError(f"{path}: not a regular file")
        if executable and not before.st_mode & 0o111:
            raise ValueError(f"{path}: executable permission is required")
        if executable:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
            content = None
        else:
            content = stream.read()
            digest = hashlib.sha256(content).hexdigest()
        after = os.fstat(stream.fileno())
        if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns,
                before.st_ctime_ns) != (
                after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns,
                after.st_ctime_ns):
            raise ValueError(f"{path}: file changed while hashing")
        if digest != expected:
            raise ValueError(f"{path}: SHA-256 mismatch")
        if executable:
            return digest
        return content


def require_standalone_runtime_baseline(
    *,
    frr_reference,
    gobgpd_digest,
    gobgp_digest,
    approved_gobgpd_sha256,
    approved_gobgp_sha256,
    approved_frr_digest,
):
    for label, digest in (
            ("approved gobgpd digest", approved_gobgpd_sha256),
            ("approved gobgp digest", approved_gobgp_sha256),
            ("approved FRR digest", approved_frr_digest)):
        if not SHA256.fullmatch(digest):
            raise ValueError(f"{label} must be 64 lowercase hex characters")
    if gobgpd_digest != approved_gobgpd_sha256:
        raise ValueError(
            "unapproved gobgpd runtime artifact: "
            f"observed={gobgpd_digest} approved={approved_gobgpd_sha256}"
        )
    if gobgp_digest != approved_gobgp_sha256:
        raise ValueError(
            "unapproved gobgp runtime artifact: "
            f"observed={gobgp_digest} approved={approved_gobgp_sha256}"
        )
    digest_match = FRR_DIGEST.fullmatch(frr_reference)
    if not digest_match:
        raise ValueError("FRR image reference must include an explicit sha256 digest")
    if digest_match.group(1) != approved_frr_digest:
        raise ValueError(
            "unapproved FRR runtime artifact: "
            f"observed={digest_match.group(1)} approved={approved_frr_digest}"
        )


def verify(*, source_root, commit, archive_sha256, receipt, receipt_sha256,
           ovn_reference=None, ovn_id=None, frr_reference, agent, agent_sha256,
           gobgpd, gobgpd_sha256, gobgp, gobgp_sha256,
           approved_gobgpd_sha256=APPROVED_GOBGPD_SHA256,
           approved_gobgp_sha256=APPROVED_GOBGP_SHA256,
           approved_frr_digest=APPROVED_FRR_DIGEST):
    if not COMMIT.fullmatch(commit) or not SHA256.fullmatch(archive_sha256):
        raise ValueError("expected source commit or archive SHA-256 is invalid")
    if not FRR_REFERENCE.fullmatch(frr_reference):
        raise ValueError("FRR image reference must include its sha256 digest")

    source = build_provenance.source_record(Path(source_root))
    if source["commit"] != commit or source["archiveSHA256"] != archive_sha256:
        raise ValueError("source commit or archive SHA-256 mismatch")

    # Verify executable artifacts first
    agent_digest = checked_file(agent, agent_sha256, executable=True)
    gobgpd_digest = checked_file(gobgpd, gobgpd_sha256, executable=True)
    gobgp_digest = checked_file(gobgp, gobgp_sha256, executable=True)
    require_standalone_runtime_baseline(
        frr_reference=frr_reference,
        gobgpd_digest=gobgpd_digest,
        gobgp_digest=gobgp_digest,
        approved_gobgpd_sha256=approved_gobgpd_sha256,
        approved_gobgp_sha256=approved_gobgp_sha256,
        approved_frr_digest=approved_frr_digest,
    )

    baseline_id = (
        STANDALONE_RUNTIME_BASELINE_ID
        if (approved_gobgpd_sha256, approved_gobgp_sha256, approved_frr_digest)
        == (APPROVED_GOBGPD_SHA256, APPROVED_GOBGP_SHA256, APPROVED_FRR_DIGEST)
        else EXPLICIT_OVERRIDE_BASELINE_ID
    )

    # Load and parse the primary receipt
    receipt_data = checked_file(receipt, receipt_sha256)
    receipt_object = json.loads(receipt_data)
    receipt_schema = receipt_object.get("schema")

    # Dispatch validation based on receipt type
    if receipt_schema == "infrastructure-only":
        # Infrastructure-only build path: receipt describes component only
        # Strict same-source-commit and archive provenance requirement (cross-revision reuse deferred)
        if receipt_object.get("originalProjectCommit") != commit:
            raise ValueError("infrastructure receipt project commit mismatch")
        if receipt_object.get("originalProjectArchiveSHA256") != archive_sha256:
            raise ValueError("infrastructure receipt archive SHA-256 mismatch")

        if ovn_reference is None or ovn_id is None:
            raise ValueError("infrastructure-only receipt requires independent OVN image identity")
        if ovn_image.selection({"EVPN_OVN_IMAGE": ovn_reference,
                                "EVPN_OVN_IMAGE_ID": ovn_id}) != (ovn_reference, ovn_id):
            raise ValueError("OVN image selection mismatch")

        # Verify receipt reference and imageID match independently supplied values
        if receipt_object.get("reference") != ovn_reference:
            raise ValueError("infrastructure receipt reference does not match independently supplied value")
        if receipt_object.get("imageID") != ovn_id:
            raise ValueError("infrastructure receipt imageID does not match independently supplied value")

        # Validate receipt structure (digest present but not used for cross-revision authorization)
        ovn_image.validate_infrastructure_component(receipt_object)

        result = {
            "kind": "local-input-check-not-runtime-identity",
            "runtimeBaseline": {
                "id": baseline_id,
                "gobgpdSHA256": approved_gobgpd_sha256,
                "gobgpSHA256": approved_gobgp_sha256,
                "frrDigestSHA256": approved_frr_digest,
            },
            "source": source,
            "ovn": {
                "reference": ovn_reference,
                "imageID": ovn_id,
                "receiptSchema": "infrastructure-only",
                "receiptSHA256": receipt_sha256,
            },
            "frr": {"reference": frr_reference},
            "nodeAgent": {"sha256": agent_digest},
            "gobgpd": {"sha256": gobgpd_digest},
            "gobgp": {"sha256": gobgp_digest},
        }
    elif receipt_schema is None or receipt_schema == "combined-image":
        # Combined-image build path: receipt describes full OVN image (legacy format)
        if ovn_reference is None or ovn_id is None:
            raise ValueError("OVN image identity is required")
        if ovn_image.selection({"EVPN_OVN_IMAGE": ovn_reference,
                                "EVPN_OVN_IMAGE_ID": ovn_id}) != (ovn_reference, ovn_id):
            raise ValueError("OVN image selection mismatch")

        if ovn_image.validate_receipt(receipt_object, source) != (ovn_reference, ovn_id):
            raise ValueError("OVN receipt does not match the independently supplied image identity")

        result = {
            "kind": "local-input-check-not-runtime-identity",
            "runtimeBaseline": {
                "id": baseline_id,
                "gobgpdSHA256": approved_gobgpd_sha256,
                "gobgpSHA256": approved_gobgp_sha256,
                "frrDigestSHA256": approved_frr_digest,
            },
            "source": source,
            "ovn": {"reference": ovn_reference, "imageID": ovn_id,
                    "receiptSchema": "combined-image",
                    "receiptSHA256": receipt_sha256},
            "frr": {"reference": frr_reference},
            "nodeAgent": {"sha256": agent_digest},
            "gobgpd": {"sha256": gobgpd_digest},
            "gobgp": {"sha256": gobgp_digest},
        }
    else:
        raise ValueError(f"unsupported receipt schema: {receipt_schema}")

    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", required=True, type=Path)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--archive-sha256", required=True)
    parser.add_argument("--receipt", required=True, type=Path)
    parser.add_argument("--receipt-sha256", required=True)
    parser.add_argument("--ovn-reference", required=True)
    parser.add_argument("--ovn-id", required=True)
    parser.add_argument("--frr-reference", required=True)
    parser.add_argument("--agent", required=True, type=Path)
    parser.add_argument("--agent-sha256", required=True)
    parser.add_argument("--gobgpd", required=True, type=Path)
    parser.add_argument("--gobgpd-sha256", required=True)
    parser.add_argument("--gobgp", required=True, type=Path)
    parser.add_argument("--gobgp-sha256", required=True)
    parser.add_argument("--approved-gobgpd-sha256", default=APPROVED_GOBGPD_SHA256)
    parser.add_argument("--approved-gobgp-sha256", default=APPROVED_GOBGP_SHA256)
    parser.add_argument("--approved-frr-digest", default=APPROVED_FRR_DIGEST)
    args = parser.parse_args(argv)
    try:
        record = verify(**vars(args))
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"artifact verification failed: {error}\n")
    print(json.dumps(record, sort_keys=True))


if __name__ == "__main__":
    main()
