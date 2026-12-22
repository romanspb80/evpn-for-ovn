# Runtime dependencies and identity checks

Runtime images and tools are inputs to an isolated test, not proof of
interoperability or security. Use immutable identities and verify them before
starting a workload.

## Roles and authority

| Component | Role | Boundary |
|---|---|---|
| GoBGP | BGP sessions and EVPN RIB | Framework uses route APIs; an external provider remains the sole writer of managed peer configuration. |
| k8gobgp | Optional Kubernetes manager for a GoBGP speaker | Its local speaker/API identity must be verified; it is not the Framework route importer. |
| OVN/OVS | Network state and workload forwarding | Controller and OVS own the workload dataplane. |
| FRR | External test peer | Used only by bounded interoperability fixtures; not a replacement project control plane. |
| containerd `ctr` | Test/inspection input where a scenario requires it | Build or retrieve from an identified source and verify the binary hash before use. |

## Kernel Unix peer pidfd capability requirement (D31)

`SO_PEERPIDFD` was introduced upstream in Linux 6.5, but supported
distributions can backport it. The required contract is API behavior, not the
kernel release string: a connected `AF_UNIX/SOCK_STREAM` probe must succeed on
`getsockopt(SOL_SOCKET, SO_PEERPIDFD)` and return a valid pidfd descriptor
(`anon_inode:[pidfd]`).

| Profile | Required runtime check |
|---|---|
| Standalone Single-VTEP and Standalone Multi-VTEP (Node-Agent + attested GoBGP speaker) | Speaker continuity and trusted local Unix transport require the above `SO_PEERPIDFD` operation to succeed on the connected peer before mutating runtime state. |
| Kubernetes Multi-VTEP | Node-Agent Unix peer authentication and continuity boundaries require the same `SO_PEERPIDFD` operation; containerized probe evidence remains mandatory for accepted inventory/profile execution. |

`tools/e2e/peerpidfdprobe` executes this operation. A kernel that fails it is
unsupported for these profiles regardless of its release string. When a host
kernel is replaced to satisfy the contract, keep the previous kernel image
installed and bootable as the rollback path; rolling back disables these
profiles until the operation succeeds again.

## Speaker readiness and continuity semantics

GoBGP `GetBgp` does not populate `Global.Families`, so an empty list is not
evidence of EVPN capability. `SpeakerReadiness` accepts a populated list only if
it contains L2VPN EVPN; for an empty list it requires a successful
`GetTable(GLOBAL, L2VPN/EVPN)`. GoBGP v4.12.0 initializes local RIBs independently
of the startup family list; this probes table availability, not configured or
negotiated per-peer EVPN capability. Verify peer state and route exchange
separately. See the [Go regression record](../testing/publication-go-results.md).

Speaker continuity hashes `/proc/PID/exe` when the Unix peer is bound and reuses
that digest only while `stat(/proc/PID/exe)` still resolves to the same file
(device, inode, size, mtime, ctime) and that file was already older than two
seconds when hashed. Any exec transition, replacement or in-place change hashes
the current executable again, and the pinned peer PID, start time, boot ID,
pidfd and administrator pins are unchanged. This identity relies on kernel
timestamps; an actor able to set the system clock is outside this protection.

<a id="standalone-single-vtep-inputs"></a>

## Standalone profile inputs

Both Standalone profiles now select the official GoBGP v4.12.0 linux/amd64
daemon and CLI for the current Standalone baseline, with
`unix:///run/gobgp/gobgp.sock`. The client module is also v4.12.0.
The new baseline ID is `standalone-runtime-baseline-gobgp-v4.12.0-v1`.
The verified runtime input contract (D34) still requires exact byte identities in addition to manifest integrity:

| Input | SHA-256 or digest |
|---|---|
| `gobgpd` | `cb0cf8fcc7876f3194f5e20af976276581f8e2fad32b33e83039235b03efd898` |
| `gobgp` | `5b7f14a7c4f70ccb77f2e253ee95e002f30f2c94aa819b3251b9d34be618792c` |
| FRR (unchanged) | `sha256:e995beaa50fdc9edb35eadcfefa29b7f062cc06f2b812613789b68fa541554d2` |

The [portable runtime bundle](../testing/standalone-runtime-bundle.md)
can acquire and verify the exact public release or use a cached archive.
This pair was exercised in both accepted Standalone profiles in the
[three-profile functional qualification](../testing/functional-qualification-results.md).
A bundle does not replace the
canonical artifact manifest, independent execution-boundary trust records (D40) or independent runtime checks.

