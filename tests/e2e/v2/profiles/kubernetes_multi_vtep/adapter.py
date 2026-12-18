"""Kubernetes case adapter primitives, not an independently executable runner.

The future owned runtime must supply guarded API/worker/OVN calls and an
atomic UID-preconditioned Kubernetes delete. No legacy runner is invoked.
This module intentionally has no live CLI or authority to create a cluster.
"""
from copy import deepcopy
from pathlib import Path
import json
import os
import stat
import time

from evidence import kubernetes as ev
from profiles.kubernetes_multi_vtep import profile as p
from profiles.kubernetes_multi_vtep.observations import collect_operator_reconciliation, collect_cni_phase


class KubernetesCaseAdapter:
    def __init__(self, *, expected, run_identity, evidence_dir, guard, kubectl, worker, runtime):
        p.validate_deployment_identity(expected, run_identity=run_identity)
        self.expected = deepcopy(expected)
        self.run_identity = run_identity
        self.directory = Path(evidence_dir)
        info = self.directory.lstat()
        p.require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and
                  stat.S_IMODE(info.st_mode) == 0o700, "Kubernetes evidence directory must be owner-private")
        p.require(self.directory.is_absolute() and self.directory.resolve() == self.directory,
                  "Kubernetes evidence directory must be canonical")
        self.guard = guard
        self.kubectl = self._guarded(kubectl)
        self.worker = self._guarded(worker)
        self.runtime = self._guarded(runtime)
        self.phases = {}
        self.identities = {}
        self.nad_uids = {}
        self.bound_pod_uids = None
        self.restored_pod_uid = None
        # Setup has to create the authoritative identity artifact independently.
        self._check_expected()

    def _guarded(self, invoke):
        def checked(*args, **kwargs):
            self.guard()
            self._check_expected()
            return invoke(*args, **kwargs)
        return checked

    def _check_expected(self):
        path = self.directory / p.DEPLOYMENT_ARTIFACT
        info = path.lstat()
        p.require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid() and
                  stat.S_IMODE(info.st_mode) == 0o600, "unsafe Kubernetes deployment artifact")
        value = json.loads(path.read_text(encoding="utf-8"))
        p.require(json.dumps(value, sort_keys=True) == json.dumps(self.expected, sort_keys=True),
                  "Kubernetes deployment identity drift")
        p.validate_deployment_identity(value, run_identity=self.run_identity)

    def _persist(self, name, payload):
        self.guard()
        self._check_expected()
        # A previous observation is evidence, not something to overwrite.
        path = self.directory / name
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, sort_keys=True, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())

    def operator_case(self):
        observation = collect_operator_reconciliation(expected=self.expected,
            run_identity=self.run_identity, kubectl=self.kubectl, worker=self.worker)
        self._persist(ev.OPERATOR_ARTIFACT, observation)
        return observation

    def bind_initial_pod_uids(self, uids):
        """Bind independent create-response UIDs before any case observation."""
        self.guard(); self._check_expected()
        p.require(self.bound_pod_uids is None and not self.phases and
                  set(uids) == {e.role for e in p.ENDPOINTS}, "invalid initial Pod UID binding")
        for uid in uids.values():
            p.canonical_uuid(uid, "created Pod")
        p.require(len(set(uids.values())) == len(uids), "duplicate created Pod UID")
        self._persist("k8s-created-pod-uids.json", uids)
        self.bound_pod_uids = deepcopy(uids)

    def bind_restored_pod_uid(self, uid):
        self.guard(); self._check_expected()
        p.require(self.bound_pod_uids is not None and self.restored_pod_uid is None and
                  tuple(self.phases) == ("before", "withdrawn"), "restored Pod UID binding out of order")
        p.canonical_uuid(uid, "restored Pod")
        p.require(uid not in self.bound_pod_uids.values(), "restored Pod UID reused")
        self._persist("k8s-restored-pod-uid.json", {"a": uid})
        self.restored_pod_uid = uid

    def check_bound_pod_uids(self, phase, identities):
        # Historical semantic unit adapters are read-only and have no create
        # transport; the owned WorkloadRuntime always binds UIDs explicitly.
        if self.bound_pod_uids is None:
            return
        wanted = deepcopy(self.bound_pod_uids)
        if phase == "withdrawn":
            del wanted["a"]
        elif phase in ("restored", "recovery"):
            p.require(self.restored_pod_uid is not None, "missing restored create-response UID")
            wanted["a"] = self.restored_pod_uid
        else:
            p.require(phase == "before", "unknown Pod UID phase")
        p.require({role: identity["uid"] for role, identity in identities.items()} == wanted,
                  "CNI observations differ from create-response Pod UIDs")

    def capture_cni_phase(self, phase):
        """Called at the common lifecycle boundaries, not in a second scenario."""
        sequence = ("before", "withdrawn", "restored")
        p.require(len(self.phases) < len(sequence) and phase == sequence[len(self.phases)],
                  "CNI phase missing, repeated or out of order")
        payload = collect_cni_phase(expected=self.expected, run_identity=self.run_identity,
                                    kubectl=self.kubectl, worker=self.worker, runtime=self.runtime)
        self._persist(f"k8s-cni-phase-{phase}.json", payload)
        identities = ev.validate_cni_phase(payload, expected=self.expected,
                                          run_identity=self.run_identity, phase=phase)
        self.check_bound_pod_uids(phase, identities)
        if phase == "withdrawn":
            ev.validate_cni_withdrawal(self.phases["before"], payload, expected=self.expected, run_identity=self.run_identity)
        if phase == "restored":
            ev.validate_cni_lifecycle({"schema": ev.CNI_SCHEMA, "profileID": p.PROFILE_ID,
                "runIdentity": self.run_identity, "phases": {**self.phases, "restored": payload}},
                expected=self.expected, run_identity=self.run_identity)
        self.phases[phase] = deepcopy(payload)
        self.identities[phase] = deepcopy(identities)
        return deepcopy(identities)

    def withdrawal_preconditions(self):
        """Exact Pod UID precondition; a name-only delete must not be used."""
        self.guard()
        self._check_expected()
        p.require(tuple(self.phases) == ("before",), "CNI withdrawal requires before evidence")
        endpoint = p.endpoint_for_role("a")
        p.require(set(self.nad_uids) == {e.role for e in p.ENDPOINTS}, "missing initial NAD identities")
        uid = self.identities["before"]["a"]["uid"]
        return {"namespace": p.NAMESPACE, "name": endpoint.name,
                "deleteOptions": {"apiVersion": "v1", "kind": "DeleteOptions",
                                  "preconditions": {"uid": uid}}}

    def _nad_identity(self, role, observed_nad):
        nad, _ = p.workload_objects(self.expected, run_identity=self.run_identity, role=role)
        meta = observed_nad.get("metadata", {})
        p.require(observed_nad.get("kind") == nad["kind"] and meta.get("name") == nad["metadata"]["name"] and
                  meta.get("namespace") == p.NAMESPACE and not meta.get("deletionTimestamp") and
                  meta.get("labels", {}).get("evpn.e2e/owner") == self.expected["owner"] and
                  observed_nad.get("spec") == nad["spec"], "CNI NAD ownership/config changed")
        return p.canonical_uuid(meta.get("uid"), "NAD")

    def record_initial_nad(self, role, observed_nad):
        """Called by the owned runtime after create; bind the original NAD UID."""
        self.guard()
        self._check_expected()
        p.require(not self.phases and role not in self.nad_uids, "NAD identity already bound or lifecycle begun")
        uid = self._nad_identity(role, observed_nad)
        p.require(uid not in self.nad_uids.values(), "duplicate NAD UID")
        self._persist(f"k8s-nad-{role}.json", observed_nad)
        self.nad_uids[role] = uid

    def recreation_objects(self, observed_nad):
        """Reuse the exact owned NAD and create only the deleted Pod."""
        self.guard()
        self._check_expected()
        p.require(tuple(self.phases) == ("before", "withdrawn"), "CNI recreation requires withdrawal evidence")
        p.require(self._nad_identity("a", observed_nad) == self.nad_uids.get("a"),
                  "CNI recreation NAD UID changed or was not bound")
        _, pod = p.workload_objects(self.expected, run_identity=self.run_identity, role="a")
        return pod

    def forwarding_context(self, label):
        """Persist independent raw topology for this exact capture window."""
        from evidence.kubernetes_forwarding import PHASES, reconstruct_context
        from profiles.kubernetes_multi_vtep.observations import collect_forwarding_context
        self.guard()
        self._check_expected()
        p.require(label in PHASES and PHASES[label] in self.phases,
                  "missing CNI observations for forwarding phase")
        phase = self.phases[PHASES[label]]
        raw = collect_forwarding_context(expected=self.expected, run_identity=self.run_identity,
                                         label=label, cni_phase=phase, kubectl=self.kubectl)
        self._persist(f"k8s-forwarding-context-{label}.json", raw)
        return raw, reconstruct_context(raw, expected=self.expected, cni_phase=phase,
                                        run_identity=self.run_identity, label=label)

    def execute_forwarding_phase(self, label, *, ownership, external_container, external):
        """Use common phase execution and independently replay persisted captures.

        The caller owns lifecycle scheduling and must provide D40/ownership-bound
        transports. The baseline's active control-plane/owned-state observations
        remain separate mandatory inputs to the common suite.
        """
        from core.suite_cases import execute_phase_attributed_forwarding
        from evidence.kubernetes_forwarding import build_profile, validate_phase
        from profiles.kubernetes_multi_vtep.forwarding import build_forwarding_adapter
        raw, context = self.forwarding_context(label)
        profile = build_profile(context, label=label)
        adapter = build_forwarding_adapter(self, label=label, raw=raw, context=context,
            ownership=ownership, external_container=external_container, external=external)
        result = execute_phase_attributed_forwarding(label=label, phase=profile.paths[0].observation_phase,
            forwarding_profile=profile, forwarding_adapter=adapter,
            required_paths=tuple(path.path_id for path in profile.paths), kubernetes_context=context)
        validate_phase(result, evidence_dir=self.directory, run_identity=self.run_identity, label=label)
        return result

    def capture_recovery_cni(self):
        """Collect fresh runtime evidence; do not reuse the lifecycle snapshot."""
        self.guard()
        self._check_expected()
        p.require(tuple(self.phases) == ("before", "withdrawn", "restored"), "recovery requires completed CNI lifecycle")
        raw = collect_cni_phase(expected=self.expected, run_identity=self.run_identity,
                               kubectl=self.kubectl, worker=self.worker, runtime=self.runtime)
        self._persist("k8s-cni-phase-recovery.json", raw)
        self.check_bound_pod_uids("recovery", ev.validate_cni_phase(raw, expected=self.expected,
                                  run_identity=self.run_identity, phase="restored"))
        return ev.recovery_witnesses(self.phases["restored"], raw, expected=self.expected, run_identity=self.run_identity)

    def cni_observation(self):
        p.require(tuple(self.phases) == ("before", "withdrawn", "restored"), "incomplete CNI lifecycle")
        persisted = {}
        for phase in self.phases:
            path = self.directory / f"k8s-cni-phase-{phase}.json"
            info = path.lstat()
            p.require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid() and
                      stat.S_IMODE(info.st_mode) == 0o600, "unsafe raw CNI phase evidence")
            value = json.loads(path.read_text(encoding="utf-8"))
            p.require(json.dumps(value, sort_keys=True) == json.dumps(self.phases[phase], sort_keys=True),
                      "persisted CNI phase differs from collected observations")
            persisted[phase] = value
        result = {"schema": ev.CNI_SCHEMA, "profileID": p.PROFILE_ID,
                  "runIdentity": self.run_identity, "phases": persisted}
        ev.validate_cni_lifecycle(result, expected=self.expected, run_identity=self.run_identity)
        return result

    def cni_case(self):
        result = self.cni_observation()
        self._persist(ev.CNI_ARTIFACT, result)
        return result


