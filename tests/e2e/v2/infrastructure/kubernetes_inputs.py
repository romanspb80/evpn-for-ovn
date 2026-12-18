"""Pinned Kubernetes runtime inputs; no cluster creation or live authorization.

Pins come from docs/testing/vm-e2e-lab.md and the existing Multus fixture.
A receipt records observed identities, not an independent signed attestation.
"""
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import stat
import subprocess
import uuid
import shutil


@dataclass(frozen=True)
class ImagePin:
    reference: str
    image_id: str
    binary: str = ""
    binary_sha256: str = ""


KIND = ImagePin("kindest/node:v1.32.3@sha256:b36e76b4ad37b88539ce5e07425f77b29f73a8eaaebf3f1a8bc9c764401d118c",
                "sha256:2fd45711f98975a41fd31c0915b7772b482e5004e061f7086e80f1ae14d26c95",
                "/usr/local/bin/ctr", "304216c90562dc1c0e2a6a458cab62e13a90a7a2614a52bfa6ce171b689e54fa")
PROVIDER = ImagePin("ghcr.io/purelb/k8gobgp@sha256:55da7e8c3d09fef10fc819203904acb84e43bce1011dde66031dad501e1185de",
                    "sha256:5210e18534979372154487954bad4fc00ad14758923b4ae058e6b0a5be10a7d0",
                    "/usr/local/bin/gobgpd", "cb1db57e29555aef67a5d6c0bdfb7809243fffc7a8a201a55aeb93a57722a15f")
FRR = ImagePin("quay.io/frrouting/frr:10.7.1@sha256:e995beaa50fdc9edb35eadcfefa29b7f062cc06f2b812613789b68fa541554d2",
               "sha256:27be65e6d6382c092d5ec87105eb8d38bee9e257e21963289623b24ceb3c99cd")
MULTUS_URL = ("https://github.com/k8snetworkplumbingwg/multus-cni/releases/"
              "download/v4.3.1/multus-cni_4.3.1_linux_amd64.tar.gz")
MULTUS_SHA256 = "88346aaec1049ec669e11157771b498e056a44073cbf93975361d52e2e338f9e"
OVN_ID = "sha256:292ad6d727ff2a3cc2b46f55ca6e2ebc9e429a6402fecf18ae08e61b06e61356"
MIN_FREE = 80 * 1024**3


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha256(path):
    p = Path(path)
    require(stat.S_ISREG(p.lstat().st_mode), f"not a regular input: {p}")
    with p.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_file(path, digest):
    require(sha256(path) == digest, f"pinned input SHA256 mismatch: {path}")


def repo_digest(reference):
    name, digest = reference.split("@", 1)
    if ":" in name.rsplit("/", 1)[-1]:
        name = name.rsplit(":", 1)[0]
    return name + "@" + digest


def validate_image(raw, pin):
    items = json.loads(raw)
    require(isinstance(items, list) and len(items) == 1, "expected one image inspection")
    image = items[0]
    require(image.get("Id") == pin.image_id and image.get("Os") == "linux"
            and image.get("Architecture") == "amd64", "pinned image ID/platform mismatch")
    digests = image.get("RepoDigests")
    require(isinstance(digests, list) and repo_digest(pin.reference) in digests,
            "pinned image repository digest missing")
    size = image.get("Size")
    require(type(size) is int and size > 0, "image size unavailable")
    return {"reference": pin.reference, "imageID": pin.image_id, "repoDigest": repo_digest(pin.reference),
            "os": "linux", "architecture": "amd64", "sizeBytes": size}


def run(*args, timeout=60, check=True):
    result = subprocess.run([str(x) for x in args], text=True, capture_output=True,
                            timeout=timeout, check=False)
    if check and result.returncode:
        raise RuntimeError(f"command failed ({result.returncode}): {args[0]} {args[1:3]}: "
                           f"{result.stderr[-4096:]} {result.stdout[-4096:]}")
    return result


def check_free(path):
    free = shutil.disk_usage(path).free
    require(free >= MIN_FREE, f"D40 disk floor violated: {free} bytes available")
    return free


def inspect_image(pin, command=run):
    return validate_image(command("docker", "image", "inspect", pin.reference).stdout, pin)


def prepare_image(pin, directory, command=run):
    """Pull only missing exact digest references, never substitute a tag."""
    check_free(directory)
    result = command("docker", "image", "inspect", pin.reference, check=False)
    if result.returncode:
        require("No such image" in result.stderr or "No such object" in result.stderr,
                "image inspection failed for a reason other than absence: " + result.stderr[-4096:])
        print(f"Pulling pinned image: {pin.reference}", flush=True)
        command("docker", "pull", "--platform", "linux/amd64", pin.reference, timeout=600)
    observed = inspect_image(pin, command)
    check_free(directory)
    return observed


