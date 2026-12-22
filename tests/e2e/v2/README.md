# EVPN-for-OVN E2E Test Suite V2

The common contract catalog and executable cases support two network use cases
and three deployment profiles. All three passed [three-profile functional qualification](../../../docs/testing/functional-qualification-results.md) (11, 15 and 17 contracts; 43/43) on the documented committed source. See the [actual log mapping](../../../docs/testing/functional-qualification-log-map.md).

For a user-facing path from the topology to a prepared lab, start with the
[E2E Quick Start](../../../docs/testing/quick-start.md). The
[final qualification checklist](../../../docs/testing/final-qualification.md)
distinguishes current execution capability from independent release acceptance.

| Use case | Deployment profile | CLI selector | Mandatory contracts |
| --- | --- | --- | ---: |
| Single-VTEP OVN-to-External EVPN Integration | Standalone Single-VTEP | `standalone-single-vtep` | 11 |
| Multi-VTEP OVN-to-External EVPN Integration | Standalone Multi-VTEP | `standalone-multi-vtep` | 15 |
| Multi-VTEP OVN-to-External EVPN Integration | Kubernetes Multi-VTEP | `kubernetes-multi-vtep` | 17 |

The semantic naming migration (D41) moved source terminology and new
runtime identities to permanent profile names while retaining the historical
verified runtime input pins (D34). New qualification
uses the separately pinned v4.12.0 Standalone baseline, with stable authorization
scopes and contract IDs. New evidence and resource identities follow the runtime
identity migration described below. Historical evidence is not rewritten.
The [test terminology reference](../../../docs/testing/terminology.md) maps
old names to permanent profiles and distinguishes legacy scenario keys from
V2 profile IDs. New resources must use semantic names.
The [profile sequence diagrams](../../../docs/testing/v2-profile-execution.md)
map actual operation boundaries to `V2_EVENT` JSON records. Use the read-only
`python3 -B tests/e2e/v2/show_events.py --color always --summary <console-log>`
viewer from the source root. Its output is never accepted as evidence.


| Directory | Responsibility |
| --- | --- |
| `core/` | Contract catalog, runner, reusable cases, workflow |
| `profiles/standalone_single_vtep/` | Single-VTEP expectations, adapter, topology, setup and cleanup |
| `profiles/standalone_multi_vtep/` | Multi-VTEP expectations, adapter, topology, setup and cleanup |
| `profiles/kubernetes_multi_vtep/` | Profile expectations, owned runtime, cases and guarded complete qualification |
| `infrastructure/` | Authorization, attempt budget, runtime helpers and common configuration mount |
| `evidence/` | Artifact provenance, raw packet replay and cleanup-time acceptance |
| `fixtures/` | Recorded and synthetic offline regression inputs |
| `unit/` | Offline harness and validation tests |

For the maintained [framework architecture and contract matrix](../../../docs/testing/test-suite-v2-framework.md) and [profile execution timelines, sizing and durations](../../../docs/testing/v2-profile-execution.md), see the testing documentation.

## Unified entrypoint

From the repository root:

```sh
python3 -B tests/e2e/v2/run.py --list-profiles
python3 -B tests/e2e/v2/run.py --unit
```

The CLI selects one deployment profile and one explicit phase (`setup`,
`baseline`, `execute`, `cleanup`). It delegates to the existing guarded phase
entrypoints. It does not create authorization, increase the attempt budget,
or deploy infrastructure implicitly. `--phase setup` requires the full owner
trust, artifact and disk inputs described below. `--phase execute` requires a
consumed authorization; `--phase cleanup` uses that same consumed receipt.
For example, after a separately authorized setup:

```sh
python3 -B tests/e2e/v2/run.py --profile standalone-single-vtep \
  --phase baseline --evidence /secure/private/evidence
```

`kubernetes-multi-vtep` uses `--phase run` for the whole guarded lifetime and
`--phase verify` for read-only independent replay. The split Standalone phases
are intentionally not Kubernetes entrypoints. Persisted profile IDs and
authorization scopes remain stable; new container/network names, capture
labels and evidence filenames use the semantic runtime identities. Prior evidence
archives are not rewritten. The common standalone configuration sources live
in `infrastructure/standalone_configs/` and are mounted under `/opt/evpn-e2e`.

<a id="kubernetes-multi-vtep--014d-foundation-historical"></a>

## Kubernetes Multi-VTEP — foundation (historical record 014D)

The profile keeps the existing runtime ID `operator-cni-multivtep-type2`.
C201 and C202 are mandatory prerequisites for cleanup-time acceptance. C201
requires the independently supplied deployment identity, current EvpnCore,
installation Lease, DaemonSet and exact agent/worker membership, published
inventory and committed worker inventory fences. Inventory reconciliation does
not imply runtime readiness: the inventory-mode `RuntimeReady=Unknown` is
intentional. C202 expects two worker endpoints and a distinct survivor on A;
withdrawal and restoration require durable CNI DEL/ADD acknowledgements, new
Pod/sandbox and NB/SB/OVS resource identities, and unchanged survivor/sibling
ownership. Raw namespace Pod lists, OVSDB tables and CNI journals are decoded
independently; a status-only result is insufficient.

At the foundation checkpoint, evidence validators and observation collectors
were an offline foundation, not a live Kubernetes adapter. At that checkpoint,
the setup identity producer, Kind/FRR provisioning, common C001–C104 adapters,
CNI lifecycle, packet replay and independent cleanup were pending; the CLI
and acceptance rejected Kubernetes execution/PASS. Later sections describe
the implemented guarded runtime and engineering verification. No historical manual FDB seeding is permitted
in the mandatory V2 execution path. The current regression inputs are synthetic.

## Standalone Single-VTEP topology

Topology:

* `ovn`: OVN NBDB/SBDB, northd, OVS, ovn-controller, standalone Node-Agent and
  one attested GoBGP speaker.
* `external`: FRR BGP peer, external VXLAN VTEP and one workload endpoint.
* One isolated Containerlab point-to-point underlay.

The external peer and VTEP are independently identified roles. The FRR
container is the peer/VTEP witness; it also creates the external workload
namespace. The OVN container creates the local workload namespace and a Linux
state-integration pair (`evpnbr1000` bridge + `evpnvx1000` VXLAN) used by
native OVN EVPN import reconciliation. The Linux state VXLAN is VNI `1000`,
local VTEP `198.18.10.2`, UDP destination port `60100`, attached only to
`evpnbr1000`, and has no static remote VTEP. It is not attached to `br-int`.

