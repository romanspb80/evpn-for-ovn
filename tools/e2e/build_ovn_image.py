#!/usr/bin/env python3
"""Build a source-pinned OVN image from a verified committed archive."""

import argparse
import hashlib
import json
import os
import re
from pathlib import Path
import subprocess
import shutil
import tarfile
import tempfile

import build_provenance
import ovn_image

ROOT = Path(__file__).resolve().parents[2]
VERSIONS = ovn_image.VERSIONS


def run(args, **kwargs):
    return subprocess.run(args, cwd=ROOT, check=True, **kwargs)


def extract_verified_context(archive_file, destination, *, expected_commit=None):
    with tarfile.open(fileobj=archive_file, mode="r:") as source_archive:
        members = source_archive.getmembers()
        # git archive --format=tar carries the selected commit in a global
        # PAX comment, inherited by each TarInfo. Permit only that exact
        # metadata; never permit PAX path, link, size or other overrides.
        allowed_pax = {}
        if source_archive.pax_headers:
            if (not isinstance(expected_commit, str) or
                    not re.fullmatch(r"[0-9a-f]{40}", expected_commit) or
                    source_archive.pax_headers != {"comment": expected_commit}):
                raise ValueError("source archive has unsupported global PAX metadata")
            allowed_pax = {"comment": expected_commit}
        seen_paths = set()
        for member in members:
            path = Path(member.name)
            if not member.name or member.name in {".", "./"}:
                raise ValueError("source archive member path is empty")
            if path.is_absolute() or ".." in path.parts:
                raise ValueError(f"source archive member escapes build context: {member.name}")
            if member.issym() or member.islnk():
                raise ValueError(f"source archive member uses link entry: {member.name}")
            if member.ischr() or member.isblk() or member.isfifo():
                raise ValueError(f"source archive member is not a regular file or directory: {member.name}")
            if not (member.isfile() or member.isdir()):
                raise ValueError(f"source archive member type is unsupported: {member.name}")
            if member.mode & 0o7000:
                raise ValueError(f"source archive member has unsupported mode bits: {member.name}")
            if member.pax_headers != allowed_pax:
                raise ValueError(f"source archive member has unsupported PAX metadata: {member.name}")
            normalized = path.as_posix().rstrip("/")
            if normalized in seen_paths:
                raise ValueError(f"source archive contains duplicate member path: {member.name}")
            seen_paths.add(normalized)
        for member in members:
            target = destination / member.name
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            extracted = source_archive.extractfile(member)
            if extracted is None:
                raise ValueError(f"source archive member extraction failed: {member.name}")
            with target.open("wb") as stream:
                shutil.copyfileobj(extracted, stream)
            os.chmod(target, member.mode & 0o777)