def build_control_plane_adapter(*, expected, run_identity, guard, read_neighbor_json,
                                read_rib_json, read_frr_json, worker, persist, rib_decoder=None, neighbor_decoder=None):
    """Bind common control-plane observations to the two expected workers.

    The query transport must be separately authenticated against the actual
    provider speaker; this adapter does not pick or launch a GoBGP binary.
    Raw input is parsed with the same readers as Standalone, with the distinct
    Kubernetes control-plane profile supplied by the caller.
    """
    from core.suite_cases import ControlPlaneObservationAdapter
    from infrastructure.standalone_runtime import (parse_gobgp_neighbor_state,
        parse_gobgp_evpn_rib, parse_frr_evpn_rib)
    p.validate_deployment_identity(expected, run_identity=run_identity)
    speakers = {f"speaker-{suffix}": deepcopy(w) for suffix, w in zip("ab", expected["workers"])}

    def resolve(speaker):
        guard()
        p.require(speaker in speakers, "unknown Kubernetes speaker")
        return deepcopy(speakers[speaker])

    def neighbor(speaker, peer):
        identity = resolve(speaker)
        p.require(peer == p.REMOTE_VTEP, "unexpected Kubernetes BGP peer")
        return (neighbor_decoder or parse_gobgp_neighbor_state)(read_neighbor_json(identity, peer), peer)

    def rib(speaker, label):
        return (rib_decoder or parse_gobgp_evpn_rib)(read_rib_json(resolve(speaker), label))

    def frr(label):
        guard()
        return parse_frr_evpn_rib(read_frr_json(label))

    def import_status(speaker):
        identity = resolve(speaker)
        response = worker(identity["name"], "cat", "/run/evpn-node-agent/import-status.json", timeout=30, check=False)
        p.require(response.returncode == 0, "Kubernetes import-status query failed")
        value = json.loads(response.stdout)
        p.require(isinstance(value, dict), "invalid Kubernetes import-status object")
        return value

    def record(name, value):
        guard()
        persist(name, value)

    return ControlPlaneObservationAdapter(neighbor, rib, frr, import_status, record)


