# EVPN-REVIEW-014B: first executable V2 slice handoff

> Historical maintainer record: statuses, names and commands refer to the
> recorded checkpoint, not current execution guidance. See the [current
> validation index](../../testing/validation-results.md) for later outcomes.

**Proposal only.** No V2 command, authorization or topology exists yet.
014B is not authority for root/live execution, host provisioning or release
changes. See [V2 design](test-suite-v2-design.md) and
[contract matrix](test-suite-v2-contract-matrix.csv). D01/D02 remain
`APPROVED_NOT_IMPLEMENTED`; the legacy suite is not protected by a V2 entrypoint.

## Exact vertical slice

Implement one **non-CNI standalone EVPN Type-2** scenario, selected as a
bounded experimental deployment rather than claiming the historically
validated two-chassis scope. One authorized external Linux host has a private
lab with:

* One OVN NBDB/SBDB and northd, one OVN/OVS chassis and a run-owned local
  OVN logical network/endpoint; an actual standalone Node-Agent in real
  OVN/OVS and Linux-veth mode, protected endpoint authorization, durable
  journal/fence and attested local GoBGP.
* A digest-pinned FRR BGP peer and a separately identified external VTEP and
  endpoint on a run-owned isolated IP underlay. Peer and VTEP may coexist in
  a fixture only if their identities and observations remain distinct.
  Configure VXLAN explicitly: the route importer does not configure OVS
  tunnels. Pin VNI, RT, peer configuration and addresses in run evidence.
* A second independently observed survivor route/endpoint sufficient to
  prove scoped withdrawal and cleanup. Capture endpoint traffic and underlay
  at both ends; verify exact OVS remote-flow and required tunnel counter
  advances, and owned Netlink FDB/neighbor state. Local flow count is
  diagnostic only.

The target has no Kind, Operator or CNI server. Existing
`tools/lib/standalone-export-smoke-test.sh` assumes an already provisioned
Operator/Kind fixture; it is prior art, not a directly usable standalone lab.
Validate whether small proven fixture pieces can build Lab A without
reintroducing that hierarchy. If not feasible within a small slice, stop and
report the concrete dependency instead of calling an unguarded legacy runner
or silently replacing standalone with an Operator test.

Sequence: read-only host/artifact preflight and exclusive lease; consume
host/run authorization; create owned lab; establish BGP; verify exact local
and remote Type-2 and actual runtime identities; send attributed traffic both
ways; withdraw the exact local endpoint route and independently observe
absence and survivor; re-add with a new acknowledged receipt and recheck
packets; collect required artifacts, exact scoped cleanup and independent
absence. A failed/interrupted stage retains observations and cannot PASS.
Do not treat ping, route exchange, self-reported cleanup or a checksum alone as
proof of the other boundaries.

## Implementation boundary and reuse

| Proposed file | Scope |
|---|---|
| `tools/e2e/v2/standalone.py` | One explicit scenario: authorized construction, bounded convergence checks, product assertions, result collection and scoped teardown. |
| `tools/e2e/v2/host.py` | Small shared authorization/lease/preflight and mutation-context checks; no VM lifecycle. |
| `tools/e2e/v2/result.py` | Single scenario-result producer and independent semantic validator with required artifact references and checksum integrity. |
| `tools/e2e/v2/test_host.py`, `test_result.py`, `test_standalone.py` | Offline good/negative controls and actual producer, entrypoint and guarded mutation wiring. |

Reuse `build_provenance.source_record`, `ovn_image.selection` and receipt
validation for clean source and image identity; `containerlab.py` exact lease
and ownership techniques only through guarded, compatible functions;
`external_frr.py` packet and route decoders without inheriting the historical
full fixture. Reuse existing foreign-witness primitives when applicable.
Record any extracted functions and consumers; copying a complete runner or
adding another orchestration class hierarchy is outside the slice.

Existing tools lack a host/run authorization boundary and a single semantic
validator for the required observations, so `host.py` and `result.py` are
proposed only for those missing responsibilities. New APIs must be small:
each V2 mutator verifies a held lease and revalidated, run-scoped context
before subprocess/network/filesystem mutations. Direct calls and nested calls
cannot bypass it; invoking `containerlab.py up` or existing shell CLI directly
is **not** authorized by an outer V2 wrapper. Do not modify unrelated legacy
entrypoints to assert blanket coverage; label them unqualified or restrict
their use operationally until individually migrated.

