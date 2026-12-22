# Engineering findings and unresolved upstream investigations

For maintainers and SDN engineers investigating compatibility, not a list
of confirmed upstream bugs. This restores discoverability of development
findings without promoting earlier observations into current acceptance.
The original detailed registries and local **unsubmitted** drafts are retained
at revision `ae07988afdd08b860eb45221ed50c01e1995769f`.

This page preserves technical evidence relevant to project limitations,
not a general upstream dependency tracker. Campaign labels in this page
identify original engineering evidence, not current product functions or
execution instructions. Current operational limits remain
in [troubleshooting](README.md).
The [validation index](../internal/validation-history/README.md)
explains evidence provenance and availability.

<a id="014f4-external-frr-advertisement-scope"></a>

## External FRR advertisement scope

**Fixture configuration defect; bounded live correction verified by functional qualification (historical record 014F.4).** On 2026-12-17,
the final-qualification candidate
`a36b8b4067761317b5c5e0ec5f1d0cba36ed7e8b` (tree
`072d10e5910325a6afef1bedbf2506743a1f1be6`) completed Standalone Single-VTEP
(11/11 contracts), but Standalone Multi-VTEP attempt
`evpn-014f4-multi-vtep-a36b8b406776` failed TSV2-C001/C002/C003.
The expected external workload MAC/IP
`02:00:00:fb:00:65 / 10.200.1.101` was present in the RIB, while both
speakers' baseline and active RIBs also contained a Type-2 IPv6 link-local
route for `22:5f:18:1b:bc:c5 / fe80::901e:5eff:fe84:fc60` with
Default Gateway and ND Router Flag extended communities. Both Node Agents
reported `remote observation frozen: invalid raw BGP path: unsupported extended community default-gateway`.
Their import snapshots remained non-authoritative (generation 0) in the later
read-only observation. This is the intended conservative rejection under
[the conservative EVPN extended-community validation decision (D36)](../internal/test-audit/approved-architecture-decisions.md#d36--evpn-extended-community-semantic-validation-conservative),
not evidence of a GoBGP v4.12.0 regression or a convergence timeout.

The source-level conflict was the positive `advertise-default-gw` command in
the Multi-VTEP external FRR setup. The Single-VTEP setup also enabled
`advertise-svi-ip`, contrary to the documented V2 fixture scope, despite its
successful run. The corrective candidate explicitly disables both commands
in the two Standalone profiles, keeps the required workload advertisements
and checks the actual running configuration before Node Agent startup.
Kubernetes renders [the existing two-worker FRR example](../../deploy/operator/examples/two-worker/frr.conf);
it does not enable these commands and is unchanged. No product import
semantics, route ownership, dependency pins, contract applicability or
historical fixtures were relaxed or altered by this correction.

Owner-retained records (SHA-256):

- Failure diagnostics: `47398245dc7eab201278a2680ac3942bf0479921165aa422d3fc486065ac94c0`.
- Pre-cleanup evidence: `b09a1ffde1a90b19d57cb3b6604a3497d9e09305a55520bb5c95f50e307ac9ef`.
- Post-cleanup evidence: `16cf5f6b7b89f3ac6b852a6bd6f77b299b1d94655ab1785f813619d761fb1a5e`.

Original attempt cleanup passed under the consumed authorization with the
original suite evidence retained; final acceptance remained `INCOMPLETE`.
A changed committed candidate requires new, independently authorized attempts
under the [final qualification checklist](../testing/final-qualification.md).
The offline correction alone did not establish live acceptance. The subsequent [accepted three-profile runs](../testing/functional-qualification-results.md) verified the corrected candidate with all 43 mandatory contracts, including the bounded import, forwarding, lifecycle/recovery and independently verified cleanup obligations. General support for Default Gateway/ND semantics would require
separate design and approval.

<a id="014f5b-owner-host-domain-lookup-compatibility"></a>

## Owner-host domain lookup compatibility

Historical record: 014F.5B.

The initial launch failed at read-only source-transfer preflight because the
installed virsh rejected `domuuid UUID`. No guest attempt was reserved.
The verified host-only R2 correction resolved the UUID to a domain name and
checked the reverse identity. The original unused authorization was then
consumed exactly once; Kubernetes passed 17/17 with independent replay.
The permanent fix and negative tests retain the UUID, running state and
inactive-XML hash checks. See [qualification provenance](../testing/functional-qualification-results.md#host-launcher-compatibility-and-closure-scope).
This is a launcher compatibility defect, not an EVPN runtime failure.

## GoBGP and k8gobgp boundaries

| Finding | Classification, impact and handling | Original evidence and next action |
|---|---|---|
| AddPath UUID versus ListPath readback | Selected API/runtime compatibility observation, not a current-stock defect attribution. Exact durable mutation receipts remain authoritative; matching RIB tuples cannot establish ownership after ambiguous AddPath or speaker replacement. | [API proposal](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/issues/gobgp-type2-api-proposal.md); current [adapter](../../pkg/evpn/type2_gobgp.go) and [recovery contract](../architecture/type2-restart-ownership.md). Compare stock/fork APIs and restart behavior before filing. |
| MAC-only/absent-IP Type-2 representation | Earlier typed apiutil serialization produced `invalid IP`; the current adapter retains binary NLRI with standard zero IP length. A valid MAC/IP control and full NLRI/RD/RT/VNI/next-hop roundtrip are separate checks. No synthetic IP or NLRI-wide deletion fallback is permitted. | Same [API proposal](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/issues/gobgp-type2-api-proposal.md) and [adapter tests](../../pkg/evpn/type2_gobgp_test.go). The earlier live client v4.5.0 is distinct from current v4.7.0 and the PureLB daemon; reproduce exact versions before attribution. |
| Declarative endpoint routes and provider lifecycle | Provider owns BGPConfiguration, peers, AFs/VRFs and its daemon; the Framework owns receipt-scoped Type-2 AddPath/DeletePath. VRF RD/RT fields do not constitute per-endpoint Type-2 intent or a supported ownership-transfer API. | [Earlier k8gobgp investigation](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/roadmap/upstream/k8gobgp.md); [current runtime ownership](../architecture/runtime-dependencies.md). Research a single-writer API only if needed; no matching filed issue recovered. |
| Secret-backed peer authentication and rotation | Secret references already exist. Pinned-source exact-key lookup, missing Secret watches and redacted password comparison leave nonempty-to-nonempty Secret-only rotation without a validated application contract. No live rotation failure or hot-rotation workaround is claimed. | [Unsubmitted rotation proposal](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/issues/k8gobgp-peer-auth-rotation-proposal.md). Test neighbor/peer-group updates, manager/daemon restart and wrong/missing-key controls before submission; never race the provider with direct peer mutation. |
| Remote security and fork Netlink behavior | Local attestation is not remote BGP authentication. General provider kernel route import/export is separate from EVPN FDB/neighbor ownership. Type-3/5, RR, MD5/AO/GTSM and rotation require exact runtime/schema and independent acceptance. | [Earlier peer-security investigation](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/roadmap/upstream/bgp-peer-security.md) and [control-plane registry](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/known-issues/control-plane-issues.md). Keep competing Netlink writers disabled; investigate without expanding release scope. |

Pinned source citations were rechecked on **2026-11-21**:
the fork's [Path schema](https://github.com/purelb/gobgp-netlink/blob/6b99046fdd0970fac50bc43f588640840798f4f9/proto/api/gobgp.proto#L938-L941)
explicitly reserves the removed read-path `uuid` field, and its
[AddPath/DeletePath implementation](https://github.com/purelb/gobgp-netlink/blob/6b99046fdd0970fac50bc43f588640840798f4f9/pkg/server/server.go#L3083-L3193)
generates UUIDs on addition and uses an in-memory UUID map for withdrawal.
These explain the selected fork boundary, not a current-stock GoBGP bug.
The previously recorded upstream
[TCP-AO source](https://github.com/osrg/gobgp/blob/fb62e885293b8f8dcec13584e3a9156c25d31323/internal/pkg/netutils/tcp_ao.go)
contains key/configuration types and validation at that revision. Source
presence alone does not establish selected-fork, k8gobgp CRD, peer/kernel
compatibility, rotation support or local acceptance.

## Pinned-provider startup

The selected k8gobgp v0.2.8 input has an upstream-reported failure after an
unclean daemon stop with persistent Unix socket storage:
[purelb/k8gobgp#98](https://github.com/purelb/k8gobgp/issues/98).
The leftover socket blocks API binding while entrypoint file-existence
checks incorrectly report readiness. This is relevant to speaker lifecycle,
not a locally reproduced failure or a general loss-of-forwarding finding.

The later [purelb/k8gobgp#102](https://github.com/purelb/k8gobgp/pull/102)
was merged on 2026-11-07, adding stale-socket startup cleanup, live API
readiness and daemon-exit checks alongside dependency upgrades. It is **not
in the selected v0.2.8 input**. The upstream report distinguishes a manifest
wedge from crash-looping probes; Pod replacement with fresh emptyDir was
reported to recover it, but is not a validated workaround for this project's
host-mounted socket fixtures. Qualify exact storage, process identity,
attestation and recovery before adopting a new image. Do not unlink a
potentially live provider socket to force readiness.

## Future FRR-managed integration boundary

The reported empty-VRF reload problem in
[metallb/frr-k8s#417](https://github.com/metallb/frr-k8s/issues/417) links
[FRRouting/frr#21245](https://github.com/FRRouting/frr/issues/21245).
The former was closed as not planned, not fixed; the latter remained open
when verified on 2026-11-21. The proposed
[FRRouting/frr#23442](https://github.com/FRRouting/frr/pull/23442)
was closed without incorporation.

The report's [pinned reloader source](https://github.com/FRRouting/frr/blob/e119526f953c05ed4d54be3836b96cd5e5b412df/tools/frr-reload.py#L1808-L1810)
retains empty VRF stanzas. This concerns future FRR/frr-k8s-managed integration,
not a confirmed failure of the selected GoBGP runtime or the project's FRR
test fixture. Manual `no vrf` worked for the reporter, not as a project-tested
cleanup recipe; do not mutate external controller-owned VRFs.

## OVN/OVS findings

The [original OVN/OVS registry](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/known-issues/ovn-ovs-issues.md)
retains complete versions, evidence, expected/actual behavior, regression
references, hypotheses and dispositions:

| Finding | Classification and recorded evidence | Current implication / next action |
|---|---|---|
| northd dynamic routing with `addresses=unknown` | OVN 26.09.0 repeated SIGSEGV and invalid-UTF-8 transaction error, reproduced without CNI. Root-cause analysis incomplete; not a confirmed source-level upstream defect. | Preserve the recorded test workaround: valid MAC-only sentinel on a separate non-dynamic switch. It is not an OVN fix or general compatibility guarantee. Obtain minimized build/core and cross-version evidence. |
| Transient SB Port_Binding deletion reference error | One remaining reference prevented a transaction; later recomputation removed the old binding and replacement converged. Referring row/table and independent trigger are unknown. | Do not conflate this with the crash or mutate northd-owned SB rows. Capture complete referring state and transaction sequence before filing. |
| Asynchronous localnet patch-port cleanup | Expected controller behavior: initial provider-bridge removal safely refused while patch attachment remained; later reconciliation succeeded. | Retain ownership checks and bounded retries. Do not force-delete controller patch ports or promise teardown latency. |
| Learned FDB after partial route withdrawal | Local OVSDB-Programmed ownership limitation, not an OVS defect: no validated per-MAC learned-entry invalidation; final tunnel removal does not certify partial-withdrawal timing or peer-cache cleanup. | Maintenance/testing-only path. Measure survivors and cache lifetime; research ownership-safe invalidation, not broad bridge/FDB flushes. |
| Superseded schema mismatch and interface-MAC failures | Earlier harness findings: raw JSON formatting comparison falsely reported mismatch; correcting test-interface/LSP MAC agreement restored traffic. | Preserve dispositions; do not present them as active OVN bugs. Capture/AppArmor, CNI_ARGS and evidence-ordering failures likewise remain harness/environment findings. |

The [dedicated crash record](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/known-issues/ovn-northd-dynamic-routing-unknown-crash.md),
[OVN-only reproduction](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/issues/ovn-port-binding-reproducer.md)
and [unsubmitted draft](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/issues/ovn-port-binding-upstream-draft.md)
remain unchanged in history. No current reproduction, matching upstream
issue/fix or source-level fault was established by this documentation review.

## Integration research and unrecovered references

The [OVN-Kubernetes GoBGP seam proposal](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/issues/ovn-kubernetes-gobgp-provider-proposal.md)
is an unsubmitted architecture investigation, not a defect or accepted adapter.
It proposes external integration first, then a reviewed control-plane seam
only if necessary, without taking over OVN-Kubernetes's OVN/kernel/FRR state.
FRR/frr-k8s-specific APIs and SVD/VLAN topology are not interchangeable with
this project's per-network Netlink path.

No exact public issue was recovered for the earlier UUID-readback,
declarative Type-2 ownership, pinned Secret-rotation,
northd `unknown` crash or transient SB-reference investigations. Searches
are not proof that no related report exists. The GoBGP FRR documentation
contribution is unrelated to those API questions.

Independent OVN-domain DCI, generalized multi-chassis/multi-VTEP lifecycle,
mobility and missed CNI DEL/API-outage acceptance remain **local incomplete
capabilities**, not presumed upstream bugs. The
[roadmap](../roadmap/README.md) remains their future-work home.

The complete earlier research inventories remain available:
[GoBGP](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/roadmap/upstream/gobgp.md),
[OVN-Kubernetes](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/roadmap/upstream/ovn-kubernetes.md)
and [OVN/OVS](https://github.com/romanspb80/evpn-for-ovn/blob/ae07988afdd08b860eb45221ed50c01e1995769f/docs/roadmap/upstream/ovn-ovs.md),
alongside the k8gobgp and peer-security records linked above.
Their contents and direct source URLs are preserved at the pinned revision;
they are research/evidence, not duplicate current issue-status inventories.

<a id="lab-a-cli-alignment-and-engineering-run-6"></a>
<a id="standalone-single-vtep-cli-alignment-and-engineering-run-6"></a>

## Historical Standalone Single-VTEP: CLI alignment and Engineering Run #6

This historical Standalone Single-VTEP campaign used the original label
"Lab A"; original binary paths, run IDs and recorded conclusions are retained.
See [testing terminology](../testing/terminology.md).

The earlier Standalone Single-VTEP CLI v4.1.0 Unix-target failure included the resolver error
`name resolver` / `produced zero addresses`. It is resolved in the exercised
Standalone Single-VTEP runtime readiness path after D25 aligned the CLI and daemon to v4.5.0;
it is not an active blocker for that aligned environment. The upstream fix
and historical version references are retained in the disposition below.

The owner reports the verified historical Standalone Single-VTEP binary identities as:

| Runtime input | Identity |
|---|---|
| Existing, unreplaced `gobgpd` | v4.5.0, `/opt/lab-a/bin/gobgpd`, SHA-256 `ab1e08fc2ad787eeb5f6f98d42a7a4aca5c7be17ebf9359fb5fc36594b8dd35c` |
| Official upstream `gobgp` CLI | v4.5.0, `/opt/lab-a/bin/gobgp`, SHA-256 `5ab0e0cd921115226893497e221cdd7a896b2cae068870f4709fba878e838aec`, 18002082 bytes, embedded revision `5f191066a78e2c1e929c54b5b75fe2c683c166e4` |
| Historical CLI backup | v4.1.0, SHA-256 `4886282a2fa4152c16ef38e338ddd0ba244f00fb41a17b7ced75d02433d6baa2`; not an active runtime dependency |

These are historical externally managed Standalone Single-VTEP inputs, not Go module or other deployment
profile pins. The standard target is `unix:///run/gobgp/gobgp.sock`.

Q1.10.15e recorded exit 0 and valid JSON for `global -j`, `global rib -a
evpn -j` and `neighbor -j` over an absolute Unix URI. Its original automated
status remains `CLI_V450_TRANSPORT_NOT_VALIDATED`: `global_as_match=false`
despite the raw successful global JSON reporting ASN 65115 and router ID
`198.51.100.15`. The exact cause of the failed predicate was not established;
that diagnostic did not achieve complete semantic qualification.

The owner reports Engineering Run #6 `engrun6-20261206T142749Z`, source
`0c807456c251a1a4d149c0690dd0e3149565a1a6`, as
`ENGINEERING_RUN_FAIL`, setup exit 1, with first failure
`setup.sh: line 687: gobgp_pid: unbound variable`. The reported binary
identities above are separate from the following control-flow inference.
In the executed source, lines 642–643 load verified process identity
assignments; lines 646–659 check the socket and query the CLI; lines 660–680
parse structured neighbor state; and lines 681–685 require the expected peer
to be Established before execution can reach line 687. The committed
[setup](../../tests/e2e/v2/profiles/standalone_single_vtep/setup.sh) and
[neighbor parser](../../tests/e2e/v2/infrastructure/standalone_runtime.py) corroborate
that sequence. Thus successful CLI Unix socket operation, the structured
readiness gate and Established BGP session readiness are inferred from the
reported failure location, not independently inspected raw neighbor JSON:
that JSON was not preserved. This subsequent evidence does not change the
historical Q1.10.15e automated status.

Configured ASN and router ID consistency, Node-Agent runtime transport,
populated EVPN RIB, remote state programming, native dataplane forwarding,
packet capture and endpoint lifecycle remained not executed or unqualified.
At that checkpoint, full Standalone Single-VTEP end-to-end qualification
and release readiness remained pending.

<a id="lab-a-engineering-run-21-engineering-evidence-only"></a>

## Standalone Single-VTEP Engineering Run #21 (engineering evidence only)

Run `evpn-review-014b-run21-exec-20261207t091059z` ended with exit 0 for setup,
baseline, `--execute` and cleanup, but it is not qualification evidence. Its
Node-Agent (`b5b4f993…e3e7c`) is `09fab9f` plus two uncommitted Go edits, not a
committed-source build; its extracted source tree is `09fab9f` with
`setup.sh`/`test_standalone.py` overwritten during the run; the lab was
modified in place (FRR `advertise-svi-ip`, `policy.json` rewrites, an OVN
attachment-generation change) and `--execute` was repeated on the same lab.
Two product defects found in review were corrected afterwards: digest reuse
that missed same-PID exec of a different file at the same path, and a
speaker-readiness check that accepted an empty GoBGP family list without
confirming EVPN. At that checkpoint the corrected binary had no live evidence and committed-source
clean-room qualification remained pending. The later [functional qualification result](../testing/functional-qualification-results.md) qualified the subsequent
committed source; it does not retroactively qualify Run #21.

## EVPN-REVIEW-014B closure updates (engineering evidence only)

The 014B campaign preserved the historical failure evidence and closed two
specific engineering blockers without promoting the result to qualification:

1. **Runtime artifact baseline regression (resolved by D34 enforcement).**
   Run24 selected unapproved convenience binaries (`gobgpd=9cc3dc32...`,
   `gobgp=4886282a...`) matching `~/.lab-a-auth/bin/*`. D34 now requires both
   manifest integrity and approved-baseline conformance for GoBGP daemon/CLI
   and pinned FRR digest, and explicitly rejects internally consistent but
   unapproved runtime artifacts.
2. **Dataplane attribution truncation in historical attempts (resolved in
   corrected run path).** Historical source snapshots for
   `evpn-review-014b-eng-20261207T110117Z` and
   `evpn-review-014b-eng2-20261207T120816Z` used `tcpdump ... -c 12`; captures
   stopped at 12 packets and missed required reverse-direction attribution
   buckets. The corrected capture lifecycle removes packet-count termination,
   keeps bounded duration/size, and synchronizes stop with traffic-phase
   completion.
3. **Run history under immutable execution contract.**
   `evpn-review-014b-run25-exec-20261207t205829Z` was rejected pre-deployment by
   the source-hygiene gate (`bytecodeFiles` present). The subsequent immutable
   Run26 (`evpn-review-014b-run26-exec-20261207t210311Z`) passed setup/execute/
   cleanup and produced full attribution buckets (`3/3` across both vantage
   points and baseline/readded phases), with independent cleanup pass.

Remaining limitations at Run26 were: engineering evidence, not committed-source
qualification, complete Test Suite V2 qualification, or release qualification.

**Closure:** the subsequent committed-source execution on commit
`57e09d2484c3def7e65bd4cd509eace9ee05bca2` passed and is recorded as
`LAB_A_COMMITTED_SOURCE_QUALIFIED` in the
[qualification record](../internal/test-audit/test-suite-v2-014b-qualification.md).
EVPN-REVIEW-014B is complete. Complete Test Suite V2 qualification,
independent clean-room release qualification and production readiness are not
claimed.

## Upstream disposition audit

This is the canonical current upstream disposition and contribution backlog;
the observations above and archived registries are evidence, not separate
current backlogs. Checked on **2026-12-06** against linked public source,
issues, PRs and releases. An upstream report is not a local reproduction.
Where a first fixed release or fork backport is not identified, it is unknown.
Release changelogs below identify the first release found containing the named
commit, not equivalence of a locally built binary.

At audit time the project Go module used `github.com/osrg/gobgp/v4` v4.7.0.
The table below retains the historical dispositions; the later v4.12.0 candidate
selection is described in [runtime dependencies](../architecture/runtime-dependencies.md).
It does not establish new local reproduction, fork fix inclusion or live acceptance. The Kubernetes
provider is [purelb/k8gobgp](https://github.com/purelb/k8gobgp), not a
similarly named repository: its [v0.2.8 go.mod](https://github.com/purelb/k8gobgp/blob/v0.2.8/go.mod)
replaces GoBGP with `purelb/gobgp-netlink/v4` v4.900.8. The provider owns
configuration, peers and its daemon; the Framework manages its receipt-scoped
Type-2 paths. Wire/API compatibility, socket transport, route ownership and
daemon-restart recovery require separate qualification of those exact inputs.
The separately supplied Standalone Single-VTEP binaries and their bounded readiness evidence
are described in [historical CLI alignment and Engineering Run #6](#standalone-single-vtep-cli-alignment-and-engineering-run-6).

| Candidate | Disposition and evidence | Applicability and remaining opportunity |
|---|---|---|
| [GoBGP #2230](https://github.com/osrg/gobgp/issues/2230), [#2407](https://github.com/osrg/gobgp/pull/2407) | `HISTORICAL_REFERENCE`: issue closed; server Unix listener merged in [dfc8ec6](https://github.com/osrg/gobgp/commit/dfc8ec6437ca3b41d32e7c79239f3e56363147ed). First release not established here. | Server support is distinct from later CLI resolver behavior; no new defect inferred. |
| GoBGP CLI Unix target, [#3283](https://github.com/osrg/gobgp/pull/3283) | `FIXED_AND_ISOLATED_TRANSPORT_VALIDATED`: stock [v4.1.0 `newConn`](https://github.com/osrg/gobgp/blob/v4.1.0/cmd/gobgp/common.go) strips `unix://` before `grpc.NewClient`; [fc80fdf](https://github.com/osrg/gobgp/commit/fc80fdf6e4d1630668c32719753efc23a6a0264a) passes the URI and first appears in [v4.3.0](https://github.com/osrg/gobgp/releases/tag/v4.3.0). Q1.10.15e recorded successful v4.5.0 CLI Unix transport, with a failed ASN predicate. | Resolved in the exercised aligned Standalone Single-VTEP readiness path, with Established state inferred from Run #6 control flow, not independently preserved neighbor JSON. That historical run did not establish full EVPN qualification. The fix PR has no dedicated CLI regression test; targeted search did not establish complete current CLI coverage. Server socket tests in [#3754](https://github.com/osrg/gobgp/pull/3754) are not that CLI test. See U-01. |
| [grpc-go #8064](https://github.com/grpc/grpc-go/issues/8064) | `DIAGNOSTIC_REFERENCE`: closed by reporter after resolver behavior was explained, without a linked library fix. `NewClient` defaults to DNS, unlike `Dial`'s passthrough; Unix targets use `unix:///absolute` or `unix:relative`. | Similar errors alone do not establish a grpc-go defect. See [resolver documentation](https://github.com/grpc/grpc/blob/master/doc/naming.md). |
| [GoBGP #3938](https://github.com/osrg/gobgp/issues/3938), [#4000](https://github.com/osrg/gobgp/pull/4000) | `POTENTIAL_DEFECT_REQUIRES_REPRODUCTION`: open upstream MAC-index growth/quadratic slowdown report and open fix with regression tests. Upstream reports v4.10.0/master and code dating to v4.0.0. | No project reproduction; actual provider daemon is the PureLB fork, whose applicability is unverified. See U-02. |
| EVPN MAC NLRI thread safety, [GoBGP #3332](https://github.com/osrg/gobgp/pull/3332) | `FIXED_UPSTREAM_FORK_UNVERIFIED`: merged [b55a5db](https://github.com/osrg/gobgp/commit/b55a5db127e1333f4c0805ba2e2d57e0194b095d), with table-manager race tests in [91337e9](https://github.com/osrg/gobgp/commit/91337e95d3d22311b9c717f8238f59024c9fd17b), first in [v4.4.0](https://github.com/osrg/gobgp/releases/tag/v4.4.0). | It precedes the project's stock v4.7.0 module; forked daemon inclusion and execution-path exposure are not established. Distinct from #3774 and #3938. See U-02. |
| MAC/IP concurrent propagation, [GoBGP #3774](https://github.com/osrg/gobgp/pull/3774) | `FUTURE_RESEARCH`: merged [0919aad](https://github.com/osrg/gobgp/commit/0919aadcc294f64f189ccbb500fa07153db2858b), first in [v4.11.0](https://github.com/osrg/gobgp/releases/tag/v4.11.0); concurrency and ordering tests cover mobility across RDs. | Applies to upstream server behavior, not automatically to the project's v4.7.0 client module or forked daemon. Fork inclusion and local reproduction are unknown. See U-02. |
| MAC-only Type-2 | `FIXED_UPSTREAM_FORK_UNVERIFIED`: stock [dd70de7](https://github.com/osrg/gobgp/commit/dd70de71a55702c73fd732f5d7e2fdb39e8d4d2c) and tests, first in [v4.6.0](https://github.com/osrg/gobgp/releases/tag/v4.6.0), precede the project's v4.7.0 module. | The earlier `invalid IP` observation used a different client; same root cause, PureLB fork inclusion and execution-path exposure are not proven. The current adapter uses binary NLRI. See U-03. |
| Type-2 route key, [GoBGP #3662](https://github.com/osrg/gobgp/pull/3662) | `HISTORICAL_REFERENCE`: merged regression coverage for an earlier key correction; unrelated to the absent-IP correction. | Selected-module/fork relevance is not established; no local reproduction. |
| Type-5 prefix length, [GoBGP #3497](https://github.com/osrg/gobgp/pull/3497) | `FUTURE_RESEARCH`: PR closed without GitHub merge, but maintainer pushed [69da7bf](https://github.com/osrg/gobgp/commit/69da7bfa762ad189adeea52cea180d61ff7b847f) separately with IPv4/IPv6 tests; first in [v4.8.0](https://github.com/osrg/gobgp/releases/tag/v4.8.0). The [v4.7.0 decoder](https://github.com/osrg/gobgp/blob/v4.7.0/pkg/packet/bgp/bgp.go) lacks that bound. | The library source is pinned but project exposure and fork status are unverified; Type-5 is not qualified, no local failure was reproduced and no current project defect is claimed. See U-11. |
| [k8gobgp #98](https://github.com/purelb/k8gobgp/issues/98), [#102](https://github.com/purelb/k8gobgp/pull/102) | `FIXED_BUT_AFFECTS_PINNED_VERSION`: upstream stale socket report closed by merged [2376a91](https://github.com/purelb/k8gobgp/commit/2376a9199dc6999d669fa8399770685b1799f86b), with unclean-stop regression coverage; fix is absent from v0.2.8. First released version containing it is not established. | Relevant to provider lifecycle, not reproduced locally and not established as Q1.10.15a's cause. See U-04. |
| Native OVN EVPN | `FEATURE_OR_DOCUMENTATION_CANDIDATE`: [dynamic-routing architecture](https://docs.ovn.org/en/latest/topics/dynamic-routing/architecture.html#evpn-ethernet-vpn-integration), pinned [neighbor exchange](https://github.com/ovn-org/ovn/blob/da7afdb1bffa5ff752f2e8ae50ffd7aecd2907f3/controller/neighbor-exchange.c) and [EVPN binding](https://github.com/ovn-org/ovn/blob/da7afdb1bffa5ff752f2e8ae50ffd7aecd2907f3/controller/evpn-binding.c). | Native feature is upstream's. Pinned [multinode tests](https://github.com/ovn-org/ovn/blob/da7afdb1bffa5ff752f2e8ae50ffd7aecd2907f3/tests/multinode.at) cover FRR EVPN, FDB/neighbor, remote VTEP and flows; complete coverage and a GoBGP-specific OVN example were not established. See U-05. |
| [OVN-Kubernetes #7090](https://github.com/ovn-kubernetes/ovn-kubernetes/issues/7090), [#7099](https://github.com/ovn-kubernetes/ovn-kubernetes/pull/7099) | `NO_ESTABLISHED_APPLICABILITY`: open upstream unmanaged-VTEP VIP-selection report, open draft fix; applicability to this project's VTEP integration is not shown. | No local reproduction; retain only as a conditional future interoperability reference. |
| [OVN-Kubernetes #7135](https://github.com/ovn-kubernetes/ovn-kubernetes/issues/7135), [#7205](https://github.com/ovn-kubernetes/ovn-kubernetes/pull/7205) | `FUTURE_RESEARCH`: open shared-VTEP Type-5 CI flake and proposed test stabilization, not an established project defect. | No local reproduction or project Type-5 qualification; outside the active defect backlog. |
| [OKEP-5088](https://ovn-kubernetes.io/master/okeps/okep-5088-evpn/), [#5988](https://github.com/ovn-kubernetes/ovn-kubernetes/pull/5988) and [OKEP-5296](https://ovn-kubernetes.io/master/okeps/okep-5296-bgp/) | `FUTURE_RESEARCH`: SVD is implemented at the specifically inspected OVN-Kubernetes source revision; OKEP-5088 describes future OVN VTEP and shared gateway direction. | Complete native-VTEP migration status is `UNVERIFIED`; source/doc/design comparison and qualification are needed. See U-06. |
| GoBGP/FRR EVPN example, [#3891](https://github.com/osrg/gobgp/pull/3891) | `HISTORICAL_REFERENCE`: merged project-author control-plane example, recorded in [accepted contributions](../project/upstream-contributions.md). | It does not demonstrate OVN forwarding or validate these other candidates. |

### Contribution backlog

The following are owner-review candidates, not submitted issues or permission
to change pinned dependencies. `P1` means near-term evidence value; `P2`
means follow-on; `P3` means exploratory. Existing upstream tests described
above remain the baseline, not evidence that project-specific behavior passes.
Priorities concern evidence development and contribution preparation, not
publication readiness.

| ID / priority | Repository and technical scope | Evidence and missing evidence | Proposed contribution / dependencies / readiness |
|---|---|---|---|
| U-01 / P1 | `osrg/gobgp`, [#3283](https://github.com/osrg/gobgp/pull/3283): CLI Unix target resolution; stock v4.1.0 affected, v4.3.0 fixed. | Source and fix verified; successful isolated Unix transport observations recorded in Q1.10.15e against the subsequently promoted v4.5.0 CLI artifact (`global -j`, `global rib -a evpn -j`, `neighbor -j` over absolute Unix URI). Current dedicated CLI regression-test coverage is still not fully audited. | Regression-test or documentation contribution only if coverage remains incomplete after audit; keep this as `NEEDS_UPSTREAM_VERIFICATION` until that audit is finished. |
| U-02 / P2 | `osrg/gobgp` and `purelb/gobgp-netlink`, [#3938](https://github.com/osrg/gobgp/issues/3938), [#4000](https://github.com/osrg/gobgp/pull/4000), [#3332](https://github.com/osrg/gobgp/pull/3332), [#3774](https://github.com/osrg/gobgp/pull/3774): MAC index scaling and concurrency. | Upstream reports/tests exist; fork code and local exposure/reproduction unknown. Stock server v4.4.0 includes MAC NLRI locking and v4.11.0 the later mobility change; neither establishes fork inclusion. | Performance investigation and, if warranted, fork regression test or upstream follow-up; depends on fork commit comparison and bounded reproduction. `NEEDS_REPRODUCTION` |
| U-03 / P2 | `osrg/gobgp` / `purelb/gobgp-netlink`: MAC-only Type-2 decoder/API compatibility; [v4.7.0](https://github.com/osrg/gobgp/releases/tag/v4.7.0) includes the stock Type-2 fix. | Upstream Type-2 tests exist; exact fork behavior, project wire exposure and reproduction absent. | Regression or interoperability test, not a speculative bug report; depends on exact version/fork and API-path comparison. `NEEDS_UPSTREAM_VERIFICATION` |
| U-04 / P1 | `purelb/k8gobgp`, [#98](https://github.com/purelb/k8gobgp/issues/98): persistent UDS after unclean stop in v0.2.8; [#102](https://github.com/purelb/k8gobgp/pull/102) fixes upstream. | Upstream regression exists; no local reproduction or accepted project upgrade. Provider restart and exact ownership/attestation remain unqualified. | Interoperability/recovery test and possible documentation PR; depends on separately authorized exact-provider and storage qualification. `NEEDS_PROJECT_QUALIFICATION` |
| U-05 / P1 | `ovn-org/ovn`: native EVPN Netlink/FDB/neighbor integration and GoBGP example for pinned OVN `da7afdb`. | Upstream FRR multinode coverage exists; the historical readiness failure did not establish forwarding/lifecycle; later [three-profile functional qualification](../testing/functional-qualification-results.md) passed on the documented source; full upstream test and GoBGP example inventory is incomplete. | Documentation PR or interoperability example, possibly regression test; depends on upstream coverage review and independently reproducible upstream-facing evidence. `NEEDS_UPSTREAM_VERIFICATION` |
| U-06 / P2 | `ovn-kubernetes/ovn-kubernetes`: OKEP-5088 native OVN VTEP direction and OKEP-5296 BGP integration, compared with commit `1cdc3f0`. | That revision creates SVD devices; migration as a whole remains unverified. No provider seam or feature parity is established. | Design discussion/interoperability example; depends on source/PR review and project qualification, without taking ownership of upstream state. `FUTURE_RESEARCH` |
| U-07 / P2 | `purelb/k8gobgp` and `purelb/gobgp-netlink`: API compatibility, Type-2 route lifecycle, UUID receipts and daemon restart with provider v0.2.8/fork v4.900.8. | The [ownership contract](../architecture/type2-restart-ownership.md) documents incomplete recovery; no matching filed issue or local end-to-end restart proof. | Design discussion or regression test for safe single-writer lifecycle; depends on exact wire/API and restart evidence. `NEEDS_PROJECT_QUALIFICATION` |
| U-08 / P2 | `ovn-org/ovn`: pinned 26.09.0 northd dynamic-routing `addresses=unknown` crash and transient SB reference observation. | Local crash reproduction and archived evidence exist; source fault, complete independent trigger and upstream match are not established. | Bug report or regression test only after minimized current-source reproduction and upstream search; depends on core/build and cross-version evidence. `NEEDS_REPRODUCTION` |
| U-09 / P2 | `purelb/k8gobgp`: v0.2.8 Secret-backed peer authentication rotation, as described in the existing unsubmitted proposal above. | Source-level watch and comparison limitations recorded; no live failure or complete rotation contract established. | Regression test or design discussion; depends on separately authorized exact-provider rotation and restart evidence. `NEEDS_REPRODUCTION` |
| U-10 / P3 | `metallb/frr-k8s` and `FRRouting/frr`, [frr-k8s#417](https://github.com/metallb/frr-k8s/issues/417), [frr#21245](https://github.com/FRRouting/frr/issues/21245): future FRR-managed empty-VRF reload behavior. | Upstream report exists; frr-k8s closed not planned, FRR issue was open when checked on 2026-11-21; no selected-runtime reproduction. | Design discussion or regression test only if FRR-managed integration becomes relevant; depends on current upstream status and exact-provider reproduction. `FUTURE_RESEARCH` |
| U-11 / P3 | `osrg/gobgp` / `purelb/gobgp-netlink`: future Type-5 prefix validation and decoder/API compatibility; stock v4.7.0 predates the fix in v4.8.0. | Upstream IPv4/IPv6 tests exist; exact fork behavior, project wire exposure and reproduction are absent. Type-5 is outside current qualification. | Regression or interoperability test, not a speculative bug report; depends on exact version/fork and API-path comparison and separate Type-5 qualification. `FUTURE_RESEARCH` |

No backlog item authorizes publication. The historical records and the
accepted-contribution ledger remain unchanged.

## RELEASE-002 R4 GoBGP readiness test

The isolated offline Go campaign reported 988 passing, 224 skipped and two
failing test events (one failed subtest, `evpn-not-enabled`, and its parent
`TestSpeakerReadinessConfirmsEVPNAgainstRealGoBGP`). Product build was not
reached. This is distinct from the completed three-profile functional qualification.

The RELEASE-002.1 read-only analysis checked the stock v4.12.0 module ZIP
against its pinned Go module checksum
`h1:b3XH8m7KndAfuKmQ6LZLYpSYu3AKkFeiE5gOfuTJqKI=`. Relevant source:
`pkg/server/server.go` (`StartBgp`, `GetBgp`, `GetTable`, `getRibInfo`),
`pkg/server/grpc_server.go` (`newGlobalFromAPIStruct`) and
`internal/pkg/table/table_manager.go` (`NewTableManager`, `GetTable`).
The startup family list is converted to configuration, but local RIBs are
initialized from `locRibFamilies()` and `GetBgp` omits `Global.Families`.
Consequently the IPv4-only startup fixture still exposes the EVPN table;
its successful readiness result is consistent with D37's table probe.

The regression update distinguishes explicit API family exclusion from
local RIB availability, with real-speaker identity and not-started controls
and mocked missing-family/probe-failure controls. Only test logic and
explanatory text change; executable production readiness, attestation,
dependency pins and runtime inputs are unchanged. The subsequent isolated Go run and seven product builds passed on the
separately tested publication candidate. The [Go verification record](../testing/publication-go-results.md)
retains the supplemental results and unresolved non-pass dispositions;
final publication remains an owner decision.

The local RIB probe is not evidence of negotiated per-peer EVPN capability.
An upstream API/documentation clarification is a
[contribution candidate](../roadmap/upstream/gobgp.md#global-family-reporting-and-local-rib-availability),
not a filed upstream defect or a change to the selected provider.