def build_lifecycle_adapter(case, *, delete_pod, get_nad, create_pod, await_phase,
                            read_route_receipts, read_ownership_receipts, read_control_plane,
                            read_owned_state, read_forwarding, persist):
    """Only Pod ADD/DEL differs from Standalone. Run the existing lifecycle case.

    Mutation callbacks belong to the independently guarded runtime; they must
    implement server-side UID preconditions and create-only semantics.
    """
    from core.suite_cases import LifecyclePrimitiveAdapter

    def identities():
        case.guard()
        case._check_expected()
        return case.identities[next(reversed(case.identities))]

    def selected():
        return ev.endpoint_projection(identities()["a"], role="a")

    def withdraw(revision):
        p.require(revision is None, "no Standalone revision in CNI lifecycle")
        deletion = case.withdrawal_preconditions()
        case._guarded(delete_pod)(deletion["namespace"], deletion["name"], deletion["deleteOptions"])
        case._guarded(await_phase)("withdrawn")
        case.capture_cni_phase("withdrawn")

    def restore(revision, generation):
        p.require(revision is None and generation is None, "no Standalone counters in CNI lifecycle")
        nad = case._guarded(get_nad)(p.endpoint_for_role("a").name)
        pod = case.recreation_objects(nad)
        case._guarded(create_pod)(pod)
        case._guarded(await_phase)("restored")
        case.capture_cni_phase("restored")
        return selected()

    def witnesses():
        current = identities()
        return {"survivorCNI": ev.endpoint_projection(current["survivor-a"], role="survivor-a"),
                "siblingCNI": ev.endpoint_projection(current["b"], role="b")}

    def transition():
        return ev.lifecycle_transition(case.cni_observation(), expected=case.expected, run_identity=case.run_identity)

    return LifecyclePrimitiveAdapter(selected, None, None, case._guarded(read_route_receipts),
        case._guarded(read_ownership_receipts), case._guarded(read_control_plane),
        case._guarded(read_owned_state), case._guarded(read_forwarding), witnesses, withdraw, restore,
        case._guarded(persist), transition)


