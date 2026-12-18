"""Kubernetes implementation of the common forwarding transport contract.

No CLI, provisioning, or authorization. The owner-guarded runtime supplies
fresh exact container ownership and FRR command transport. Never seed FDB,
neighbor state or flood entries. Use common capture and replay infrastructure.
"""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re
import time

from core.suite_cases import ForwardingPrimitiveAdapter
from evidence import kubernetes_forwarding as ev
from infrastructure.standalone_runtime import (CaptureRuntime, parse_ovs_interface_identity,
    parse_ovs_port_inventory, parse_tunnel_counters)
from profiles.kubernetes_multi_vtep import profile as p

# All five vantage processes overlap six serial, identity-guarded traffic
# paths. The 45s standalone ceiling expired in the first Kubernetes Multi-VTEP
# V2 engineering run before the second Geneve path completed. Keep a bounded,
# profile-local ceiling.
KUBERNETES_CAPTURE_TIMEOUT_SECONDS = 600


def interface_for_address(rows, address):
    p.require(isinstance(rows, list), "invalid interface inventory")
    matches = [row for row in rows if any(a.get("family") == "inet" and a.get("local") == address
               for a in row.get("addr_info", []))]
    p.require(len(matches) == 1, "missing or ambiguous underlay interface for " + address)
    row = matches[0]
    p.require(row.get("ifname") in {"eth0", "eth1", "eth2"} and type(row.get("ifindex")) is int
              and row["ifindex"] > 0 and "UP" in row.get("flags", []), "invalid owned underlay interface")
    return row["ifname"], row["ifindex"]


def ping_observation(result, *, path, interface):
    matches = re.findall(r"(?m)^\s*(\d+) packets transmitted,\s*(\d+)(?: packets)? received,\s*([0-9.]+)% packet loss", result.stdout)
    p.require(result.returncode == 0 and len(matches) == 1, "workload ping failed for " + path.path_id)
    tx, rx, loss = matches[0]
    p.require(int(tx) == int(rx) == 3 and float(loss) == 0, "workload ping loss for " + path.path_id)
    return {"pathID": path.path_id, "sourceInterface": interface, "destination": path.destination_workload_ip,
            "returncode": result.returncode, "transmitted": int(tx), "received": int(rx),
            "lossPercent": float(loss), "stdout": result.stdout, "stderr": result.stderr}


