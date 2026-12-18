"""Guarded Kubernetes Multi-VTEP readiness primitives from the historical 014D engineering smoke, run 10.

These are preconditions, not V2 acceptance. The runtime supplies D40/ownership
checks, a setup-captured Service identity and a verified input transport. No
Pod-IP fallback, implicit trust generation or topology mutation occurs here.
"""
from dataclasses import dataclass
import hashlib
import ipaddress
import json
from pathlib import Path
import re
import stat
import time
import uuid


SERVICE_DNS = "secondary-ovn.cni-test.svc"
PROBE_SCHEMA = "engineering-sbdb-dns-probe-v1"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def _ipv4(value):
    ip = ipaddress.IPv4Address(value)
    require(str(ip) == value and not (ip.is_unspecified or ip.is_loopback or
            ip.is_multicast or ip.is_link_local), "invalid Service/Pod IPv4")
    return value


def _uuid(value):
    parsed = uuid.UUID(value)
    require(parsed.int != 0 and str(parsed) == value, "invalid Kubernetes/Chassis UUID")
    return value


def _sha(value):
    require(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value), "invalid SHA256 pin")
    return value


def bounded_timeout(deadline, ceiling=12):
    remaining = deadline - time.monotonic()
    if remaining <= 0.1:
        raise TimeoutError("Kubernetes readiness wall-clock deadline expired")
    return min(ceiling, remaining)


def observe_command(guard, invoke, args, deadline, ceiling=12):
    guard()  # A failed ownership/boundary check is never a retryable command error.
    start = time.monotonic()
    try:
        result = invoke(*args, timeout=bounded_timeout(deadline, ceiling), check=False)
        return {"returncode": result.returncode, "stdout": result.stdout, "stderr": result.stderr,
                "elapsedSeconds": time.monotonic() - start}
    except Exception as error:
        return {"errorType": type(error).__name__, "error": str(error)}


def _json(item, label):
    require(item.get("returncode") == 0, label + " failed: " + str(item.get("error", item.get("stderr", "")))[:400])
    return json.loads(item["stdout"])


def verify_go_probe_report(item, vip, identity):
    if item.get("returncode") != 0:
        return False
    try:
        return json.loads(item["stdout"]) == {
            "schema": PROBE_SCHEMA, "status": "PASS", "endpoint": f"tcp:{SERVICE_DNS}:6642",
            "expectedVIP": vip, "expectedName": identity["chassis"], "expectedUUID": identity["chassisUUID"],
            "dnsAddresses": [vip], "dnsStatus": "PASS", "sbdbStatus": "PASS",
            "rows": [{"name": identity["chassis"], "uuid": identity["chassisUUID"]}],
        }
    except (ValueError, TypeError, KeyError):
        return False


def _read_private(path, maximum):
    # The caller binds the enclosing input directory to authorized source and
    # artifact provenance. Never accept symlinks or group/world-writable files.
    import os
    path = Path(path)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        require(stat.S_ISREG(info.st_mode) and not info.st_mode & 0o022 and
                0 < info.st_size <= maximum, "unsafe probe input")
        result = stream.read(maximum + 1)
        require(len(result) == info.st_size, "probe input size changed")
        return result


@dataclass(frozen=True)
class PinnedSBDBProbe:
    payload: bytes
    digest: str

    @classmethod
    def load(cls, binary, receipt, *, receipt_sha256, project_archive_sha256):
        raw = _read_private(receipt, 65536)
        require(hashlib.sha256(raw).hexdigest() == _sha(receipt_sha256), "probe receipt digest mismatch")
        doc = json.loads(raw)
        require(doc.get("schema") == "engineering-sbdb-probe-build-v1" and doc.get("status") == "PREPARED" and
                doc.get("projectArchiveSHA256") == _sha(project_archive_sha256), "probe source provenance mismatch")
        payload = _read_private(binary, 64 * 1024**2)
        digest = hashlib.sha256(payload).hexdigest()
        require(digest == _sha(doc.get("binarySHA256")), "probe binary digest mismatch")
        return cls(payload, digest)

    def query(self, node, vip, identity, deadline, *, guard, exec_input):
        """exec_input must bind the exact owned worker runtime Pod/UID and ovn container.

        The receiver verifies the binary before execution in a private temporary
        directory. No persistent Pod file and no alternate database endpoint.
        """
        guard()
        _ipv4(vip)
        name, chassis = identity["chassis"], _uuid(identity["chassisUUID"])
        require(isinstance(name, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name), "invalid Chassis name")
        require(hashlib.sha256(self.payload).hexdigest() == _sha(self.digest), "probe payload integrity mismatch")
        script = '''umask 077
 d=$(mktemp -d /tmp/evpn-sbdb-probe.XXXXXXXX)
 trap 'rm -f -- "$d/probe"; rmdir -- "$d"' EXIT
 cat > "$d/probe"
 printf '%s  %s\\n' "$1" "$d/probe" | sha256sum -c - >&2
 chmod 0700 "$d/probe"
 timeout 12s "$d/probe" "$2" "$3" "$4"
'''
        started = time.monotonic()
        try:
            result = exec_input(node, "ovn", ("sh", "-ec", script, "probe", self.digest, vip, name, chassis),
                                self.payload, timeout=bounded_timeout(deadline, 22))
            def as_text(value):
                return value.decode(errors="replace") if isinstance(value, bytes) else value
            return {"returncode": result.returncode, "stdout": as_text(result.stdout),
                    "stderr": as_text(result.stderr), "elapsedSeconds": time.monotonic() - started}
        except Exception as error:
            return {"errorType": type(error).__name__, "error": str(error)}