Native forwarding remains OVN-controlled: `ovn-controller` creates and owns a
separate OVS VXLAN tunnel on `br-int` (external ID `ovn-evpn-tunnel=true`) with
`local_ip=flow`, `remote_ip=flow`, `key=flow`, and UDP destination port
`4789`. The forwarding dataplane uses this controller-owned tunnel, while the
Linux bridge/VXLAN pair represents imported EVPN state.

Setup and functional verification treat native tunnel discovery as bounded
readiness. Missing controller-owned tunnel rows and pending ofport assignment
are transient, while malformed/ambiguous OVSDB observations, invalid required
tunnel options, non-empty Interface error, or non-`br-int` attachment are
fatal. Verification does not require the absence of an identically named Linux
netdevice.

OVN chassis binding readiness keeps empty or not-yet-ready observations
transient, but treats malformed row structures, invalid UUID atoms, ambiguous
identity, and failed OVN SB queries as fatal.

VNI `1000`, RT `64512:1000`, local VTEP `198.18.10.2`, remote VTEP
`198.18.10.4` and addresses are fixed in the source configs.

The OVN node also creates an independent survivor logical-port/workload pair:
`single-vtep-survivor`, MAC `02:00:00:fa:00:0b`, IP `10.100.1.11`. Withdrawal
changes the policy to the survivor-only endpoint set; it does not withdraw the
survivor route or its local traffic path.

Endpoint setup rejects existing namespace and interface names, reports
namespace creation errors, and verifies the namespace before moving a veth.
`topology.clab.yml` applies `security-opts: [apparmor=unconfined]` only to the
`ovn` and `external` nodes, because both execute `endpoint_netns.sh` and create
named endpoint namespaces. This is a disposable lab-scoped correction for
namespace creation denials; containers remain non-privileged, capabilities are
unchanged, and seccomp is not relaxed.

Production entrypoints used:

* Node-Agent (the OVN image executable name):
  `evpn_node_agent --mode=real-ovn-ovs --network-backend=linux-veth`
  `--standalone-evpn-export-config=/run/evpn-node-agent/single-vtep/runtime.json`
* Co-hosted remote import uses `--evpn-remote-config=...import.json`.
* GoBGP: `gobgpd -f /run/gobgp/gobgpd.yaml --api-hosts unix:///run/gobgp/gobgp.sock`.

Pinned OVN references used by this lab contract:

* `ovn/controller/encaps.c` (`is_evpn_tunnel_port`, `encaps_run`) for
  `ovn-evpn-vxlan-ports` parsing and controller-owned EVPN tunnel creation.
* `ovn/controller/evpn-binding.c` for EVPN tunnel selection by `dst_port` and
  `ovn-evpn-tunnel=true`.
* `ovn/northd/en-datapath-logical-switch.c` for
  `dynamic-routing-vni`/`dynamic-routing-bridge-ifname`/`dynamic-routing-vxlan-ifname`
  propagation.
* `ovn/controller/neighbor.c` + `ovn/controller/physical.c` for Linux bridge
  and VXLAN netdevice consumption of imported EVPN state.

This package does not build images or binaries. Prepare and independently
verify the OVN image, Node-Agent executable, GoBGP executable and digest-pinned
FRR image outside this package. The FRR image digest is in `topology.clab.yml`.
Supply absolute paths to the pinned GoBGP pair through the canonical manifest;
setup rejects missing or mismatched executables. Keep binaries outside the
immutable source tree.