The previously exercised v4.5.0 pair is preserved as the **historical**
`standalone-runtime-baseline-d34-v2`:
`gobgpd` SHA-256
`ab1e08fc2ad787eeb5f6f98d42a7a4aca5c7be17ebf9359fb5fc36594b8dd35c`
and official CLI SHA-256
`5ab0e0cd921115226893497e221cdd7a896b2cae068870f4709fba878e838aec`.
The historical daemon has a separate owner-retained identity; do not identify
it with the official release daemon. Historical qualification is replayed with
the exact original source, inputs and evidence, not the new default baseline.

Standalone and the Kubernetes provider remain independently versioned.
See the [V2 guide](../../tests/e2e/v2/README.md) and
[historical engineering finding](../known-issues/engineering-findings.md#standalone-single-vtep-cli-alignment-and-engineering-run-6)
for readiness evidence and limits.

## Pinned provider input

The actual upstream is [purelb/k8gobgp](https://github.com/purelb/k8gobgp).
The selected v0.2.8 source is
[71b26cb8](https://github.com/purelb/k8gobgp/commit/71b26cb8ea5d48762c00f764e0204ce03e9b6e46);
its [module replacement](https://github.com/purelb/k8gobgp/blob/71b26cb8ea5d48762c00f764e0204ce03e9b6e46/go.mod)
uses [purelb/gobgp-netlink](https://github.com/purelb/gobgp-netlink)
v4.900.8 (user-facing v1.3.8 / daemon `PureLB-fork:01.03.08`, commit
`6b99046fdd0970fac50bc43f588640840798f4f9`). The current Framework Go
client is `osrg/gobgp/v4 v4.12.0`; neither it nor upstream `main` identifies
the selected fork's runtime. See [provider startup limitations](../known-issues/engineering-findings.md#pinned-provider-startup),
including the later stale-socket fix not contained in this pin.

The candidate example pins the k8gobgp image to:

```text
ghcr.io/purelb/k8gobgp@sha256:55da7e8c3d09fef10fc819203904acb84e43bce1011dde66031dad501e1185de
```

The expected image config ID required by the linux/amd64 fixture is:

```text
sha256:5210e18534979372154487954bad4fc00ad14758923b4ae058e6b0a5be10a7d0
```

After an image archive is loaded, pull the exact digest reference from its
registry and verify both that RepoDigest and the expected config ID. Docker
save/load does not reliably preserve repository digest aliases. Do not
substitute a mutable tag, another digest, or a matching config ID alone. The
[VM E2E helper](../testing/vm-e2e-lab.md) enforces this check after image
transfer.

The Framework GoBGP client module version and the daemon version are separate
inputs. Likewise, an image label or source revision is not a signed build
attestation. Record the actual runtime image ID, architecture, source/build
identity and test result for each supported scenario.

## FRR fixture inputs

The [shared FRR acceptance helper](../../tools/lib/cni-evpn-frr-interop-test.sh)
defines `FRR_IMAGE` (digest-qualified image) and `FRR_IMAGE_ID` (expected
linux/amd64 config ID), verifies them before use, and captures read-only
inspection with `vtysh`: `show version`, `show bgp l2vpn evpn summary`, and
`show bgp l2vpn evpn route detail`. The
[Containerlab coordinator](../../tools/e2e/containerlab.py)
defines the peer image used when rendering its run-owned lab topology.

These pins and diagnostics alone are not acceptance evidence. The bounded
FRR reference profiles passed in the [functional qualification](../testing/functional-qualification-results.md). Inspect the helper for maintained pins and commands; do not source
or execute it merely to read the constants. It is intended only for an
explicitly authorized disposable live test.

## Single-writer boundaries

In managed deployments, the provider owns global speaker identity, neighbors
and EVPN address-family configuration. The Framework manages only its
receipt-owned Type-2 paths. OVN/OVS owns workload forwarding; the selected
Netlink adapter manages only integration state that OVN/OVS consumes. Do not
enable competing provider Netlink writers or race legacy peer-management RPCs.

For the candidate, direct OVSDB route programming is maintenance/test-only.
See [network-state programming](integrations.md), [security requirements](../security/netlink-deployment-security-contract.md),
and [testing scope](../../TESTING_GUIDE.md).
