# k8gobgp and PureLB development directions

**Targets:** [purelb/k8gobgp](https://github.com/purelb/k8gobgp) and, where
appropriate, [purelb/gobgp-netlink](https://github.com/purelb/gobgp-netlink).
These are proposed development directions, not an assertion that the
provider lacks general Netlink or EVPN support. The
[historical roadmap](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/roadmap/upstream/k8gobgp.md)
and [peer-security plan](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/roadmap/upstream/bgp-peer-security.md)
are the complete source texts.

The selected provider v0.2.8 manages `BGPConfiguration`, global speaker
identity, peers, address families, VRFs and its daemon. The project Framework
owns its receipt-scoped Type-2 paths; OVN/OVS owns forwarding. The provider
already supports general connected-route Netlink import/kernel route export;
avoid enabling competing writers. Exact pins and the example's independently
managed provider image are in [runtime dependencies](../../architecture/runtime-dependencies.md).
EvpnCore does not own the provider CRDs or DaemonSet; its example
`gobgpImage` field is inert, not an Operator-managed daemon deployment.

## Declarative EVPN endpoint intent

**Motivation and proposal:** investigate whether a provider-neutral,
Kubernetes-oriented desired-state contract can represent an endpoint's
MAC-only or MAC/IP identity, network/VNI, route distinguisher and targets,
VTEP/next hop, and declarative Type-2 advertisement. Specify creation,
updates, withdrawal, deletion, idempotent reconciliation, status and
authorization, including how endpoint or network deletion, process restart,
stale observations and ownership conflicts are handled.

**Current status and boundary:** provider VRF RD/RT configuration is not a
per-endpoint route-intent collection. The project already translates
authorized endpoint observations to GoBGP AddPath and exact-UUID DeletePath;
its CNI and standalone observers have different authority sources. OVN
provenance, endpoint authorization, per-node identity, recovery fences and
Netlink receipts are project/integration concerns, not automatically generic
k8gobgp API requirements. A provider-neutral interface or external route
writer may be preferable to adding a CRD; first decide the upstream consumer
and a single writer per route. Never infer ownership from a matching RIB tuple.

**Dependencies and validation:** define stable identities and scope, network
policy and authoritative observation; compare the provider's existing APIs
and reconcile loops. Test MAC-only/MAC/IP, update/delete, exact withdrawal,
partial or unavailable inventory, competing writers, manager/daemon/agent
restart and foreign-route preservation. A design discussion or documentation
contribution is possible only after this comparison; no accepted upstream
abstraction or submission-ready proposal is established. See
[U-07](../../known-issues/engineering-findings.md#contribution-backlog) and
[route ownership](../../architecture/type2-restart-ownership.md).

## EVPN-aware Netlink reconciliation

**Motivation and proposal:** determine which responsibilities belong in
k8gobgp, its gobgp-netlink fork, or an external integration before proposing
EVPN-aware FDB and neighbor reconciliation. An explicit contract would cover
network/VNI, remote VTEP/next-hop and MAC/IP semantics; creation, replacement
and withdrawal; exact per-object ownership; restart observation and recovery;
and preservation of unrelated routes, devices, FDBs and neighbors.

**Current status:** this project already reconciles owned Linux integration
state with authoritative Type-2 observations and receipts. Under D24, its
Linux bridge/VXLAN objects represent EVPN state consumed through Netlink by
OVN; native OVN/OVS, not Linux bridge transit, forwards workloads. This
constraint is specific to this integration, not a judgment on legitimate
Linux-based forwarding designs upstream.

**Dependencies and validation:** audit the exact fork's existing Netlink
implementation and writer boundaries first; general kernel route support does
not establish EVPN FDB/neighbor support. Exercise shared VNI/VTEP and
multi-owner deletion, daemon/agent restart, stale or partial snapshots and
foreign-state preservation. A research investigation followed by an API
design, documentation or regression test may be appropriate; no upstream
defect or contribution readiness is implied. See
[U-05 and U-07](../../known-issues/engineering-findings.md#contribution-backlog)
and the [OVN state-contract direction](ovn-ovs.md#native-evpn-state-contract-and-interoperability).

## Configuration ownership and recovery

**Motivation and proposal:** make provider-owned desired configuration,
external path writers, session continuity and stale-state recovery explicit.
Document how the manager reconciles BGPConfiguration, peer/AF/VRF changes,
and what survives manager versus daemon restart. Define safe stale
configuration handling and recovery only for exactly identified owned
objects; a missing or incomplete observation cannot authorize broad cleanup.

**Current status:** historical FW-02 addressed competing configuration
writers; FW-04 addressed broader agent/controller/daemon/device recovery.
[U-07](../../known-issues/engineering-findings.md#contribution-backlog)
concerns provider API, Type-2 receipts and restart qualification, not proof
that either historical task is complete. Separately, U-04 tracks an
upstream-reported persistent stale-socket problem: the fix is upstream but
absent from selected v0.2.8; local reproduction and upgrade qualification
remain pending. Never unlink a potentially live provider socket.

**Dependencies and validation:** independently identify process, socket,
storage and configuration ownership; test manager-only and daemon restart,
stale versus live sockets, reattestation, session continuity or deliberate
reconnect, receipt persistence and foreign preservation. A documentation
contribution or regression test is possible after exact-provider
qualification; no unverified workaround or guaranteed uninterrupted session
is proposed.

## Type-5 and advanced routing

**Motivation and proposal:** research provider-neutral IP-VRF/Type-5 prefix
intent, RD/RT and L3-VNI policy, next-hop/IRB ownership, route reflection and
peer/client lifecycle. A schema field or GoBGP route-family capability does
not establish a project routed dataplane or RR integration.

**Dependencies and validation:** first specify separate prefix and VRF
ownership, policy, failure/recovery and loop-prevention contracts; compare
actual fork/provider capabilities. Validate import, export, withdrawal,
forwarding and RR failover independently, without weakening Type-2 safety.
Potential contribution: design discussion or research investigation. This is
future work, outside current Type-2 acceptance; see
[U-11](../../known-issues/engineering-findings.md#contribution-backlog).

## Peer authentication and Secret rotation

The pinned v0.2.8 provider already implements neighbor and peer-group
`authPasswordSecretRef`; adding the field again would be incorrect. The
[detailed unsubmitted proposal](k8gobgp-peer-auth-rotation-proposal.md)
restores the source observations, controlled reconfiguration design and
FRR-based validation matrix. Historical SEC-01 addresses remote BGP security
and FW-02 the single configuration writer; current U-09 tracks the
source-supported rotation investigation. Neither establishes a live defect
or the behavior of newer upstream versions.
