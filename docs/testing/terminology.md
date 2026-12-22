# Test terminology and historical identifiers

Use the networking use case and deployment profile first. Start new runs
with the [Quick Start](quick-start.md), not a historical campaign command.
This reference is for reading source, reports and older evidence.

## Permanent deployment profile names

| Networking use case | Deployment profile | V2 CLI selector | Persisted profile ID / authorization scope | Historical label |
|---|---|---|---|---|
| Single-VTEP OVN-to-External EVPN Integration | Standalone Single-VTEP | `standalone-single-vtep` | `standalone-type2` | Lab A (`lab_a`, `lab-a`) |
| Multi-VTEP OVN-to-External EVPN Integration | Standalone Multi-VTEP | `standalone-multi-vtep` | `standalone-multivtep-type2` | Lab B (`lab_b`, `lab-b`) |
| Multi-VTEP OVN-to-External EVPN Integration | Kubernetes Multi-VTEP | `kubernetes-multi-vtep` | `operator-cni-multivtep-type2` | Lab C (`lab_c`, `lab-c`) |

The OVN domain is the architectural scope in all three profiles; the use
cases differ in the participating OVN-side VTEPs, not the number of OVN
domains. Do not use the historical labels for new resources, test dispatch
or new diagnostic messages. Persisted IDs and authorization scopes are
stable compatibility keys, not temporary abbreviations.

A campaign number (for example 014D) and run number denote historical
engineering context, not a profile name. The 014D Kubernetes Multi-VTEP
engineering smoke run 10, V2 functional checkpoint run 5 and independently
accepted V2 run 6 are different records. In particular, "R6" alone is
ambiguous across campaigns. See [validation results](validation-results.md)
for exact run/source scope; a historical PASS is not current qualification.

The final functional qualification of all three deployment profiles
(43/43 mandatory profile-contract instances, 2026-12-17/18) was recorded
under campaign `014F`. Use [three-profile functional qualification](functional-qualification-results.md)
in current documentation; the original campaign ID remains in historical evidence
identities and internal audit references, not in current document filenames.
Likewise, documentation and release-preparation campaign numbers are not
product versions or public workflow names.

## Legacy Operator Type-2 selectors

These selectors of [the original Operator runner](../../tools/run-operator-type2-e2e.sh)
are retained for compatibility. They are **not** selectors of the V2 runner
and none is an equivalence or acceptance claim for Kubernetes Multi-VTEP.

| Legacy CLI | Descriptive scenario |
|---|---|
| `uc02` | Operator-managed Type-2 base CNI lifecycle, route exchange, attributed forwarding, withdrawal and cleanup |
| `uc06-agent-restart` | Base lifecycle plus Node-Agent restart |
| `uc06-speaker-restart` | Base lifecycle plus GoBGP speaker restart |
| `full` | Base lifecycle plus the runner's declared recovery cases |

Use their exact legacy spelling when reproducing that runner via
[Testing Guide](../../TESTING_GUIDE.md#prepare-and-execute-the-scoped-scenarios).
The guarded V2 entrypoint accepts the three permanent profile selectors above.

## Legacy external EVPN fabric cases

These original identifiers appear in the older runners under `tools/e2e/`,
their tests, schema IDs and recorded results. The historical fixture used
local OVN chassis A/B and external peers R1 (FRR) / R2 (Remote2 GoBGP/Linux)
on independent external paths. Those are topology roles, not Lab A/B or
V2 profiles. In this context R2 in a node/address/withdrawal identifier
means Remote2, while a campaign run number is separate.

| Original legacy campaign/scenario | Meaning | Source |
|---|---|---|
| R3 | Remote2 projector-only, speaker-only and combined restart research | [remote2_restart.py](../../tools/e2e/remote2_restart.py) |
| R4 / E1, E2 | Strict Route Target and allowed-VTEP isolation, with positive controls | [cross_domain.py](../../tools/e2e/cross_domain.py), [versioned policy descriptor](../../tools/e2e/contracts/r4-policy-v1.json) |
| R5 / F1–F4 | Local and external endpoint retirement/recreation, replacement and foreign-state preservation | [endpoint_lifecycle.py](../../tools/e2e/endpoint_lifecycle.py) |
| H1 | Independently observed final drain before owned resource destruction | [final_drain.py](../../tools/e2e/final_drain.py) |

The underlying [historical fabric case matrix](../internal/validation-history/external-evpn-fabric.md)
defines the following evidence keys. Interpret them only with its topology,
source revision and recorded status, not as V2 contract IDs.

| Key | Meaning |
|---|---|
| A1/A2 | Local Geneve connectivity without external dependency; disable/restore external paths |
| B1/B2 | Independent identities and ownership; non-owner authorization candidate rejection |
| C1/C2/C3 | FRR external path: route export/import and bidirectional forwarding |
| D1/D2/D3 | Remote2 GoBGP/Linux external path: route export/import and bidirectional forwarding |
| E1/E2 | Wrong/dual RT and disallowed VTEP rejection |
| E3/E4 | No transit between external paths; conflict freezes unsafe mutation |
| F1/F2 | Exact local/external endpoint retirement and external lifecycle |
| F3/F4/F5 | Local LSP replacement, foreign-state preservation, incomplete-observation retention |
| G1/G2/G3 | Local A/B agent restart recovery, ambiguous old-incarnation/path replacement safety |
| H1 / C0 | Independent final drain before shutdown / original fixture cleanup contract |

Do not silently migrate legacy research/security contracts into mandatory
V2 gates or treat a similarly named V2 case as their full replacement.
The [consolidation audit](../internal/test-audit/e2e-contract-consolidation.md)
records the retirement conditions and missing coverage. Stable
`TSV2-C...` contract IDs, `V2.*` event IDs, D31/D34/D39/D40 decisions,
versioned legacy schema keys and source pins must not be renamed for style.

## Source and evidence naming rules

- Use semantic names for new topology resources, preparation containers,
  lifecycle attachments, logs and synthetic test identities.
- Preserve exact UUIDs, names, selectors and hashes in original historical
  reports and fixtures. Original source/evidence replay uses its exact
  committed source, not a renamed copy.
- V2 [recorded fixture reader](../../tests/e2e/v2/unit/recorded_fixture.py)
  is the explicit test-only location for old-name projections. All four
  recorded JSON inputs are independently hash-pinned; raw reads preserve
  source identities. A projection is synthetic regression input and cannot
  establish historical or new live acceptance.
- Active test, tool, Go source and deployment configuration paths and contents
  are checked by offline naming regressions; explicit archive exceptions do not permit new use of
  old resource labels. Legacy scenario/schema IDs remain documented and
  unchanged.

See [the semantic naming decision (D41) and its follow-ups](../internal/test-audit/approved-architecture-decisions.md#d41--semantic-naming-migration)
for the approved naming and provenance boundary.
