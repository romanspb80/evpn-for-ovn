"""Decode the authenticated type2rib helper's native Type2RIBPath output.

This is not a speaker-session witness. The caller must pin the actual helper,
verify speaker identity and check its exit status before using this decoder.
"""
import ipaddress
import json
from profiles.kubernetes_multi_vtep import profile as p


def _ipv4(value):
    p.require(isinstance(value,str) and str(ipaddress.IPv4Address(value)) == value,
              'noncanonical IPv4 address in native RIB')
    return value


def parse_native_type2_rib(raw):
    # Go Snapshot initializes a nil slice; a successful empty snapshot is null.
    paths=json.loads(raw)
    if paths is None:
        return []
    p.require(isinstance(paths,list),'native Type-2 RIB must be a list')
    routes=[]
    for path in paths:
        p.require(isinstance(path,dict) and type(path.get('Local')) is bool and
                  isinstance(path.get('PathUUID'),str),'invalid native Type-2 path')
        if path['PathUUID']:
            p.canonical_uuid(path['PathUUID'],'path')
        nlri=path['NLRI']; attrs=path['PathAttributes']
        p.require(isinstance(nlri,dict) and isinstance(attrs,dict),'malformed native Type-2 attributes')
        # Kubernetes Multi-VTEP declares IPv4-address RDs. Do not reinterpret ASN RDs.
        admin,separator,assigned=nlri['RD'].partition(':')
        p.require(separator and assigned.isascii() and assigned.isdecimal() and
                  str(int(assigned))==assigned and int(assigned)<=65535,'invalid native IPv4 RD')
        rd={'type':1,'admin':_ipv4(admin),'assigned':int(assigned)}
        mac=p.token(nlri['MAC'],r'(?:[0-9a-f]{2}:){5}[0-9a-f]{2}','native RIB MAC')
        p.token(nlri['ESI'],r'[0-9a-f]{20}','native RIB ESI')
        p.require(type(nlri['EthernetTag']) is int and 0<=nlri['EthernetTag']<2**32,'invalid Ethernet tag')
        ip=nlri['IP']; p.require(isinstance(ip,str),'invalid native RIB IP')
        if ip: _ipv4(ip)
        labels=nlri['Labels']
        p.require(isinstance(labels,list) and labels and all(type(x) is int and 0<=x<2**24 for x in labels),
                  'invalid native RIB labels')
        communities=attrs['ExtendedCommunities']
        p.require(isinstance(communities,list) and all(isinstance(c,dict) and isinstance(c.get('Kind'),str) and
                  isinstance(c.get('Value'),str) for c in communities),'invalid native RIB communities')
        # AFI/SAFI come from the helper's explicit ListPath request, not the
        # returned path fields. A peer address is not present in this schema.
        routes.append({'mac':mac,'ip':ip,'rd':rd,'labels':labels,'vni':labels[0],
                       'nexthop':_ipv4(attrs['NextHop']),'afi':25,'safi':70,
                       'routeTargets':[c['Value'] for c in communities if c['Kind']=='route-target'],
                       'vxlan':any(c['Kind']=='encapsulation' and c['Value']=='vxlan' for c in communities),
                       'peer':None,'local':path['Local'],'pathUUID':path['PathUUID']})
    return routes
