# Multi-VTEP OVN-to-External EVPN Integration

## Problem

Workloads placed on different OVN chassis need connectivity to an external
EVPN domain, without routing their ordinary intra-domain traffic through
EVPN or requiring a centralized gateway.

## Solution

Multiple OVN chassis participate using their own VTEPs, Node-Agents and
GoBGP speakers. Each chassis processes external EVPN Type-2 routes for its
local integration while OVN retains native forwarding inside the domain.
The external BGP speaker and VTEP are separate roles and may be co-located.

## Topology

[![Multi-VTEP intended topology](../uml/multi-vtep-overview.svg)](../uml/multi-vtep-overview.svg)

This describes intended architecture, not full use-case qualification. The
OVN domain with a common NBDB/SBDB control plane spans both chassis; each has
an independent Node-Agent, GoBGP speaker and VTEP, native Geneve connects the
chassis, and each VTEP has its own external VXLAN path. The
[Standalone Multi-VTEP and Kubernetes Multi-VTEP profiles](../testing/README.md#test-suite-v2-deployment-profiles)
passed [three-profile functional qualification](../testing/functional-qualification-results.md) (15/15 and 17/17) on the documented committed source.
The [editable source](../uml/multi-vtep-overview.puml) is maintained alongside
the SVG.

## Expected traffic paths

- **Native OVN:** workloads on chassis A and B communicate using OVN's
  intra-domain forwarding, independently of external EVPN Type-2 routes.
- **External via A:** a workload on A uses VTEP A and the VXLAN underlay to
  reach an external VTEP and workload, with a corresponding return path.
- **External via B:** a workload on B uses its own VTEP B and an external
  VXLAN path, with a corresponding return path.
- **Control plane and ownership:** the speakers exchange Type-2 reachability
  with the external domain; each chassis maintains its own route ownership.
  Route exchange is not itself evidence that either packet path works.

## Try this use case

Choose [Standalone Multi-VTEP](../testing/quick-start.md#standalone-multi-vtep)
(15 mandatory contracts) or [Kubernetes Multi-VTEP](../testing/quick-start.md#kubernetes-multi-vtep)
(17 mandatory contracts) to reproduce the networking scenario. Both use the
same OVN domain and distributed external integration; they differ in deployment
and workload lifecycle. Open the corresponding [Standalone sequence](../testing/v2-profile-execution.md#standalone-multi-vtep)
or [Kubernetes sequence](../testing/v2-profile-execution.md#kubernetes-multi-vtep)
while following the highlighted E2E log markers.

## Deployment options

The [standalone integration](../guides/deployment-and-integration.md#standalone-ovn-integration)
and [Kubernetes Operator](../guides/deployment-and-integration.md#kubernetes-operator)
are deployment mechanisms. [CNI/Multus](../guides/deployment-and-integration.md#kubernetes-secondary-cni--multus)
can provide secondary workload attachments in supported Kubernetes setups.
Consult the [capability matrix](../project/capability-matrix.md) for the
bounded implementation, rather than assuming any combination is supported.

## Implemented functionality and validation scope

Worker-local inventory, Node-Agent and Type-2 paths are implemented
experimentally. Earlier bounded Operator evidence records external forwarding from each
worker; later V2 Standalone and Kubernetes Multi-VTEP engineering runs
accepted 15 and 17 contracts respectively, including bounded lifecycle and
recovery. The later [functional qualification results](../testing/functional-qualification-results.md) qualify the documented source; see [actual sequence-to-log events](../testing/functional-qualification-log-map.md).
The separate [directly peered two-chassis fixture](../internal/validation-history/two-chassis.md)
does not include a distinct external EVPN domain. Test Suite V2 qualification
is separate and does not follow from either record.

## Limitations

Distributed external connectivity is **not automatic endpoint redundancy**.
It does not imply classical EVPN multihoming, ESI/DF procedures, automatic
failover through another VTEP, zero-loss migration or generalized mobility.
Production operation and generalized multi-VTEP lifecycle are unqualified.
Use trusted disposable environments and follow [security guidance](../../SECURITY.md).

## Deployment and architecture details

[Multi-VTEP placement](../guides/network-topologies.md#multi-worker--multi-vtep-placement) ·
[Deployment and operations](../guides/deployment-and-integration.md) ·
[Network topology and forwarding](../architecture/network-topologies.md) ·
[Reliability and lifecycle](../guides/reliability-and-lifecycle.md) ·
[Use-case index](README.md)
