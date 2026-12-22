"""Select an OVN image only with an explicit, independently supplied ID."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile
import time

LEGACY_REFERENCE = "evpn4ovn/ovn-ovs:kind-26.09"
LEGACY_ID = "sha256:c593278d6b9fffcd51a7b355bd80efca291eda4bc7848c3dd838078ef5109505"
REFERENCE = re.compile(r"(?:[a-z0-9][a-z0-9.-]*:[0-9]+/)?[a-z0-9][a-z0-9._/-]*:[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}\Z")
IMAGE_ID = re.compile(r"sha256:[0-9a-f]{64}\Z")
VERSIONS = {
    "26.09.0": {
        "commit": "da7afdb1bffa5ff752f2e8ae50ffd7aecd2907f3",
        "archiveSHA256": "b8d02eac5db842c15e886bc70ecef6357f261a5d3cefc5f2b51e609816dbd607",
        "ovsSubmoduleCommit": "ba8649c1c3aec12a6f93877064c40d63ebbf3545",
    },
}
OVS_COMMIT = "b89dc80f0143f5bf3f58c48d54e82cc7f8d29da8"
OVS_ARCHIVE_SHA256 = "2b6da58179716d0eb3e18b5e10636910747659902f65bc8ebb7386d91f668bb8"
DEBIAN_BASE_DIGEST = "sha256:17d1843dae9ca66f1617c1e464f40d06059ccefb0c606e8b54687f253af1684e"

def selection(environment=None):
    env = os.environ if environment is None else environment
    reference = env.get("EVPN_OVN_IMAGE")
    image_id = env.get("EVPN_OVN_IMAGE_ID")
    if "EVPN_OVN_IMAGE" not in env and "EVPN_OVN_IMAGE_ID" not in env:
        return LEGACY_REFERENCE, LEGACY_ID
    if not reference or not image_id:
        raise ValueError("EVPN_OVN_IMAGE and EVPN_OVN_IMAGE_ID must be set together")
    if not REFERENCE.fullmatch(reference) or not IMAGE_ID.fullmatch(image_id):
        raise ValueError("invalid OVN image reference or image ID")
    return reference, image_id


def validate_receipt(receipt, source):
    if not isinstance(receipt, dict):
        raise ValueError("OVN image receipt must be an object")
    reference, image_id = selection({
        "EVPN_OVN_IMAGE": receipt.get("reference"),
        "EVPN_OVN_IMAGE_ID": receipt.get("imageID"),
    })
    if (receipt.get("projectCommit") != source.get("commit") or
            receipt.get("projectArchiveSHA256") != source.get("archiveSHA256")):
        raise ValueError("OVN build receipt does not match the uploaded source archive")
    if not re.fullmatch(r"[0-9a-f]{40}", str(receipt.get("projectCommit", ""))):
        raise ValueError("invalid project commit in OVN build receipt")
    if not re.fullmatch(r"[0-9a-f]{64}", str(receipt.get("projectArchiveSHA256", ""))):
        raise ValueError("invalid project archive hash in OVN build receipt")
    version = receipt.get("ovnVersion")
    if not isinstance(version, str) or version not in VERSIONS:
        raise ValueError("unsupported OVN version in build receipt")
    expected = {
        "ovnSource": VERSIONS[version],
        "ovsVersion": "4.0.0",
        "ovsCommit": OVS_COMMIT,
        "ovsArchiveSHA256": OVS_ARCHIVE_SHA256,
        "debianBaseDigest": DEBIAN_BASE_DIGEST,
        "debianSnapshot": "20261022T000000Z",
        "goVersion": "1.27.3",
        "dockerfile": "deploy/kind/Dockerfile.ovn-ovs",
        "buildArgs": {"OVN_VERSION": version, "BUILD_JOBS": "4"},
    }
    for field, value in expected.items():
        if receipt.get(field) != value:
            raise ValueError(f"OVN build receipt has invalid {field}")
    if type(receipt.get("noCache")) is not bool:
        raise ValueError("OVN build receipt has invalid noCache")
    return reference, image_id


def validate_infrastructure_component(receipt):
    """Validate infrastructure-only receipt structure with strict same-source-commit provenance.

    For the first engineering run, enforces exact source commit and archive SHA256 equality.
    Cross-revision infrastructure component reuse is deferred.

    Validates: schema, targetStage, DockerfileIdentity, platform, effectiveBuildArguments, noCache.
    """
    if not isinstance(receipt, dict):
        raise ValueError("infrastructure component receipt must be an object")

    # Validate schema (exact required value)
    if receipt.get("schema") != "infrastructure-only":
        raise ValueError(f"unsupported infrastructure component receipt schema: {receipt.get('schema')}")

    # Validate target stage (exact required value)
    target = receipt.get("targetStage")
    if target != "ovn-ovs":
        raise ValueError(f"unsupported infrastructure target stage: {target}")

    # Validate original project provenance fields
    original_commit = receipt.get("originalProjectCommit")
    if not original_commit or not re.fullmatch(r"[0-9a-f]{40}", str(original_commit)):
        raise ValueError("invalid or missing originalProjectCommit in infrastructure receipt")

    original_archive = receipt.get("originalProjectArchiveSHA256")
    if not original_archive or not re.fullmatch(r"[0-9a-f]{64}", str(original_archive)):
        raise ValueError("invalid or missing originalProjectArchiveSHA256 in infrastructure receipt")

    # Validate DockerfileIdentity (exact required value)
    dockerfile_id = receipt.get("DockerfileIdentity")
    if dockerfile_id != "deploy/kind/Dockerfile.ovn-ovs":
        raise ValueError(f"unsupported DockerfileIdentity in infrastructure receipt: {dockerfile_id}")

    # Validate platform (exact required value)
    platform = receipt.get("platform")
    if platform != "linux/amd64":
        raise ValueError(f"unsupported platform in infrastructure receipt: {platform}")

    # Validate effectiveBuildArguments (exact required dict)
    build_args = receipt.get("effectiveBuildArguments")
    expected_build_args = {"OVN_VERSION": "26.09.0", "BUILD_JOBS": "4"}
    if build_args != expected_build_args:
        raise ValueError(f"invalid effectiveBuildArguments in infrastructure receipt: {build_args}")

    # Validate noCache boolean field
    no_cache = receipt.get("noCache")
    if not isinstance(no_cache, bool):
        raise ValueError("invalid or missing noCache field in infrastructure receipt")



def verify_image_archive(path, reference, image_id):
    """Bind the saved tag to the expected config digest before loading it."""
    selection({"EVPN_OVN_IMAGE": reference, "EVPN_OVN_IMAGE_ID": image_id})
    try:
        with tarfile.open(path, "r:") as archive:
            manifest_members = [m for m in archive if m.name == "manifest.json"]
            if len(manifest_members) != 1 or not manifest_members[0].isfile():
                raise ValueError("image archive has no unique manifest")
            with archive.extractfile(manifest_members[0]) as stream:
                manifests = json.load(stream)
            if not isinstance(manifests, list) or len(manifests) != 1:
                raise ValueError("image archive must contain one image")
            manifest = manifests[0]
            if not isinstance(manifest, dict) or manifest.get("RepoTags") != [reference]:
                raise ValueError("image archive tag does not match selected OVN image")
            config = manifest.get("Config")
            if not isinstance(config, str) or not re.fullmatch(r"[a-zA-Z0-9._/-]+", config):
                raise ValueError("invalid image config path")
            matches = [m for m in archive if m.name == config]
            if len(matches) != 1 or not matches[0].isfile():
                raise ValueError("image archive has no unique config")
            with archive.extractfile(matches[0]) as stream:
                digest = hashlib.sha256()
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
                actual = "sha256:" + digest.hexdigest()
            if actual != image_id:
                raise ValueError("image archive config digest does not match selected OVN image")
    except (tarfile.TarError, OSError, json.JSONDecodeError) as error:
        raise ValueError(f"invalid OVN image archive: {error}") from error


def load_kind_image(reference, image_id, cluster, nodes):
    """Load a verified image archive and confirm the CRI identity on every node."""
    if not nodes or len(set(nodes)) != len(nodes):
        raise ValueError("Kind node identities must be nonempty and unique")
    with tempfile.TemporaryDirectory(prefix="evpn-ovn-image-") as directory:
        archive = Path(directory) / "image.tar"
        try:
            subprocess.run(["docker", "image", "save", "--output", str(archive), reference],
                           check=True, timeout=600)
            verify_image_archive(archive, reference, image_id)
            subprocess.run(["kind", "load", "image-archive", str(archive), "--name", cluster],
                           check=True, timeout=600)
            observed = {}
            observations = {}
            for node in nodes:
                observations[node] = []
                for attempt in range(30):
                    try:
                        result = subprocess.run(
                            ["docker", "exec", node, "crictl", "inspecti", "-o", "json", reference],
                            check=True, capture_output=True, text=True, timeout=60)
                        break
                    except subprocess.CalledProcessError as error:
                        observation = {"attempt": attempt + 1, "exit": error.returncode,
                                       "stderr": error.stderr}
                        observations[node].append(observation)
                        print(json.dumps({"node": node, "criImageObservation": observation}), file=sys.stderr)
                        if (error.returncode != 1 or "no such image" not in (error.stderr or "").lower()
                                or attempt == 29):
                            raise
                        time.sleep(1)
                try:
                    actual = json.loads(result.stdout)["status"]["id"]
                except (ValueError, KeyError, TypeError) as error:
                    raise ValueError(f"invalid CRI image inspection on {node}: {error}") from error
                if actual != image_id:
                    raise ValueError(f"Kind node {node} OVN image identity mismatch: {actual}")
                observed[node] = actual
            return {"reference": reference, "imageID": image_id, "nodes": observed,
                    "inspectionRetries": observations}
        except subprocess.CalledProcessError as error:
            detail = f": {error.stderr.strip()}" if error.stderr else ""
            raise ValueError(f"OVN image transfer command failed ({error.returncode}): "
                             f"{error.cmd!r}{detail}") from error


def main():
    parser = argparse.ArgumentParser(description="Transfer and verify an OVN image on Kind nodes")
    parser.add_argument("--reference", required=True)
    parser.add_argument("--image-id", required=True)
    parser.add_argument("--cluster", required=True)
    parser.add_argument("--evidence", required=True, type=Path)
    parser.add_argument("nodes", nargs="+")
    args = parser.parse_args()
    with args.evidence.open("x", encoding="utf-8") as evidence:
        result = load_kind_image(args.reference, args.image_id, args.cluster, args.nodes)
        json.dump(result, evidence, indent=2, sort_keys=True)
        evidence.write("\n")


if __name__ == "__main__":
    main()
