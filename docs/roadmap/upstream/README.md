# Upstream development roadmap

This programme translates historical proposals into evidence-led development
directions; it is not an upstream issue tracker or a delivery commitment.
The [project roadmap](../README.md) owns project-wide plans,
[known limitations](../../known-issues/README.md) summarize operational limits,
[engineering findings](../../known-issues/engineering-findings.md) own observations
and the U-01 through U-11 contribution backlog, and
[accepted contributions](../../project/upstream-contributions.md) records
accepted project-author work. [Testing documentation](../../testing/README.md)
and Test Suite V2 have separate validation contracts; these roadmaps are not
qualification.
Each item below is a potential contribution, not authorization or readiness to
submit. Check exact versions, existing upstream work, evidence and ownership
before any future contribution.

| Target | Development programme |
|---|---|
| [k8gobgp and PureLB Netlink](k8gobgp.md) | Endpoint intent, ownership-safe reconciliation, provider recovery and peer security. |
| [GoBGP and its PureLB fork](gobgp.md) | Type-2 lifecycle/API, interoperability, scaling, concurrency and Unix transport. |
| [OVN-Kubernetes](ovn-kubernetes.md) | Native OVN VTEP integration and a possible cloud-native control-plane seam. |
| [OVN and OVS](ovn-ovs.md) | Native EVPN Netlink state contracts, lifecycle, interoperability and offload research. |
| [Peer authentication rotation proposal](k8gobgp-peer-auth-rotation-proposal.md) | Detailed unsubmitted v0.2.8 source-based proposal and reproduction prerequisites. |

## Architecture and qualification boundary

GoBGP is the intentional BGP implementation and OVN/OVS the intentional
networking foundation. Platform independence concerns orchestration and
deployment, not removal of OVN. In this project's D24 native integration,
Linux bridge/VXLAN devices carry EVPN state consumed through Netlink; they are
not a workload forwarding path. Native OVN/OVS forwards external EVPN VXLAN
traffic, while OVN Geneve remains intra-domain. Other projects may legitimately
use Linux forwarding. The [architecture comparison](../../architecture/integrations.md)
explains the bounded OVN-Kubernetes lineage and ownership distinction.

The current project scope is Type-2; Type-5/IP-VRF, route reflection and
generalized multi-VTEP lifecycle are future work, not additions to release
acceptance. Historical harness corrections (record Q1.10.25d) had 91 offline tests passing;
Engineering Run #8 failed during Node-Agent startup observation, with no
preserved startup log to establish the exact cause. These are historical
findings, not the current verification state. The three Test Suite V2 profiles
passed [three-profile functional qualification](../../testing/functional-qualification-results.md) on the documented committed source. Upstream claims require their own verification. Legacy
acceptance infrastructure has not been retired. See the
[maintained V2 entrypoint](../../../tests/e2e/v2/README.md).

## Historical recovery and disposition

The release restructuring commit `0d3a4525ce020d134586b310d2524ca1804aa236`
removed the documents below. Its parent is
`ae07988afdd08b860eb45221ed50c01e1995769f`, so the links identify the complete
historical texts, not a reconstruction of their original wording. The local
Git objects were inspected; external links were not independently checked
during this restoration. Historical statuses and broken historical links are
not current commitments.

