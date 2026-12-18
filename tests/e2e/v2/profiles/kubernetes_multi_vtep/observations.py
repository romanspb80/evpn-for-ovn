"""Read-only C201/C202 collectors, wired through the future owned runtime adapter.

The caller must provide D40/ownership-bound command primitives. These functions
have no standalone CLI and cannot deploy, delete, restart or repair anything.
"""
import json
from evidence.kubernetes import OPERATOR_SCHEMA, validate_operator_reconciliation
from evidence.kubernetes_ovsdb import NB_COLUMNS, SB_COLUMNS, OVS_COLUMNS
from profiles.kubernetes_multi_vtep.profile import PROFILE_ID, NAMESPACE, validate_deployment_identity, require


def _output(call, *args):
    result = call(*args, timeout=30, check=False)
    require(result.returncode == 0 and isinstance(result.stdout, str),
            "Kubernetes observation command failed: " + " ".join(str(a) for a in args))
    return result.stdout


def _get(kubectl, *args):
    document = json.loads(_output(kubectl, *args, "-o", "json"))
    require(isinstance(document, dict), "Kubernetes API observation is not an object")
    return document


def collect_operator_reconciliation(*, expected, run_identity, kubectl, worker):
    validate_deployment_identity(expected, run_identity=run_identity)
    names = [w["name"] for w in expected["workers"]]
    pods = _get(kubectl, "-n", NAMESPACE, "get", "pods", "--chunk-size=0", "-l", "app=evpn-node-agent")["items"]
    # Do not exec into unknown Pods before verifying their exact owner/placement.
    core = _get(kubectl, "-n", NAMESPACE, "get", "evpncore", "evpn-core")
    ds = _get(kubectl, "-n", NAMESPACE, "get", "daemonset", "evpn-node-agent")
    ds_uid = ds["metadata"]["uid"]
    require(core["metadata"]["uid"] == expected["installationUID"] and
            ds["metadata"].get("labels", {}).get("evpn.romanspb80.github.io/installation-uid") == expected["installationUID"],
            "unowned operator workload")
    require(len(pods) == len(names) and {pod["spec"]["nodeName"] for pod in pods} == set(names),
            "unexpected agent Pod membership")
    for pod in pods:
        require(pod["metadata"].get("namespace") == NAMESPACE and not pod["metadata"].get("deletionTimestamp") and any(
            ref.get("uid") == ds_uid and ref.get("kind") == "DaemonSet" and ref.get("controller") is True
            for ref in pod["metadata"].get("ownerReferences", [])), "unowned agent Pod")
    result = {"schema": OPERATOR_SCHEMA, "profileID": PROFILE_ID, "runIdentity": run_identity,
        "core": core, "daemonset": ds, "pods": pods,
        "lease": _get(kubectl, "-n", "evpn-operator-system", "get", "lease", "evpn-core-installation"),
        "nodes": [_get(kubectl, "get", "node", name) for name in names],
        "publication": _get(kubectl, "-n", NAMESPACE, "get", "configmap", "evpn-worker-inventory"),
        "journals": {name: _output(worker, name, "cat", "/var/lib/evpn-worker/inventory/journal.json") for name in names},
        "agentNodeNames": {pod["spec"]["nodeName"]: _output(kubectl, "-n", NAMESPACE, "exec", pod["metadata"]["name"],
                 "-c", "agent", "--", "printenv", "NODE_NAME").strip() for pod in pods}}
    validate_operator_reconciliation(result, expected=expected, run_identity=run_identity)
    return result


def collect_cni_phase(*, expected, run_identity, kubectl, worker, runtime):
    validate_deployment_identity(expected, run_identity=run_identity)
    names = [w["name"] for w in expected["workers"]]
    def central(binary, tables):
        return {name: _output(kubectl, "-n", "cni-test", "exec", "deploy/secondary-ovn-central", "--",
                    binary, "--timeout=5", "--format=json", "--columns="+",".join(cols), "list", name)
                for name, cols in tables.items()}
    return {"podList": _get(kubectl, "-n", NAMESPACE, "get", "pods", "--chunk-size=0"),
            "journals": {name: _output(worker, name, "cat", "/var/lib/evpn-worker/cni/journal.json") for name in names},
            "nbTables": central("ovn-nbctl", NB_COLUMNS), "sbTables": central("ovn-sbctl", SB_COLUMNS),
            "ovsTables": {node: {name: _output(runtime, node, "ovn", "ovs-vsctl", "--timeout=5", "--format=json",
                    "--columns="+",".join(cols), "list", name) for name, cols in OVS_COLUMNS.items()} for node in names}}


def collect_forwarding_context(*, expected, run_identity, label, cni_phase, kubectl):
    """Capture raw Node/Chassis/Encap/datapath observations through the owned API.

    Capture transport is still required to prove the exact worker namespace;
    this does not authorize Kubernetes commands independently.
    """
    from evidence.kubernetes_forwarding import (SCHEMA, PHASES, PB_COLUMNS, DP_COLUMNS,
        CHASSIS_COLUMNS, ENCAP_COLUMNS, digest)
    validate_deployment_identity(expected, run_identity=run_identity)
    require(label in PHASES, "unknown Kubernetes forwarding phase")

    def table(name, columns):
        return _output(kubectl, "-n", "cni-test", "exec", "deploy/secondary-ovn-central", "--",
                       "ovn-sbctl", "--timeout=5", "--format=json", "--columns="+",".join(columns), "list", name)

    return {"schema": SCHEMA, "profileID": PROFILE_ID, "runIdentity": run_identity, "label": label,
            "cniPhaseSHA256": digest(cni_phase),
            "nodes": [_get(kubectl, "get", "node", w["name"]) for w in expected["workers"]],
            "chassis": table("Chassis", CHASSIS_COLUMNS), "encaps": table("Encap", ENCAP_COLUMNS),
            "portBindings": table("Port_Binding", PB_COLUMNS), "datapaths": table("Datapath_Binding", DP_COLUMNS)}
