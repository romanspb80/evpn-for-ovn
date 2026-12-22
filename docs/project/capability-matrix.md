# Capabilities and integration maturity

Implemented functionality, test scenarios and operational support are
different concepts. This matrix describes the current experimental candidate,
not a record of all earlier test results or a production support guarantee. Its
architecture dimensions are independent concepts; this is not a promise that
every possible combination is implemented or supported.

| Architecture dimension | Current scope | Boundary |
|---|---|---|
| Network-state programming | Netlink is the selected experimental release integration | Direct OVSDB is retained for maintenance and testing only, outside release deployment scope |
| Deployment and orchestration | Standalone Node-Agent EVPN import/export runtime, or Kubernetes Operator lifecycle | Standalone paths do not require the Operator and do not start a CNI server; a CNI-serving Node-Agent may be independently started for secondary-network service; Kubernetes profiles are constrained, not a general deployment matrix |
| Workload integration | CNI/Multus secondary attachment and OVN endpoint lifecycle | Separate from the cluster primary CNI and from standalone non-CNI EVPN paths |
| Platform integration | Project-owned OVN/OVS is current | OVN-Kubernetes and Neutron / ML2-OVN are planned, not implemented platform adapters |
| BGP/EVPN control plane | GoBGP engine; optional `k8gobgp` Kubernetes speaker provider | Operator accepts only `k8gobgp`; no standalone Operator provider is implemented |
| Vendor EVPN/VXLAN interoperability | Bounded FRR reference; broader Type-2 peer test program planned | FRR reference profiles passed functional qualification; Nokia SR Linux, Juniper cJunosEvolved, NVIDIA Cumulus VX and Arista cEOS await authorized image and lab readiness; no broad vendor qualification is claimed |

| Area | Implementation / maturity | Boundary |
|---|---|---|
| Netlink-Programmed Type-2 | Implemented; experimental | GoBGP route processing and owned Linux integration state; OVN/OVS workload forwarding. |
| Standalone exporter/importer co-hosting | Implemented; experimental | Standalone route import/export paths are separate from Operator lifecycle and CNI serving. |
| Directly peered two-chassis fixture | Bounded results recorded for v0.1.0 | Two OVN/OVS chassis share NBDB/SBDB and exchange Type-2 routes through GoBGP, with VXLAN forwarding. This fixture has no distinct external EVPN domain and does not qualify the Multi-VTEP external integration use case. |
| Operator inventory-gated multi-worker profile | Implemented; experimental | Bounded per-worker external forwarding; not generalized worker-to-worker traffic or lifecycle support. |
| Exact owned-route withdrawal / foreign-route preservation | Implemented; bounded validation | Route withdrawal is scoped to owned receipts; arbitrary foreign-state preservation is not a release guarantee. |
| Endpoint delete, replacement and controlled migration | Implemented; bounded lifecycle | Does not promise zero-loss mobility or generalized multi-VTEP support. |
| Kubernetes CNI / Multus | Implemented experimental secondary ADD/CHECK/DEL lifecycle when the CNI-serving Node-Agent is enabled | Project-owned OVN domain; separate from the primary CNI and standalone non-CNI runtime |
| Operator-managed Node-Agent | Experimental lifecycle and worker-inventory publication | Kubernetes readiness is not route convergence or node-local ownership acceptance |
| Standalone EVPN runtime | Opt-in import/export with protected configuration | Administrator authorization, OVN identity, speaker attestation and durable fencing required; no CNI server or standalone Operator provider |
| CNI peer transport | Mandatory root:root `SO_PEERCRED` and `SO_PEERPIDFD` | Independent of optional continuity; does not protect against host compromise |
| Agent / speaker recovery | Implemented; experimental | Durable journals, exact receipts and identity-gated restart paths; generalized recovery and availability are not guaranteed |
| Missed DEL / orphan recovery | Exact-receipt retirement path | Operational acceptance incomplete; API absence and ambiguous host state must fail closed |
| Kubernetes API-unavailability | Authority gating and inventory recovery paths | Operational acceptance incomplete; an unavailable API does not prove endpoint retirement |
| Multi-worker / multi-VTEP | Worker-local inventory and test templates | Generalized multi-VTEP lifecycle and arbitrary foreign-state preservation are not guaranteed |
| OVSDB-Programmed | Maintenance and isolated tests only | Outside selected experimental deployment scope; advanced regressions deferred |
| OVN-Kubernetes / Neutron ML2-OVN | Planned adapters | Not implemented platform integrations |
| EVPN Type-3 / Type-5 | Outside implemented Type-2 release scope | No full BUM membership or routed Type-5 service claim |
| Production operations | Not qualified | Privileges, upgrades, rollback, platform support and availability remain open |

The historical v0.1.0 reported acceptance is retained separately in the
[validation-history archive](../internal/validation-history/README.md); the
revised inventory and final evidence bundle are unavailable.

## Current Test Suite V2 verification boundary

| Deployment profile | Earlier engineering acceptance | Final committed-source qualification |
|---|---:|---|
| [Standalone Single-VTEP](../testing/quick-start.md#standalone-single-vtep) | 11/11 | 11/11 PASS |
| [Standalone Multi-VTEP](../testing/quick-start.md#standalone-multi-vtep) | 15/15 | 15/15 PASS |
| [Kubernetes Multi-VTEP](../testing/quick-start.md#kubernetes-multi-vtep) | 17/17 | 17/17 PASS |

The [functional qualification record](../testing/functional-qualification-results.md) identifies the exact qualified source. These source-specific results cover bounded FRR interoperability, control
plane, actual packet forwarding, lifecycle and exact cleanup, with restart
recovery for Multi-VTEP and Operator/CNI contracts for Kubernetes. They do not
extend the historical v0.1.0 release claims or qualify arbitrary vendor
peers, platforms, automatic failover or production operations. See
[validation results](../testing/validation-results.md) and the
[contract matrix](../testing/test-suite-v2-framework.md).

The intended networking use cases are
[Single-VTEP OVN-to-External EVPN Integration](../use-cases/single-vtep.md)
and [Multi-VTEP OVN-to-External EVPN Integration](../use-cases/multi-vtep.md).
They do not imply qualification of every topology or deployment. CNI/Multus,
standalone OVN and Operator are deployment/integration mechanisms; ownership
and recovery are lifecycle requirements. Test Suite V2 qualification is
separate from the bounded fixture results in this matrix.
The [vendor interoperability plan](../roadmap/README.md#3-vendor-evpnvxlan-interoperability)
is future test planning, not release-snapshot acceptance or a production
interoperability guarantee.

See [deployment and operations](../guides/deployment-and-integration.md),
[topology scenarios](../guides/network-topologies.md),
[reliability and lifecycle](../guides/reliability-and-lifecycle.md),
[current publication candidate](../release/publication-readiness.md),
[historical release notes](../release/v0.1.0.md),
[test scenarios](../../TESTING_GUIDE.md),
[roadmap](../roadmap/README.md),
[security contract](../security/netlink-deployment-security-contract.md),
[known limitations](../known-issues/README.md), and
[validation-history archive](../internal/validation-history/README.md).