def build(reference, version, output, *, no_cache=False):
    if not ovn_image.REFERENCE.fullmatch(reference):
        raise ValueError("invalid image reference")
    if version not in VERSIONS:
        raise ValueError("unsupported OVN version")
    if output.exists() or output.is_symlink():
        raise ValueError("refusing existing provenance file")
    source = build_provenance.source_record(ROOT)
    commit = source["commit"]
    existing = subprocess.run(["docker", "image", "inspect", reference],
                              cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    if existing.returncode == 0:
        raise ValueError("refusing to overwrite an existing image tag")
    if b"no such image" not in existing.stderr.lower() and b"not found" not in existing.stderr.lower():
        raise RuntimeError(f"cannot inspect image reference: {existing.stderr.decode(errors='replace')}")
    with tempfile.TemporaryDirectory(prefix="evpn-ovn-build-") as directory, \
            tempfile.TemporaryFile() as archive:
        if (ROOT / ".git").exists():
            run(["git", "archive", "--format=tar", commit], stdout=archive)
        else:
            path = Path(os.environ.get("EVPN_SOURCE_ARCHIVE_PATH",
                                       Path.home() / "evpn-for-ovn-source.tar"))
            with path.open("rb") as stream:
                shutil.copyfileobj(stream, archive)
        archive.seek(0)
        digest = hashlib.file_digest(archive, "sha256").hexdigest()
        if digest != source["archiveSHA256"]:
            raise ValueError("source archive changed before the build")
        archive.seek(0)
        context_dir = Path(directory) / "context"
        context_dir.mkdir()
        extract_verified_context(archive, context_dir, expected_commit=commit)
        dockerfile_path = context_dir / "deploy" / "kind" / "Dockerfile.ovn-ovs"
        if not dockerfile_path.is_file() or dockerfile_path.is_symlink():
            raise ValueError("verified source context is missing deploy/kind/Dockerfile.ovn-ovs")
        iidfile = Path(directory) / "image.iid"
        flags = ["--no-cache", "--pull"] if no_cache else []
        run(["docker", "build", *flags, "--platform", "linux/amd64", "--iidfile", str(iidfile),
             "--build-arg", f"OVN_VERSION={version}",
             "--build-arg", "BUILD_JOBS=4", "-f",
             "deploy/kind/Dockerfile.ovn-ovs", "-t", reference, str(context_dir)])
        image_id = iidfile.read_text().strip()
    ovn_image.selection({"EVPN_OVN_IMAGE": reference, "EVPN_OVN_IMAGE_ID": image_id})
    observed = run(["docker", "image", "inspect", reference, "--format", "{{.Id}}"],
                   stdout=subprocess.PIPE, text=True).stdout.strip()
    if observed != image_id:
        raise ValueError("OVN image tag no longer matches the builder identity")
    receipt = {
        "schema": "combined-image",
        "reference": reference, "imageID": image_id, "projectCommit": commit,
        "projectArchiveSHA256": digest, "ovnVersion": version,
        "ovnSource": VERSIONS[version], "ovsVersion": "4.0.0", "ovsCommit": ovn_image.OVS_COMMIT,
        "ovsArchiveSHA256": ovn_image.OVS_ARCHIVE_SHA256,
        "debianBaseDigest": ovn_image.DEBIAN_BASE_DIGEST,
        "debianSnapshot": "20261022T000000Z", "goVersion": "1.27.3",
        "dockerfile": "deploy/kind/Dockerfile.ovn-ovs",
        "DockerfileIdentity": "deploy/kind/Dockerfile.ovn-ovs",
        "platform": "linux/amd64",
        "buildArgs": {"OVN_VERSION": version, "BUILD_JOBS": "4"},
        "effectiveBuildArguments": {"OVN_VERSION": version, "BUILD_JOBS": "4"},
        "noCache": no_cache,
    }
    fd = os.open(output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w") as stream:
        json.dump(receipt, stream, indent=2, sort_keys=True)
        stream.write("\n")
    return receipt


def build_infrastructure_only(reference, output, *, no_cache=False):
    """Build infrastructure-only (ovn-ovs target) image with provenance."""
    if not ovn_image.REFERENCE.fullmatch(reference):
        raise ValueError("invalid image reference")
    if output.exists() or output.is_symlink():
        raise ValueError("refusing existing provenance file")
    source = build_provenance.source_record(ROOT)
    commit = source["commit"]
    existing = subprocess.run(["docker", "image", "inspect", reference],
                              cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    if existing.returncode == 0:
        raise ValueError("refusing to overwrite an existing image tag")
    if b"no such image" not in existing.stderr.lower() and b"not found" not in existing.stderr.lower():
        raise RuntimeError(f"cannot inspect image reference: {existing.stderr.decode(errors='replace')}")

    with tempfile.TemporaryDirectory(prefix="evpn-ovn-infra-build-") as directory, \
            tempfile.TemporaryFile() as archive:
        if (ROOT / ".git").exists():
            run(["git", "archive", "--format=tar", commit], stdout=archive)
        else:
            path = Path(os.environ.get("EVPN_SOURCE_ARCHIVE_PATH",
                                       Path.home() / "evpn-for-ovn-source.tar"))
            with path.open("rb") as stream:
                shutil.copyfileobj(stream, archive)
        archive.seek(0)
        digest = hashlib.file_digest(archive, "sha256").hexdigest()
        if digest != source["archiveSHA256"]:
            raise ValueError("source archive changed before the build")
        archive.seek(0)
        context_dir = Path(directory) / "context"
        context_dir.mkdir()
        extract_verified_context(archive, context_dir, expected_commit=commit)
        dockerfile_path = context_dir / "deploy" / "kind" / "Dockerfile.ovn-ovs"
        if not dockerfile_path.is_file() or dockerfile_path.is_symlink():
            raise ValueError("verified source context is missing deploy/kind/Dockerfile.ovn-ovs")
        iidfile = Path(directory) / "image.iid"
        flags = ["--no-cache", "--pull"] if no_cache else []
        build_args = ["OVN_VERSION=26.09.0", "BUILD_JOBS=4"]
        run(["docker", "build", *flags, "--platform", "linux/amd64", "--target", "ovn-ovs",
             "--iidfile", str(iidfile), "-f", "deploy/kind/Dockerfile.ovn-ovs", "-t", reference,
             *[f"--build-arg={arg}" for arg in build_args], str(context_dir)])
        image_id = iidfile.read_text().strip()

    observed = run(["docker", "image", "inspect", reference, "--format", "{{.Id}}"],
                   stdout=subprocess.PIPE, text=True).stdout.strip()
    if observed != image_id:
        raise ValueError("OVN infrastructure image tag no longer matches the builder identity")

    receipt = {
        "schema": "infrastructure-only",
        "reference": reference, "imageID": image_id, "originalProjectCommit": commit,
        "originalProjectArchiveSHA256": digest, "targetStage": "ovn-ovs",
        "DockerfileIdentity": "deploy/kind/Dockerfile.ovn-ovs",
        "platform": "linux/amd64",
        "effectiveBuildArguments": {"OVN_VERSION": "26.09.0", "BUILD_JOBS": "4"},
        "noCache": no_cache,
    }
    fd = os.open(output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w") as stream:
        json.dump(receipt, stream, indent=2, sort_keys=True)
        stream.write("\n")
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", required=True)
    parser.add_argument("--target", choices=["combined", "infrastructure"], default="combined",
                        help="build target: 'combined' (default, includes Node-Agent/CNI) or 'infrastructure' (OVN/OVS only)")
    parser.add_argument("--ovn-version", choices=VERSIONS, help="OVN version (required for combined target)")
    parser.add_argument("--receipt", required=True, type=Path)
    parser.add_argument("--no-cache", action="store_true",
                        help="rebuild all layers and pull the pinned base image")
    args = parser.parse_args()

    if args.target == "infrastructure":
        result = build_infrastructure_only(args.reference, args.receipt, no_cache=args.no_cache)
    else:
        if not args.ovn_version:
            parser.error("--ovn-version is required for combined target")
        result = build(args.reference, args.ovn_version, args.receipt, no_cache=args.no_cache)

    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