Fresh one-use explicit authorization binds observable host boot identity,
local daemon identity, run ID, scope and expiration; atomic consumption and
exclusive lock handle concurrent execution and reuse. External provisioner
guarantees dedication, host destruction and no sharing; checks cannot prove
every property. Preflight must not load modules, install packages, prune or
alter host state. Check local Docker and all containers, namespaces/mounts,
OVN/OVS conflicts, kernel modules/capabilities, pinned tools/artifacts, private
non-symlink evidence path and an owner-approved free-space threshold. Failure
to inspect is failure. Revalidate before mutation, later scenario and cleanup.
Ambiguous identity or incomplete cleanup blocks further mutation; leave
receipt/evidence for separately authorized recovery.

## Offline verification before any live qualification

Use the real V2 entrypoint/producer/validator with faked subprocess boundaries
and spies, not tests of helpers alone. Cover:

1. Valid authorization and separately missing, wrong host/run/scope, stale,
   reused, changed boot/daemon, remote/shared Docker, uninspectable state,
   conflicting workload, bad lease, concurrency and no space. No privileged
   call before rejection. Test direct mutators and forged nested context.
2. Clean commit/archive, dirty tree, wrong archive/image/binary digest,
   changed runtime identity, private evidence ownership/symlink failures.
3. Missing peer RIB, incorrect RD/RT/VNI/next hop, route nonwithdrawal,
   survivor loss, missing remote flow, nonadvancing RX/TX, unmatched/truncated
   packet capture, and a valid control. The local-flow-zero control must pass
   if all actual required forwarding observations hold.
4. Producer/reader disagreeing PASS and exit, skipped/blocked/interrupted
   required contracts, missing/tampered file, bad checksum, cleanup error,
   surviving owned UUID, foreign-state mutation and missing independent
   observation: each cannot become PASS. Valid complete control passes.
5. Cleanup is exact ID/receipt guarded; injected failure and identity change
   retain evidence and avoid unsafe subsequent mutation. No automatic replay
   of a used authorization; test interruption and unresolved lease.

These are offline behavior checks, not actual network, kernel or OVSDB proof.
Focused real OVSDB transaction and real peer-pidfd tests remain separate
authorization/qualification requirements.

## Future commands — interface proposal, not runnable now

After implementation publishes exact argument names, operator provides host,
private authorization, pins and source/evidence paths. Illustrative proposed
interface, **not an existing command or authorization**:

```sh
# On an externally prepared, separately authorized disposable host ONLY,
# with the final candidate source and verified artifacts already present:
python3 tools/e2e/v2/standalone.py run \
  --authorization "$AUTHORIZATION_FILE" --run-id "$RUN_ID" \
  --evidence "$PRIVATE_EVIDENCE_DIR" --ovn-receipt "$OVN_RECEIPT" \
  --gobgpd "$GOBGPD" --gobgpd-sha256 "$GOBGPD_SHA256" \
  --min-free-bytes "$OWNER_APPROVED_MIN_FREE_BYTES"
python3 tools/e2e/v2/result.py verify \
  --scenario standalone-type2 --evidence "$PRIVATE_EVIDENCE_DIR"
```

014B must define actual flags, source/archive identity, exact image and FRR
pins, privilege escalation/identity handoff, exit semantics, tool/kernel
compatibility and safe operator-owned paths before commands can be executable.
No such command was run. After separately approved host and live work,
qualify on two independent clean-room hosts/runs at the same final candidate
commit, distinct authorization, run IDs and evidence paths. Record phase
durations, sampled filesystem peak, residual and evidence sizes. Stop on
unauthorized host, identity drift, conflicts, low space, incomplete evidence,
foreign mutation or cleanup uncertainty. Independently validate artifacts and
absence after each run; no host destruction substitutes for scoped cleanup.

## Retirement, exclusions and completion

After actual contract mapping, offline negatives, separately authorized live
qualification and consumer/command migration, portions of
`standalone-export-smoke-test.sh` and corresponding historical standalone
Type-2 gates may be retirement candidates; neither entire file nor gate is
assumed redundant. `applyRoutes` and other shared consumers must be preserved
or relocated before retiring their providers. VM CLI/guest/Vagrant/VM tests
cannot retire from Lab A alone: their baseline, continuity, both aggregation,
inventory and evidence contracts require the later mapped slices as well.

Exclude Lab B/C, Operator/CNI, mobility/R3 research, R4 strict RT, H1 drain,
API-outage expansions, independent domains, Type-5, legacy backend removal,
general scheduler and release-policy changes. Their contract groups remain
explicitly pending. 014B completion means a small independently executable
slice exists with its actual offline suite passing, failure paths and
nonpromotion validated, compatibility documented, and no claim of live
qualification until separately performed. Full VM-C/VM retirement requires
later complete contract coverage and independent live qualification.