def build_owned_state_adapter(case, *, persist, diagnostic_label=None):
    """Use the existing OVS/netlink/receipt reader on actual Kind worker mounts.

    No synthetic Standalone runtime.json. The worker's own exporter/importer
    configuration supplies identity; the independently collected deployment
    artifact binds it to the expected installation, Node and chassis.
    """
    from dataclasses import replace
    from core.suite_cases import InfrastructureObservationContext, build_owned_state_observation_adapter
    from infrastructure.standalone_runtime import (parse_ovs_interface_identity,
        parse_ovs_port_inventory, parse_tunnel_counters)
    names = {"speaker-"+suffix: w["name"] for suffix, w in zip("ab", case.expected["workers"])}
    by_name = {w["name"]: w for w in case.expected["workers"]}

    def resolve(key):
        case.guard(); case._check_expected()
        p.require(key in names, "unknown Kubernetes owned-state chassis")
        return names[key]

    query_sequence = 0
    if diagnostic_label is not None:
        p.require(diagnostic_label in ("withdrawn", "restored"), "unknown owned-state diagnostic phase")

    def command(key, *args):
        nonlocal query_sequence
        node = resolve(key)
        if args[0] in ("ovs-vsctl", "ovs-ofctl"):
            return case.runtime(node, "ovn", *args, timeout=30, check=True)
        if args[0] in ("ip", "bridge"):
            started = time.time_ns()
            result = case.worker(node, *args, timeout=30, check=diagnostic_label is None)
            if diagnostic_label is not None:
                query_sequence += 1
                persist(f"k8s-owned-query-{diagnostic_label}-{query_sequence:03d}.json", {
                    "runIdentity": case.run_identity, "phase": diagnostic_label, "speaker": key,
                    "node": node, "argv": list(args), "startUnixNS": started, "endUnixNS": time.time_ns(),
                    "returncode": result.returncode, "stdout": result.stdout, "stderr": result.stderr})
                p.require(result.returncode == 0, "owned-state kernel query failed: " + " ".join(args))
            return result
        raise ValueError("unsupported Kubernetes owned-state query")

    def sb(*args):
        return case.kubectl("-n", "cni-test", "exec", "deploy/secondary-ovn-central", "--", *args,
                            timeout=30, check=True)

    def read_json(node, relative):
        p.require(node in by_name, "unknown Kubernetes owned-state Node")
        paths = {"import.json": "/run/evpn-node-agent/import.json",
                 "export.json": "/run/evpn-node-agent/export.json",
                 "import-receipts/receipts-v1/journal.json": "/var/lib/evpn-worker/import/receipts-v1/journal.json"}
        p.require(relative in paths, "unexpected Kubernetes runtime artifact")
        value = json.loads(case.worker(node, "cat", paths[relative], timeout=30, check=True).stdout)
        p.require(isinstance(value, dict), "invalid Kubernetes runtime JSON")
        return value

    contexts = tuple(InfrastructureObservationContext(key,
        lambda *args, key=key: command(key, *args), node, sb) for key,node in names.items())
    common = build_owned_state_observation_adapter(contexts=contexts, runtime_json_reader=read_json,
        parse_ovs_interfaces=parse_ovs_interface_identity, parse_ovs_ports=parse_ovs_port_inventory,
        parse_tunnel_counters=parse_tunnel_counters, persist_observation=case._guarded(persist))

    def identity(key):
        node = resolve(key)
        expected = by_name[node]
        export = read_json(node, "export.json")
        imported = read_json(node, "import.json")
        domain = export["Recovery"]["Domain"]
        import_domain = imported["Netlink"]["Recovery"]["Domain"]
        p.require(export.get("Enabled") is True and imported.get("Enabled") is True and
            export.get("LocalChassis") == expected["chassis"] and
            domain["InstallationUID"] == import_domain["InstallationUID"] == case.expected["installationUID"] and
            domain["NodeUID"] == import_domain["NodeUID"] == expected["nodeUID"],
            "Kubernetes exporter/importer runtime identity mismatch")
        return {"localChassis": export["LocalChassis"], "installationUID": domain["InstallationUID"], "nodeUID": domain["NodeUID"]}

    def marker(key):
        node = resolve(key)
        config = read_json(node, "import.json")
        p.require(config["Netlink"]["StateDirectory"] == "/var/lib/evpn-node-agent/import",
                  "unexpected Kubernetes importer mount")
        lines = case.worker(node, "cat", "/var/lib/evpn-worker/import/remote-netlink-owner", timeout=30, check=True).stdout.splitlines()
        p.require(len(lines) >= 2 and lines[0].strip() and lines[1].strip(), "invalid Kubernetes ownership marker")
        return {"controller": lines[0].strip(), "target": lines[1].strip()}

    return replace(common, read_runtime_identity=identity, read_ownership_marker=marker)
