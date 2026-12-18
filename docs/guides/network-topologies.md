# Network topologies

Topology describes VTEP placement and forwarding paths, not a separate
deployment mechanism or a guarantee that every configuration is supported.
Start with the [networking use cases](../use-cases/README.md).

## Single-VTEP placement

One participating chassis connects an OVN domain to an external EVPN domain.
The [Single-VTEP overview](../use-cases/single-vtep.md) distinguishes BGP
Type-2 exchange from OVN/OVS VXLAN workload forwarding. The external BGP
speaker and external VTEP are distinct roles, even when co-located.

## Multi-worker / multi-VTEP placement

Multiple chassis in the OVN domain each have an OVN-side VTEP, Node-Agent
and GoBGP speaker. The [Multi-VTEP overview](../use-cases/multi-vtep.md)
shows each participating chassis with a direct external VXLAN path into one
external EVPN domain. A common OVN NBDB/SBDB control plane is a normal OVN topology property,
not the defining use case.

Traffic between workloads inside the OVN domain uses native OVN forwarding,
typically Geneve between chassis. It does not need EVPN Type-2. External
workload traffic uses the relevant OVN/OVS VTEP and external VXLAN path;
BGP carries routes rather than packets. Each chassis has its own identity
and route ownership.

Worker-local inventory and templates are experimental. A bounded Operator
fixture reported external forwarding for each worker, but did not establish
worker-to-worker traffic, restart, withdrawal or relocation in that attempt.
It does not qualify the complete Multi-VTEP use case. Distributed VTEPs do
not imply ESI/DF multihoming, automatic endpoint failover or generalized
mobility.

## Bounded directly peered fixture

The [two-chassis record](../internal/validation-history/two-chassis.md)
documents two OVN/OVS namespaces with a common NB/SB and directly peered GoBGP
speakers. Its reported bidirectional VXLAN, reconciliation, Agent-A restart
and cleanup results apply to that fixture. It does not establish a distinct
external EVPN domain or the full Multi-VTEP use case.

## Further details

See the [architecture topology reference](../architecture/network-topologies.md),
[deployment and integration](deployment-and-integration.md),
[reliability guide](reliability-and-lifecycle.md), and
[diagram library](../uml/README.md). The
[two-worker example](../../deploy/operator/examples/two-worker/README.md)
describes a constrained Kubernetes configuration, not general lifecycle
acceptance.
