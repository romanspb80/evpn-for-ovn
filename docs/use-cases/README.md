# EVPN networking use cases

EVPN-for-OVN connects workloads in the OVN domain with workloads in an
external EVPN domain. Choose the topology by the number of participating
OVN-side VTEPs:

- [Single-VTEP OVN-to-External EVPN Integration](single-vtep.md)
- [Multi-VTEP OVN-to-External EVPN Integration](multi-vtep.md)

Both are experimental. A topology diagram describes the intended architecture,
not proof that every deployment or lifecycle combination has passed
qualification. [Deployment and integration](../guides/deployment-and-integration.md)
describes standalone, Operator and CNI/Multus mechanisms; these are not
additional networking use cases.

[Choose a profile and run the E2E Quick Start](../testing/quick-start.md).
All three documented profiles passed [three-profile functional qualification](../testing/functional-qualification-results.md)
on the recorded source. The [actual sequence-to-log correspondence](../testing/functional-qualification-log-map.md)
shows the observed steps for each profile.

## Bounded fixture evidence

<a id="two-chassis-evpn-type-2-connectivity"></a>

The [directly peered two-chassis fixture](../internal/validation-history/two-chassis.md)
recorded Type-2 exchange and bidirectional VXLAN forwarding between two
chassis managed by the OVN control plane. It did **not** establish connectivity
through multiple OVN-side VTEPs to a distinct external EVPN domain.
Its results are supporting evidence for that fixture, not qualification of
the Multi-VTEP use case.

<a id="integrating-ovn-with-an-external-evpnvxlan-fabric"></a>
<a id="connect-ovn-workloads-to-an-external-evpnvxlan-fabric"></a>

For the external integration goal, start with the
[Single-VTEP](single-vtep.md) or [Multi-VTEP](multi-vtep.md) page.

## Supporting guides

<a id="provision-a-kubernetes-secondary-network"></a>
[Kubernetes secondary network](../guides/deployment-and-integration.md#kubernetes-secondary-cni--multus)

<a id="recover-safely-from-failures-and-missed-cleanup"></a>
[Recovery and ownership](../guides/reliability-and-lifecycle.md#recovery-and-ownership)

<a id="operate-evpn-across-multiple-worker-nodes"></a>
[Multi-worker placement](../guides/network-topologies.md#multi-worker--multi-vtep-placement)

<a id="integrate-with-an-existing-standalone-ovn-deployment"></a>
[Standalone integration](../guides/deployment-and-integration.md#standalone-ovn-integration)

<a id="deploy-and-operate-through-kubernetes-operator"></a>
[Kubernetes Operator](../guides/deployment-and-integration.md#kubernetes-operator)
