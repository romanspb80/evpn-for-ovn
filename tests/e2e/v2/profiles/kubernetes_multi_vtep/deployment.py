"""Collect setup identity independently of case journals, without deployment.

Call only through an already authorized, owned Kubernetes runtime. The rendered
configuration and discovered installation/Node/chassis identities must originate
from setup, not from a case observation or the journal being tested.
"""
from copy import deepcopy
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import stat

from evidence.kubernetes_ovsdb import _rows, _uuidset
from evidence.kubernetes_forwarding import CHASSIS_COLUMNS, ENCAP_COLUMNS
from profiles.kubernetes_multi_vtep import profile as p

NB_ENDPOINT = "tcp:secondary-ovn.cni-test.svc:6641"
OVS_ENDPOINT = "unix:/var/run/openvswitch/db.sock"
CONFIG_PATH = "/run/evpn-node-agent/cni.json"


def _one(rows, predicate, label):
    found = [row for row in rows if predicate(row)]
    p.require(len(found) == 1, "missing or ambiguous " + label)
    return found[0]


def _ipv4(value):
    ip = ipaddress.IPv4Address(value)
    p.require(str(ip) == value and not (ip.is_loopback or ip.is_unspecified or
              ip.is_multicast or ip.is_link_local), "invalid worker IPv4 address")
    return value


def _output(guard, call, *args):
    guard()
    result = call(*args, timeout=30, check=False)
    p.require(result.returncode == 0 and isinstance(result.stdout, str),
              "deployment identity query failed: " + " ".join(map(str, args)))
    return result.stdout


def cni_domain(config, *, node, node_uid, installation, boot, netns):
    """Reproduce the exact Go JSON digest for this fixed inventory fixture.

    See pkg/nodeagent/cni_continuity_runtime.go EnableCNIContinuity and
    CNIAdmissionConfig in cni_caller_linux.go. Reject unfamiliar config fields
    instead of trying to emulate arbitrary Go JSON configuration.
    """
    keys = {"JournalDirectory", "Create", "Domain", "NodeName", "Kubeconfig",
            "CRIEndpoint", "CTRPath", "CTRSHA256", "Networks", "Admission"}
    p.require(set(config) == keys and config["JournalDirectory"] == "/var/lib/evpn-node-agent/cni"
              and config["Create"] is True and config["NodeName"] == node
              and config["Kubeconfig"] == "" and config["CRIEndpoint"] == "unix:///run/containerd/containerd.sock"
              and config["CTRPath"] == "/usr/local/libexec/evpn-ctr" and config["Networks"] == {p.NETWORK:p.NETWORK},
              "unexpected setup CNI configuration")
    p.token(node, r"[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?", "Node name")
    for value, label in ((node_uid, "Node"), (installation, "installation"), (boot, "boot")):
        p.canonical_uuid(value, label)
    p.token(netns, r"net:\[[1-9][0-9]*\]", "host netns")
    domain = {"InstallationUID": installation, "NodeUID": node_uid,
              "BootID": boot, "NetworkNamespace": netns}
    p.require(set(config["Domain"]) in (set(domain), set(domain) | {"ConfigDigest"}) and
              all(config["Domain"].get(k) == v for k,v in domain.items()), "CNI configuration domain mismatch")
    digest_fields = ("CNIExecutableSHA256", "MultusExecutableSHA256", "RuntimeExecutableSHA256",
                     "WrapperExecutableSHA256", "WrapperScriptSHA256")
    admission = config["Admission"]
    p.require(set(admission) == set(digest_fields) | {"WrapperScriptPath"} and
              admission["WrapperScriptPath"] == "/opt/cni/bin/evpn-cni", "unexpected CNI admission configuration")
    for key in digest_fields:
        p.token(admission[key], r"[0-9a-f]{64}", key)
    p.token(config["CTRSHA256"], r"[0-9a-f]{64}", "ctr SHA256")
    # Field order and explicit Go struct tags matter. All accepted string
    # values are ASCII and contain no Go HTML-escaping characters.
    mapping = {"Node": node, "Kubeconfig": "", "NB": NB_ENDPOINT, "OVS": OVS_ENDPOINT,
               "CRI": config["CRIEndpoint"], "CTR": config["CTRPath"], "CTRHash": config["CTRSHA256"],
               "Networks": config["Networks"], "Admission": {
                   **dict(zip(("cniExecutableSHA256", "multusExecutableSHA256", "runtimeExecutableSHA256",
                                "wrapperExecutableSHA256", "wrapperScriptSHA256"),
                               (admission[key] for key in digest_fields))),
                   "wrapperScriptPath": admission["WrapperScriptPath"]}}
    digest = hashlib.sha256(json.dumps(mapping, separators=(",", ":"), ensure_ascii=True).encode("ascii")).hexdigest()
    p.require(config["Domain"].get("ConfigDigest", "") in ("", digest), "CNI config digest pin mismatch")
    return {**domain, "ConfigDigest": digest}


