# Network-state programming

EVPN for OVN uses GoBGP for BGP/EVPN control-plane state and OVN/OVS for
workload forwarding. The Netlink integration reconciles Linux state consumed
by OVN/OVS; it does not replace OVN/OVS as the workload dataplane. A Linux
bridge is not an independent workload forwarding path.

## Lineage and architectural direction

The [2018-09-12 prototype](https://github.com/romanspb80/evpn-for-ovn/tree/63777a5b23cd66f9776cb9a7c9de735773e860ec)
predates OVN-Kubernetes EVPN. The project owner confirms that the later
Netlink-programmed integration used OVN-Kubernetes EVPN as a reference
architecture; the exact reference revision has not been established. The
earliest identified Go framework commit in local history is
[`38f0821`](https://github.com/romanspb80/evpn-for-ovn/commit/38f0821)
on 2026-11-02; this does not establish when the framework was first
implemented. Netlink-programmed EVPN integration is not claimed as an original
invention of this project.

EVPN-for-OVN builds upon the Netlink-programmed EVPN integration model adopted
from OVN-Kubernetes. Its GoBGP-based integration leverages native OVN/OVS
VXLAN forwarding, realizing the architectural direction originally identified
as future work in
[OKEP-5088](https://ovn-kubernetes.io/master/okeps/okep-5088-evpn/).
The original OKEP was merged on 2025-12-12 at
[`4568650`](https://github.com/ovn-kubernetes/ovn-kubernetes/commit/4568650412f85cdcf7671c74d2e9b3bb67d3b366).

In this specific aspect of dataplane integration, EVPN-for-OVN advances beyond
the SVD-based architecture retained by the inspected OVN-Kubernetes revision
[`1cdc3f067ee9b9b6e1541505928c8ecac69aa327`](https://github.com/ovn-kubernetes/ovn-kubernetes/tree/1cdc3f067ee9b9b6e1541505928c8ecac69aa327).
The project adopts native OVN EVPN capabilities rather than implementing a
separate Linux bridge-based workload forwarding path. End-to-end qualification
of the current Test Suite V2 implementation remains in progress. This is not a
claim of overall superiority, feature parity, measured performance or
qualified hardware offload. OVN is the intentional networking foundation;
platform-agnostic means deployment, orchestration and cloud-management choices,
not independence from OVN. GoBGP is the intentionally selected BGP
implementation.

At that OVN-Kubernetes revision,
the [EVPN node controller](https://github.com/ovn-kubernetes/ovn-kubernetes/blob/1cdc3f067ee9b9b6e1541505928c8ecac69aa327/go-controller/pkg/node/controllers/evpn/evpn_node_controller.go)
still creates the SVD-based devices described by
[upstream EVPN documentation](https://ovn-kubernetes.io/master/features/bgp-integration/evpn/)
and [merged PR #5988](https://github.com/ovn-kubernetes/ovn-kubernetes/pull/5988).
This is a bounded source comparison, not proof about every release or every
upstream development path: the overall native-VTEP migration status remains
unverified. [OKEP-5296](https://ovn-kubernetes.io/master/okeps/okep-5296-bgp/)
describes the related BGP integration.

The initial OKEP-5088 design reflects the functionality available when it was
proposed. FRR and Zebra exchange BGP and program or observe kernel state;
OVN-Kubernetes manages a VLAN-filtering Linux bridge, a Single VXLAN Device
(SVD), VLAN-to-VNI mappings, per-network VRFs, and OVS internal ports for L2
UDNs. The L2 SVI provides the neighbor table for ARP suppression; an existing
`ovn-k8s-mpx` management port connects the UDN to its IP-VRF. Workload traffic
actually transits the Linux bridge/SVD or Linux VRF as applicable. SVD was
chosen for simplicity and fewer devices than one VXLAN device per network,
at the cost of VLAN-based scale limits. The proposal initially scopes EVPN to
local gateway mode and identifies OVN VTEP and shared gateway mode as future
work. Linux forwarding is a valid design, not an error. In its
[Alternatives section](https://ovn-kubernetes.io/master/okeps/okep-5088-evpn/#alternatives),
OKEP-5088 explicitly identifies hardware offload as a motivation for future
OVN-handled encapsulation in shared gateway mode. That motivation is not
experimental evidence or hardware-offload qualification for EVPN-for-OVN.

## Architecture comparison

| Aspect | OVN-Kubernetes documented SVD | Native OVN EVPN | EVPN-for-OVN selected design |
|---|---|---|---|
| BGP and state programming | FRR/Zebra and FRR-K8S; node controllers manage devices and local entries. | External BGP daemon and Linux FDB/neighbor state delivered by Netlink. | GoBGP plus Node-Agent; validates Type-2, VNI, route target and next hop, reconciles owned state and uses receipts for local paths. Node-Agent is not a complete Zebra replacement. |
| State and ownership | Linux bridge/SVD, VLAN-to-VNI, SVI and VRFs; OVN-Kubernetes and FRR have distinct responsibilities. | Dynamic-routing configuration maps logical switch to VNI; `ovn-controller` consumes Linux state and OVN databases. | Per-chassis state bridge/VXLAN and owned FDB/neighbors represent integration state, not transit. OVN owns its flows and native tunnel. |
| External forwarding / VTEP | OVS internal port and Linux bridge/SVD encapsulate and decapsulate VXLAN; Linux VRF handles applicable routed traffic. | OVN realizes remote VTEPs and installs OpenFlow on flow-based OVS VXLAN tunnel ports. OVS encapsulates and decapsulates workload traffic. | Native OVN/OVS external VXLAN path; no Linux bridge transit or parallel dataplane. |
| Deployment and lifecycle | Kubernetes UDN/CUDN, VTEP and route-advertisement resources, FRR-K8S. | Networking capability, not a complete BGP or orchestration product. | Microservices, standalone and Kubernetes Operator; secondary CNI where supported. Ownership, reconciliation and recovery have explicit [boundaries](type2-restart-ownership.md). |
| Intra-domain traffic | OVN Geneve where applicable, distinct from external EVPN. | native OVN Geneve within an OVN domain; external EVPN uses VXLAN. | Same separation; each participating chassis has its own VTEP, speaker and owned state. |
| Routes and qualification | OKEP describes Type-2 MAC/IP and Type-5 IP prefixes; implementation/release support must be checked separately. | Consumes integration state; protocol support depends on the external daemon. | Selected import/export is Type-2; bounded Multi-VTEP lifecycle passed [three-profile functional qualification](../testing/functional-qualification-results.md). Generalized lifecycle and Type-5 remain outside the established results. |

[OVN dynamic-routing documentation](https://docs.ovn.org/en/latest/topics/dynamic-routing/architecture.html#evpn-ethernet-vpn-integration)
describes the external daemon, FDB/neighbor Netlink exchange and logical-switch
VNI mapping. At the project's pinned OVN source
[`da7afdb`](https://github.com/ovn-org/ovn/tree/da7afdb1bffa5ff752f2e8ae50ffd7aecd2907f3),
`controller/neighbor-exchange.c` consumes state,
`controller/evpn-binding.c` associates remote VTEPs with datapaths and tunnel
ports, `controller/encaps.c` creates flow-based EVPN tunnel interfaces,
and `controller/physical.c` participates in forwarding realization.
The [image source pins](../../deploy/kind/Dockerfile.ovn-ovs) separately identify
OVS executable revision `b89dc80f0143f5bf3f58c48d54e82cc7f8d29da8` and
OVN-linked OVS library revision `ba8649c1c3aec12a6f93877064c40d63ebbf3545`.
The pinned OVS
[`lib/netdev-vport.c`](https://github.com/openvswitch/ovs/blob/b89dc80f0143f5bf3f58c48d54e82cc7f8d29da8/lib/netdev-vport.c)
contains tunnel vport configuration.
The Linux VXLAN state netdev, an OVSDB tunnel interface and any OVS kernel
datapath tunnel backing device are different objects. Native OVS forwarding
need not be userspace-only.

**D24: native OVN EVPN integration only.** State VXLAN devices must not be
attached to `br-int` as system ports; do not introduce Linux bridge transit,
a parallel dataplane or the deprecated LinuxVXLANBackend. In Standalone Single-VTEP, the state
device uses UDP 60100 and native EVPN forwarding uses UDP 4789; this separation
is a project fixture choice, not a universal EVPN requirement. External FRR
peers may legitimately use Linux forwarding.

Potential benefits include a simpler logical packet path, unified OVN/OVS
forwarding, less dependence on Linux bridge transit, possible OVS hardware
offload, hybrid Geneve and external VXLAN, the GoBGP ecosystem and deployment
beyond Kubernetes. These are architectural possibilities, not measurements.
Single-VTEP and Multi-VTEP both connect the OVN domain to a distinct external
fabric. Multi-VTEP additionally uses multiple OVN chassis, intra-domain Geneve,
and per-chassis external VTEP, BGP integration and state ownership. Neither
ESI/DF multihoming nor automatic workload failover is claimed.

## Conceptual diagrams

These text diagrams use the repository's fenced-text convention and show
intended architecture, not observed packet evidence. Legend: `-B->` BGP,
`-C->` control/state exchange, `-N->` Netlink, `-O->` OpenFlow programming,
`<==>` bidirectional workload forwarding; `...>` denotes architectural
evolution. Reverse arrowheads indicate bidirectional exchange. Control and
workload rows are independent; BGP daemons do not forward workload packets.

### 1. Shared Netlink-programmed lineage

```text
OVN-Kubernetes EVPN reference -C-> Netlink-programmed integration model
                                          |
                                          C
                                          v
                              EVPN-for-OVN native integration design
```

### 2. OVN-Kubernetes SVD-based forwarding

```text
LOCAL CHASSIS                                           | EXTERNAL FABRIC
                                                        |
Control and state:                                      |
  FRR/Zebra <-B---------------------------------------->| BGP peer
  FRR/Zebra -N-> Linux bridge FDB and SVI neighbors     |
  OVN-Kubernetes node-controller -C-> device config:    |
    bridge, SVD, VLAN/VNI, SVI, VRF, OVS internal port |
                                                        |
Workload forwarding (MAC-VRF):                          |
  workload <==> OVN/OVS <==> OVS internal port          |
    <==> Linux bridge <==> SVD <== VXLAN ==============>| VTEP/fabric
                                                        |
Workload forwarding (applicable IP-VRF):                |
  workload <==> OVN/OVS <==> ovn-k8s-mpx <==> Linux VRF |
    <==> bridge VLAN/SVI <==> SVD <== VXLAN ===========>| VTEP/fabric
```

### 3. Native OVN EVPN forwarding

This example uses GoBGP and Node-Agent for the external integration; native
OVN itself does not require either component.

```text
LOCAL CHASSIS                                           | EXTERNAL FABRIC
                                                        |
Control and state:                                      |
  GoBGP <-B-------------------------------------------->| BGP peer
  GoBGP <-C-> Node-Agent                                |
  Node-Agent -N-> [state FDB/neighbors]                 |
  [state FDB/neighbors] -N-> ovn-controller            |
  State devices: Linux bridge/VXLAN                     |
  NB/SB logical network + VNI -C-> ovn-controller       |
  ovn-controller -O-> OVS OpenFlow rules                |
  OVN endpoint observation -C-> Node-Agent -C-> GoBGP   |
                                                        |
Workload forwarding:                                    |
  workload <==> OVN/OVS OpenFlow <==> native OVS VXLAN  |
    tunnel <================ VXLAN ====================>| VTEP/fabric
```

### 4. EVPN-for-OVN integration

```text
LOCAL CHASSIS                                           | EXTERNAL FABRIC
                                                        |
Control and state:                                      |
  GoBGP <-B-------------------------------------------->| BGP peer
  GoBGP <-C-> Node-Agent                                |
  Node-Agent -N-> [owned state FDB/neighbors]           |
  [owned state FDB/neighbors] -N-> ovn-controller      |
  State devices: Linux bridge/VXLAN                     |
  NB/SB logical network + VNI -C-> ovn-controller       |
  ovn-controller -O-> OVS OpenFlow rules                |
  OVN endpoint observation -C-> Node-Agent -C-> GoBGP   |
                                                        |
Workload forwarding:                                    |
  workload <==> OVN/OVS OpenFlow <==> native OVS VXLAN  |
    tunnel <================ VXLAN ====================>| VTEP/fabric
```

Linux state devices appear only in the control/state rows; the native OVS
logical tunnel and any kernel datapath backing device are distinct objects.

### 5. Evolution of the forwarding architecture

```text
OVN-Kubernetes SVD: OVS <==> Linux bridge <==> SVD <==> external VXLAN
                         ...> OKEP-5088 future OVN VTEP direction
EVPN-for-OVN design: OVS OpenFlow <==> OVS VXLAN <==> external fabric
                     Netlink state -C-> OVN; not a workload path
```

Sources were reviewed on 2026-12-06. Mutable upstream documentation describes
its current content, not all past releases. Historical Standalone Single-VTEP Engineering Run #5 initialized
Linux state devices and the native OVS EVPN tunnel, but its GoBGP CLI
observation failed; Node-Agent, end-to-end forwarding and lifecycle were not
executed. The historical CLI comparison (record Q1.10.15a)
did not execute either CLI variant. These facts do not
alter earlier release records or establish V2 qualification.

## Netlink-Programmed — selected experimental release integration

The framework reads complete GoBGP Type-2 snapshots, validates network/VNI/RT
and next-hop policy, and reconciles only owned Linux FDB/neighbor entries.
Local export observes authorized OVN endpoint state and advertises exact
Type-2 paths through GoBGP. Ownership receipts and stable observations gate
mutation and withdrawal. OVN controllers consume the integration state and
program the OVS forwarding path.

The real OVN/OVS plus Linux-veth CNI mode requires root:root
`SO_PEERCRED` and kernel `SO_PEERPIDFD` on the connected Unix peer. This
requirement is independent of continuity configuration. Standalone export
uses protected authorization policy and actual speaker attestation.

## OVSDB-Programmed — maintenance and tests only

The direct OVSDB code is retained for basic maintenance and isolated regression
tests. It is not the selected candidate forwarding mode and does not have
release-level restart/withdrawal acceptance; it is outside selected release
deployment scope. No equivalence or performance comparison with the Netlink
path is claimed.

## Boundaries

- BGP routes are control-plane state; packet forwarding must be independently
  verified through OVN/OVS and packet evidence.
- OVN Geneve provides connectivity within an OVN domain; this does not
  depend on EVPN Type-2.
- FRR is an external peer in bounded interoperability fixtures, not a
  replacement project control plane.
- `bgp_ad_handler` and legacy management RPC services are not part of the
  supported Operator Netlink profile.
- Benchmark-only provenance bypass options are excluded from supported secure
  profiles and acceptance runs.
- These programming choices are separate from deployment lifecycle,
  CNI/Multus endpoint integration, platform and provider choice. The current
  platform is project-owned OVN/OVS; OVN-Kubernetes and Neutron / ML2-OVN are
  planned. The Operator currently accepts only the `k8gobgp` provider.

See [component responsibilities](framework-architecture.md),
[network topologies](network-topologies.md), and the [candidate record](../release/publication-readiness.md).
