#!/bin/bash
set -euo pipefail

for dev in eth1 eth2; do
  for _ in $(seq 1 30); do
    if ip link show "$dev" >/dev/null 2>&1; then
      break
    fi
    sleep 1
  done
  ip link set "$dev" up
done

ip addr replace 198.18.10.4/24 dev eth1
ip addr replace 198.18.20.4/24 dev eth2

/usr/lib/frr/frrinit.sh start || true

for _ in $(seq 1 30); do
  if vtysh -c "show version" >/dev/null 2>&1; then
    break
  fi
  sleep 1
done

vtysh -b

if vtysh -c "show bgp summary json" 2>/dev/null | grep -q "bgpd is not running"; then
  /usr/lib/frr/bgpd \
    -A 127.0.0.1 \
    -F traditional \
    -f /etc/frr/frr.conf \
    -i /var/run/frr/bgpd.pid \
    -z /var/run/frr/zserv.api \
    -d
  for _ in $(seq 1 30); do
    if vtysh -c "show bgp summary json" >/dev/null 2>&1; then
      break
    fi
    sleep 1
  done
  vtysh -b
fi

tail -f /dev/null
