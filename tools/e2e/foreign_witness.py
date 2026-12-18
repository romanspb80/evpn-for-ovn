"""Receipt-owned empty-switch witness, independent of endpoint ownership."""

import json
import secrets
import uuid


def require_uuid_absent(raw, identity):
    document = json.loads(raw)
    if document.get("headings") != ["_uuid"] or not isinstance(document.get("data"), list):
        raise ValueError("incomplete UUID absence inventory")
    seen = set()
    for row in document["data"]:
        if (not isinstance(row, list) or len(row) != 1 or not isinstance(row[0], list) or
                len(row[0]) != 2 or row[0][0] != "uuid" or not isinstance(row[0][1], str)):
            raise ValueError("malformed UUID absence inventory")
        observed = str(uuid.UUID(row[0][1]))
        if observed in seen:
            raise ValueError("duplicate UUID in absence inventory")
        seen.add(observed)
    if identity in seen:
        raise ValueError("exact receipt UUID remains after owner cleanup")


class ForeignSwitch:
    def __init__(self, nb, record):
        self.nb = nb
        self.record = record
        self.owner = "witness-" + secrets.token_hex(12)
        self.name = self.owner
        self.receipt = None

    def snapshot(self, identity):
        raw = json.loads(self.nb("--format=json", "--columns=_uuid,name,external_ids,ports",
                                 "list", "Logical_Switch", identity))
        if (set(raw.get("headings", [])) != {"_uuid", "name", "external_ids", "ports"} or
                len(raw.get("data", [])) != 1):
            raise ValueError("foreign switch snapshot is incomplete or ambiguous")
        row = dict(zip(raw["headings"], raw["data"][0]))
        if (row["_uuid"] != ["uuid", identity] or row["name"] != self.name or
                row["external_ids"] != ["map", [["evpn.e2e.owner", self.owner]]] or
                row["ports"] != ["set", []]):
            raise ValueError("foreign switch identity, owner or empty state changed")
        return row

    def create(self):
        if self.receipt is not None:
            raise ValueError("foreign witness already has a receipt")
        existing = self.nb("--bare", "--columns=_uuid", "find", "Logical_Switch",
                           f"name={self.name}").strip()
        if existing:
            raise ValueError("refusing a pre-existing witness name")
        identity = self.nb("create", "Logical_Switch", f"name={self.name}",
                           f"external_ids:evpn.e2e.owner={self.owner}").strip().strip('"')
        identity = str(uuid.UUID(identity))
        self.receipt = {"uuid": identity, "name": self.name, "owner": self.owner,
                        "snapshot": self.snapshot(identity)}
        self.record("foreign-switch-receipt.json", self.receipt)

    def verify(self, stage):
        if self.receipt is None:
            raise ValueError("missing foreign witness receipt")
        if self.snapshot(self.receipt["uuid"]) != self.receipt["snapshot"]:
            raise ValueError("foreign switch snapshot differs from its receipt")
        self.record(f"foreign-switch-{stage}.json",
                    {"status": "PASS", "receipt": self.receipt})

    def cleanup(self):
        self.verify("before-owner-cleanup")
        identity = self.receipt["uuid"]
        self.nb("--timeout=5", "--", "wait-until", "Logical_Switch", identity,
                f"name={self.name}",
                'external_ids={"evpn.e2e.owner"="' + self.owner + '"}', "ports=[]",
                "--", "destroy", "Logical_Switch", identity)
        require_uuid_absent(self.nb("--format=json", "--columns=_uuid",
                                    "list", "Logical_Switch"), identity)
        self.record("foreign-switch-owner-cleanup.json",
                    {"status": "PASS", "receipt": self.receipt})
