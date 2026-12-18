# OVN-Kubernetes development directions

**Target:** [ovn-kubernetes/ovn-kubernetes](https://github.com/ovn-kubernetes/ovn-kubernetes).
This is an integration and design investigation, not an implemented adapter,
accepted provider ABI or defect report. The complete historical
[roadmap](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/roadmap/upstream/ovn-kubernetes.md)
and [unsubmitted provider-seam proposal](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/issues/ovn-kubernetes-gobgp-provider-proposal.md)
record historical INT-03 and its prerequisites.

## Native VTEP and Netlink contracts

**Motivation and proposal:** explore native OVN EVPN VTEP integration and
clearly defined Netlink FDB/neighbor, VNI, remote VTEP and lifecycle contracts
for cloud-native orchestration. Compare documented SVD/VLAN behavior with
OVN-handled external VXLAN, including ownership, coexistence, recovery and
compatibility with existing consumers.

**Current architectural positioning:** EVPN-for-OVN builds upon the
Netlink-programmed EVPN integration model adopted from OVN-Kubernetes. Its
GoBGP-based integration leverages native OVN/OVS VXLAN forwarding, realizing
the direction identified as future work in OKEP-5088. In this specific
dataplane-integration aspect, it advances beyond the SVD-based architecture
retained at the previously inspected OVN-Kubernetes revision `1cdc3f0`.
This is not overall product superiority, feature parity, a performance or
offload result, or a claim that the project invented native OVN EVPN. The
status of native-VTEP migration in current upstream master is unverified.
The [source comparison](../../architecture/integrations.md#lineage-and-architectural-direction)
records the revisions and the legitimate SVD/Linux forwarding design.

**Dependencies and validation:** pin the actual upstream source and APIs;
compare CUDN, VTEP, MAC-VRF/IP-VRF, `RouteAdvertisements`, Linux devices and
OVN state. Establish exact VNI, endpoint and VTEP ownership and check native
controller behavior, withdrawal, restart and foreign-state isolation with
route and packet evidence. A design discussion, documentation or regression
contribution is possible after independent project and upstream qualification.
See [U-06](../../known-issues/engineering-findings.md#contribution-backlog).

## Orchestration and interoperability

**Motivation and proposal:** start with an external integration that consumes
selected network/VTEP/endpoint intent. If insufficient, investigate a narrow
provider-neutral control-plane seam for desired peer, VRF, policy and route
state with explicit capabilities. A GoBGP mapping must respect the existing
provider configuration owner; changing a container image is not a drop-in
replacement for FRR/frr-k8s-specific APIs and reconciliation.

**Current status:** no compatible OVN-Kubernetes adapter or GoBGP provider
seam is implemented here. Existing upstream FRR users and their deployment
behavior remain legitimate; EVPN-for-OVN intentionally uses GoBGP and retains
FRR as an external peer. A separate FRR-managed empty-VRF reload issue is
[U-10](../../known-issues/engineering-findings.md#contribution-backlog),
future research only if that integration becomes relevant, not a selected
GoBGP-runtime defect.

**Dependencies and validation:** establish one writer per BGP, OVN and
kernel object; do not take over ovnkube-node's devices, OVN rows, FDBs,
routes or FRR configuration. Compare MAC-only/MAC-IP route and withdrawal
semantics, peer policy and restart behavior on pinned versions before an
external-adapter experiment. Type-5/IP-VRF, DCI and RR require separate
design and acceptance. A design discussion or interoperability example is
not ready for submission without version, duplicate and lifecycle evidence.

## Multi-VTEP and forwarding boundaries

Multi-VTEP is an external EVPN integration direction: multiple chassis
participate in the OVN domain, each with its own VTEP, speaker and owned state;
native OVN Geneve remains the intra-domain path. Prove per-node identity,
route and remote-state reconciliation, survivor forwarding and last-owner
cleanup independently of orchestration readiness. This is not a claim of
ESI/DF multihoming, automatic failover or completed current qualification.
Hardware-offload compatibility is research only and needs actual platform,
driver and dataplane evidence.
