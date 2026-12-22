# Testing documentation

For developers, authorized lab operators and evidence reviewers. Test
procedures, implementation contracts and recorded results are different
kinds of documentation; a runnable command is not a passing release result.

New to the project? Start with the [E2E Quick Start](quick-start.md) to choose
a profile, prepare an authorized lab and follow its execution sequence.

| Document | Purpose and scope |
|---|---|
| [Development and testing guide](../../TESTING_GUIDE.md) | Existing testing guide: offline checks, nine technical live scenarios and exact cleanup; see the V2 entrypoint below for the maintained V2 profiles and the [offline CI integration example](../../TESTING_GUIDE.md#ci-integration-example-for-test-suite-v2). |
| [Test terminology and historical identifiers](terminology.md) | Permanent profile names, legacy selector/case meanings and historical evidence naming rules. |
| [V2 framework architecture](test-suite-v2-framework.md) | Components, exact applicability matrix, reusable cases, evidence and extension guidance. |
| [V2 profile execution and infrastructure](v2-profile-execution.md) | Profile timelines, expected artifacts, VM/disk planning and historical durations. |
| [Standalone runtime bundle](standalone-runtime-bundle.md) | Pinned public GoBGP release acquisition, portable packaging and offline verification; no authorization or execution. |
| [Disposable VM laboratory](vm-e2e-lab.md) | Environment preparation, immutable source/image/binary inputs, guest execution, collection and ownership-aware cleanup. Contains distinct workflow variants, not one combined validated deployment. |
| [Lifecycle scenario map](lifecycle-scenarios.md) | Maps the nine scenarios to implementation entry points, topology/recovery diagrams, procedures and fixture/acceptance gaps. Does not replace the Testing Guide or detailed architecture contracts. |
| [Containerlab guide](../../deploy/containerlab/README.md) | Fixture coordination, profiles, isolation, resource receipts and cleanup beneath the authorized environment. Containers alone do not replace guest-kernel isolation. |
| [Final qualification checklist](final-qualification.md) | Owner-approved three-profile scope and repeatable qualification procedure. |
| [Functional qualification results](functional-qualification-results.md) | 43/43 live contracts, provenance, independent acceptance, measured durations and disk. |
| [Actual sequence-to-log correspondence](functional-qualification-log-map.md) | All 118 profile diagram rows mapped to real events and highlighted viewer output. |
| [Publication candidate Go verification](publication-go-results.md) | Exact tested tree, 1185/1216 original events accepted, 3 blocked, 28 deferred; not a new live qualification. |
| [Validation results](validation-results.md) | Bounded outcomes, release acceptance and evidence provenance; not a current test procedure. |
| [External EVPN fabric evidence](../internal/validation-history/external-evpn-fabric.md) | Engineering record with per-attempt scope, failures and full-fabric acceptance limits. |

The Operator lifecycle runner checks the supported Netlink resource inventory:
the `ovn-ovs` Service and Deployment, and the `evpn-node-agent` DaemonSet.
Lost-journal recovery must restore their exact API identities and UIDs.
Namespace round trips check those resources and their selected source-built
images; legacy management Deployments are not part of this profile.

The [Single-VTEP](../use-cases/single-vtep.md) and
[Multi-VTEP](../use-cases/multi-vtep.md) external integration use cases explain
why a user would exercise these paths; linked deployment, topology and
lifecycle guides describe supporting workflows. The [diagram index](../uml/README.md)
distinguishes current contracts, recorded topologies and proposed designs.

## Test Suite V2 deployment profiles

The [unified V2 entrypoint](../../tests/e2e/v2/README.md) is the maintained
source for profile selectors, mandatory contracts, execution boundaries and
independent acceptance. All three profiles passed [three-profile functional qualification](functional-qualification-results.md) (11, 15 and 17 contracts respectively) on the documented committed source. Earlier engineering records remain historical.

The project has two networking use cases, Single-VTEP and Multi-VTEP. Test
Suite V2 exercises them through three deployment profiles; a profile is a
deployment and orchestration mechanism, not a third use case. Each diagram
separates BGP EVPN control (blue dashed) from native OVN/OVS workload
forwarding and external VXLAN (green).

### Standalone Single-VTEP

[Quick Start](quick-start.md#standalone-single-vtep) · [Sequence diagram](v2-profile-execution.md#standalone-single-vtep) · [Actual log events](functional-qualification-log-map.md#standalone-single-vtep)

**Functional qualification: 11/11 PASS.** [Current qualification record](functional-qualification-results.md). An earlier bounded committed-source `standalone-type2` scenario passed on commit `57e09d2484c3def7e65bd4cd509eace9ee05bca2`
([internal record](../internal/test-audit/test-suite-v2-014b-qualification.md)).
That earlier result was not full Test Suite V2 qualification. Neither record establishes independent clean-room release qualification or production readiness.

[![Standalone Single-VTEP: one participating OVN chassis, Node-Agent, GoBGP speaker and OVN/OVS VXLAN VTEP connected to a distinct external EVPN domain](../uml/single-vtep-overview.svg)](../uml/single-vtep-overview.svg)

### Standalone Multi-VTEP

[Quick Start](quick-start.md#standalone-multi-vtep) · [Sequence diagram](v2-profile-execution.md#standalone-multi-vtep) · [Actual log events](functional-qualification-log-map.md#standalone-multi-vtep)

**Functional qualification: 15/15 PASS.** Two participating chassis in the
OVN domain, each with its own Node-Agent, GoBGP speaker and OVN/OVS VXLAN VTEP, native Geneve
between the chassis OVN/OVS dataplanes and independent external VXLAN paths. The historical bounded
[two-chassis fixture](../uml/two-chassis-evpn-type2.svg) is not qualification evidence for this profile.

[![Standalone Multi-VTEP: two chassis in the OVN domain with common NBDB/SBDB, native Geneve and independent OVN/OVS VTEP external VXLAN paths](../uml/multi-vtep-overview.svg)](../uml/multi-vtep-overview.svg)

### Kubernetes Multi-VTEP

[Quick Start](quick-start.md#kubernetes-multi-vtep) · [Sequence diagram](v2-profile-execution.md#kubernetes-multi-vtep) · [Actual log events](functional-qualification-log-map.md#kubernetes-multi-vtep)

**Functional qualification: 17/17 PASS.** The same Multi-VTEP networking
architecture, deployed and managed by the EVPN Operator on two Kubernetes
workers with secondary-CNI endpoint lifecycle. The historical bounded Operator
[Attempt 8 fixture](../uml/operator-inventory-type2-two-worker.svg) is not qualification evidence for this profile.

[![Kubernetes Multi-VTEP: the Multi-VTEP architecture with Kubernetes API and EVPN Operator reconciling Node-Agents on two workers, with Pods and secondary CNI endpoints, in the OVN domain](../uml/multi-vtep-kubernetes-overview.svg)](../uml/multi-vtep-kubernetes-overview.svg)

None of these diagrams implies classical EVPN multihoming, ESI/DF procedures or
automatic endpoint failover.

## Current tests and acceptance gaps

Use the unified V2 entrypoint for V2 profiles, the Testing Guide for the remaining scenarios, and the exact source for the selected scenario.
The lifecycle map distinguishes the independent switch witness, separate
missed-DEL/CNI API-outage fixtures and H054 Type-2 API-outage subcase from
root-transport skips and unqualified generalized multi-worker recovery.
Their presence does not establish passing final-commit live evidence.
Direct OVSDB procedures remain
maintenance/testing-only, outside the selected Netlink deployment.
No earlier PASS, successful ADD, route observation or Ready condition
fills those gaps. Keep scenario-specific source/build provenance, route and
packet evidence, exact cleanup and actual PASS/FAIL/BLOCKED/SKIP statuses.

Follow [security prerequisites](../../SECURITY.md) before any live workflow.
No test or infrastructure was executed merely to organize these documents.
