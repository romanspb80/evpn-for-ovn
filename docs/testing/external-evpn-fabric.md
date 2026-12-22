# External EVPN fabric evidence

The detailed engineering report is in the
[validation archive](../internal/validation-history/external-evpn-fabric.md).
It preserves scenario IDs, per-attempt outcomes, proposed topology, evidence
limits and recorded diagrams. It is not a current test procedure or a full
fabric acceptance claim. See the [historical case terminology](terminology.md#legacy-external-evpn-fabric-cases)
for the preserved scenario identifiers and their scope.

<a id="isolation-and-lifecycle-evidence"></a>

The [archived isolation and lifecycle evidence](../internal/validation-history/external-evpn-fabric.md#isolation-and-lifecycle-evidence)
is available at its canonical location.

For current reproduction instructions, use the
[Testing Guide](../../TESTING_GUIDE.md). The canonical campaign index is the
[validation archive](../internal/validation-history/README.md).

## Source identity and the R4 policy contract

This page is explanatory; its bytes are not a case-specific R4 source input
for new executions. The versioned [R4 policy descriptor](../../tools/e2e/contracts/r4-policy-v1.json)
records the exact E1/E2 case matrix and strict RT pins. The runner validates
it against its executable scope before collecting inputs, copies the original
bytes into evidence and includes their SHA256 in both source and build input
maps. The inherited R5 and H1 workflows retain the same source pin. Runtime
assertions and binary verification remain mandatory; the descriptor is not a
new V2 contract, a policy override, or evidence of acceptance.

Historical evidence that pins the earlier Markdown must be checked with its
original source revision and original input map. Do not remove, replace or
recalculate old pins to make historical evidence pass against current source.
Whole-source archive identity still covers documentation bytes: a new commit
or archive requires its own provenance, even for an editorial change.
