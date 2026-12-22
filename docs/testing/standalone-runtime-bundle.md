# Portable Standalone runtime bundle

Both Standalone profiles require exact GoBGP binaries under
[verified runtime input decision (D34)](../architecture/runtime-dependencies.md#standalone-single-vtep-inputs).
The current source selects the official GoBGP v4.12.0 linux/amd64 pair for
new qualification. It does not change the separate Kubernetes provider or
claim that the new pair has passed live qualification.

## Obtain the bundle

From the reviewed source root on the owner host or an approved guest,
with Python 3 and curl available, acquire the pinned public release:

```bash
umask 077
BUNDLE_ROOT=$(mktemp -d)
BUNDLE="$BUNDLE_ROOT/standalone-runtime"
python3 -B tools/e2e/v2/runtime_bundle.py acquire --directory "$BUNDLE"
python3 -B tools/e2e/v2/runtime_bundle.py verify --directory "$BUNDLE"
```

The helper downloads the exact [v4.12.0 release](https://github.com/osrg/gobgp/releases/tag/v4.12.0)
checksum manifest and archive over HTTPS, verifies their pinned sizes
and SHA-256 values, then extracts only the two pinned regular executable
files. The archive is `gobgp_4.12.0_linux_amd64.tar.gz`, SHA-256
`d8c13378acab82f2c962b1dc865b431f0c3f111cd027099f3b8da3f0a5ec6e8c`.
To use an already verified local copy without network access, set
`ARCHIVE` to its absolute path and use a fresh destination:

```bash
python3 -B tools/e2e/v2/runtime_bundle.py acquire \
  --directory "$BUNDLE" --archive "$ARCHIVE"
```

The cached path verifies the archive and both binary pins; it does not fetch
the release checksum manifest. Neither path executes or installs the binaries.
The bundle contains exactly `gobgpd`, `gobgp`, and `runtime-bundle.json`.
Pinned release bytes are not a signed build attestation.

## Owner: package exact current bytes once

On the owner host, from the reviewed checkout, with `GOBGPD` and `GOBGP`
set to absolute paths to the exact pinned current regular executable files,
create a private bundle under a new private directory. Neither binary is
executed. The helper does not download, build, install or authorize anything.

```bash
umask 077
BUNDLE_ROOT=$(mktemp -d)
BUNDLE="$BUNDLE_ROOT/standalone-runtime"
python3 -B tools/e2e/v2/runtime_bundle.py create \
  --directory "$BUNDLE" --gobgpd "$GOBGPD" --gobgp "$GOBGP"
```

The destination must not exist. Source files are not changed. If packaging
fails, keep the incomplete directory for diagnosis; do not treat it as a valid
bundle. Archive the completed directory in owner-controlled storage and retain
the original provenance records separately. This does not authorize public
publication of the binaries.

## User: verify a received bundle

Transfer the three named files through the independently verified SSH channel
into a fresh private directory on the disposable guest. Do not copy previous
campaign authorizations or trust files with the bundle. As the authorized guest
user, ensure the new directory is owned by that user with mode `0700`, the
binaries are regular owned files with mode `0700`, and the manifest is a regular
owned file with mode `0600`. Do not normalize unknown or symlinked inputs.
Set `BUNDLE` to the absolute path of this directory and run from the reviewed
extracted source root:

```bash
python3 -B tools/e2e/v2/runtime_bundle.py verify --directory "$BUNDLE"
GOBGPD="$BUNDLE/gobgpd"
GOBGP="$BUNDLE/gobgp"
```

The result has kind `local-bundle-check-not-runtime-identity`. Both binary
hashes must match the selected constants in `tools/e2e/v2/artifacts.py`, not merely the
manifest. The manifest also records the FRR digest but cannot attest a local
FRR image or runtime platform. Verification does not execute the binaries.
Stop on any error and obtain an approved replacement bundle from the owner.

Continue with [Standalone artifact and campaign preparation](quick-start.md#standalone-artifact-and-campaign-preparation).
Node-Agent and OVN/OVS still require the exact current source and build receipt;
setup still requires the canonical artifact manifest, independent execution-boundary trust (D40),
fresh authorization and attempt budget (D39) and the existing runtime checks. The bundle is not any
of those inputs, nor a PASS for any live contract.

## Historical D34 bundles

The original v4.5.0 pair has a separate identifier,
`standalone-runtime-baseline-d34-v2`. Its daemon bytes are not established
as identical to the official v4.5.0 daemon. Preserve existing bundles and
qualification artifacts unchanged. Explicitly select this identifier to
review the historical pair:

```bash
python3 -B tools/e2e/v2/runtime_bundle.py verify --directory "$HISTORICAL_BUNDLE" \
  --baseline-id standalone-runtime-baseline-d34-v2
```

The same selector is available for `create` to package the original exact
bytes. The default verifier rejects a historical bundle. This option is for
preservation and inspection only; it does not switch the live profile setup
back to the old baseline. Replay historical qualification with the exact
recorded source and evidence. Do not publish owner-retained binaries without
separate authorization.

## Offline regression

```bash
PYTHONPATH=tools/e2e python3 -B -m unittest discover \
  -s tools/e2e/v2 -p 'test_runtime_bundle.py' -v
```

The tests use temporary fixture bytes with test-local expected hashes. They
exercise packaging, mocked release acquisition and rejection behavior; they
do not establish live interoperability or reproduce the release build.