def build_forwarding_adapter(case, *, label, raw, context, ownership, external_container, external,
                             capture_runtime=None):
    """Return the existing common ForwardingPrimitiveAdapter, not new assertions.

    `ownership()` revalidates the live lab and returns its container-ID map
    inside a receipt; `external(id, ...)` executes only in that immutable FRR
    container. Both must come from the D40-bound runtime. `case` carries the
    independently collected CNI identities. No default live executor exists.
    """
    case.guard(); case._check_expected()
    p.require(label in ev.PHASES and ev.PHASES[label] in case.phases, "missing forwarding phase")
    phase = ev.PHASES[label]
    expected = deepcopy(case.expected)
    independent = ev.reconstruct_context(raw, expected=expected, cni_phase=case.phases[phase],
                                         run_identity=case.run_identity, label=label)
    p.require(independent == context, "forwarding context differs from independent observations")
    p.require(json.loads((case.directory / f"k8s-forwarding-context-{label}.json").read_text()) == raw,
              "persisted forwarding context mismatch")
    profile = ev.build_profile(context, label=label)
    vantages = {v.vantage_id: v.capture_filter for v in profile.captures}
    paths = {path.path_id: path for path in profile.paths}
    nodes = expected["workers"]
    p.require(external_container not in {node["name"] for node in nodes}, "external container overlaps workers")
    cap = capture_runtime or CaptureRuntime(case.directory, execute=True, run_identity=case.run_identity)
    observed = {}
    handles = {}
    traffic_sequence = 0

    def guard():
        case.guard(); case._check_expected()

    def owned(name):
        guard()
        receipt = ownership()
        cid = receipt.get("containers", {}).get(name)
        p.require(isinstance(cid, str) and re.fullmatch(r"[0-9a-f]{64}", cid), "missing owned container ID")
        return receipt, cid

    def external_call(*args, **kwargs):
        _, cid = owned(external_container)
        return external(cid, *args, **kwargs)

    def vantage_identity(vantage):
        p.require(vantage in vantages, "unexpected capture vantage")
        if vantage == "external-vxlan":
            return external_container, p.REMOTE_VTEP
        idx = 0 if vantage.startswith("worker-a-") else 1
        node = nodes[idx]
        return node["name"], node["vtep"] if vantage.endswith("vxlan") else node["geneveIP"]

    def underlay(name, address):
        if name == external_container:
            reply = external_call("ip", "-j", "-4", "addr", "show", timeout=15, check=True)
        else:
            reply = case.worker(name, "ip", "-j", "-4", "addr", "show", timeout=15, check=True)
        p.require(reply.returncode == 0, "underlay address query failed")
        return interface_for_address(json.loads(reply.stdout), address)

    def resolve(vantage):
        name, address = vantage_identity(vantage)
        receipt, cid = owned(name)
        cap.verify_capture_prereqs()
        target = cap.resolve_capture_target(receipt, name)
        p.require(target["containerID"] == cid and target["container"] == name,
                  "capture target identity differs from owned container")
        guest_ns = cap.privileged_host("stat", "-Lc", "%i", "/proc/self/ns/net").stdout.strip()
        p.require(guest_ns.isdigit() and guest_ns != target["netns"]["inode"], "capture target is guest root namespace")
        iface, index = underlay(name, address)
        target = {**target, "interface": iface, "interfaceIndex": index, "address": address}
        p.require(vantage not in observed, "duplicate capture vantage")
        observed[vantage] = deepcopy(target)
        return target

    def verify(vantage, target):
        name, address = vantage_identity(vantage)
        _, cid = owned(name)
        p.require(observed.get(vantage) == target and target["containerID"] == cid and target["container"] == name,
                  "capture ownership changed")
        cap.verify_capture_target_identity(target)
        p.require(underlay(name, address) == (target["interface"], target["interfaceIndex"]),
                  "capture interface identity changed")

    def start(actual_label, vantage, target, filter_):
        p.require(actual_label == label and vantages.get(vantage) == filter_ and vantage not in handles,
                  "capture label/filter differs from profile")
        verify(vantage, target)
        path = case.directory / f"{label}-{vantage}.pcap"
        capture = cap.start_vm_capture(target, vantage, label, path, filter_,
                                      capture_interface=target["interface"], exclusive=True, stream_output=True,
                                      timeout_seconds=KUBERNETES_CAPTURE_TIMEOUT_SECONDS)
        handle = {"vantageID": vantage, "capture": capture, "pcapPath": str(path)}
        handles[vantage] = handle
        return handle

    def ready(handle):
        guard()
        cap.wait_capture_ready(handle["capture"], timeout=15)

    def running(handle, reason):
        guard()
        cap.assert_capture_active(handle["capture"], reason)

    def query(chassis, *args):
        p.require(chassis in ("speaker-a", "speaker-b"), "unknown tunnel chassis")
        return case.runtime(nodes[0 if chassis == "speaker-a" else 1]["name"], "ovn", *args, timeout=15, check=True).stdout

    def tunnel(chassis, encapsulation):
        interfaces = parse_ovs_interface_identity(query(chassis, "ovs-vsctl", "--format=json",
            "--columns=_uuid,name,type,ofport,options,error", "list", "Interface"))
        ports = parse_ovs_port_inventory(query(chassis, "ovs-vsctl", "--format=json",
            "--columns=name,interfaces,external_ids", "list", "Port"))
        candidates = [i for i in interfaces.values() if i.get("type") == encapsulation]
        if encapsulation == "geneve":
            idx = 0 if chassis == "speaker-a" else 1
            candidates = [i for i in candidates if i.get("options", {}).get("local_ip") == nodes[idx]["geneveIP"]
                          and i.get("options", {}).get("remote_ip") == nodes[1-idx]["geneveIP"]]
        else:
            p.require(encapsulation == "vxlan", "unknown encapsulation")
            candidates = [i for i in candidates if i.get("options", {}).get("dst_port") == "4789"]
        p.require(len(candidates) == 1, "missing or ambiguous native tunnel")
        item = candidates[0]
        p.canonical_uuid(item.get("uuid"), "native tunnel")
        p.require(type(item.get("ofport")) is int and item["ofport"] > 0 and item.get("error") == "",
                  "native tunnel is not ready")
        membership = [port for port in ports if item["uuid"] in port.get("interfaces", [])]
        p.require(len(membership) == 1, "missing or ambiguous native tunnel port")
        port = membership[0]["name"]
        bridge = query(chassis, "ovs-vsctl", "port-to-br", port).strip()
        p.require(bridge == "br-int", "native tunnel bridge mismatch")
        return {**item, "portName": port, "bridge": bridge, "sourceChassis": chassis}

    def counters(chassis):
        return parse_tunnel_counters(query(chassis, "ovs-ofctl", "dump-ports", "br-int"))

    def verify_pod(role):
        endpoint = p.endpoint_for_role(role)
        identity = case.identities[phase][role]
        result = case.kubectl("-n", p.NAMESPACE, "get", "pod", endpoint.name, "-o", "json", timeout=15, check=True)
        pod = json.loads(result.stdout)
        meta = pod["metadata"]
        p.require(meta.get("uid") == identity["uid"] and not meta.get("deletionTimestamp") and
                  meta.get("labels", {}).get("evpn.e2e/owner") == expected["owner"] and
                  pod["spec"].get("nodeName") == nodes[endpoint.worker_index]["name"], "workload Pod identity drift")
        return endpoint

    def diagnostic_snapshot(path, sequence, moment):
        # Read-only observations. Never repair neighbor state, force learning,
        # or replace the original failing traffic assertion with diagnostics.
        prefix = f"k8s-ping-{label}-{sequence:03d}-{path.path_id}-{moment}"
        def record(name, invoke, args):
            guard()
            started = time.time_ns()
            try:
                value = invoke(*args, timeout=15, check=False)
                data = {"returncode": value.returncode, "stdout": value.stdout[:512*1024],
                        "stderr": value.stderr[:64*1024],
                        "truncated": len(value.stdout)>512*1024 or len(value.stderr)>64*1024}
            except Exception as error:
                data = {"error": str(error)[:4096]}
            case._persist(prefix+"-"+name+".json", {"runIdentity": case.run_identity,
                "label": label, "pathID": path.path_id, "moment": moment,
                "argv": list(args), "startTimeNs": started, "endTimeNs": time.time_ns(), **data})
        survivor = verify_pod("survivor-a")
        def pod(*args, **kwargs):
            verify_pod("survivor-a")
            value = case.kubectl("-n", p.NAMESPACE, "exec", survivor.name, "-c", "client", "--", *args, **kwargs)
            verify_pod("survivor-a")
            return value
        record("survivor-neigh", pod, ("ip", "-j", "neigh", "show", "dev", "net1"))
        record("survivor-route", pod, ("ip", "-j", "route", "get", p.REMOTE_IP))
        for idx, node in enumerate(nodes):
            def controller(*args, **kwargs):
                return case.runtime(node["name"], "ovn", *args, **kwargs)
            for kind in ("remote-vtep", "vtep-binding", "vtep-fdb", "vtep-arp"):
                record(f"worker-{idx}-{kind}", controller,
                       ("ovn-appctl", "-t", "ovn-controller", "evpn/"+kind+"-list"))
            record(f"worker-{idx}-arp-flows", controller, ("ovs-ofctl", "dump-flows", "br-int", "arp"))
            if idx == 0:
                iface = case.identities[phase]["survivor-a"]["interface"]
                port = iface["ofport"]
                p.require(type(port) is int and port > 0, "invalid survivor ofport")
                def trace(*args, **kwargs):
                    identity = controller("ovs-vsctl", "get", "Interface", iface["uuid"], "ofport", **kwargs)
                    p.require(identity.returncode == 0 and identity.stdout.strip() == str(port),
                              "survivor ofport changed before diagnostic trace")
                    return controller(*args, **kwargs)
                flow = (f"in_port={port},arp,dl_src={survivor.mac},dl_dst=ff:ff:ff:ff:ff:ff,"
                        f"arp_op=1,arp_spa={survivor.ip},arp_tpa={p.REMOTE_IP},"
                        f"arp_sha={survivor.mac},arp_tha=00:00:00:00:00:00")
                record("worker-a-arp-trace", trace, ("ovs-appctl", "ofproto/trace", "br-int", flow))

    def traffic(path):
        nonlocal traffic_sequence
        p.require(paths.get(path.path_id) == path, "traffic path outside phase contract")
        traffic_sequence += 1
        sequence = traffic_sequence
        survivor_probe = label in ("lifecycle-before", "lifecycle-withdrawn") and path.path_id in ("survivor-a-to-external-vxlan", "external-to-survivor-a-vxlan")
        if survivor_probe and path.source_endpoint == "survivor-a":
            diagnostic_snapshot(path, sequence, "before")
        started = time.time_ns()
        args = ("ping", "-n", "-I", "frr-work0" if path.source_endpoint == "external" else "net1",
                "-c", "3", "-W", "3", path.destination_workload_ip)
        if path.destination_endpoint != "external":
            verify_pod(path.destination_endpoint)
        if path.source_endpoint == "external":
            result = external_call("ip", "netns", "exec", "remote-workload", *args, timeout=18, check=False)
        else:
            ep = verify_pod(path.source_endpoint)
            result = case.kubectl("-n", p.NAMESPACE, "exec", ep.name, "-c", "client", "--", *args, timeout=18, check=False)
            verify_pod(path.source_endpoint)
        # Save the raw command result even when the subsequent assertion fails.
        case._persist(f"k8s-ping-{label}-{sequence:03d}-{path.path_id}.json", {
            "runIdentity": case.run_identity, "label": label, "pathID": path.path_id,
            "sourceEndpoint": path.source_endpoint, "destinationEndpoint": path.destination_endpoint,
            "argv": list(args), "returncode": result.returncode, "stdout": result.stdout, "stderr": result.stderr,
            "startTimeNs": started, "endTimeNs": time.time_ns()})
        if path.destination_endpoint != "external":
            verify_pod(path.destination_endpoint)
        try:
            return ping_observation(result, path=path, interface=args[3])
        except Exception:
            if survivor_probe:
                try:
                    diagnostic_snapshot(path, sequence, "failure")
                except Exception as error:
                    print("Survivor forwarding diagnostics incomplete: "+str(error), flush=True)
            raise

    def verify_traffic(path, result):
        p.require(result.get("pathID") == path.path_id and result.get("destination") == path.destination_workload_ip and
                  result.get("returncode") == 0 and result.get("transmitted") == result.get("received") == 3 and
                  result.get("lossPercent") == 0, "invalid functional traffic observation")

    def stop(items):
        # Never gate termination of our existing process handles on a fresh
        # runtime guard: the common engine also calls stop on failure. Only
        # our exact recorded handles are eligible. No broad process killing.
        for handle in items:
            p.require(handles.get(handle["vantageID"]) is handle, "unknown capture handle")
        pending = [h for h in items if not h.get("stopped")]
        if pending:
            try:
                # Let the final delivered reply reach libpcap before SIGINT.
                if all(h["capture"]["process"].poll() is None for h in pending):
                    time.sleep(1)
            finally:
                cap.stop_capture_processes([h["capture"] for h in pending])
            for handle in pending:
                handle["stopped"] = True
        return {"complete": True, "captures": [{"vantageID": h["vantageID"], "pcapPath": h["pcapPath"],
                "returncode": h["capture"]["process"].returncode} for h in items]}

    def read(handle):
        guard()
        vantage = handle["vantageID"]
        p.require(handles.get(vantage) is handle and handle.get("stopped"), "capture has not stopped")
        p.require(handle["capture"]["process"].returncode == 0, "capture did not terminate cleanly")
        verify(vantage, observed[vantage])
        path = Path(handle["pcapPath"])
        p.require(path.is_file() and not path.is_symlink() and 24 < path.stat().st_size <= 8 * 1024**2,
                  "invalid bounded capture file")
        decoded = ev.replay_capture(path, context=context)
        log_path = handle["capture"]["logPath"]
        p.require(log_path.name == f"{label}-{vantage}-capture.log" and log_path.is_file() and
                  not log_path.is_symlink() and log_path.stat().st_size <= 1024**2, "invalid capture log")
        log = log_path.read_bytes()
        decoded["captureStatistics"] = ev.capture_statistics(log.decode(errors="replace"), decoded["pcapIntegrity"]["recordCount"])
        decoded["captureLogSHA256"] = hashlib.sha256(log).hexdigest()
        return ev.capture_receipt(decoded, raw=raw, run_identity=case.run_identity, label=label,
                                  vantage=vantage, pcap_path=str(path))

    return ForwardingPrimitiveAdapter(tunnel, counters, resolve, start, ready, running, verify,
        traffic, verify_traffic, stop, read, case._persist)
