#!/usr/bin/env python3
"""Acquire or package exact Standalone runtime inputs without running them.

The bundle is a transfer format, not a trust record, artifact manifest,
authorization or live qualification result.
"""

import argparse
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile

import artifacts


MANIFEST = "runtime-bundle.json"
RELEASE_TAG = "v4.12.0"
RELEASE_COMMIT = "e78a9d035be175006bd7da28a1af13464f8ee3a1"
RELEASE_ARCHIVE = "gobgp_4.12.0_linux_amd64.tar.gz"
RELEASE_ARCHIVE_SHA256 = "d8c13378acab82f2c962b1dc865b431f0c3f111cd027099f3b8da3f0a5ec6e8c"
RELEASE_ARCHIVE_SIZE = 16181918
RELEASE_CHECKSUMS = "gobgp_4.12.0_checksums.txt"
RELEASE_CHECKSUMS_SHA256 = "2dbd532ac2731a09a156537a0143832a3920e705608c8e56928cf0bed41c9941"
RELEASE_CHECKSUMS_SIZE = 390
RELEASE_BINARY_SIZES = {"gobgpd": 23928992, "gobgp": 19386528}


def expected_manifest(baseline_id=None):
    if baseline_id is None:
        baseline_id = artifacts.STANDALONE_RUNTIME_BASELINE_ID
    if baseline_id == artifacts.STANDALONE_RUNTIME_BASELINE_ID:
        files = {
            "gobgpd": artifacts.APPROVED_GOBGPD_SHA256,
            "gobgp": artifacts.APPROVED_GOBGP_SHA256,
        }
    elif baseline_id == artifacts.HISTORICAL_STANDALONE_RUNTIME_BASELINE_ID:
        files = {
            "gobgpd": artifacts.HISTORICAL_GOBGPD_SHA256,
            "gobgp": artifacts.HISTORICAL_GOBGP_SHA256,
        }
    else:
        raise ValueError(f"unknown runtime baseline: {baseline_id}")
    return {
        "schema": "evpn-standalone-runtime-bundle-v1",
        "baselineID": baseline_id,
        "platform": "linux/amd64",
        "files": files,
        "frrDigest": "sha256:" + artifacts.APPROVED_FRR_DIGEST,
    }


def canonical(path):
    path = Path(path)
    if not path.is_absolute() or path.resolve(strict=False) != path:
        raise ValueError(f"{path}: use an absolute path without symlinks")
    return path


def private_directory(path):
    path = canonical(path)
    info = path.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid()
            or stat.S_IMODE(info.st_mode) != 0o700):
        raise ValueError(f"{path}: expected an owned private directory (0700)")
    return path


def read_manifest(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                or stat.S_IMODE(info.st_mode) != 0o600 or info.st_size > 8192):
            raise ValueError("unsafe runtime bundle manifest")
        return json.loads(stream.read(8193))


def verify(directory, baseline_id=None):
    directory = private_directory(directory)
    expected = expected_manifest(baseline_id)
    if set(p.name for p in directory.iterdir()) != {*expected["files"], MANIFEST}:
        raise ValueError("runtime bundle must contain exactly two binaries and its manifest")
    if read_manifest(directory / MANIFEST) != expected:
        raise ValueError("runtime bundle metadata does not match the selected pinned baseline")
    for name, digest in expected["files"].items():
        path = directory / name
        info = path.lstat()
        if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700:
            raise ValueError(f"{path}: expected an owned executable (0700)")
        artifacts.checked_file(path, digest, executable=True)
    return expected


def copy_binary(source, target, digest):
    # Never execute supplied files; validate the copied bytes too. Exclusive
    # creation means an existing destination cannot be silently replaced.
    fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError("runtime bundle input is not a regular file")
        out = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o700)
        with os.fdopen(out, "wb") as destination:
            shutil.copyfileobj(stream, destination)
            destination.flush()
            os.fchmod(destination.fileno(), 0o700)
            os.fsync(destination.fileno())
    artifacts.checked_file(target, digest, executable=True)