| Historical material at `ae07988` | Disposition in this programme |
|---|---|
| [Upstream index](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/roadmap/upstream/README.md), [k8gobgp](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/roadmap/upstream/k8gobgp.md), [peer security](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/roadmap/upstream/bgp-peer-security.md), [rotation draft](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/issues/k8gobgp-peer-auth-rotation-proposal.md) | **Still relevant:** one configuration writer and safe Secret reconciliation. **Relevant with architectural updates:** endpoint intent and native EVPN Netlink state. |
| [GoBGP roadmap](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/roadmap/upstream/gobgp.md), [Type-2 API draft](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/issues/gobgp-type2-api-proposal.md), [control-plane registry](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/known-issues/control-plane-issues.md) | **Already implemented:** binary MAC-only NLRI and exact path receipts locally, not complete recovery. **Fixed upstream but applicability requires verification:** selected MAC-only/concurrency fixes versus the fork; the old absence-of-fix status is superseded. |
| [OVN-Kubernetes roadmap](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/roadmap/upstream/ovn-kubernetes.md), [provider-seam draft](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/issues/ovn-kubernetes-gobgp-provider-proposal.md) | **Relevant with architectural updates:** external integration first and a possible provider seam, informed by the later bounded native-VTEP comparison. No current-master equivalence is assumed. |
| [OVN/OVS roadmap](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/roadmap/upstream/ovn-ovs.md), [registry](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/known-issues/ovn-ovs-issues.md), [crash record](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/known-issues/ovn-northd-dynamic-routing-unknown-crash.md), [reproducer](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/issues/ovn-port-binding-reproducer.md), [draft](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/issues/ovn-port-binding-upstream-draft.md) | **Still relevant:** exact ownership and diagnostic separation. **Insufficient evidence:** crash root cause and independent transient-reference trigger; neither is an established upstream fix. |
| [Backlog](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/roadmap/backlog.md), [framework roadmap](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/roadmap/framework.md), [Kubernetes roadmap](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/roadmap/kubernetes-integration.md), [implementation TODO](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/architecture/implementation-todo.md) | **Relevant with architectural updates:** lifecycle, network intent, recovery and multi-VTEP. Type-5, RR and performance remain future work; multihoming is **research-only**. Project-wide details stay in the main roadmap. |
| [Integration index](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/roadmap/integrations/README.md), [DCI/multi-cluster](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/roadmap/integrations/dci-multicluster.md), [Neutron](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/roadmap/integrations/openstack-neutron.md), [integration goals](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/roadmap/integration-goals.md) | **Still relevant:** platform integration and independent routed/multi-site design; consolidated in the main roadmap, not a second upstream backlog. |
| [Cilium scope decision](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/roadmap/upstream/cilium.md) | **No longer applicable as an active development item:** no concrete consumer or compatible ownership contract identified; revisit on evidence. |
| [Old roadmap index](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/roadmap/README.md), [overview](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/roadmap/overview.md), [release gates](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/roadmap/release.md), [upstream pointer](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/roadmap/upstream.md), [draft index](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/issues/README.md) | **Superseded:** navigation, release gates and historical claims that no relevant upstream fix or accepted contribution was identified. Current evidence and contribution pages take precedence. |

Do not restore the former SVD/VLAN idea as this project's forwarding path:
D24 selects native OVN/OVS. The historical alternative remains a legitimate
OVN-Kubernetes architecture to compare, not a defect. Historical OVSDB
forwarding and cleanup ideas remain maintenance/test-only, not the selected
production direction.

## Finding traceability

IDs and readiness below are pointers to the existing
[contribution backlog](../../known-issues/engineering-findings.md#contribution-backlog),
not new findings or submission decisions. Historical FW/SEC/UP IDs refer to
the pinned backlog above; U IDs retain their current meanings.

| Current ID | Roadmap connection | Historical correspondence |
|---|---|---|
| U-01 | [GoBGP Unix transport](gobgp.md#unix-transport-and-session-recovery) | Later transport investigation; no direct historical FW mapping. |
| U-02 | [GoBGP scalability and concurrency](gobgp.md#scalability-and-concurrency) | Historical performance research RS-02; fork applicability unverified. |
| U-03 | [GoBGP Type-2 representations](gobgp.md#type-2-representation-and-exact-lifecycle) | UP-02 / BGP-002; stock fix does not establish fork behavior. |
| U-04 | [k8gobgp configuration and recovery](k8gobgp.md#configuration-ownership-and-recovery) | FW-02/FW-04 concern ownership and recovery; the later stale-socket finding is distinct. |
| U-05 | [OVN/OVS native integration](ovn-ovs.md#native-evpn-state-contract-and-interoperability) | Native Netlink direction; not the historical crash finding. |
| U-06 | [OVN-Kubernetes native VTEP](ovn-kubernetes.md#native-vtep-and-netlink-contracts) | INT-03 and the provider-seam draft, updated with a bounded source comparison. |
| U-07 | [k8gobgp route ownership and recovery](k8gobgp.md#configuration-ownership-and-recovery) | FW-02/FW-04 and UP-02 / BGP-001 overlap in ownership and receipts; none proves end-to-end restart recovery. |
| U-08 | [OVN/OVS lifecycle and diagnostics](ovn-ovs.md#lifecycle-and-diagnostic-boundaries) | UP-01, OVN-001 and OVN-002; separate observations. |
| U-09 | [Peer-auth rotation proposal](k8gobgp-peer-auth-rotation-proposal.md) | SEC-01, FW-02 and BGP-003; source-level v0.2.8 observation, not a live failure. |
| U-10 | [OVN-Kubernetes interoperability](ovn-kubernetes.md#orchestration-and-interoperability) | FRR-managed empty-VRF research only if relevant; not this project's GoBGP runtime defect. |
| U-11 | [GoBGP Type-5 research](gobgp.md#type-5-and-routing-research) | FW-10 Type-5 direction; specific decoder applicability remains unverified. |