Both Standalone profiles select the official GoBGP v4.12.0 linux/amd64 pair
for new qualification (`standalone-runtime-baseline-gobgp-v4.12.0-v1`).
Acceptance-oriented setup enforces exact D34 runtime inputs:
`gobgpd` SHA-256
`cb0cf8fcc7876f3194f5e20af976276581f8e2fad32b33e83039235b03efd898`,
`gobgp` SHA-256
`5b7f14a7c4f70ccb77f2e253ee95e002f30f2c94aa819b3251b9d34be618792c`, and
FRR digest `sha256:e995beaa50fdc9edb35eadcfefa29b7f062cc06f2b812613789b68fa541554d2`.
See [runtime dependencies](../../../docs/architecture/runtime-dependencies.md#standalone-single-vtep-inputs)
and the [public release bundle workflow](../../../docs/testing/standalone-runtime-bundle.md).
These are the current pinned inputs, not evidence of live qualification.
The historical v4.5.0 pair and earlier evidence remain bound to the exact
original source and historical D34 baseline. The Kubernetes provider is
independently pinned and unchanged.

The VM kernel must pass the `getsockopt(SOL_SOCKET, SO_PEERPIDFD)` capability
check on a connected `AF_UNIX/SOCK_STREAM` socket (`tools/e2e/peerpidfdprobe`)
before setup; see the
[kernel capability requirement](../../../docs/architecture/runtime-dependencies.md#kernel-unix-peer-pidfd-capability-requirement-d31).

Packet capture prerequisites are VM-side only. The standalone functional test
executes `/usr/bin/tcpdump` from the disposable VM with
`sudo -n /bin/sh -ec 'exec 3</proc/<owned-pid>/ns/net; nsenter --net=/proc/self/fd/3 -- ...'`
after ownership/PID/namespace identity verification. Capture uses
`tcpdump -w -` and writes into pre-opened private evidence files (`0600`) from
the test runner. Required VM tools are `/usr/bin/tcpdump`, `/usr/bin/nsenter`,
and `/usr/bin/timeout` (if capture timeout is hit). The pinned OVN/FRR images
are not required to contain `tcpdump`.

GoBGP session readiness is observed against
`unix:///run/gobgp/gobgp.sock` with structured `gobgp neighbor -j` output for
the exact expected peer (`198.18.10.4`) and established session state.
Engineering Run #6 passed that gate as inferred from the executed setup
control flow, then failed on an unrelated shell variable; the raw neighbor
JSON was not independently preserved. This is a historical readiness observation, not the later bounded
Standalone Single-VTEP qualification or final functional acceptance.

The setup is not a complete automated disposable-VM authorization and
execution workflow. The external provisioner must
independently supply a disposable host and private authorization JSON.
`hostIdentity` is a SHA-256 of `/etc/machine-id`, `bootIdentity` is
`/proc/sys/kernel/random/boot_id`, `dockerDaemonIdentity` is the local Docker
daemon ID, and `runID`/scope/expiration/nonce/lease remain owner supplied.
Matching a machine ID alone does not prove disposability.

Setup also requires `--min-free-bytes OWNER_APPROVED_NUMBER`. It performs no
package installation, module loading or Docker pruning.

Artifact input must follow the canonical contract consumed by `setup.sh`.
Use the [canonical manifest producer in the Quick Start](../../../docs/testing/quick-start.md#standalone-artifact-and-campaign-preparation)
to create a private manifest from the actual owner-pinned source, image,
receipt and executable identities. Do not pass the verifier output record as
setup input. The Quick Start contains the maintained shell command; the
CLI schema is defined in `evidence/artifact_input_manifest.py`.

## Mutating commands

These commands require separate owner approval and a prepared, disposable
environment. A complete independently attested disposable-VM automation
workflow and general authorization service remain pending (historical
VM-C design, D01/D02); these entrypoints do not establish that capability.

```sh
tests/e2e/v2/profiles/standalone_single_vtep/setup.sh \
  --authorization /secure/private/single-vtep.json \
  --evidence /secure/private/single-vtep-evidence \
  --min-free-bytes "$OWNER_APPROVED_MIN_FREE_BYTES" \
  --execution-boundary-baseline /secure/private/single-vtep-execution-boundary-baseline.json \
  --independent-guest-verification /secure/private/single-vtep-independent-domain-guest-verification.json \
  --artifacts /secure/private/single-vtep-artifacts.json

tests/e2e/v2/profiles/standalone_single_vtep/adapter.py \
  --evidence /secure/private/single-vtep-evidence

tests/e2e/v2/profiles/standalone_single_vtep/adapter.py \
  --execute \
  --authorization /secure/private/single-vtep.json.consumed \
  --evidence /secure/private/single-vtep-evidence

tests/e2e/v2/profiles/standalone_single_vtep/cleanup.sh \
  --authorization /secure/private/single-vtep.json.consumed \
  --evidence /secure/private/single-vtep-evidence
```

`setup.sh` fails closed without its private authorization file and requires
matching boot and Docker daemon identities. It consumes the authorization by
an atomic rename. This is manual safety support, not a complete disposable-VM authorization boundary.
The test executes exact policy revision withdrawal/re-add only with
`--execute` and the private authorization. Cleanup targets the exact
`evpn-standalone-single-vtep` topology and requires an ownership receipt. Cleanup writes
independent cleanup evidence even when `standalone-single-vtep-result.json` is missing or
invalid; only complete functional execution is promotable to `PASS`.

When setup fails after ownership reservation, bounded startup diagnostics are
captured before cleanup under `startup-diagnostics/` in the evidence directory.
The capture records process classifications, PID observations, executable
identity checks, startup logs, GoBGP readiness JSON, and bounded OVN/OVS/Linux
state snapshots, while preserving the original setup failure exit status.
Before Node-Agent startup, setup also records trusted administrative input
metadata in `speaker-provisioning-metadata.json` and
`trusted-admin-prestart-metadata.json` (path, file type, UID/GID, mode, SHA256
and validation result) without exposing file contents.

To report one-use authorization state without reopening an already consumed
authorization path, use:

```sh
tests/e2e/v2/infrastructure/authorization_state.py \
  --authorization /secure/private/single-vtep.json \
  --consumed /secure/private/single-vtep.json.consumed
```

`authorization_state.py` outputs a machine-readable
`standalone-authorization-state-v1` report with `state`
(`original-only`, `consumed-only`, `both-present`, `both-absent`), per-file
historical validation, strict active validation for the original receipt only,
recorded identity fields, and current runtime identity observations. Historical
inspection never authorizes execution.

## Common standalone framework boundary (Standalone Single-VTEP + Standalone Multi-VTEP)

The standalone profiles share one execution/security/provenance boundary:

* `context.py`: host/boot/daemon authorization validation and exclusive lease.
* `execution_boundary_gate.py`: D40 fail-closed baseline + independent
  libvirt/SSH verification gate, Docker target validation and post-artifact
  guest free-space checks.
* `attempt_budget.py`: campaign-scoped D39 attempt reservation with atomic
  ledger updates, strict one-use/run binding, free-space enforcement and
  profile/scope authorization checks.
* `artifact_input_manifest.py` + `tools/e2e/v2/artifacts.py`: canonical
  runtime artifact input/verification contract, including D34 baseline checks.
* `suite_contracts.py`: authoritative D35 contract catalog and profile
  applicability matrix.
* `suite_runner.py`: common contract resolver/executor plus D38 semantic
  evidence validator.
* `suite_cases.py`: common executable Standalone Single-VTEP/Standalone Multi-VTEP product test case
  implementations and shared observation validators.
* `suite_execution.py`: shared executable-case wiring that binds profile
  infrastructure operations to common suite contracts.
* `suite_acceptance.py`: shared cleanup-time acceptance update using the common
  validator.
* `runtime_controller.sh`: trusted administrative file provisioning/validation,
  runtime directory safety, OVN state readiness helpers and ownership-scoped
  capture diagnostics primitives.
* ownership receipts (`standalone-single-vtep-ownership.json`, `standalone-multi-vtep-ownership.json`) and
  independent cleanup inventory verification before and after teardown.

Profile-specific scripts keep topology and deployment operations profile-specific,
while equivalent contract execution and acceptance semantics delegate to the
shared suite components above.

Attempt-budget trust boundary (D39): local reservation enforcement protects
against accidental budget reset and concurrent reservation races when all
entrypoints use the same owner-authorized ledger path. It does not claim to
prevent deliberate bypass by an unrestricted privileged administrator.

Campaign budget initialization is explicit and separate from setup execution:
`attempt_budget.py init` creates/attests the authoritative ledger and campaign
anchor once; `attempt_budget.py reserve` refuses missing or replaced ledgers
and never creates them implicitly.

Default Gateway EVPN extended-community semantics remain unsupported by the
product contract (D36). Both Standalone FRR profiles retain ordinary workload
Type-2 EVPN advertisement (`advertise-all-vni`), explicitly disable
`advertise-default-gw` and `advertise-svi-ip`, and read back the running FRR
configuration before starting the Node Agents. Setup fails if the readback
cannot be obtained, lacks `advertise-all-vni`, or still enables either
out-of-scope advertisement. The raw `frr-running-config.txt` is retained in
the attempt evidence; `EXTERNAL_FRR_WORKLOAD_TYPE2_SCOPE_VERIFIED` is a
configuration check, not proof of route import or forwarding. Kubernetes uses
the existing workload-only FRR example configuration (without either
advertisement). See the [external FRR advertisement-scope finding](../../../docs/known-issues/engineering-findings.md#014f4-external-frr-advertisement-scope)
for the failed run and verification boundary.

## Standalone Multi-VTEP profile

Multi-VTEP entrypoints in `profiles/standalone_multi_vtep/` use a dedicated topology and authorization
scope (`standalone-multivtep-type2`) with two OVN chassis (`ovn-a`, `ovn-b`)
using the OVN control plane and one external EVPN node:

```sh
tests/e2e/v2/profiles/standalone_multi_vtep/setup.sh \
  --authorization /secure/private/multi-vtep.json \
  --evidence /secure/private/multi-vtep-evidence \
  --min-free-bytes "$OWNER_APPROVED_MIN_FREE_BYTES" \
  --execution-boundary-baseline /secure/private/multi-vtep-execution-boundary-baseline.json \
  --independent-guest-verification /secure/private/multi-vtep-independent-domain-guest-verification.json \
  --artifacts /secure/private/multi-vtep-artifacts.json

tests/e2e/v2/profiles/standalone_multi_vtep/adapter.py \
  --evidence /secure/private/multi-vtep-evidence

tests/e2e/v2/profiles/standalone_multi_vtep/adapter.py \
  --execute \
  --authorization /secure/private/multi-vtep.json.consumed \
  --evidence /secure/private/multi-vtep-evidence

tests/e2e/v2/profiles/standalone_multi_vtep/cleanup.sh \
  --authorization /secure/private/multi-vtep.json.consumed \
  --evidence /secure/private/multi-vtep-evidence
```

## Offline verification

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B tests/e2e/v2/run.py --unit
bash -n tests/e2e/v2/profiles/standalone_single_vtep/setup.sh \
  tests/e2e/v2/profiles/standalone_single_vtep/cleanup.sh \
  tests/e2e/v2/profiles/standalone_multi_vtep/setup.sh \
  tests/e2e/v2/profiles/standalone_multi_vtep/cleanup.sh
python3 -B - <<'PY'
from pathlib import Path

for relative in (
    "tests/e2e/v2/profiles/standalone_single_vtep/adapter.py",
    "tests/e2e/v2/profiles/standalone_multi_vtep/adapter.py",
    "tests/e2e/v2/unit/test_observations.py",
    "tests/e2e/v2/evidence/artifact_input_manifest.py",
    "tests/e2e/v2/infrastructure/attempt_budget.py",
    "tests/e2e/v2/core/suite_contracts.py",
    "tests/e2e/v2/core/suite_runner.py",
    "tests/e2e/v2/core/suite_execution.py",
    "tests/e2e/v2/evidence/suite_acceptance.py",
    "tests/e2e/v2/infrastructure/process_observer.py",
    "tests/e2e/v2/infrastructure/startup_diagnostics.py",
    "tests/e2e/v2/infrastructure/authorization_state.py",
):
    source = Path(relative).read_text(encoding="utf-8")
    compile(source, relative, "exec")
PY
python3 -B -c 'import yaml; yaml.safe_load(open("tests/e2e/v2/profiles/standalone_single_vtep/topology.clab.yml"))'
python3 -B -c 'import yaml; yaml.safe_load(open("tests/e2e/v2/profiles/standalone_multi_vtep/topology.clab.yml"))'
```

Owner execution-boundary trust inputs (D40): install the baseline and independently observed libvirt/SSH verification JSON manually in a root-owned, non-group/world-writable directory (for example `/etc/evpn-for-ovn/`), mode 0600. Do not generate these from the campaign runtime. The setup CLI requires root-owned, non-symlink trust paths and rejects non-local Docker targets. This cooperative guard does not protect against unrestricted root deliberately replacing trust inputs. The guest disk floor is 80 GiB even if a lower CLI value is supplied.

The following development subsections (historical campaign 014D) are checkpoints, not
current CLI restrictions. The maintained Kubernetes entrypoint is the
[guarded qualification entrypoint](#guarded-kubernetes-qualification-entrypoint);
the functional qualification result is recorded in the [qualification results](../../../docs/testing/functional-qualification-results.md).

### Kubernetes pinned inputs (014D)

Before any Kubernetes live campaign, obtain the exact linux/amd64 Kind node
and PureLB provider images recorded in `docs/testing/vm-e2e-lab.md`, and the
pinned Multus archive. `infrastructure/kubernetes_inputs.py` validates both
repository digests and image config IDs, rehashes the extracted `ctr` and
`gobgpd` and checks the existing FRR and OVN image identities. The binaries
are copied from stopped, exactly identified temporary containers; they are
never executed during input preparation. The input receipt is not a live
acceptance or an authorization. The later runtime adapter must revalidate
inputs, check `ctr` against the actual worker containerd and probe the agent's
actual SO_PEERPIDFD capability. The 80 GiB disk floor remains mandatory;
preparation does not authorize creation of a cluster or lower that floor.

### Kubernetes case-adapter integration (014D.3a)

The Kubernetes profile defines three workload roles (`a`, `b`, `survivor-a`),
not a dictionary indexed by worker name. `workload_objects()` produces
create-only NAD/Pod manifests; the selected Pod may be removed only using a
server-side UID precondition. Its existing NAD must be validated before Pod
recreation. These are specifications, not live API operations.

`KubernetesCaseAdapter` supplies C201/C202 collection and phase-bound CNI
observations. Its caller must provide independently authorized, owned runtime
command primitives and a guard that rechecks D40/ownership. Each observation
is validated against the setup identity artifact, and raw CNI phases are
retained even on semantic failure. The common runner now dispatches both
Kubernetes case IDs and reopens their evidence artifacts; the same validators
are used by the archived readers. Attempt-budget policy recognizes the exact
Kubernetes scope, without authorizing any deployment.

The control-plane expectations use the IPv4 RD configured by the Kubernetes
FRR template, not the Standalone Type-0 RD. This is a partial implementation:
Kind provisioning, guarded mutation transport, common network forwarding
and recovery integration, and independent cleanup are not implemented here.
The Kubernetes CLI and final acceptance remain fail-closed. No new live
attempt is authorized by this change.

### Kubernetes Multi-VTEP forwarding integration (014D.3b development)

The shared forwarding phase engine now accepts explicit Kubernetes phase
context. The byte-level VXLAN/Geneve replay is shared with Standalone Multi-VTEP;
Kubernetes has independent topology/ownership expectations. The deployment
identity must include each worker's setup-observed `geneveIP` (Kind Node
InternalIPv4), which must differ from the EVPN VTEP. The raw per-phase context
includes Node, SB Chassis/Encap, Port_Binding and Datapath_Binding observations
bound to the previously validated CNI phase. Recreated Pod LSP and binding
identities must be derived from the new Pod UID. The withdrawn phase includes
external connectivity of the survivor on worker A as well as worker B.

The original Ethernet PCAPs are reopened independently. Context, phase/run,
packet/ICMP attribution and exact native tunnel counter coverage are validated.
The UUID fields in packet observations remain `unqualified`; SB UUIDs are
observed separately, not read from the wire. All five capture vantage types
are profile-defined (two worker VXLAN, one external VXLAN, two worker Geneve);
the recovery window needs only the VXLAN vantages.

This is an offline-verified development checkpoint, not a live Kubernetes
runner. Guarded provisioning, concrete capture/traffic/mutation transports,
owned-state/lifecycle/restart semantics, and independent cleanup/final
acceptance are still required. Kubernetes CLI execution remains disabled.

### Multi-VTEP lifecycle and recovery parity (014D development)

Kubernetes uses `execute_common_lifecycle_test()` with actual CNI ADD/DEL
identities, rather than fabricated Standalone policy revisions and attachment
generations. The role `a` remains stable but the Pod UID, sandbox, LSP and
export path identity must be replaced. The withdrawn CNI journal must contain
the original durable DEL receipt, and the deleted NB/SB/OVS resources must be
absent before the next ADD is permitted. The common lifecycle payload binds
all three phase-specific CNI identities to export and ownership path receipts.
Both live-case and archived readers include the original phase PCAPs and raw
CNI/forwarding context in their evidence manifest.

The Kubernetes owned-state query adapter uses the existing common observer,
reading the worker's real exporter/importer configurations and journal mounts,
OVS queries in the runtime container, and SB queries at the central service.
The recovery validator uses restored CNI endpoint IDs, Node/installation and
chassis identity, the existing pinned GoBGP binary and the common freshness,
process and import continuity checks. It requires a newly collected raw CNI
snapshot after restart, not merely a repetition of prior PASS fields.

This change supplies common semantic and query-adapter integration. It does
not yet supply the independently guarded provisioning, actual Kubernetes API
mutation and capture transports, restart driver or verified cleanup/acceptance.
The live CLI remains disabled. Synthetic parity tests are not live evidence.

### 014D.3 runtime primitives after R10 (development)

The 014D Kubernetes Multi-VTEP R10 engineering smoke passed all six unseeded ICMP paths
and independently checked Docker/Kind cleanup. It is not V2 acceptance.
The external FRR/Linux fixture must enable `neigh_suppress` on the owned
VXLAN bridge port; verify its readback against the VNI, port and bridge
identity. Zebra must install the MAC/IP bindings dynamically from Type-2.
The fixture does not require worker IMET routes for the tested known-IPv4
MAC/IP endpoints; this does not establish general BUM replication support.
Do not call the legacy `seed_forwarding_state()` or add static ARP/FDB/flood
entries in the V2 profile.

The inventory central readiness probe preserves the NB/SB queries while using
R10's 10-second period and timeout. `infrastructure/kubernetes_health.py`
requires the setup-bound central Pod and Service identities, exact ready
Endpoints/EndpointSlice, worker TCP reachability and (after identity discovery)
both an IPv4 Service Chassis query and a Go/libovsdb SELECT through the DNS
Service name. A direct Pod-IP query cannot substitute for the Service checks.
`tools/e2e/sbdbprobe` retains the C5b probe source and tests; build and hash it
against the exact authorized new source archive, with the pinned Go toolchain
and module selection. The old R10 binary/receipt cannot establish provenance
for a changed archive. The guarded runtime must supply the exact owned Pod
stdin transport and independently pinned receipt.

`KubernetesCaseAdapter.execute_forwarding_phase()` calls the shared phase
engine and reopens its saved evidence. The Kubernetes transport resolves
VXLAN and Geneve interfaces from independent setup addresses and the current
owned container identities; no host or `any` capture. It uses the common
bounded capture runtime with exclusive private outputs and a stdout pipe,
waits for readiness and allows a short drain interval before termination.
Kubernetes Multi-VTEP V2 R1 exposed the standalone 45-second capture ceiling during serial
identity-guarded traffic paths. Kubernetes uses a bounded 600-second ceiling
per capture; standalone retains 45 seconds. The 8 MiB file limit, early-exit
failure, exact ownership checks, and campaign deadline remain enforced.
The phase validator hashes the raw tcpdump logs and PCAPs, rechecks capture
statistics against the record count, rejects kernel drops, and replays packet
attribution. Existing shared ICMP correlation semantics remain unchanged;
this is not a new guarantee that every ping packet is recorded. Runtime
transport tests use mocks or local binary subprocesses, not a live Kind lab.

This checkpoint leaves the Kubernetes CLI disabled: independently authorized
provisioning with three CNI workload roles, concrete Pod UID-preconditioned
mutation, restart/continuity driver, image transfer and provenance wiring,
resource monitoring and independent final cleanup/acceptance still have to
be integrated before a new V2 live campaign. Do not treat successful smoke
logs or these offline tests as PASS for the 17 mandatory contracts.

### Kubernetes runtime integration checkpoint (014D.3b, offline)

The owned runtime transport, D39 reservation revalidation, deployment identity,
create-response Pod UID binding, UID-preconditioned CNI deletion, native Type-2
RIB decoder, and Kind bridge ownership/cleanup primitives are available for
integration. These components do not themselves authorize or execute a complete
live campaign. The native RIB decoder does not establish BGP peer readiness;
that requires an independent observation against the pinned speaker. Cleanup
observation is not persisted acceptance and cannot substitute for C010/C011.
The Kubernetes CLI stays disabled pending the complete guarded phase driver,
restart/recovery, cross-process cleanup authority and independent replay.
No R10 smoke evidence is promoted to V2 contract acceptance.

### Kubernetes authenticated speaker observation (014D.3c, offline integration)

The `type2rib` test helper retains its default read-only Type-2 snapshot mode
and adds an exact `-peer` ListPeer query. Both modes bind the Unix peer to the
attested PID/start ticks, root UID and a live `SO_PEERPIDFD`; no fallback or
reconnect to a replacement speaker is permitted. The Kubernetes speaker
adapter requires a same-source helper digest and independently rendered
provider configuration; verifies them before and after each RPC; and stores
both native exporter statuses and the projected, non-secret RPC response.
The receipt validator can replay these observations against the independent
setup pins. A disabled or missing EVPN family cannot be inferred as enabled.
This component does not activate the profile or replace lifecycle, recovery,
independent cleanup, or final suite acceptance validation. The new Go helper
must be rebuilt and verified in the supported Go/kernel environment.

### Kubernetes lifecycle and restart adapters (014D.3c, offline integration)

`LifecycleRuntime` correlates the current independently collected CNI phase
with both native exporter statuses, checksummed durable export journals and
GoBGP/FRR observations. It uses the common lifecycle adapter with UID-bound
Pod DEL and create-only restoration. A withdrawn MAC must be absent from both
speaker RIBs and the FRR RIB, including MAC-only entries. A surviving endpoint
must retain its path UUID. Raw journal records are retained, and journal domain,
incarnation and sequence must not regress during the same speaker lifetime.

`AgentRestartTransport` binds the agent DaemonSet, Pod UID, CRI container ID,
containerd task, host PID/start ticks, executable digest and boot identity. It
requests one server-side UID-preconditioned Pod deletion, observes the new
agent, requires the old task/process to disappear, and checks the sibling's
identity. `RecoveryRuntime` supplies the common recovery engine with fresh
export/import status, positive SO_PEERPIDFD probes, CNI and forwarding
observations. The helper is deliberately not a speaker restart mechanism.

These are offline-tested adapter components, not a live-qualified profile.
The final driver must still supply independently verified build and setup
pins, register original native observations in acceptance evidence, implement
cross-process cleanup authorization and replay, and connect the complete
profile to the unified runner. Do not execute a standalone component against
a live cluster or promote R10 smoke evidence to formal V2 acceptance.

### Kubernetes common workflow assembly (014D.3d)

`profiles/kubernetes_multi_vtep/workflow.py` binds the authenticated speaker,
owned-state, forwarding, lifecycle, recovery, Operator and CNI observations
to the shared executable case callbacks. It checks same-source executable
pins and requires the independently verified artifact inputs before CNI ADD.
The caller must supply a reserved, provisioned and independently attested
runtime. The common engine reuses the already validated active control-plane
observation for Kubernetes instead of overwriting its exclusive evidence file.

The Kubernetes Multi-VTEP cleanup guard revalidates the existing reservation in the final
cleanup interval, without the engineering disk floor or engineering-window
check. Overall authorization expiry, D40 execution boundary and exact resource
ownership remain mandatory. It does not authorize any setup or workload
mutation. The ownership receipt records the exact Kind bridge, topology and
kubeconfig digests and initial inventory. Unrecorded resources are preserved.

This is the execute-stage assembly, not a complete launch command. A guarded
setup-to-cleanup driver, independent reopening of the cleanup receipt and
native acceptance evidence validation remain required. The Kubernetes CLI
remains disabled; neither callback completion nor inventory cleanup establishes
formal acceptance of the 17 mandatory contracts.

### Kubernetes external workload retention during lifecycle engineering

The external Linux bridge `br1000` in the run-owned FRR container uses a
bounded 7200-second dynamic MAC ageing interval, longer than the 105-minute
engineering window. This isolates the selected Kubernetes endpoint withdrawal
from unrelated external workload idle expiry during slow guarded observations.
Learning stays enabled, and no FDB/ARP entries are manually seeded. The
configuration and exact readback are recorded; FRR RIB observations retain
separate read-only bridge, FDB, neighbor and Zebra snapshots. This is a lab
fixture policy, not a production requirement or an ageing/convergence test.
The R4 archive establishes external route absence, not the cause of ageing;
that hypothesis requires live verification of the original local learning state.

### Kubernetes independent cleanup witnesses (014D.4a)

The R5 functional checkpoint established the fifteen non-finalization
contracts. It did not qualify C010 or C011. To prepare independent cleanup
replay, a future guarded driver may opt in to `LabCleanup`'s
`independent_source_sha256` argument, supplying the verified source archive
digest. The guard reopens the consumed D39 reservation and D40 trust inputs;
it does not create an attempt or renew the authorization. The witness records
are `k8s-cleanup-binding.json`, `k8s-cleanup-pre-destroy.json`, and
`k8s-cleanup-post-destroy.json`, in addition to the setup ownership and
baseline/final inventory records. Pre-destroy verification checks the full
Docker/Kind inventory, both bridge identities, volume attribution to owned
containers, topology and kubeconfig digests, lease and run-image identity.
Unknown or changed resources prevent teardown rather than authorizing a
broader deletion. Post-destroy observations check the exact baseline inventory,
released lease, removed run image tag, preserved shared tags and guest-host
OVN/OVS inventory. The intentionally retained base/build cache is not claimed
to have been removed.

`evidence.kubernetes_cleanup.replay()` independently reopens the required
records and validates them against binding, ownership and host baseline pins
supplied by the trusted caller. It must not be used to manufacture missing
historical witnesses or infer authenticity from self-supplied records. The
full acceptance finalizer must still bind the pins to the verified campaign
and build/source evidence, preserve all original records, replay functional
contracts, and finalize only after teardown. No profile activation, automatic
retry, cross-process teardown authorization or C010/C011 PASS is introduced
by this component. The existing R5 driver remains unchanged.
### Kubernetes independent functional replay (014D.4b)

`evidence.kubernetes_acceptance` reopens the original functional suite and
its independently pinned files, runs the shared contract validators, replays
all five forwarding phases (including the pre-DEL survivor condition), and
re-decodes the 32 ordered speaker queries across six control-plane phases.
The original GoBGP/FRR responses are compared with the common route checks;
provider configuration, helper digest, worker identities, and the external
container identity must come from verified setup, not the queried status.
The two recovery-specific session witnesses and speaker continuity across
phases are checked. Import-status projections remain pinned phase evidence.
The caller may opt in to `execute_cases(..., prepare_finalization=True)` to
persist setup pins before workloads and seal the originals after successful
execution. The seal is also returned to the caller in memory. It must be
anchored independently by the guarded driver; a self-supplied archived seal
is not an authentication mechanism.

`replay_for_finalization()` joins functional replay with the independent
cleanup witness replay and checks the common source/run/ownership and temporal
binding. It produces eligibility, not a C011 PASS or an authorization. The
remaining integration must anchor the seal to the reserved attempt and
verified artifacts, collect all required original files (including
`restart.json`), and invoke finalization after teardown. The existing CLI and
unconditional Kubernetes final-acceptance blocker remain unchanged.

### Kubernetes post-teardown verification (014D.4c)

The guarded engineering launcher reserves a single attempt and holds independent
setup pins before creating workloads. It seals original execution evidence and
build receipts before teardown; C010/C011 remain `NOT_EXECUTED` in that original
suite. The cleanup collector records and checks exact owned inventory before
teardown and exact baseline inventory after teardown. Only the pinned replay of
all mandatory functional contracts and cleanup witnesses can publish a separate
`k8s-final-acceptance.json`. The original `suite-evidence-v1.json` is not rewritten.

Offline verification does not create resources, consume an attempt, extend
an authorization or trust a self-reported cleanup status. Use an owner-private
extraction of the complete exported evidence and the two independently retained
SHA256 values printed by the guarded launcher:

```sh
python3 -B tests/e2e/v2/run.py --profile kubernetes-multi-vtep --phase verify \
  --evidence /absolute/path/to/extracted-evidence \
  --anchor-sha256 "$PRE_TEARDOWN_ANCHOR_SHA256" \
  --cleanup-sha256 "$POST_TEARDOWN_SEAL_SHA256"
```

This mode is read-only and returns nonzero if any input is missing, altered or
semantically invalid. Hashes are local provenance pins, not digital signatures;
retain them independently of the archived evidence. The generic standalone
phase CLI is not a Kubernetes provisioning or cleanup entrypoint. The 014D owner launcher was the accepted execution entrypoint; the new
repository-owned qualification entrypoint below requires a separate integration
qualification.
A successful engineering snapshot does not constitute final committed-source
release qualification across the three profiles.


### Guarded Kubernetes qualification entrypoint

The permanent runner reuses the accepted functional cases and independent
post-teardown replay. It requires a single in-process ownership lifetime for
setup, execution and cleanup. It does not initialize attempt-budget campaigns (D39), generate
owner authorizations, transfer archives via SSH or provision VMs. The owner
supplies these separately; host replay is still mandatory after export.

From the independently attested disposable guest, using the extracted source
archive (not a dirty Git checkout):

```sh
python3 -B tests/e2e/v2/run.py --profile kubernetes-multi-vtep --phase run \
  --plan /absolute/private/workspace/qualification-plan.json \
  --plan-sha256 "$OWNER_PLAN_SHA256"
```

The workspace must be a fresh mode-0700 child of the independently
attested authorization root, owned by the executing guest user. It contains `source/`, `source.tar`,
`source-provenance.json`, `network-baseline.json`, the distinct private
`artifact-preparation-boundary.json` and `authorization.json` receipts, and an
already initialized unused one-attempt ledger, its lock, campaign anchor and
binding. The source receipt may describe a committed archive or an explicit
engineering snapshot. The final qualification must use committed source.

The plan is a mode-0600 JSON object with exactly these fields (SHA256 pins
must be provided independently by the owner, not inferred from run output):

| Fields | Meaning |
| --- | --- |
| `schema` | `kubernetes-qualification-plan-v1` |
| `runIdentity`, `sourceCommit`, `sourceArchiveSHA256`, `sourceProvenanceSHA256` | Run and immutable source pins |
| `preparedInputsDirectory`, `preparedInputsReceiptSHA256` | Existing verified image and executable inputs |
| `executionBoundaryBaseline`, `executionBoundaryBaselineSHA256` | Root-owned execution-boundary baseline (D40) |
| `independentGuestVerification`, `independentGuestVerificationSHA256` | Independent domain-to-guest identity |
| `networkBaselineSHA256` | Pin of the exact three initial Docker network ID/name rows |
| `preparationAuthorizationSHA256`, `authorizationSHA256` | Distinct preparation and one-use live authorization pins |

Before preparation the runner checks the actual SO_PEERPIDFD capability,
Verified execution-boundary guest identity and local Docker target (D40), exact baseline inventory, unused
campaign, owner pins and 110-GiB free-space floor. The preparation does not
reserve an attempt. Before deploying anything it rechecks the owner inputs
and reserves exactly one attempt with the existing attempt-budget API (D39). The reserved
lifetime uses the 80-GiB runtime floor and a bounded engineering interval
(no more than 104 minutes, with a reserved cleanup tail). The runner cannot
renew expired authorization or recreate a missing ledger.

`V2_FINALIZATION_ANCHOR` and `V2_FINALIZATION_CLEANUP` are retained by the
owner outside the guest. The full qualification uses the same C010/C011
semantic replay as `--phase verify`; a host-side replay of exported originals
remains required. The source-specific image tag is unique per run, while
Docker build layers are cached. Base images are not pruned. The owner envelope
for preparing the workspace and exporting evidence remains separate from the
repository-owned runtime. The new CLI path requires live integration verification
before release; historical accepted snapshots and evidence are unchanged.

### Owner-side committed-source preparation and evidence transport

`infrastructure/kubernetes_owner.py` is the permanent owner envelope for
Kubernetes Multi-VTEP. It does not contain a second live driver. It does not
select or create a VM, issue or renew authorizations, initialize an attempt
campaign, alter execution-boundary trust (D40), install packages, or retry a run. Those remain
separate explicit owner actions. This path requires live integration
qualification; the historical R6 acceptance is not transferred to new code.

On the physical host, from the repository root, select the exact commit and
create a fresh private output directory. The archive excludes dirty working
files and untracked files. A committed-source archive is not a canonical
engineering overlay snapshot.

```sh
umask 077
COMMIT=$(git rev-parse HEAD)
SOURCE_OUT=$(mktemp -d)
python3 -B tests/e2e/v2/infrastructure/kubernetes_owner.py archive-source \
  --repo "$PWD" --commit "$COMMIT" --output "$SOURCE_OUT"
SOURCE_SHA=$(sha256sum "$SOURCE_OUT/source.tar" | cut -d' ' -f1)
```

Before `launch`, the owner independently verifies the libvirt domain-to-guest
SSH mapping, confirms the correct running disposable VM, retains the exact
SSH configuration and inactive domain XML with their SHA256 pins, and
prepares the existing execution-boundary baseline (D40), independent verification, prepared inputs,
network baseline, separate preparation/live authorizations and unused attempt-budget (D39)
campaign. The fresh mode-0700 guest workspace must already contain the
owner-pinned `qualification-plan.json`, `source-provenance.json` generated
above (mode 0600), and the other inputs from the plan table. It must **not**
contain `source.tar`, `source/` or a partial source transfer. The plan pin is
retained on the host. A separately installed trusted copy of the exact selected
commit's V2 and `tools/e2e` trees must be available to the guest as the owner
toolkit; it is distinct from the fresh execution source directory. Use an
archive extraction without `.pyc`, untracked files or mutable build output.
The host independently checks the toolkit files against the selected commit
before each remote entrypoint is imported. Provisioning and initially staging
these owner inputs/toolkit are not performed by the envelope.

The host command below assumes these owner inputs exist and uses the pinned
SSH alias from the independently verified configuration, not a discovered
target. `DOMAIN_XML_SHA256` is the hash of the exact bytes from
`LC_ALL=C virsh -c qemu:///system dumpxml "$DOMAIN_UUID" --inactive`
retained during independent owner verification. Do not generate replacement
pins simply because a check fails. `GUEST_TOOLKIT` is the absolute guest path
to the trusted `tests/e2e/v2/infrastructure/kubernetes_owner.py`;
`GUEST_PLAN` is the absolute path to the fresh workspace plan.

```sh
OUT=$(mktemp -d)
python3 -B tests/e2e/v2/infrastructure/kubernetes_owner.py launch \
  --execute-one-attempt \
  --ssh-config "$SSH_CONFIG" --ssh-config-sha256 "$SSH_CONFIG_SHA256" \
  --ssh-alias "$SSH_ALIAS" --domain-uuid "$DOMAIN_UUID" \
  --domain-xml-sha256 "$DOMAIN_XML_SHA256" \
  --guest-python "$GUEST_PYTHON" --guest-toolkit "$GUEST_TOOLKIT" \
  --guest-plan "$GUEST_PLAN" --plan-sha256 "$OWNER_PLAN_SHA256" \
  --run-id "$RUN_ID" --commit "$COMMIT" \
  --source-archive "$SOURCE_OUT/source.tar" --source-sha256 "$SOURCE_SHA" \
  --output "$OUT"
```

The envelope checks the independently pinned libvirt domain and SSH config,
then calls the following repository-owned entrypoints over the verified SSH
channel, once each: `receive-source` (bounded source transfer with SHA256 and
Git commit header verification before publication), `prepare` (bounded safe
extraction after Unix peer pidfd, attempt-budget, execution-boundary (D31/D39/D40) and prepared-input checks), `run.py --phase run`
(the only live execution entrypoint), and `export` (read-only original
artifacts). Only `run.py` reserves the authorized attempt. The host then
invokes `run.py --phase verify` against the extracted evidence using the
verified source archive and independently captured console pins. A successful
run requires `V2_HOST_REPLAY` with all 17 contracts passed. The live console
is written to `$OUT/guest-live.log`; it can be inspected with `tail -f` in a
separate terminal. Finalization remains fail-closed if preparation, transfer,
execution, export, domain identity, or host replay fails. A failed transfer
retains its partial file without publishing a source archive. A transport
interruption is an unknown guest outcome, not authorization for a retry or
an extra cleanup. Preserve the workspace and investigate before further
owner action.

The read-only `export` command uses the independently pinned guest plan and
original or consumed authorization identity (expiration does not prevent
historical export). It includes every file required by the successful anchor
and cleanup seal, verifies their SHA256, and preserves optional bounded
observations. Raw authorization receipts, private kubeconfig and binary
inputs are not included by the diagnostic filename allowlist. The host archive
is published only after the export command completes successfully. Guest
failure remains a failed host workflow even if a diagnostic archive is
successfully retrieved. To independently replay an already exported archive
without SSH, Docker, or a working lab, use:

```sh
REPLAY_OUT=$(mktemp -d)
python3 -B tests/e2e/v2/infrastructure/kubernetes_owner.py replay \
  --archive "$EVIDENCE_ARCHIVE" --archive-sha256 "$EVIDENCE_SHA256" \
  --source-archive "$SOURCE_OUT/source.tar" --source-sha256 "$SOURCE_SHA" \
  --commit "$COMMIT" --console "$OWNER_LIVE_CONSOLE" --output "$REPLAY_OUT"
```

This path also supports explicitly pinned historical engineering archives for
replay only. The console must be retained separately from the evidence
archive. It supplies the pre-teardown anchor, post-teardown cleanup seal and
final report pins. Archive integrity, the exact source identity, semantic
verdict and equality with the original guest result are all mandatory. These
local hashes are not digital signatures and do not replace independent owner
trust or final committed-source qualification of all three profiles.

### Runtime identity migration

New standalone runs use distinct `evpn-standalone-single-vtep` and
`evpn-standalone-multi-vtep` Containerlab resource namespaces, semantic
endpoint and policy identifiers, `/opt/evpn-e2e` for mounted runtime inputs,
and profile-specific ownership/result filenames. Linux interface names are
shortened only to respect the kernel's 15-byte interface name limit. The
pre-reservation network guard also rejects an overlapping existing management
subnet independently of resource names. It never removes observed resources.

Use a new private workspace and freshly authorized attempt for each new run.
Do not rename, upgrade or reuse existing runtime resources or historical
receipts. Historical evidence must be replayed with its exact recorded source
snapshot and original hashes; this migration is not a historical evidence
conversion. The test-only projection of pinned historical JSON fixtures is
solely for synthetic offline regression of the new names, not acceptance.
The contract IDs, profile scope values and packet/route criteria are unchanged.
The semantic naming migration (D41) retained verified runtime input pins (D34) and used
`standalone-runtime-baseline-d34-v2`. The subsequent v4.12.0 migration selects
`standalone-runtime-baseline-gobgp-v4.12.0-v1` for new runs; old receipts
are not rewritten.

Diagnostic `V2_EVENT` JSON lines are written to stderr, separately from CLI
results. See [execution events and correlation](../../../docs/testing/v2-profile-execution.md#structured-execution-events).
