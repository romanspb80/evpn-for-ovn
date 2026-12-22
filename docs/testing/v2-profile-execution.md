# Test Suite V2 profile execution and infrastructure

Start with the [E2E Quick Start](quick-start.md) to select and execute a profile.
These timelines describe the current semantic operation boundaries.
They are not per-command traces, performance guarantees or authorizations.
The [framework architecture](test-suite-v2-framework.md) explains contract
applicability and evidence; the [maintained execution guide](../../tests/e2e/v2/README.md)
contains exact guarded CLI arguments. The event IDs in these diagrams refer to
the diagnostic execution stream described below. They mark boundaries and checkpoints, not every message
exchanged with an external component. Open the full-size SVG for a white-background
sequence view in light or dark IDE themes. A paired label `START/END` identifies
both boundaries of a span; its end may follow nested steps.

## Standalone Single-VTEP

[Topology overview](../uml/single-vtep-overview.svg). One participating OVN
chassis, its Node-Agent and GoBGP speaker, native OVN/OVS external VXLAN, and
a separate external FRR/Linux EVPN peer. No Kubernetes Operator or CNI
lifecycle is required. The endpoint lifecycle is exercised by the standalone
adapter; the Multi-VTEP restart contract is not applicable.

[![Standalone Single-VTEP execution sequence](diagrams/standalone-single-vtep.svg)](diagrams/standalone-single-vtep.svg)

## Standalone Multi-VTEP

[Topology overview](../uml/multi-vtep-overview.svg). Two participating OVN
chassis in the OVN domain, each with its own Node-Agent, GoBGP speaker and
external VXLAN VTEP; native Geneve between chassis. The shared case engine
adds per-chassis route/packet attribution, sibling preservation and
Node-Agent recovery. The sibling is not assumed to be a failover VTEP.

[![Standalone Multi-VTEP execution sequence](diagrams/standalone-multi-vtep.svg)](diagrams/standalone-multi-vtep.svg)

## Kubernetes Multi-VTEP

[Topology overview](../uml/multi-vtep-kubernetes-overview.svg). The same
Multi-VTEP networking use case is deployed through a two-worker Kind cluster,
EVPN Operator and secondary CNI/Multus. The external FRR/Linux fixture runs
outside the Kind cluster in the authorized guest. The primary CNI is not
replaced. The owner transport verifies the guest and source before invoking
one guarded runtime; host replay is read-only and separate from live execution.

[![Kubernetes Multi-VTEP execution sequence](diagrams/kubernetes-multi-vtep.svg)](diagrams/kubernetes-multi-vtep.svg)

