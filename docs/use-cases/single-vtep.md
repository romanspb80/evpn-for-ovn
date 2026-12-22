# Single-VTEP OVN-to-External EVPN Integration

## Problem

Workloads in an OVN domain need to reach workloads in an external EVPN/VXLAN
network without replacing their existing OVN networking.

## Solution

One participating OVN-side VTEP connects the domains. A Node-Agent drives a
GoBGP speaker that exchanges BGP EVPN Type-2 endpoint reachability with an
external speaker; OVN/OVS forwards workload packets over VXLAN to the external
VTEP. The external speaker and
VTEP are distinct roles, though one device may provide both.

## Topology

[![Single-VTEP intended topology](../uml/single-vtep-overview.svg)](../uml/single-vtep-overview.svg)

This is an intended topology, not a deployment recipe or a complete
interoperability qualification. The [editable source](../uml/single-vtep-overview.puml)
is maintained alongside the SVG.

## Expected traffic paths

- **Inside OVN:** local workload traffic follows native OVN forwarding;
  it does not require external EVPN routes.
- **To the external domain:** workload traffic uses the OVN-side VTEP and
  VXLAN underlay to reach the external VTEP and workload. Return traffic uses
  the corresponding reverse path.
- **Control plane:** BGP EVPN Type-2 exchanges endpoint MAC/IP reachability
  and VTEP next hops; BGP does not forward the workload packets.

## Try this use case

[Try Standalone Single-VTEP](../testing/quick-start.md#standalone-single-vtep)
in a disposable laboratory: follow the topology, resource requirements,
[sequence diagram with matching E2E log markers](../testing/v2-profile-execution.md#standalone-single-vtep),
E2E commands, logs and expected 11-contract result.

## Deployment options

Use the experimental [standalone path](../guides/deployment-and-integration.md#standalone-ovn-integration)
or a supported [Kubernetes Operator profile](../guides/deployment-and-integration.md#kubernetes-operator).
[CNI/Multus](../guides/deployment-and-integration.md#kubernetes-secondary-cni--multus)
is a separate secondary-workload integration mechanism. Not every combination
is implemented or qualified.

## Implemented functionality and validation scope

Experimental Type-2 import/export and standalone and Kubernetes integration
paths exist. Separate bounded external-peer fixtures recorded route exchange
and selected forwarding checks; they do not establish arbitrary external
fabric or vendor interoperability. See the [capability matrix](../project/capability-matrix.md)
and [standalone evidence](../internal/validation-history/standalone-type2.md)
for exact boundaries. Test Suite V2 qualification is separate from those
recorded results and is not established by this diagram. The Standalone Single-VTEP
profile passed 11/11 in [three-profile functional qualification](../testing/functional-qualification-results.md); see [actual log events](../testing/functional-qualification-log-map.md#standalone-single-vtep). Earlier records remain historical; these results do not establish production readiness.

## Limitations

The project is not production-qualified. Route exchange alone does not prove
bidirectional packets. Platform compatibility, recovery and release support
are bounded by the chosen deployment; OVN-Kubernetes and Neutron integrations
remain planned. Follow the [security guidance](../../SECURITY.md) and use only
trusted disposable environments for live examples.

## Deployment and architecture details

[Deployment and operations](../guides/deployment-and-integration.md) ·
[Network topology and forwarding](../architecture/network-topologies.md) ·
[Type-2 ownership and recovery](../architecture/type2-restart-ownership.md) ·
[Use-case index](README.md)
