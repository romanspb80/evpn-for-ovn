#!/usr/bin/env python3
"""Authoritative E2E V2 contract catalog and profile applicability."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, FrozenSet, List, Tuple


# Persisted runtime IDs remain unchanged during the first D41 migration step.
PROFILE_STANDALONE_SINGLE_VTEP = "standalone-type2"
PROFILE_STANDALONE_MULTI_VTEP = "standalone-multivtep-type2"
PROFILE_KUBERNETES_MULTI_VTEP = "operator-cni-multivtep-type2"


USE_CASE_SINGLE_VTEP = "Single-VTEP OVN-to-External EVPN Integration"
USE_CASE_MULTI_VTEP = "Multi-VTEP OVN-to-External EVPN Integration"


CAP_SPEAKER_READINESS = "speaker-readiness"
CAP_CONTROL_PLANE_TYPE2 = "control-plane-type2"
CAP_ROUTE_ATTRIBUTE_VALIDATION = "route-attribute-validation"
CAP_OWNED_STATE_VALIDATION = "owned-state-validation"
CAP_DATAPLANE_VXLAN_ATTRIBUTION = "dataplane-vxlan-attribution"
CAP_DATAPLANE_GENEVE_ATTRIBUTION = "dataplane-geneve-attribution"
CAP_TUNNEL_COUNTER_VALIDATION = "tunnel-counter-validation"
CAP_LIFECYCLE = "lifecycle-withdraw-readd"
CAP_SURVIVOR_PRESERVATION = "survivor-preservation"
CAP_OWNERSHIP_ISOLATION = "ownership-isolation"
CAP_MULTI_CHASSIS_ATTRIBUTION = "multi-chassis-attribution"
CAP_MULTI_CHASSIS_OWNERSHIP = "multi-chassis-ownership"
CAP_SIBLING_PRESERVATION = "sibling-preservation"
CAP_AGENT_RECOVERY = "node-agent-recovery"
CAP_CLEANUP_VERIFICATION = "cleanup-verification"
CAP_EVIDENCE_VALIDATION = "evidence-validation"
CAP_K8S_OPERATOR_RECONCILIATION = "k8s-operator-reconciliation"
CAP_K8S_CNI_LIFECYCLE = "k8s-cni-lifecycle"


@dataclass(frozen=True)
class DeploymentProfile:
    id: str
    title: str
    use_case: str
    capabilities: FrozenSet[str]
    notes: str


@dataclass(frozen=True)
class TestContract:
    id: str
    purpose: str
    applicability: FrozenSet[str]
    required_inputs: Tuple[str, ...]
    required_observations: Tuple[str, ...]
    semantic_assertions: Tuple[str, ...]
    mandatory_evidence: Tuple[str, ...]
    acceptance_criteria: Tuple[str, ...]
    dependencies: Tuple[str, ...]
    required_capabilities: FrozenSet[str]
    case_id: str
    requires_execute: bool
    mandatory: bool = True


PROFILES: Dict[str, DeploymentProfile] = {
    PROFILE_STANDALONE_SINGLE_VTEP: DeploymentProfile(
        id=PROFILE_STANDALONE_SINGLE_VTEP,
        title="Standalone Single-VTEP",
        use_case=USE_CASE_SINGLE_VTEP,
        capabilities=frozenset({
            CAP_SPEAKER_READINESS,
            CAP_CONTROL_PLANE_TYPE2,
            CAP_ROUTE_ATTRIBUTE_VALIDATION,
            CAP_OWNED_STATE_VALIDATION,
            CAP_DATAPLANE_VXLAN_ATTRIBUTION,
            CAP_TUNNEL_COUNTER_VALIDATION,
            CAP_LIFECYCLE,
            CAP_SURVIVOR_PRESERVATION,
            CAP_OWNERSHIP_ISOLATION,
            CAP_CLEANUP_VERIFICATION,
            CAP_EVIDENCE_VALIDATION,
        }),
        notes="Standalone single-chassis deployment with an external EVPN peer.",
    ),
    PROFILE_STANDALONE_MULTI_VTEP: DeploymentProfile(
        id=PROFILE_STANDALONE_MULTI_VTEP,
        title="Standalone Multi-VTEP",
        use_case=USE_CASE_MULTI_VTEP,
        capabilities=frozenset({
            CAP_SPEAKER_READINESS,
            CAP_CONTROL_PLANE_TYPE2,
            CAP_ROUTE_ATTRIBUTE_VALIDATION,
            CAP_OWNED_STATE_VALIDATION,
            CAP_DATAPLANE_VXLAN_ATTRIBUTION,
            CAP_DATAPLANE_GENEVE_ATTRIBUTION,
            CAP_TUNNEL_COUNTER_VALIDATION,
            CAP_LIFECYCLE,
            CAP_SURVIVOR_PRESERVATION,
            CAP_OWNERSHIP_ISOLATION,
            CAP_MULTI_CHASSIS_ATTRIBUTION,
            CAP_MULTI_CHASSIS_OWNERSHIP,
            CAP_SIBLING_PRESERVATION,
            CAP_AGENT_RECOVERY,
            CAP_CLEANUP_VERIFICATION,
            CAP_EVIDENCE_VALIDATION,
        }),
        notes="Standalone two-chassis deployment in the OVN domain with two independent VTEPs.",
    ),
    PROFILE_KUBERNETES_MULTI_VTEP: DeploymentProfile(
        id=PROFILE_KUBERNETES_MULTI_VTEP,
        title="Kubernetes Multi-VTEP",
        use_case=USE_CASE_MULTI_VTEP,
        capabilities=frozenset({
            CAP_SPEAKER_READINESS,
            CAP_CONTROL_PLANE_TYPE2,
            CAP_ROUTE_ATTRIBUTE_VALIDATION,
            CAP_OWNED_STATE_VALIDATION,
            CAP_DATAPLANE_VXLAN_ATTRIBUTION,
            CAP_DATAPLANE_GENEVE_ATTRIBUTION,
            CAP_TUNNEL_COUNTER_VALIDATION,
            CAP_LIFECYCLE,
            CAP_SURVIVOR_PRESERVATION,
            CAP_OWNERSHIP_ISOLATION,
            CAP_MULTI_CHASSIS_ATTRIBUTION,
            CAP_MULTI_CHASSIS_OWNERSHIP,
            CAP_SIBLING_PRESERVATION,
            CAP_AGENT_RECOVERY,
            CAP_CLEANUP_VERIFICATION,
            CAP_EVIDENCE_VALIDATION,
            CAP_K8S_OPERATOR_RECONCILIATION,
            CAP_K8S_CNI_LIFECYCLE,
        }),
        notes="Operator-managed two-worker deployment with secondary OVN networking and CNI lifecycle.",
    ),
}


CATALOG: Dict[str, TestContract] = {
    "TSV2-C001": TestContract(
        id="TSV2-C001",
        purpose="Verify positive EVPN speaker readiness semantics.",
        applicability=frozenset({PROFILE_STANDALONE_SINGLE_VTEP, PROFILE_STANDALONE_MULTI_VTEP, PROFILE_KUBERNETES_MULTI_VTEP}),
        required_inputs=("speaker endpoint", "expected ASN", "expected router ID"),
        required_observations=("GetBgp identity", "EVPN family readiness probe where required"),
        semantic_assertions=("D37 readiness contract is satisfied",),
        mandatory_evidence=("baseline-control-plane.json",),
        acceptance_criteria=("speaker readiness observed as ready",),
        dependencies=(),
        required_capabilities=frozenset({CAP_SPEAKER_READINESS}),
        case_id="case-control-plane-baseline",
        requires_execute=False,
    ),
    "TSV2-C002": TestContract(
        id="TSV2-C002",
        purpose="Validate EVPN Type-2 export/import control-plane observations.",
        applicability=frozenset({PROFILE_STANDALONE_SINGLE_VTEP, PROFILE_STANDALONE_MULTI_VTEP, PROFILE_KUBERNETES_MULTI_VTEP}),
        required_inputs=("expected local endpoints", "expected RT/VNI identities"),
        required_observations=("GoBGP EVPN RIB", "external FRR EVPN RIB", "import status receipts"),
        semantic_assertions=("local and imported Type-2 identities match expectations",),
        mandatory_evidence=("baseline-control-plane.json",),
        acceptance_criteria=("all expected Type-2 identities are observed",),
        dependencies=("TSV2-C001",),
        required_capabilities=frozenset({CAP_CONTROL_PLANE_TYPE2}),
        case_id="case-control-plane-baseline",
        requires_execute=False,
    ),
    "TSV2-C003": TestContract(
        id="TSV2-C003",
        purpose="Validate exact EVPN route attribute semantics.",
        applicability=frozenset({PROFILE_STANDALONE_SINGLE_VTEP, PROFILE_STANDALONE_MULTI_VTEP, PROFILE_KUBERNETES_MULTI_VTEP}),
        required_inputs=("expected RD/RT/VNI/next-hop",),
        required_observations=("decoded Type-2 route attributes",),
        semantic_assertions=("exact route attributes are validated",),
        mandatory_evidence=("baseline-control-plane.json",),
        acceptance_criteria=("attribute-level assertions pass",),
        dependencies=("TSV2-C002",),
        required_capabilities=frozenset({CAP_ROUTE_ATTRIBUTE_VALIDATION}),
        case_id="case-control-plane-baseline",
        requires_execute=False,
    ),
    "TSV2-C004": TestContract(
        id="TSV2-C004",
        purpose="Validate owned FDB/neighbor state and import ownership boundaries.",
        applicability=frozenset({PROFILE_STANDALONE_SINGLE_VTEP, PROFILE_STANDALONE_MULTI_VTEP, PROFILE_KUBERNETES_MULTI_VTEP}),
        required_inputs=("expected owned remote endpoint state",),
        required_observations=("owned import state", "FDB/neighbor observations"),
        semantic_assertions=("only expected owned state is installed",),
        mandatory_evidence=("baseline-dataplane.json",),
        acceptance_criteria=("owned state semantics are validated",),
        dependencies=("TSV2-C002",),
        required_capabilities=frozenset({CAP_OWNED_STATE_VALIDATION}),
        case_id="case-dataplane-forwarding",
        requires_execute=True,
    ),
    "TSV2-C005": TestContract(
        id="TSV2-C005",
        purpose="Validate native external VXLAN forwarding with packet attribution.",
        applicability=frozenset({PROFILE_STANDALONE_SINGLE_VTEP, PROFILE_STANDALONE_MULTI_VTEP, PROFILE_KUBERNETES_MULTI_VTEP}),
        required_inputs=("required forwarding paths", "expected tunnel endpoints"),
        required_observations=("captured packets", "path-attribution observations"),
        semantic_assertions=("required VXLAN paths are attributable",),
        mandatory_evidence=("baseline-dataplane.json",),
        acceptance_criteria=("all required VXLAN paths pass attribution",),
        dependencies=("TSV2-C004",),
        required_capabilities=frozenset({CAP_DATAPLANE_VXLAN_ATTRIBUTION}),
        case_id="case-dataplane-forwarding",
        requires_execute=True,
    ),
    "TSV2-C006": TestContract(
        id="TSV2-C006",
        purpose="Validate packet attribution and correlated tunnel counters.",
        applicability=frozenset({PROFILE_STANDALONE_SINGLE_VTEP, PROFILE_STANDALONE_MULTI_VTEP, PROFILE_KUBERNETES_MULTI_VTEP}),
        required_inputs=("expected encapsulation and path direction",),
        required_observations=("packet evidence", "tunnel counters before/after"),
        semantic_assertions=("packet attribution and counter deltas are correlated",),
        mandatory_evidence=("baseline-dataplane.json",),
        acceptance_criteria=("attribution and counters match expected paths",),
        dependencies=("TSV2-C005",),
        required_capabilities=frozenset({CAP_TUNNEL_COUNTER_VALIDATION}),
        case_id="case-dataplane-forwarding",
        requires_execute=True,
    ),
    "TSV2-C007": TestContract(
        id="TSV2-C007",
        purpose="Validate endpoint withdrawal semantics.",
        applicability=frozenset({PROFILE_STANDALONE_SINGLE_VTEP, PROFILE_STANDALONE_MULTI_VTEP, PROFILE_KUBERNETES_MULTI_VTEP}),
        required_inputs=("selected endpoint identity",),
        required_observations=("withdrawn route state", "survivor route state"),
        semantic_assertions=("selected endpoint withdraws while survivors remain",),
        mandatory_evidence=("lifecycle.json",),
        acceptance_criteria=("withdrawal evidence satisfies ownership/lifecycle assertions",),
        dependencies=("TSV2-C003", "TSV2-C006", "TSV2-C101", "TSV2-C102"),
        required_capabilities=frozenset({CAP_LIFECYCLE}),
        case_id="case-lifecycle",
        requires_execute=True,
    ),
    "TSV2-C008": TestContract(
        id="TSV2-C008",
        purpose="Validate endpoint re-add semantics and identity changes.",
        applicability=frozenset({PROFILE_STANDALONE_SINGLE_VTEP, PROFILE_STANDALONE_MULTI_VTEP, PROFILE_KUBERNETES_MULTI_VTEP}),
        required_inputs=("new endpoint logical identity", "expected attachment generation"),
        required_observations=("new route UUID", "re-added route observations"),
        semantic_assertions=("re-add emits new identities and restores forwarding",),
        mandatory_evidence=("lifecycle.json",),
        acceptance_criteria=("re-add lifecycle assertions pass",),
        dependencies=("TSV2-C007",),
        required_capabilities=frozenset({CAP_LIFECYCLE}),
        case_id="case-lifecycle",
        requires_execute=True,
    ),
    "TSV2-C009": TestContract(
        id="TSV2-C009",
        purpose="Validate survivor and ownership preservation semantics.",
        applicability=frozenset({PROFILE_STANDALONE_SINGLE_VTEP, PROFILE_STANDALONE_MULTI_VTEP, PROFILE_KUBERNETES_MULTI_VTEP}),
        required_inputs=("survivor endpoint identities",),
        required_observations=("survivor control-plane and forwarding state",),
        semantic_assertions=("survivor state remains intact",),
        mandatory_evidence=("lifecycle.json",),
        acceptance_criteria=("survivor evidence is preserved throughout lifecycle changes",),
        dependencies=("TSV2-C007",),
        required_capabilities=frozenset({CAP_SURVIVOR_PRESERVATION, CAP_OWNERSHIP_ISOLATION}),
        case_id="case-lifecycle",
        requires_execute=True,
    ),
    "TSV2-C010": TestContract(
        id="TSV2-C010",
        purpose="Validate ownership-aware cleanup and independent cleanup verification.",
        applicability=frozenset({PROFILE_STANDALONE_SINGLE_VTEP, PROFILE_STANDALONE_MULTI_VTEP, PROFILE_KUBERNETES_MULTI_VTEP}),
        required_inputs=("ownership receipts", "prepared topology identity"),
        required_observations=("pre/post inventories", "cleanup result update"),
        semantic_assertions=("cleanup validates ownership and preserves unrelated resources",),
        mandatory_evidence=("standalone-single-vtep-result.json", "standalone-multi-vtep-result.json"),
        acceptance_criteria=("cleanup status can be independently verified",),
        dependencies=("TSV2-C009", "TSV2-C104", "TSV2-C201", "TSV2-C202"),
        required_capabilities=frozenset({CAP_CLEANUP_VERIFICATION}),
        case_id="case-cleanup",
        requires_execute=False,
    ),
    "TSV2-C011": TestContract(
        id="TSV2-C011",
        purpose="Validate evidence-based semantic acceptance.",
        applicability=frozenset({PROFILE_STANDALONE_SINGLE_VTEP, PROFILE_STANDALONE_MULTI_VTEP, PROFILE_KUBERNETES_MULTI_VTEP}),
        required_inputs=("suite evidence model", "contract catalog", "cleanup status"),
        required_observations=("contract outcomes", "evidence validation issues"),
        semantic_assertions=("final PASS requires complete valid mandatory evidence and verified cleanup",),
        mandatory_evidence=("suite-evidence-v1.json",),
        acceptance_criteria=("invalid or incomplete evidence is rejected",),
        dependencies=("TSV2-C010",),
        required_capabilities=frozenset({CAP_EVIDENCE_VALIDATION}),
        case_id="case-acceptance",
        requires_execute=False,
    ),
    "TSV2-C101": TestContract(
        id="TSV2-C101",
        purpose="Validate native inter-chassis Geneve forwarding attribution.",
        applicability=frozenset({PROFILE_STANDALONE_MULTI_VTEP, PROFILE_KUBERNETES_MULTI_VTEP}),
        required_inputs=("required inter-chassis path matrix",),
        required_observations=("Geneve path observations",),
        semantic_assertions=("native Geneve paths are independently attributable",),
        mandatory_evidence=("baseline-dataplane.json",),
        acceptance_criteria=("all required Geneve directions are verified",),
        dependencies=("TSV2-C005",),
        required_capabilities=frozenset({CAP_DATAPLANE_GENEVE_ATTRIBUTION, CAP_MULTI_CHASSIS_ATTRIBUTION}),
        case_id="case-dataplane-forwarding",
        requires_execute=True,
    ),
    "TSV2-C102": TestContract(
        id="TSV2-C102",
        purpose="Validate independent per-chassis route attribution.",
        applicability=frozenset({PROFILE_STANDALONE_MULTI_VTEP, PROFILE_KUBERNETES_MULTI_VTEP}),
        required_inputs=("per-chassis expected route ownership",),
        required_observations=("per-chassis Type-2 route receipts",),
        semantic_assertions=("route attribution remains independent per chassis",),
        mandatory_evidence=("active-control-plane.json",),
        acceptance_criteria=("cross-chassis attribution checks pass",),
        dependencies=("TSV2-C002",),
        required_capabilities=frozenset({CAP_MULTI_CHASSIS_ATTRIBUTION}),
        case_id="case-dataplane-forwarding",
        requires_execute=True,
    ),
    "TSV2-C103": TestContract(
        id="TSV2-C103",
        purpose="Validate sibling chassis preservation and independent ownership.",
        applicability=frozenset({PROFILE_STANDALONE_MULTI_VTEP, PROFILE_KUBERNETES_MULTI_VTEP}),
        required_inputs=("sibling endpoint witnesses",),
        required_observations=("sibling route and forwarding continuity",),
        semantic_assertions=("selected lifecycle changes preserve sibling state",),
        mandatory_evidence=("lifecycle.json",),
        acceptance_criteria=("sibling preservation assertions pass",),
        dependencies=("TSV2-C009",),
        required_capabilities=frozenset({CAP_MULTI_CHASSIS_OWNERSHIP, CAP_SIBLING_PRESERVATION}),
        case_id="case-lifecycle",
        requires_execute=True,
    ),
    "TSV2-C104": TestContract(
        id="TSV2-C104",
        purpose="Validate node-agent restart recovery semantics.",
        applicability=frozenset({PROFILE_STANDALONE_MULTI_VTEP, PROFILE_KUBERNETES_MULTI_VTEP}),
        required_inputs=("restart operation", "expected pre/post process identities"),
        required_observations=("restart evidence", "post-restart control/dataplane state"),
        semantic_assertions=("replacement identity, ownership recovery and sibling preservation are verified",),
        mandatory_evidence=("restart.json",),
        acceptance_criteria=("recovery observations satisfy mandatory contracts",),
        dependencies=("TSV2-C103",),
        required_capabilities=frozenset({CAP_AGENT_RECOVERY}),
        case_id="case-recovery",
        requires_execute=True,
    ),
    "TSV2-C201": TestContract(
        id="TSV2-C201",
        purpose="Validate Kubernetes operator reconciliation contracts.",
        applicability=frozenset({PROFILE_KUBERNETES_MULTI_VTEP}),
        required_inputs=("operator-managed resources",),
        required_observations=("operator reconciliation receipts",),
        semantic_assertions=("operator reconciliation behavior is validated",),
        mandatory_evidence=("k8s-operator-reconciliation.json", "k8s-deployment-identity.json"),
        acceptance_criteria=("operator reconciliation contract passes",),
        dependencies=("TSV2-C002",),
        required_capabilities=frozenset({CAP_K8S_OPERATOR_RECONCILIATION}),
        case_id="case-k8s-operator",
        requires_execute=True,
    ),
    "TSV2-C202": TestContract(
        id="TSV2-C202",
        purpose="Validate Kubernetes CNI lifecycle contracts.",
        applicability=frozenset({PROFILE_KUBERNETES_MULTI_VTEP}),
        required_inputs=("pod lifecycle operations",),
        required_observations=("CNI lifecycle receipts",),
        semantic_assertions=("CNI lifecycle behavior is validated",),
        mandatory_evidence=("k8s-cni-lifecycle.json", "k8s-deployment-identity.json"),
        acceptance_criteria=("CNI lifecycle contract passes",),
        dependencies=("TSV2-C201", "TSV2-C009", "TSV2-C103"),
        required_capabilities=frozenset({CAP_K8S_CNI_LIFECYCLE}),
        case_id="case-k8s-cni",
        requires_execute=True,
    ),
}


SHARED_BASELINE_MANDATORY_IDS: FrozenSet[str] = frozenset({
    "TSV2-C001",
    "TSV2-C002",
    "TSV2-C003",
    "TSV2-C004",
    "TSV2-C005",
    "TSV2-C006",
    "TSV2-C007",
    "TSV2-C008",
    "TSV2-C009",
    "TSV2-C010",
    "TSV2-C011",
})


def _validate_profile_baseline(profile_id: str, selected: List[TestContract]) -> None:
    selected_ids = {contract.id for contract in selected if contract.mandatory}
    required = SHARED_BASELINE_MANDATORY_IDS
    if profile_id in (PROFILE_STANDALONE_MULTI_VTEP, PROFILE_KUBERNETES_MULTI_VTEP):
        required |= frozenset({"TSV2-C101", "TSV2-C102", "TSV2-C103", "TSV2-C104"})
    if profile_id == PROFILE_KUBERNETES_MULTI_VTEP:
        required |= frozenset({"TSV2-C201", "TSV2-C202"})
    missing = sorted(required - selected_ids)
    if missing:
        raise RuntimeError(
            "profile applicability is missing shared mandatory contracts: "
            + ", ".join(missing)
        )


def profile(profile_id: str) -> DeploymentProfile:
    if profile_id not in PROFILES:
        raise KeyError(f"unknown deployment profile: {profile_id}")
    return PROFILES[profile_id]


def applicable_contracts(profile_id: str) -> List[TestContract]:
    if profile_id not in PROFILES:
        raise KeyError(f"unknown deployment profile: {profile_id}")
    selected = [
        contract for contract in CATALOG.values()
        if profile_id in contract.applicability
    ]
    _validate_profile_baseline(profile_id, selected)
    return sorted(selected, key=lambda contract: contract.id)
