#!/bin/sh
set -eu

/usr/share/openvswitch/scripts/ovs-ctl --system-id=random start
ovs-vsctl --may-exist add-br br-int
ip link set br-int up
ovs-vsctl set Open_vSwitch . \
  external_ids:ovn-remote=tcp:198.18.11.2:6642 \
  external_ids:ovn-encap-type=geneve \
  external_ids:ovn-encap-ip=198.18.11.3 \
  external_ids:ovn-evpn-local-ip=198.18.20.2 \
  external_ids:ovn-evpn-vxlan-ports=4789 \
  external_ids:hostname=evpn-standalone-multi-vtep-ovn-b
/usr/share/ovn/scripts/ovn-ctl start_controller
exec sleep infinity