def create(directory, gobgpd, gobgp, baseline_id=None):
    directory = canonical(directory)
    if directory.exists() or directory.is_symlink():
        raise ValueError("refusing existing runtime bundle directory")
    expected = expected_manifest(baseline_id)
    sources = {"gobgpd": canonical(gobgpd), "gobgp": canonical(gobgp)}
    for name, digest in expected["files"].items():
        artifacts.checked_file(sources[name], digest, executable=True)
    # Retain an incomplete directory on failure for diagnosis. No overwrites,
    # implicit cleanup, Docker, network operations or campaign state changes.
    directory.mkdir(mode=0o700)
    private_directory(directory)
    for name, digest in expected["files"].items():
        copy_binary(sources[name], directory / name, digest)
    fd = os.open(directory / MANIFEST, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        json.dump(expected, stream, indent=2, sort_keys=True)
        stream.write("\n")
        stream.flush()
        os.fchmod(stream.fileno(), 0o600)
        os.fsync(stream.fileno())
    return verify(directory, baseline_id)


def download_release_asset(name, path, size):
    # No user-selectable URL or latest lookup. Curl may follow HTTPS release
    # redirects but receives no credentials; the resulting bytes are pinned.
    url = f"https://github.com/osrg/gobgp/releases/download/{RELEASE_TAG}/{name}"
    subprocess.run(
        ["curl", "-q", "--fail", "--silent", "--show-error", "--location",
         "--proto", "=https", "--proto-redir", "=https", "--max-redirs", "5",
         "--connect-timeout", "20", "--max-time", "180", "--max-filesize", str(size),
         "--output", str(path), url],
        check=True, timeout=190,
    )


def pinned_release_bytes(path, digest, size):
    path = canonical(path)
    # Reject wrong-size inputs before reading; then validate the exact bytes
    # consumed by the parser, including a concurrent size/change check.
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_size != size:
        raise ValueError(f"{path}: unexpected release asset size or type")
    content = artifacts.checked_file(path, digest)
    if len(content) != size:
        raise ValueError(f"{path}: unexpected verified release asset size")
    return content


def check_published_checksum(content):
    matches = []
    for line in content.decode("utf-8").splitlines():
        match = re.fullmatch(r"([0-9a-fA-F]{64})\s+\*?(.+)", line.strip())
        if match and match.group(2) == RELEASE_ARCHIVE:
            matches.append(match.group(1).lower())
    if matches != [RELEASE_ARCHIVE_SHA256]:
        raise ValueError("published checksum manifest does not match the pinned release archive")


def extract_release_binaries(content, directory):
    expected = expected_manifest()["files"]
    seen = set()
    # Do not use archive extraction APIs to construct filesystem paths.
    # Only the two named regular files are copied, from verified archive bytes.
    with tarfile.open(fileobj=io.BytesIO(content), mode="r:gz") as package:
        for index, member in enumerate(package):
            path = PurePosixPath(member.name)
            if index >= 512 or path.is_absolute() or ".." in path.parts:
                raise ValueError("unsafe or unexpected release archive members")
            name = path.name
            if name not in expected:
                continue
            if (not member.isfile() or name in seen
                    or member.size != RELEASE_BINARY_SIZES[name]):
                raise ValueError(f"unexpected release binary member: {member.name}")
            source = package.extractfile(member)
            if source is None:
                raise ValueError(f"missing release binary content: {member.name}")
            target = directory / name
            with source, target.open("xb") as stream:
                shutil.copyfileobj(source, stream)
            target.chmod(0o700)
            artifacts.checked_file(target, expected[name], executable=True)
            seen.add(name)
    if seen != set(expected):
        raise ValueError("release archive must contain both pinned binaries")


def acquire(directory, archive=None):
    """Prepare the current official pair, online or from an exact cached archive."""
    directory = canonical(directory)
    if directory.exists() or directory.is_symlink():
        raise ValueError("refusing existing runtime bundle directory")
    # Staging is private and separate from the final bundle; no source files,
    # runtime processes, Docker, trust records or historical bundles are changed.
    with tempfile.TemporaryDirectory(prefix=".runtime-acquire-", dir=directory.parent) as temp:
        staging = Path(temp)
        if archive is None:
            checksums = staging / RELEASE_CHECKSUMS
            download_release_asset(RELEASE_CHECKSUMS, checksums, RELEASE_CHECKSUMS_SIZE)
            check_published_checksum(pinned_release_bytes(
                checksums, RELEASE_CHECKSUMS_SHA256, RELEASE_CHECKSUMS_SIZE))
            archive = staging / RELEASE_ARCHIVE
            download_release_asset(RELEASE_ARCHIVE, archive, RELEASE_ARCHIVE_SIZE)
        content = pinned_release_bytes(archive, RELEASE_ARCHIVE_SHA256, RELEASE_ARCHIVE_SIZE)
        extract_release_binaries(content, staging)
        return create(directory, staging / "gobgpd", staging / "gobgp")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("create", "verify"):
        command = sub.add_parser(action, allow_abbrev=False)
        command.add_argument("--directory", required=True, type=Path)
        command.add_argument(
            "--baseline-id", default=artifacts.STANDALONE_RUNTIME_BASELINE_ID,
            choices=(artifacts.STANDALONE_RUNTIME_BASELINE_ID,
                     artifacts.HISTORICAL_STANDALONE_RUNTIME_BASELINE_ID),
            help="historical selection is for preserving/reviewing old bundles only",
        )
        if action == "create":
            command.add_argument("--gobgpd", required=True, type=Path)
            command.add_argument("--gobgp", required=True, type=Path)
    command = sub.add_parser("acquire", allow_abbrev=False)
    command.add_argument("--directory", required=True, type=Path)
    command.add_argument("--archive", type=Path,
                         help="use this exact cached release tar.gz instead of a download")
    args = parser.parse_args(argv)
    try:
        if args.action == "acquire":
            result = acquire(args.directory, args.archive)
        elif args.action == "create":
            result = create(args.directory, args.gobgpd, args.gobgp, args.baseline_id)
        else:
            result = verify(args.directory, args.baseline_id)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, tarfile.TarError) as error:
        print(f"Standalone runtime bundle rejected: {error}", file=sys.stderr)
        return 1
    print(json.dumps({"kind": "local-bundle-check-not-runtime-identity", **result}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