def validate_service_identity(*, central, service, endpoints, slices, baseline, owner, control_plane):
    """Require exact setup-observed Pod/Service identity and both endpoint APIs."""
    pod_uid = _uuid(baseline["centralPodUID"])
    svc_uid = _uuid(baseline["service"]["metadata"]["uid"])
    pod_meta, pod_status = central["metadata"], central["status"]
    require(pod_meta.get("uid") == pod_uid and pod_meta.get("labels", {}).get("evpn.e2e/owner") == owner and
            not pod_meta.get("deletionTimestamp") and central["spec"].get("nodeName") == control_plane and
            any(c.get("type") == "Ready" and c.get("status") == "True" for c in pod_status.get("conditions", [])),
            "central Pod identity/placement/readiness differs")
    vip, pod_ip = _ipv4(service["spec"]["clusterIP"]), _ipv4(pod_status["podIP"])
    require(service["metadata"].get("uid") == svc_uid and
            service["metadata"].get("labels", {}).get("evpn.e2e/owner") == owner and
            vip == baseline["service"]["spec"]["clusterIP"] and baseline["ovnRemote"] == f"tcp:{vip}:6642",
            "central Service identity or VIP differs")
    ports = [p for p in service["spec"]["ports"] if p.get("name") == "southbound"]
    require(len(ports) == 1 and ports[0].get("port") == 6642 and ports[0].get("targetPort") == 6642 and
            ports[0].get("protocol", "TCP") == "TCP", "SBDB Service port differs")
    ready = [(a.get("ip"), a.get("targetRef", {}).get("uid"), a.get("targetRef", {}).get("kind"))
             for subset in endpoints.get("subsets", [])
             if any(p.get("name") == "southbound" and p.get("port") == 6642 and p.get("protocol", "TCP") == "TCP" for p in subset.get("ports", []))
             for a in subset.get("addresses", [])]
    require(ready == [(pod_ip, pod_uid, "Pod")], "SBDB Endpoints identity differs")
    ready_slices = [(tuple(e.get("addresses", [])), e.get("targetRef", {}).get("uid"))
                    for s in slices["items"] if s["metadata"].get("labels", {}).get("kubernetes.io/service-name") == "secondary-ovn"
                    and any(p.get("name") == "southbound" and p.get("port") == 6642 and p.get("protocol", "TCP") == "TCP" for p in s.get("ports", []))
                    for e in s.get("endpoints", []) if e.get("conditions", {}).get("ready") is True]
    require(ready_slices == [((pod_ip,), pod_uid)], "SBDB EndpointSlice identity differs")
    return vip, pod_ip


def health_gate(*, guard, kubectl, worker, runtime, probe, baseline, owner, control_plane,
                workers, identities, label, deadline, persist):
    """Kubernetes Multi-VTEP readiness checks; caller must use an independently guarded runtime.

    Persist raw observations even on failure. `identities=None` is permitted
    only before chassis discovery; subsequent phases must pass the setup map.
    """
    obs = {}
    error = None
    try:
        require(len(workers) == 2 and len(set(workers)) == 2, "expected two owned workers")
        if identities is not None:
            require(set(identities) == set(workers) and callable(probe), "missing Chassis/probe identity")
        def k(key, *args):
            obs[key] = observe_command(guard, kubectl, ("--request-timeout=8s", *args), deadline)
            return obs[key]
        ready = k("apiserver-readyz", "get", "--raw=/readyz")
        require(ready.get("returncode") == 0 and ready.get("stdout", "").strip() == "ok", "Kubernetes /readyz not OK")
        central = _json(k("central-pods", "-n", "cni-test", "get", "pods", "-l", "app=secondary-ovn-central", "-o", "json"), "central Pods")["items"]
        require(len(central) == 1, "central Pod count differs")
        svc = _json(k("service", "-n", "cni-test", "get", "service", "secondary-ovn", "-o", "json"), "Service")
        endpoints = _json(k("endpoints", "-n", "cni-test", "get", "endpoints", "secondary-ovn", "-o", "json"), "Endpoints")
        slices = _json(k("endpointslices", "-n", "cni-test", "get", "endpointslices", "-l", "kubernetes.io/service-name=secondary-ovn", "-o", "json"), "EndpointSlices")
        vip, pod_ip = validate_service_identity(central=central[0], service=svc, endpoints=endpoints,
            slices=slices, baseline=baseline, owner=owner, control_plane=control_plane)
        failures = []
        for node in workers:
            for path, host in (("pod", pod_ip), ("service", vip)):
                for port in (6641, 6642):
                    key = f"{node}-{path}-{port}"
                    obs[key] = observe_command(guard, worker, (node, "timeout", "4s", "bash", "-ec",
                        'exec 3<>/dev/tcp/"$1"/"$2"', "probe", host, str(port)), deadline, 6)
                    if obs[key].get("returncode") != 0:
                        failures.append(key)
            if identities is not None:
                identity = identities[node]
                key = node + "-sbdb-chassis-query-ipv4"
                obs[key] = observe_command(guard, runtime, (node, "ovn", "ovn-sbctl", "--timeout=5",
                    "--db=tcp:" + vip + ":6642", "--bare", "--columns=_uuid", "find", "Chassis",
                    "name=" + identity["chassis"]), deadline, 10)
                if obs[key].get("returncode") != 0 or obs[key].get("stdout", "").split() != [_uuid(identity["chassisUUID"])]:
                    failures.append(key)
                key = node + "-sbdb-go-dns-query"
                guard()
                obs[key] = probe(node, vip, identity, deadline)
                if not verify_go_probe_report(obs[key], vip, identity):
                    failures.append(key)
        require(not failures, "OVN path/Chassis check failed: " + ", ".join(failures))
    except Exception as failure:
        error = str(failure)
        raise
    finally:
        persist({"label": label, "observations": obs, "status": "PASS" if error is None else "FAILED", "error": error})