def collect_deployment_identity(*, run_identity, owner, installation, cluster_uid, agent_image,
                                worker_names, discovered, rendered, guard, kubectl, worker, runtime):
    """Recheck live Node, Chassis, Encap, installed config and namespace identity."""
    names = tuple(worker_names)
    p.require(len(names) == len(set(names)) == 2 and set(names) == set(discovered) == set(rendered["workers"]),
              "unexpected setup worker membership")
    def k(*args):
        return _output(guard, kubectl, *args)
    core = json.loads(k("-n", p.NAMESPACE, "get", "evpncore", "evpn-core", "-o", "json"))
    meta, spec = core["metadata"], core["spec"]
    p.require(core.get("kind") == "EvpnCore" and meta.get("name") == "evpn-core" and
              meta.get("namespace") == p.NAMESPACE and meta.get("uid") == installation and
              not meta.get("deletionTimestamp") and spec.get("enabled") is True and
              spec.get("dataplaneMode") == "external-ovn", "setup installation identity differs")
    agent = spec["nodeAgent"]
    p.require(agent.get("image") == agent_image and agent.get("ovnNBEndpoint") == NB_ENDPOINT and
              agent.get("ovsdbEndpoint", OVS_ENDPOINT) == OVS_ENDPOINT and
              agent.get("cniContinuityConfigPath") == CONFIG_PATH and
              agent.get("nodeSelector") == {"evpn.e2e/owner": owner}, "setup agent configuration differs")
    inventory = spec["workerInventory"]
    p.require(inventory.get("clusterUID") == cluster_uid and len(inventory["workers"]) == 2,
              "setup inventory scope differs")
    def table(name, cols):
        return _rows(k("-n", "cni-test", "exec", "deploy/secondary-ovn-central", "--", "ovn-sbctl",
                       "--timeout=5", "--format=json", "--columns="+",".join(cols), "list", name), cols)
    chassis_rows, encap_rows = table("Chassis", CHASSIS_COLUMNS), table("Encap", ENCAP_COLUMNS)
    p.require(len(chassis_rows) == 2, "unexpected secondary SB Chassis membership")
    identities = []
    for index,name in enumerate(names):
        ident, cfg = discovered[name], rendered["workers"][name]
        vtep = p.WORKER_VTEPS[index]
        node = json.loads(k("get", "node", name, "-o", "json"))
        nm = node["metadata"]
        p.require(node.get("kind") == "Node" and nm.get("name") == name and nm.get("uid") == ident["nodeUID"]
                  and not nm.get("deletionTimestamp") and nm.get("labels", {}).get("evpn.e2e/owner") == owner
                  and "node-role.kubernetes.io/control-plane" not in nm.get("labels", {})
                  and any(c.get("type") == "Ready" and c.get("status") == "True" for c in node["status"]["conditions"]),
                  "setup Node identity/readiness differs")
        assignment = _one(inventory["workers"], lambda w: w.get("nodeName") == name, "inventory worker")
        p.require(assignment.get("nodeUID") == cfg.get("nodeUID") == ident["nodeUID"] and
                  assignment.get("chassis") == cfg.get("chassis") == ident["chassis"] and
                  assignment.get("localVTEP") == assignment.get("speakerRouterID") == cfg.get("vtep") == vtep and
                  assignment.get("speakerASN") == p.ASN and assignment.get("networks") == [
                    {"id":p.NETWORK, "logicalSwitch":p.NETWORK, "vni":p.VNI}], "setup worker assignment differs")
        ip = _ipv4(_one(node["status"]["addresses"], lambda a: a.get("type") == "InternalIP"
                        and ":" not in a.get("address", ""), "worker InternalIPv4")["address"])
        ch = _one(chassis_rows, lambda c: c["name"] == ident["chassis"], "SB Chassis")
        p.require(ch["_uuid"] == ident["chassisUUID"] and ch["hostname"] == name, "setup SB Chassis differs")
        encap = _one(encap_rows, lambda e: e["_uuid"] in _uuidset(ch["encaps"]) and e["type"] == "geneve", "Geneve Encap")
        p.require(encap["chassis_name"] == ident["chassis"] and encap["ip"] == ip, "setup Geneve Encap differs")
        def w(*args):
            return _output(guard, worker, name, *args)
        def ovs(key):
            return _output(guard, runtime, name, "ovn", "ovs-vsctl", "get", "Open_vSwitch", ".",
                           "external_ids:"+key).strip().strip('"')
        p.require(ovs("system-id") == ident["chassis"] and ovs("ovn-encap-ip") == ip and
                  ovs("ovn-evpn-local-ip") == vtep, "setup local OVS identity differs")
        addresses = json.loads(w("ip", "-j", "-4", "addr", "show"))
        for address in (ip,vtep):
            _one(addresses, lambda row: any(a.get("family") == "inet" and a.get("local") == address
                 for a in row.get("addr_info", [])), "local address " + address)
        actual = json.loads(w("cat", CONFIG_PATH))
        p.require(actual == cfg["cni.json"], "installed CNI configuration differs from setup")
        domain = cni_domain(actual, node=name, node_uid=ident["nodeUID"], installation=installation,
                            boot=w("cat", "/proc/sys/kernel/random/boot_id").strip(),
                            netns=w("readlink", "/proc/self/ns/net").strip())
        identities.append({"name":name, **{key:ident[key] for key in ("nodeUID","chassis","chassisUUID")},
                           "vtep":vtep, "geneveIP":ip, "cniDomain":domain})
    ips = {w["geneveIP"] for w in identities}
    p.require(len(ips) == 2 and not ips & (set(p.WORKER_VTEPS)|{p.REMOTE_VTEP}), "Geneve/EVPN address overlap")
    return p.validate_deployment_identity({"schema":p.DEPLOYMENT_SCHEMA, "profileID":p.PROFILE_ID,
        "runIdentity":run_identity, "owner":owner, "installationUID":installation, "clusterUID":cluster_uid,
        "agentImage":agent_image, "workers":identities}, run_identity=run_identity)


def persist_deployment_identity(directory, expected, *, run_identity, guard):
    guard()
    directory = Path(directory)
    info = directory.lstat()
    p.require(directory.is_absolute() and directory.resolve() == directory and stat.S_ISDIR(info.st_mode) and
              info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o700, "unsafe deployment evidence directory")
    payload = deepcopy(p.validate_deployment_identity(expected, run_identity=run_identity))
    p.require(all(w.get("geneveIP") for w in payload["workers"]), "missing setup Geneve IP")
    path = directory / p.DEPLOYMENT_ARTIFACT
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd,"w",encoding="utf-8") as handle:
        json.dump(payload,handle,sort_keys=True,indent=2)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    return payload
