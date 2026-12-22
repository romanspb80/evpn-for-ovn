# Test Suite V2 framework architecture

This document describes the executable framework after the semantic naming
and runtime identity migration. It is not a new acceptance record or a replacement for the
[execution guide](../../tests/e2e/v2/README.md). Historical engineering
results are source-specific; [three-profile functional qualification passed 43/43](functional-qualification-results.md) on the documented committed source.

## Use cases and deployment profiles

A use case describes the networking problem, while a deployment profile
selects the topology, orchestration, runtime capabilities and expected
observations. The three profiles exercise two use cases, not three different
implementations of EVPN semantics.

| Networking use case | Deployment profile | CLI selector | Persisted profile ID | Contracts |
|---|---|---|---|---:|
| Single-VTEP OVN-to-External EVPN Integration | Standalone Single-VTEP | `standalone-single-vtep` | `standalone-type2` | 11 |
| Multi-VTEP OVN-to-External EVPN Integration | Standalone Multi-VTEP | `standalone-multi-vtep` | `standalone-multivtep-type2` | 15 |
| Multi-VTEP OVN-to-External EVPN Integration | Kubernetes Multi-VTEP | `kubernetes-multi-vtep` | `operator-cni-multivtep-type2` | 17 |

The persisted profile ID is also the runtime scope used by the authorization
and evidence machinery. Do not infer the runtime identity from a display
name, or rewrite old receipts to match new names. See the [semantic naming decision (D41)](../internal/test-audit/approved-architecture-decisions.md#d41--semantic-naming-migration).

The [Single-VTEP](../use-cases/single-vtep.md) topology exercises a single
participating OVN chassis and external FRR/Linux EVPN domain. Both
[Multi-VTEP](../use-cases/multi-vtep.md) profiles have two participating
chassis in the OVN domain and independently attributable external VXLAN
paths, with native Geneve between OVN/OVS chassis. Kubernetes adds Operator
reconciliation and secondary CNI endpoint lifecycle, not another forwarding
architecture. GoBGP is the EVPN control plane; native OVN/OVS owns workload
forwarding. Linux bridge/VXLAN importer objects represent imported EVPN state;
they are not a substitute workload-forwarding path.

## Components and dependency direction

[![Test Suite V2 component dependency direction](diagrams/framework-components.svg)](diagrams/framework-components.svg)

Arrows indicate orchestration or information flow, not packet forwarding.
The physical host is not a deployment target. Infrastructure guards verify
independent owner trust before topology mutation; adapters do not grant
permission to operate on an arbitrary container or cluster.

| Layer | Responsibility | Source |
|---|---|---|
| CLI | Select the profile and allowed execution phase; reject incomplete/invalid argument sets | [`run.py`](../../tests/e2e/v2/run.py) |
| Contract catalog | Declare capabilities, applicability, dependencies, case IDs and mandatory evidence | [`suite_contracts.py`](../../tests/e2e/v2/core/suite_contracts.py) |
| Engine | Resolve applicable contracts, order dependencies, execute or reuse case outcomes, validate evidence | [`suite_runner.py`](../../tests/e2e/v2/core/suite_runner.py) |
| Case implementations | Common control plane, forwarding, lifecycle and recovery semantics; profile-specific callbacks | [`suite_cases.py`](../../tests/e2e/v2/core/suite_cases.py) |
| Workflow | Collect source/artifact identities, assemble handlers, execute suite and persist results | [`suite_execution.py`](../../tests/e2e/v2/core/suite_execution.py) |
| Profiles | Topology-specific expectations and runtime adapter bindings; Kubernetes also has a guarded lifetime | [`profiles/`](../../tests/e2e/v2/profiles/) |
| Infrastructure | Execution boundary, attempt reservation, process identity, artifact preparation and owner transport | [`infrastructure/`](../../tests/e2e/v2/infrastructure/) |
| Evidence | Semantic validation of persisted observations, raw captures and ownership/cleanup evidence | [`evidence/`](../../tests/e2e/v2/evidence/) |
| Offline tests | Synthetic or recorded fixtures and negative regression tests; not new live acceptance | [`unit/`](../../tests/e2e/v2/unit/), [`fixtures/`](../../tests/e2e/v2/fixtures/) |

### Expectations versus runtime adapters

Each profile defines the expected network identities, routes, paths, endpoint
roles and lifecycle/recovery semantics in its `profile.py`. The runtime
adapter and associated profile modules implement how to observe and operate
on the exact authorized resources. Common cases receive both through callback
bindings, rather than duplicating the contract catalog in each profile.

For example, the standalone adapters collect owned Containerlab resources
and namespace/OVN state, while the Kubernetes adapter binds exact worker,
Pod, container and workload identities and CNI journals. The common forwarding
engine validates path attribution and correlated counters, with different
profile-specific observation methods. Kubernetes reuses the already validated
active control-plane observation instead of overwriting its exclusive evidence.
The recovery contract is applicable to the two Multi-VTEP profiles only.

## Contract catalog and applicability

There are 17 distinct mandatory contract IDs. The 11 common contracts are
required by all profiles, four extend the Multi-VTEP use case, and two add
Kubernetes-specific semantics. There are 43 mandatory profile-contract
instances (11 + 15 + 17), not 43 independent implementations or 43 live
scenarios. The executable catalog remains authoritative.

S = Standalone Single-VTEP; M = Standalone Multi-VTEP;
K = Kubernetes Multi-VTEP. A dash in the applicability columns means not in
that profile's resolved contract set, not a skipped mandatory test.

| Contract | Purpose | S | M | K | Case ID | Catalog dependencies | Requires execute |
|---|---|:---:|:---:|:---:|---|---|:---:|
| `TSV2-C001` | Verify positive EVPN speaker readiness semantics. | yes | yes | yes | `case-control-plane-baseline` | — | no |
| `TSV2-C002` | Validate EVPN Type-2 export/import control-plane observations. | yes | yes | yes | `case-control-plane-baseline` | `TSV2-C001` | no |
| `TSV2-C003` | Validate exact EVPN route attribute semantics. | yes | yes | yes | `case-control-plane-baseline` | `TSV2-C002` | no |
| `TSV2-C004` | Validate owned FDB/neighbor state and import ownership boundaries. | yes | yes | yes | `case-dataplane-forwarding` | `TSV2-C002` | yes |
| `TSV2-C005` | Validate native external VXLAN forwarding with packet attribution. | yes | yes | yes | `case-dataplane-forwarding` | `TSV2-C004` | yes |
| `TSV2-C006` | Validate packet attribution and correlated tunnel counters. | yes | yes | yes | `case-dataplane-forwarding` | `TSV2-C005` | yes |
| `TSV2-C007` | Validate endpoint withdrawal semantics. | yes | yes | yes | `case-lifecycle` | `TSV2-C003`, `TSV2-C006`, `TSV2-C101`, `TSV2-C102` | yes |
| `TSV2-C008` | Validate endpoint re-add semantics and identity changes. | yes | yes | yes | `case-lifecycle` | `TSV2-C007` | yes |
| `TSV2-C009` | Validate survivor and ownership preservation semantics. | yes | yes | yes | `case-lifecycle` | `TSV2-C007` | yes |
| `TSV2-C010` | Validate ownership-aware cleanup and independent cleanup verification. | yes | yes | yes | `case-cleanup` | `TSV2-C009`, `TSV2-C104`, `TSV2-C201`, `TSV2-C202` | no |
| `TSV2-C011` | Validate evidence-based semantic acceptance. | yes | yes | yes | `case-acceptance` | `TSV2-C010` | no |
| `TSV2-C101` | Validate native inter-chassis Geneve forwarding attribution. | — | yes | yes | `case-dataplane-forwarding` | `TSV2-C005` | yes |
| `TSV2-C102` | Validate independent per-chassis route attribution. | — | yes | yes | `case-dataplane-forwarding` | `TSV2-C002` | yes |
| `TSV2-C103` | Validate sibling chassis preservation and independent ownership. | — | yes | yes | `case-lifecycle` | `TSV2-C009` | yes |
| `TSV2-C104` | Validate node-agent restart recovery semantics. | — | yes | yes | `case-recovery` | `TSV2-C103` | yes |
| `TSV2-C201` | Validate Kubernetes operator reconciliation contracts. | — | — | yes | `case-k8s-operator` | `TSV2-C002` | yes |
| `TSV2-C202` | Validate Kubernetes CNI lifecycle contracts. | — | — | yes | `case-k8s-cni` | `TSV2-C201`, `TSV2-C009`, `TSV2-C103` | yes |

Each contract additionally declares required inputs, observations, semantic
assertions, acceptance criteria, capabilities and evidence. Dependencies
outside a profile's applicability set are not scheduled. Missing required
capabilities, handlers and failed prerequisites cannot be treated as PASS.

### Reusable execution and dependency handling

`SuiteRunner.resolve()` selects and dependency-orders the catalog. For each
resolved contract the runner checks capability and phase requirements, reuses
an existing outcome for the same case ID where available, or checks applicable
prerequisites and executes the case handler. An exception becomes a failed
case outcome; missing prerequisites produce `NOT_EXECUTED`. The case cache is
per invocation, not a persistent cache or a cross-profile shortcut. A shared
case may therefore satisfy several contract IDs without repeating the live
mutation. Semantic validation of the persisted result is still mandatory.

[![Common contract engine decision flow](diagrams/case-engine.svg)](diagrams/case-engine.svg)

The executable contract order, not the numerical suffix, controls scheduling.
The resolved orders at this baseline are:

- **Standalone Single-VTEP:** `C001`, `C002`, `C003`, `C004`, `C005`, `C006`, `C007`, `C008`, `C009`, `C010`, `C011`.
- **Standalone Multi-VTEP:** `C001`, `C002`, `C003`, `C004`, `C005`, `C006`, `C101`, `C102`, `C007`, `C008`, `C009`, `C103`, `C104`, `C010`, `C011`.
- **Kubernetes Multi-VTEP:** `C001`, `C002`, `C003`, `C004`, `C005`, `C006`, `C101`, `C102`, `C007`, `C008`, `C009`, `C103`, `C104`, `C201`, `C202`, `C010`, `C011`.

## Provisioning and execution lifecycle

For Standalone profiles, the CLI dispatches `setup` and `cleanup` to the
profile shell scripts and `baseline` and `execute` to its Python adapter.
The baseline is read-only with respect to the mutating test phases, not an
authorization for execution. Setup checks source, inputs, independent guest
identity and disk requirements before reserving an attempt; mutating phases
must use the consumed authorization. Cleanup uses recorded ownership, not a
name-based search. The Kubernetes `run` path combines preparation, execution
and cleanup within one guarded ownership lifetime; it cannot be replaced by
four Standalone invocations.

See the [profile execution timelines](v2-profile-execution.md) for phase
sequences, expected artifacts, durations and infrastructure planning.

## Evidence and independent acceptance

The workflow stores `suite-evidence-v1.json` (schema
`evpn-unified-suite-evidence-v1`), with source and artifact identities, run
identity, resolved contract IDs, per-contract status, case ID, observations,
evidence references and UTC start/end timestamps. A per-contract timestamp
for a cached result is not a new live operation duration. Profile execution
results bind hashes of the suite and referenced artifacts.

Standalone cleanup independently observes owned resources before and after
teardown and invokes [`suite_acceptance.py`](../../tests/e2e/v2/evidence/suite_acceptance.py).
A successful shell exit or cleanup flag alone cannot promote incomplete or
invalid execution evidence to `PASS`. Kubernetes defers C010 and C011 in
its immutable execution suite, seals functional evidence before teardown,
collects real cleanup witnesses, and reopens original evidence after teardown
with independently held anchor and cleanup SHA256 pins. Guest replay and
separate host replay must agree; the original execution suite is not rewritten
to manufacture the final verdict. See
[`kubernetes_finalization.py`](../../tests/e2e/v2/evidence/kubernetes_finalization.py)
and the [owner envelope](../../tests/e2e/v2/README.md#owner-side-committed-source-preparation-and-evidence-transport).

Provenance includes the exact source archive, runtime artifacts, run and
ownership identities and independently retained pins. Hashes establish byte
identity relative to trusted pins, not digital signatures or trust in an
unattested environment. Historical fixtures and acceptance archives retain
original names and bytes; a test-only projection is not a new live result.

## Test levels and CI integration

| Level | What it establishes | What it does not establish |
|---|---|---|
| Product unit tests | Local behavior of product components | Real end-to-end forwarding or environment trust |
| V2 offline regression | Catalog, adapters, validators, negative cases and recorded/synthetic replay | Fresh runtime evidence or final qualification |
| Artifact tooling and builder regression | Source and artifact validation with isolated inputs and mocked Docker boundaries | Actual image build or a running topology |
| Bounded live engineering | Functional observations and independent acceptance on the exact authorized run | Acceptance of another source snapshot or release |
| Final committed-source qualification | All mandatory profile-contract instances, exact provenance, cleanup and independent acceptance in the authorized environment | General production or vendor interoperability claims |

Offline CI can run the following without a live topology, given the project's
pinned toolchain and dependencies. Preserve output and propagate nonzero exit
codes; do not make an offline job initialize an authorization or run Docker
provisioning. Live qualification is a separate owner-authorized workflow.

```sh
python3 -B tests/e2e/v2/run.py --list-profiles
python3 -B tests/e2e/v2/run.py --unit
PYTHONPATH=tools/e2e python3 -B -m unittest discover -s tools/e2e/v2 -p 'test_artifacts.py'
PYTHONPATH=tools/e2e python3 -B -m unittest discover -s tools/e2e -p 'test_build_ovn_image.py'
```

## Adding or extending a profile

1. Define the supported use case, exact topology and immutable profile ID;
   establish capabilities, authorization and ownership boundary explicitly.
2. Reuse applicable contract IDs and common case implementations. Extend the
   catalog only for genuinely additional semantics, with dependency and
   evidence rules; never omit common mandatory contracts to obtain a pass.
3. Implement profile expectations and runtime adapters independently. Define
   setup/provisioning, teardown, resource receipt and raw observation paths.
4. Register the selector and supported phases in `run.py`; keep invalid phase
   combinations fail-closed. Add offline positive and negative tests of
   applicability, identity, ownership, failure propagation and replay.
5. Document topology, execution sequence, resources and expected artifacts;
   run only on an independently attested disposable VM under an approved
   budget. Accept results only with independent semantic evidence and cleanup.

The registered execution event and step IDs correlate the profile timelines
with emitted structured log events. The [actual sequence-to-log correspondence](functional-qualification-log-map.md)
records all 118 profile diagram rows against 337 reviewed events from the
three-profile functional qualification. Structural framework diagrams explain
component and execution relationships; they are not independent acceptance evidence.

## Documentation and source provenance

The executable catalog and runtime code remain authoritative. The documented
contract matrix and profile selectors are checked by offline documentation
regression tests; the structured event catalog is checked against the event
emitter's registered IDs. These checks do not parse user documentation at
runtime or confer acceptance authority on prose or log events.

The retained historical R4/R5/H1 harnesses use the versioned
[R4 policy descriptor](../../tools/e2e/contracts/r4-policy-v1.json) instead of
pinning the explanatory external-fabric Markdown in their case-specific source
maps. This does not retire those harnesses, change their policy or extend the
17-contract V2 catalog. The test-infrastructure-specific Remote2 lifecycle
contract (`tools/e2e/remote2/README.md`) remains an explicitly pinned input of
its historical harness; it is not the editable public testing guide.

Whole-source archive identity remains unchanged as a mechanism: it covers
all committed files, including documentation. New source trees require new
provenance and qualification. Reproduce historical evidence using its
original source, binaries, input maps and expected digests, not a rewritten
receipt or a compatibility fallback to current source.
