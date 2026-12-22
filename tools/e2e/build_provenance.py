#!/usr/bin/env python3
"""Local, unsigned source/build records for disposable E2E fixtures."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tarfile
import tempfile

sys.dont_write_bytecode = True

import ovn_image

ROOT = Path(__file__).resolve().parents[2]


def digest_file(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_record(path, value):
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w") as stream:
        json.dump(value, stream, indent=2, sort_keys=True)
        stream.write("\n")


def verify_tree(root, archive):
    expected = {}
    with tarfile.open(archive, "r:") as source:
        for member in source:
            relative = Path(member.name)
            if (relative.is_absolute() or ".." in relative.parts or
                    not (member.isfile() or member.isdir())):
                raise ValueError(f"unsafe source member: {member.name}")
            target = root / relative
            if target.is_symlink() or any(parent.is_symlink() for parent in target.parents
                                          if parent != root.parent):
                raise ValueError(f"symlink in source tree: {member.name}")
            if member.isfile():
                if member.name in expected or not target.is_file():
                    raise ValueError(f"missing/duplicate source file: {member.name}")
                with source.extractfile(member) as stream:
                    digest = hashlib.file_digest(stream, "sha256").hexdigest()
                if digest_file(target) != digest:
                    raise ValueError(f"changed source file: {member.name}")
                if bool(target.stat().st_mode & stat.S_IXUSR) != bool(member.mode & stat.S_IXUSR):
                    raise ValueError(f"changed executable bit: {member.name}")
                expected[member.name] = digest
    actual = set()
    for path in root.rglob("*"):
        relative = path.relative_to(root)
        if relative.parts[0] == ".git":
            continue
        if path.is_symlink() or not (path.is_dir() or path.is_file()):
            raise ValueError(f"unsafe source path: {relative}")
        if path.is_file():
            actual.add(relative.as_posix())
    if actual != set(expected):
        raise ValueError("source tree has missing or extra files")


def source_record(root=ROOT):
    root = Path(root)
    if (root / ".git").exists():
        status = subprocess.run(
            ["git", "-C", str(root), "status", "--porcelain", "--untracked-files=all"],
            check=True, capture_output=True, text=True).stdout
        if status:
            raise ValueError("E2E source checkout must be clean")
        commit = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"],
                                check=True, capture_output=True, text=True).stdout.strip()
        with tempfile.TemporaryFile() as archive:
            subprocess.run(["git", "-C", str(root), "archive", "--format=tar", commit],
                           stdout=archive, check=True)
            archive.seek(0)
            digest = hashlib.file_digest(archive, "sha256").hexdigest()
        return {"commit": commit, "archiveSHA256": digest,
                "archiveFormat": "tar", "archiveCommand": f"git archive --format=tar {commit}"}
    path = Path(os.environ.get("EVPN_SOURCE_PROVENANCE_PATH",
                               Path.home() / "evpn-for-ovn-source-provenance.json"))
    archive = Path(os.environ.get("EVPN_SOURCE_ARCHIVE_PATH",
                                  Path.home() / "evpn-for-ovn-source.tar"))
    if any(p.is_symlink() or not p.is_file() for p in (path, archive)):
        raise ValueError("source archive/receipt missing or unsafe")
    record = json.loads(path.read_text())
    archive_digest = digest_file(archive)
    if not isinstance(record, dict):
        raise ValueError("source receipt must be a provenance object")
    commit = record.get("commit", "")
    committed_shape = (
        isinstance(commit, str)
        and re.fullmatch("[0-9a-f]{40}", commit)
        and record == {
            "commit": commit,
            "archiveSHA256": archive_digest,
            "archiveFormat": "tar",
            "archiveCommand": f"git archive --format=tar {commit}",
        }
    )
    if committed_shape:
        if commit == archive_digest[:40]:
            raise ValueError(
                "source receipt reuses an archive SHA-256 prefix as commit; "
                "use engineering-source-snapshot-v1 provenance"
            )
        verify_tree(root, archive)
        return {
            "kind": "committed-source-archive-v1",
            **record,
        }
    if record.get("kind") != "engineering-source-snapshot-v1":
        raise ValueError("source receipt does not match committed or engineering snapshot provenance")
    base_commit = record.get("baseCommit")
    snapshot_identity = record.get("snapshotIdentity")
    archive_command = record.get("archiveCommand")
    if not (isinstance(base_commit, str) and re.fullmatch("[0-9a-f]{40}", base_commit)):
        raise ValueError("engineering snapshot provenance has invalid baseCommit")
    if not (isinstance(snapshot_identity, str) and re.fullmatch("[0-9a-f]{12,64}", snapshot_identity)):
        raise ValueError("engineering snapshot provenance has invalid snapshotIdentity")
    if snapshot_identity == base_commit:
        raise ValueError("engineering snapshot snapshotIdentity must differ from baseCommit")
    if record.get("archiveSHA256") != archive_digest:
        raise ValueError("engineering snapshot archiveSHA256 does not match source archive")
    if record.get("archiveFormat") != "tar":
        raise ValueError("engineering snapshot archiveFormat must be tar")
    if not (isinstance(archive_command, str) and archive_command.strip()):
        raise ValueError("engineering snapshot archiveCommand must be non-empty")
    verify_tree(root, archive)
    return {
        "kind": "engineering-source-snapshot-v1",
        "commit": base_commit,
        "baseCommit": base_commit,
        "snapshotIdentity": snapshot_identity,
        "archiveSHA256": archive_digest,
        "archiveFormat": "tar",
        "archiveCommand": archive_command,
    }


def prepare(directory, root=ROOT):
    source = source_record(root)
    reference, image_id = ovn_image.selection()
    receipt_path = Path(os.environ.get("EVPN_OVN_RECEIPT_PATH",
                                      Path.home() / "evpn-ovn-image-provenance.json"))
    if receipt_path.is_symlink() or not receipt_path.is_file():
        raise ValueError("a source-built OVN receipt is required for E2E")
    digest = digest_file(receipt_path)
    if os.environ.get("EVPN_OVN_RECEIPT_SHA256", digest) != digest:
        raise ValueError("OVN receipt checksum mismatch")
    receipt = json.loads(receipt_path.read_text())
    if ovn_image.validate_receipt(receipt, source) != (reference, image_id):
        raise ValueError("OVN receipt does not match the selected image")
    toolchain = json.loads(subprocess.run(
        ["go", "env", "-json", "GOVERSION", "GOOS", "GOARCH", "GOFLAGS", "GOTOOLCHAIN"],
        check=True, capture_output=True, text=True).stdout)
    if (toolchain.get("GOVERSION") != "go1.27.3" or
            toolchain.get("GOOS") != "linux" or toolchain.get("GOARCH") != "amd64"):
        raise ValueError("E2E project binaries require the pinned Go 1.27.3 linux/amd64 toolchain")
    observed = json.loads(subprocess.run(
        ["docker", "image", "inspect", image_id], check=True,
        capture_output=True, text=True).stdout)[0]
    if observed["Id"] != image_id or (observed["Os"], observed["Architecture"]) != ("linux", "amd64"):
        raise ValueError("OVN runtime platform/identity mismatch")
    write_record(Path(directory) / "source-build-provenance.json", {
        "kind": "unsigned-local-build-record", "source": source, "ovnBuild": receipt,
        "ovnReceiptSHA256": digest, "projectToolchain": toolchain,
    })
    status = "VERIFIED_COMMITTED_SOURCE"
    if source.get("kind") == "engineering-source-snapshot-v1":
        status = "VERIFIED_ENGINEERING_SNAPSHOT_SOURCE"
    for name, value in (("source-head.txt", source["commit"] + "\n"),
                        ("source-status.txt", status + "\n")):
        fd = os.open(Path(directory) / name, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w") as stream:
            stream.write(value)
    return source


def derived(directory, reference, image_id, dockerfile, context):
    initial = json.loads((Path(directory) / "source-build-provenance.json").read_text())
    if source_record() != initial["source"]:
        raise ValueError("source changed during the build")
    inputs = {}
    for path in Path(context).rglob("*"):
        if path.is_symlink() or not (path.is_dir() or path.is_file()):
            raise ValueError(f"unsafe build input: {path}")
        if path.is_file():
            inputs[path.relative_to(context).as_posix()] = digest_file(path)
    recipe = {"path": str(dockerfile), "sha256": digest_file(dockerfile)}
    images = json.loads(subprocess.run(
        ["docker", "image", "inspect", image_id, initial["ovnBuild"]["imageID"]],
        check=True, capture_output=True, text=True).stdout)
    image, base = images
    base_layers = base["RootFS"]["Layers"]
    if (base["Id"] != initial["ovnBuild"]["imageID"] or not base_layers or
            image["Id"] != image_id or reference not in (image.get("RepoTags") or []) or
            image["RootFS"]["Layers"][:len(base_layers)] != base_layers):
        raise ValueError("derived image does not match its tag/runtime lineage")
    name = hashlib.sha256(reference.encode()).hexdigest()[:16]
    write_record(Path(directory) / f"derived-image-{name}.json", {
        "reference": reference, "imageID": image_id, "dockerfile": recipe,
        "buildArgs": {"RUNTIME_IMAGE": base["Id"]}, "contextSHA256": inputs,
        "source": initial["source"], "kind": "unsigned-local-build-record",
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--derived", nargs=4, metavar=("REFERENCE", "ID", "DOCKERFILE", "CONTEXT"))
    args = parser.parse_args()
    if args.derived:
        reference, image_id, recipe, context = args.derived
        derived(args.directory, reference, image_id, Path(recipe), Path(context))
    else:
        prepare(args.directory)


if __name__ == "__main__":
    main()