The timelines group related operations for readability; the full-size previews
are generated from [sequence sources](diagrams/sequence-sources.json). In
Standalone execution, control plane can be observed again in the forwarding
case; Kubernetes consumes the existing active observation rather than repeating it.
The baseline phase persists its own results. For the execute phase, the engine's exact
contract order is defined in the [catalog](test-suite-v2-framework.md#contract-catalog-and-applicability).
Kubernetes Operator/CNI contract validation can consume observations produced
earlier in the guarded lifetime; the diagram does not imply a second workload
lifecycle for C201/C202. A failed operation does not authorize an automatic
retry or foreign-resource cleanup.

## Structured execution events

Diagnostic lines are emitted to stderr as `V2_EVENT ` followed by one JSON
object (`schema: evpn-v2-execution-event-v1`). Existing stdout JSON, console
pin markers, authorization checks, case handlers, persisted evidence and
acceptance rules are unchanged. The event stream is not accepted as evidence
and a successful event is not a qualification verdict.

| Event IDs | Real boundary / component |
|---|---|
| `V2.PHASE.START`, `V2.PHASE.END` | Standalone CLI setup, baseline and execute subprocess |
| `V2.SETUP.CHECKPOINT` | Existing standalone setup stage transition (point event) |
| `V2.RUN.START`, `V2.RUN.END` | Kubernetes CLI, guarded guest runner and owner SSH run |
| `V2.PREFLIGHT.START`, `V2.PREFLIGHT.END` | Initial guest checks, owner preparation, common container readiness |
| `V2.STAGE.START`, `V2.STAGE.END` | Named Kubernetes stage callback (guard checks outside callback still apply) |
| `V2.CASE.START`, `V2.CASE.END` | Actual common case handler invocation, not every contract |
| `V2.STEP.START`, `V2.STEP.END` | Actual semantic operation callback or reservation boundary; `stepId` selects its name |
| `V2.CASE.REUSE` | Cached outcome; `reusedFrom` identifies original contract |
| `V2.CASE.NOT_RUN` | Deferred, blocked, requires execute, missing capability or handler |
| `V2.EVIDENCE.WRITTEN` | Common suite and profile result persistence (not final acceptance) |
| `V2.EVIDENCE.SEALED` | Kubernetes anchor or cleanup seal written and hashed |
| `V2.CLEANUP.START`, `V2.CLEANUP.END` | Standalone cleanup subprocess or Kubernetes owned cleanup callback |
| `V2.ACCEPTANCE.START`, `V2.ACCEPTANCE.END` | Standalone acceptance, Kubernetes finalization or read-only verify |
| `V2.TRANSFER.START`, `V2.TRANSFER.END` | Owner source transfer and receipt checks |
| `V2.EXPORT.START`, `V2.EXPORT.END` | Owner export and local archive hashing |
| `V2.REPLAY.START`, `V2.REPLAY.END` | Owner independent replay |

Every event has UTC `timestamp`, `profileId` (catalog identity), `component`,
`phase`, `operationId`, operation-local `sequence` and `status`.
`runIdentity` is null until available from the existing trusted workflow;
standalone CLI subprocess wrappers and read-only verify do not read extra
input files to invent an identity. The verify end event can bind the run
identity returned by the existing verifier. A read-only adapter may use its existing
read-only run identifier. Correlate by run identity when present and by
operation ID/sequence within each producer; there is no global sequence
across subprocesses or hosts. `contractId`, `caseId`, `stage`, `stepId`, `reason`,
`reusedFrom` and `returncode` appear only where applicable. Paired end events
carry monotonic `elapsedMs`; setup checkpoints and reused cases deliberately
have no duration. Nested durations overlap; never sum them as wall time.

`RETURNED` means a callback returned normally, not an accepted contract.
`EXIT_ZERO`/`EXIT_NONZERO` describe a subprocess only; even successful
standalone cleanup may retain incomplete execution acceptance. `PASSED` and
`FAILED` describe a case outcome. `NOT_EXECUTED` is not a pass. Acceptance
status is reported only from the existing verifier. Errors and interruptions
close a span where Python can unwind; abrupt process termination may leave
an unmatched start. Diagnostic sink failures do not replace the original
exception or change the execution status. No raw exception strings, command
arguments, file paths, authorization contents or environment enter events.

### Semantic step catalog

Match `eventId=V2.STEP.START` or `V2.STEP.END` and the exact `stepId`
shown in each diagram. A case may contain several steps, and the same step
may occur in different phases or cases. A returned step does not assert that
subsequent enclosing validation passed. Steps do not carry a fresh result
for reused or blocked cases. Operator observation happens before workload
creation; later C201 verifies the original observation. The CNI evidence
step reads the actual lifecycle records, not another DEL/ADD.

| Step ID | Significant action |
|---|---|
| `CONTROL.BASELINE` | Observe baseline EVPN sessions and routes |
| `CONTROL.ACTIVE` | Observe active GoBGP/FRR EVPN routes and import |
| `FORWARD.LEARN` | Prime workload learning |
| `FORWARD.OWNED` | Observe owned tunnel, FDB and neighbor state |
| `FORWARD.PACKETS` | Capture and attribute workload forwarding |
| `ENDPOINT.REMOVE` | Remove selected endpoint |
| `ENDPOINT.WITHDRAW_RIB` | Observe withdrawn EVPN routes |
| `ENDPOINT.WITHDRAW_STATE` | Observe owned state after withdrawal |
| `ENDPOINT.WITHDRAW_WITNESSES` | Observe unrelated witnesses during withdrawal |
| `ENDPOINT.SURVIVOR` | Observe survivor forwarding |
| `ENDPOINT.RECREATE` | Recreate selected endpoint |
| `ENDPOINT.RESTORE_RIB` | Observe restored EVPN routes |
| `ENDPOINT.RESTORE_PACKETS` | Observe restored forwarding |
| `ENDPOINT.RESTORE_STATE` | Observe restored owned state |
| `ENDPOINT.RESTORE_WITNESSES` | Observe unrelated witnesses after restore |
| `RECOVERY.RESTART` | Restart selected Node-Agent |
| `RECOVERY.PROCESS` | Wait for replacement Node-Agent process |
| `RECOVERY.ATTEST` | Observe replacement runtime attestation |
| `RECOVERY.SPEAKER` | Observe speaker continuity |
| `RECOVERY.IMPORT` | Observe import state after restart |
| `RECOVERY.RIB` | Observe recovered EVPN routes |
| `RECOVERY.PACKETS` | Observe recovered forwarding |
| `RECOVERY.SIBLING` | Observe sibling witnesses after restart |
| `K8S.RESERVATION` | Reserve one attempt in the D39 ledger |
| `K8S.OPERATOR` | Observe initial Operator reconciliation |
| `K8S.WORKLOADS` | Create initial secondary-CNI workloads |
| `K8S.EXPORT` | Observe initial native export state |
| `K8S.CNI_EVIDENCE` | Read CNI lifecycle observations |

For Standalone, capture the complete raw console per phase (stdout and stderr), or retain those streams separately.
For Kubernetes, the owner transport retains guest stdout and stderr together
in `guest-live.log`; the host replay captures its own stderr. For example,
read an existing console without modifying it:

```bash
python3 -B tests/e2e/v2/show_events.py --color always --summary guest-live.log
```

The viewer retains input order; with multiple Standalone phase logs pass
them in phase order. With Kubernetes include the owner-host console separately
when available. There is no cross-host total order or synchronized duration
clock. The summary counts diagnostic records and lists min/max measured end
durations per profile, run identity (when known), component, phase and step/stage. It does not sum nested durations
or count case reuse as execution. `--color never` (or non-interactive auto mode)
writes plain text; `--color always` highlights identifiers and statuses. This is
a read-only view, not a substitute for source pins, original logs, acceptance or
evidence. The viewer reports malformed/no-event inputs nonzero and never
infers acceptance. Capture owner-host stderr separately as well. The
standalone setup checkpoints identify provisioning stages but do not measure
individual shell operations; phase wall time is provided by the CLI wrapper.
Kubernetes build stages report elapsed time, not proof of cache hits. Exact
cache and measured resource observations are in the [functional qualification results](functional-qualification-results.md); the [actual line-by-line mapping](functional-qualification-log-map.md) covers all 118 profile diagram rows. A separate cold/cached comparison is optional.

## Execution milestones and retained evidence

| Milestone | Expected observations or artifacts | Acceptance boundary |
|---|---|---|
| Preflight and preparation | Source archive and provenance, artifact input manifest and verification, independent trust inputs and baseline, prepared topology/plan | No live reservation before required preflight checks |
| Reservation and setup | Consumed authorization, D39 reservation, exact resource ownership, setup diagnostics on failure | Ownership must bind the run and scope |
| Control plane | `baseline-control-plane.json`, `active-control-plane.json`, GoBGP/FRR observations and exact route attributes | C001–C003; a RIB alone is not dataplane evidence |
| Forwarding | `baseline-dataplane.json`, `active-owned-state.json`, raw captures and attributable counter observations | C004–C006; C101/C102 additionally for Multi-VTEP |
| Lifecycle and recovery | Withdrawal/re-add observations, survivor/sibling and current process evidence; raw captures as required by profile | C007–C009; C103/C104 for Multi-VTEP |
| Kubernetes integration | `k8s-deployment-identity.json`, `k8s-operator-reconciliation.json`, `k8s-cni-lifecycle.json` and raw identity/journal observations | C201/C202 only in Kubernetes |
| Execution result | `suite-evidence-v1.json`, profile result and artifact hashes | Not final acceptance before cleanup and semantic replay |
| Cleanup and finalization | Standalone ownership receipt and cleanup observation; Kubernetes `k8s-finalization-anchor.json`, `k8s-finalization-cleanup-seal.json`, `k8s-final-acceptance.json` | C010/C011; independently verified removal and replay |
| Kubernetes export and host replay | Original artifacts, separately retained console pins, exported archive hash and matching host verdict | No second live attempt or reconstructed evidence |

File names shown are examples using semantic runtime names, not an exhaustive allowlist or a
substitute for the executable catalog. Raw trust credentials, private
kubeconfig and binary inputs are not included in the Kubernetes diagnostic
export allowlist.

## Guest sizing and disk accounting

The [disposable VM guide](vm-e2e-lab.md) contains host and tool prerequisites.
The following planning baselines are not measured minimum CPU/RAM requirements.
Use a separately attested disposable VM with actual Unix peer pidfd (`SO_PEERPIDFD`, D31)
capability (not merely a kernel version claim), OVS kernel support and the
pinned runtime inputs. Kind workers use the guest kernel. Do not execute live
scenarios on the physical host or a shared/production Docker daemon.

| Resource | Standalone Single-VTEP | Standalone Multi-VTEP | Kubernetes Multi-VTEP |
|---|---:|---:|---:|
| Preliminary VM vCPU | 4 | 4 | 24 (historical engineering reference) |
| Preliminary VM RAM | 8 GiB | 8 GiB | 32 GiB (historical engineering reference) |
| Planning virtual disk | 128 GiB | 128 GiB | 160 GiB |
| Required free space before start | at least 80 GiB, or higher owner minimum | at least 80 GiB, or higher owner minimum | at least 110 GiB, or higher owner minimum |
| Runtime free-space floor (D40) | 80 GiB | 80 GiB | 80 GiB |

The 110-GiB Kubernetes start floor is enforced by `qualification_plan.py`;
the 80-GiB runtime floor is enforced by the infrastructure guard. The
engineering window is bounded (up to 104 minutes with a separate cleanup
reserve in the authorization); it is not an expected duration. A cleanup
window is not authorization for new workload mutation. The exact owner
policy and current measured capacity must be checked before execution.

Virtual disk capacity is not guest filesystem free space and a sparse disk
is not reserved physical host capacity. Measure host pool availability and
guest filesystem use independently. Account for guest Docker layers,
source-derived images, Go build cache, source archives, evidence and image
transfer intermediates. In Kubernetes, image loading also consumes per-node
containerd storage inside each Kind node; host-level Docker image inventory
alone cannot measure that footprint. Earlier engineering observations
indicated roughly 10–11 GiB incremental use during preparation before full
rollout; this is a planning observation, not a peak or a new guaranteed bound.
The [measured qualification disk record](functional-qualification-results.md#observed-guest-disk-footprint) captures sampled peak and residual use; a full cold/cached comparison and individual worker storage measurements remain deferred.

## Historical durations and measurement plan

See the [measured qualification totals](functional-qualification-results.md#measured-elapsed-time) for the later accepted runs. These source-specific historical measurements are preliminary scheduling
references, not measurements from the final three-profile qualification. Cold-start means images and required
build inputs are not already cached; cached-start means the same pinned
inputs can reuse verified layers and tool caches. Never label a run cached
without evidence of that state.

| Deployment profile | Historical observed run | Cached-start planning reference | Cold-start estimate |
|---|---|---|---|
| Standalone Single-VTEP | 014B: 212.48 s live scenario; 21m54s qualification wall time (owner-reported) | Not separately classified in that record | Not measured |
| Standalone Multi-VTEP | 014C.7-R5: 10m11s live cycle (historical engineering summary) | Cache state not independently established | Not measured |
| Kubernetes Multi-VTEP | 014D-R6: 67m22s through teardown (historical engineering summary) | 65–70 min preliminary on 24 vCPU / 32 GiB VM, excludes export and host replay | Not measured |

The Single-VTEP figures are recorded in the [historical Single-VTEP qualification record (014B)](../internal/test-audit/test-suite-v2-014b-qualification.md#results-and-evidence-basis).
The other figures are retained owner engineering-history summaries; the
original private run logs are not included in this documentation patch.
Do not confuse the shorter offline unit test duration with any live duration.

For each planned profile run, record the observed cache state, VM sizing,
source/artifact pins,
wall-clock boundaries for preparation, provisioning, control plane,
forwarding, lifecycle/recovery, cleanup, export and independent replay as
applicable. Use monotonic elapsed time for durations and UTC timestamps for
correlation. Keep raw logs, phase exit statuses, peak/residual disk samples
and exact evidence identities. Report unavailable measurements explicitly;
do not derive timings from a timeout, add overlapping case durations or count
cached outcomes as fresh executions. The [qualification measurement record](functional-qualification-results.md) reports actual observations and leaves unmeasured cache classes explicitly unmeasured, without modifying old evidence. See the
[approved three-profile qualification checklist](final-qualification.md).
