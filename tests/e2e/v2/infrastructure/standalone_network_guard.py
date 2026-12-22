#!/usr/bin/env python3
"""Read-only pre-reservation management subnet conflict check.

A renamed topology must not overlap a network left by a previous run,
regardless of that network's name. Never remove an observed resource.
"""
from __future__ import annotations

import argparse
import ipaddress
import json
import re
import subprocess


def require_free_subnet(subnet: str, *, run=subprocess.check_output) -> None:
    target = ipaddress.IPv4Network(subnet)
    ids = run(["docker", "network", "ls", "--quiet", "--no-trunc"],
              text=True, timeout=15).splitlines()
    if (not ids or len(ids) != len(set(ids)) or
            any(not re.fullmatch(r"[0-9a-f]{64}", identity) for identity in ids)):
        raise RuntimeError("invalid or missing Docker network inventory")
    # Inspect one network at a time: bound argv size and bind each exact ID.
    for identity in ids:
        rows = json.loads(run(["docker", "network", "inspect", identity],
                              text=True, timeout=15))
        if (not isinstance(rows, list) or len(rows) != 1 or
                not isinstance(rows[0], dict) or rows[0].get("Id") != identity):
            raise RuntimeError("Docker network identity changed during inspection")
        ipam = rows[0].get("IPAM")
        if not isinstance(ipam, dict) or "Config" not in ipam:
            raise RuntimeError("Docker network IPAM inventory missing")
        configs = ipam["Config"]
        # Host/none networks may have null or empty IPAM configuration.
        if configs is None:
            continue
        if not isinstance(configs, list):
            raise RuntimeError("invalid Docker network IPAM configuration")
        for config in configs:
            if not isinstance(config, dict) or not isinstance(config.get("Subnet"), str):
                raise RuntimeError("invalid Docker network subnet")
            existing = ipaddress.ip_network(config["Subnet"], strict=False)
            if existing.version == 4 and target.overlaps(existing):
                raise RuntimeError(f"management subnet {target} overlaps existing Docker network {identity}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--subnet", required=True)
    args = parser.parse_args(argv)
    require_free_subnet(args.subnet)
    print("Standalone management subnet available")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