def extract_binary(pin, destination, command=run):
    """Copy from a stopped, run-owned container of the exact verified image.

    Never start the container, remove by name, or remove foreign resources.
    If identity cannot be verified, retain it for manual diagnosis.
    """
    require(bool(pin.binary and pin.binary_sha256), "image has no pinned binary")
    destination = Path(destination)
    require(not destination.exists() and not destination.is_symlink(), "destination already exists")
    inspect_image(pin, command)
    owner = "evpn-kubernetes-input-" + uuid.uuid4().hex
    cid = command("docker", "create", "--name", owner, "--label", "evpn.e2e.owner=" + owner,
                  "--network", "none", "--read-only", "--entrypoint", "/bin/true", pin.image_id).stdout.strip()
    require(re.fullmatch(r"[0-9a-f]{64}", cid), "invalid created container ID")

    def owned_stopped():
        items = json.loads(command("docker", "inspect", cid).stdout)
        require(isinstance(items, list) and len(items) == 1, "container inspection unavailable")
        item = items[0]
        require(item.get("Id") == cid and item.get("Image") == pin.image_id
                and item.get("Name") == "/" + owner
                and (item.get("Config", {}).get("Labels") or {}).get("evpn.e2e.owner") == owner
                and item.get("State", {}).get("Status") == "created"
                and item.get("State", {}).get("Running") is False,
                "extraction container identity/state mismatch; retained for inspection")
    try:
        owned_stopped()
        command("docker", "cp", cid + ":" + pin.binary, destination)
        verify_file(destination, pin.binary_sha256)
        destination.chmod(0o700)
    finally:
        owned_stopped()
        command("docker", "rm", cid)
    return {"file": destination.name, "sha256": pin.binary_sha256, "sourceImageID": pin.image_id,
            "sourcePath": pin.binary}


def verify_prepared(directory, command=run):
    """Revalidate real local bytes and image identities, not a stored PASS flag."""
    directory = Path(directory)
    require(directory.is_dir() and not directory.is_symlink(), "invalid input directory")
    images = {name: inspect_image(pin, command) for name, pin in (("kind", KIND), ("provider", PROVIDER), ("frr", FRR))}
    for name, pin in (("ctr", KIND), ("gobgpd", PROVIDER)):
        verify_file(directory / name, pin.binary_sha256)
        require(bool((directory / name).stat().st_mode & stat.S_IXUSR), "binary not executable")
    verify_file(directory / "multus.tar.gz", MULTUS_SHA256)
    items = json.loads(command("docker", "image", "inspect", OVN_ID).stdout)
    require(len(items) == 1 and items[0].get("Id") == OVN_ID and items[0].get("Os") == "linux"
            and items[0].get("Architecture") == "amd64", "OVN infrastructure image mismatch")
    return {"schema": "kubernetes-pinned-inputs-v1", "images": images,
            "ovnImageID": OVN_ID,
            "binaries": {"ctr": {"sha256": KIND.binary_sha256, "sourceImageID": KIND.image_id, "sourcePath": KIND.binary},
                         "gobgpd": {"sha256": PROVIDER.binary_sha256, "sourceImageID": PROVIDER.image_id, "sourcePath": PROVIDER.binary}},
            "multus": {"url": MULTUS_URL, "sha256": MULTUS_SHA256}, "freeBytes": check_free(directory)}


def prepare_inputs(directory, command=run):
    """Called only by an explicitly authorized, boundary-verified owner wrapper."""
    directory = Path(directory)
    require(directory.is_dir() and not directory.is_symlink() and not any(directory.iterdir()),
            "input preparation requires a fresh empty directory")
    inspect_image(FRR, command)  # Already present, do not change it.
    for name, pin in (("ctr", KIND), ("gobgpd", PROVIDER)):
        print(json.dumps(prepare_image(pin, directory, command), sort_keys=True), flush=True)
        print(json.dumps(extract_binary(pin, directory / name, command), sort_keys=True), flush=True)
        check_free(directory)
    archive = directory / "multus.tar.gz"
    command("curl", "--fail", "--silent", "--show-error", "--location", "--proto", "=https",
            "--proto-redir", "=https", "--connect-timeout", "30", "--max-time", "300", "--max-filesize", "134217728",
            "--output", archive, MULTUS_URL, timeout=330)
    verify_file(archive, MULTUS_SHA256)
    receipt = verify_prepared(directory, command)
    receipt_path = directory / "pinned-inputs.json"
    with receipt_path.open("x", encoding="utf-8") as stream:
        json.dump(receipt, stream, indent=2, sort_keys=True)
        stream.write("\n")
    return receipt
