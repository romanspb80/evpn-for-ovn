# OVN and OVS development directions

**Targets:** [ovn-org/ovn](https://github.com/ovn-org/ovn) and
[openvswitch/ovs](https://github.com/openvswitch/ovs). OVN is the intentional
networking foundation, not a replaceable implication of platform-neutral
orchestration. The
[historical roadmap](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/roadmap/upstream/ovn-ovs.md)
and its [full diagnostic registry](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/known-issues/ovn-ovs-issues.md)
remain available at the restructuring parent.

## Native EVPN state contract and interoperability

**Motivation and proposal:** improve documentation and, where evidence
supports it, regression coverage for native OVN EVPN integration with
externally supplied BGP state. Define logical-switch/network identity and
VNI mapping, Linux bridge/VXLAN state devices, remote VTEP, FDB and neighbor
semantics, authoritative observation, exact ownership and asynchronous
reconciliation. Explore a GoBGP interoperability example without implying
that native OVN requires GoBGP.

**Current status:** native OVN capabilities are upstream's. The project
translates GoBGP Type-2 state into owned Netlink objects that OVN consumes;
`ovn-controller` and OVS own native external VXLAN forwarding. D24 prohibits
attaching state VXLAN devices to `br-int` as system ports, Linux bridge
transit or a parallel workload dataplane in this integration. Other upstream
Linux forwarding architectures remain valid. Native OVN Geneve carries
intra-domain traffic; external EVPN uses VXLAN. See the
[architecture and pinned-source comparison](../../architecture/integrations.md).

**Dependencies and validation:** review the exact OVN/OVS versions and
existing upstream FRR multinode coverage; distinguish Linux state netdevs,
OVS tunnel interfaces and datapath backing devices. Test VNI/RT/next-hop
scope, MAC-only/MAC/IP import/export, withdrawal, independent external
forwarding and packet evidence, partial observation, restart and foreign-state
preservation. Potential contributions are documentation, an interoperability
example or a focused regression only after coverage review and independent
qualification. [U-05](../../known-issues/engineering-findings.md#contribution-backlog)
is not yet project-qualified.

## Lifecycle and diagnostic boundaries

**Motivation and proposal:** document exact controller versus integration
ownership for network, chassis, FDB and device lifecycle, including
asynchronous teardown, multiple external VTEPs, surviving owners and safe
restart recovery. Never mutate OVN-owned SB rows or controller-created patch
ports to force convergence; absence under incomplete observation is not
deletion authority.

**Current status:** historical OVN-001 is a reproduced northd crash with
unproven source-level root cause; OVN-002 is a distinct transient
Port_Binding reference observation without an independent trigger or
identified referring row. OVN-003 asynchronous patch teardown is expected
behavior. OVS-001 is a local maintenance-only OVSDB path limitation, not an
established OVS defect. Full classifications and evidence are in
[engineering findings](../../known-issues/engineering-findings.md#ovnovs-findings);
historical UP-01 maps to [U-08](../../known-issues/engineering-findings.md#contribution-backlog),
not to a confirmed fix.

**Dependencies and validation:** before any bug report or regression proposal,
obtain minimized current-source and exact-build reproductions, symbols/core,
cross-version comparison and duplicate review. Capture the transient
reference's table, row and transaction separately from the crash. Validate
ownership-safe per-MAC invalidation only if the maintenance path warrants it;
do not flush broad state or claim cleanup latency.

## Hardware-offload and scale research

**Motivation and proposal:** investigate whether a native OVN/OVS EVPN path
can coexist with hardware-offload-capable deployments, and what tunnel,
flow, NIC, driver and lifecycle contracts would be required. OKEP-5088
identified offload as a motivation for future OVN-handled encapsulation; it
is not a measured result for this project.

**Dependencies and validation:** specify hardware/software identities and
feature support, comparable workloads and topology, route scale, recovery,
packet path and offload counters before making claims. A research investigation
or documentation proposal may follow; no offload, scalability or performance
advantage is demonstrated. Type-5, RR and generalized multi-VTEP qualification
remain separate from the current Type-2 release scope.
