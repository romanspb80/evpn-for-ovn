# GoBGP and PureLB fork development directions

**Targets:** [osrg/gobgp](https://github.com/osrg/gobgp) and, where the
selected provider requires it, [purelb/gobgp-netlink](https://github.com/purelb/gobgp-netlink).
GoBGP remains the project's intentional BGP implementation. FRR is an
external interoperability/validation peer, not a replacement backend.
The complete historical [GoBGP roadmap](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/roadmap/upstream/gobgp.md)
and [Type-2 API proposal](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/issues/gobgp-type2-api-proposal.md)
are retained in local history. Current issue dispositions and version-specific
evidence belong to the [engineering findings](../../known-issues/engineering-findings.md#upstream-disposition-audit).

## Separate dependency and runtime identities

| Environment | Current documented identity and boundary |
|---|---|
| Project Go module | `github.com/osrg/gobgp/v4` v4.12.0, used by the Framework client and adapters; this is not proof of the daemon version. |
| Kubernetes provider source | k8gobgp v0.2.8 selects `purelb/gobgp-netlink/v4` v4.900.8, daemon `PureLB-fork:01.03.08` / `6b99046`; fork fix inclusion must be checked independently. |
| Operator deployment example | The separately managed digest-pinned k8gobgp image contains its manager and daemon. The example's `gobgpImage` field is inert; EvpnCore does not deploy or own that provider. Image identity is not build attestation. |
| Standalone profiles | Official v4.12.0 daemon and CLI exercised in the accepted Standalone profiles during functional qualification; the separately pinned historical v4.5.0 pair remains evidence-specific. The Unix socket transport direction (D25) is unchanged. |

See [runtime dependencies](../../architecture/runtime-dependencies.md) and
the [Operator example](../../../deploy/operator/examples/evpncore.yaml)
for exact image and input identities. Do not equate any of these environments
or infer runtime qualification from a module version.

## Global family reporting and local RIB availability

**GoBGP v4.12.0 readiness finding (historical record RELEASE-002.1):** stock v4.12.0 `GetBgp` omits `Global.Families`;
`StartBgp` creates local RIBs independently of the supplied global family
list. The successful EVPN `GetTable` response in the IPv4-only startup
fixture confirms local table availability, not peer AFI/SAFI negotiation.
See [the exact-version engineering finding](../../known-issues/engineering-findings.md#release-002-r4-gobgp-readiness-test).

**Contribution candidate:** review current upstream API semantics, existing
issues/tests and the separately pinned PureLB fork; clarify the distinction
between configured global families, available local RIB families and
configured/negotiated per-neighbor families. A documentation or regression-test
contribution may be appropriate after duplicate review. Do not infer a
functional upstream defect, change pins or require a peer session for the
project's local RIB readiness gate based on this finding alone.

## Type-2 representation and exact lifecycle

**Motivation and proposal:** clarify and test MAC-only and MAC/IP Type-2
encoding, RD/RT/VNI/next-hop preservation and route ownership across stock
GoBGP APIs, the selected fork and external peers. Investigate how mutation
receipts, readback identity and restart semantics should be documented or
improved without assuming that missing ListPath UUID readback is a bug.

**Current implementation:** the project adapter uses binary NLRI for MAC-only
and retains AddPath UUID receipts for exact DeletePath; it requires payload
and authority checks and refuses unsafe NLRI-wide deletion or synthetic IPs.
This is implemented local safety logic, not complete live recovery.
Historical typed `invalid IP` evidence used a v4.5.0 client. The stock
MAC-only fix first identified in v4.6.0 precedes the historical v4.7.0
module, but its relation to the historical observation, selected fork
inclusion and exposed execution path remain unverified.

**Dependencies and validation:** compare exact protobuf descriptors, typed
and binary encode/decode, complete snapshots, AddPath receipt, ListPath and
UUID-only withdrawal on separately identified stock and fork versions. Include
valid MAC/IP controls, peer visibility, ambiguous mutation, daemon replacement,
re-advertisement and foreign-route preservation. A regression test,
interoperability example or API clarification may follow a bounded comparison
and duplicate review; no speculative bug report is ready. Historical UP-02 /
BGP-001 and BGP-002 correspond respectively to receipt/readback and encoding;
see [U-03 and U-07](../../known-issues/engineering-findings.md#contribution-backlog).

## Scalability and concurrency

**Motivation and proposal:** study EVPN MAC-index scaling, route update
ordering, concurrent propagation and memory/CPU costs under reproducible
endpoint churn. Distinguish GoBGP server behavior, fork changes and project
adapter behavior; do not infer performance from functional tests.

**Current status:** upstream MAC NLRI thread-safety work is fixed in stock
v4.4.0, and later concurrent MAC/IP propagation work first appears in stock
v4.11.0. Fork inclusion and local exposure are unknown. The upstream
MAC-index growth report and proposed fix are not a project reproduction.
See [U-02](../../known-issues/engineering-findings.md#contribution-backlog)
for precise references and disposition.

**Dependencies and validation:** compare actual fork source and execution
paths, then define route population, churn, concurrency, workload and
measurements, including race and regression tests. Possible contributions
are a bounded performance investigation, fork regression or upstream
follow-up if independently justified; none is ready based on present evidence.

## Unix transport and session recovery

**Motivation and proposal:** preserve the Unix socket transport direction (D25) and improve
provider/CLI interoperability, exact process attestation and session recovery.
Document `unix:///absolute/path` semantics, distinguish daemon listener,
client resolver and process identity, and retain sole peer-configuration
ownership.

**Current status:** the historical stock CLI resolver fix first identified in
v4.3.0 is upstream. In the historical Unix-transport investigation (Q1.10.15e), v4.5.0 CLI commands returned exit 0 and
valid JSON over the absolute Unix URI, but `global_as_match=false` and the
automated result remained `CLI_V450_TRANSPORT_NOT_VALIDATED`. Later Run #6
control flow supports an inference of the exercised readiness path and
Established state; its raw neighbor JSON was not preserved. Neither evidence
fully qualifies Node-Agent transport, EVPN forwarding or lifecycle.

**Dependencies and validation:** audit existing upstream CLI coverage before
proposing a targeted Unix-target regression or documentation change; test
absolute socket paths, daemon and manager restarts, actual socket/process
identity, session reconnection and route receipts separately. Upstream
server-socket tests are not necessarily CLI resolver tests. See
[U-01 and U-04](../../known-issues/engineering-findings.md#contribution-backlog)
and the [full evidence](../../known-issues/engineering-findings.md#standalone-single-vtep-cli-alignment-and-engineering-run-6).

## Type-5 and routing research

**Motivation and proposal:** research Type-5 prefix validation and API/wire
interoperability alongside IP-VRF, route reflection, policy and multi-site
recovery. Define prefix/VRF ownership and independent forwarding semantics
before choosing an upstream API or implementation change.

**Current status and prerequisites:** the upstream Type-5 prefix-length fix
first identified in v4.8.0 postdates the historical v4.7.0 library and precedes the v4.12.0 candidate; actual
project exposure and fork inclusion are not established. No local failure or
Type-5 qualification is claimed. Compare exact versions and execution paths,
then run independent IPv4/IPv6, policy, withdrawal, restart and routed
forwarding tests before considering a regression, interoperability example or
design discussion. [U-11](../../known-issues/engineering-findings.md#contribution-backlog)
remains future research; Type-5 and RR do not expand current Type-2 acceptance.
