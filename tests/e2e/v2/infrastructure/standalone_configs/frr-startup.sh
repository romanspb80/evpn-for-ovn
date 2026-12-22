#!/bin/bash
set -e

echo "[FRR Startup] Waiting for eth1 to become available..."
for i in {1..30}; do
  if ip link show eth1 >/dev/null 2>&1; then
    echo "[FRR Startup] eth1 is available!"
    break
  fi
  if [ $i -eq 30 ]; then
    echo "[FRR Startup] ERROR: eth1 did not become available!"
    exit 1
  fi
  sleep 1
done

echo "[FRR Startup] Configuring eth1 IP address..."
ip link set eth1 up
ip addr add 198.18.10.4/24 dev eth1 || true
ip addr show eth1

echo "[FRR Startup] Starting FRR daemons..."
/etc/init.d/frr start

echo "[FRR Startup] Waiting for BGP daemon to be ready..."
sleep 10

echo "[FRR Startup] Verifying BGP daemon..."
ps aux | grep bgpd | grep -v grep || echo "BGP daemon not found!"

echo "[FRR Startup] Waiting for vtysh to be responsive..."
for i in {1..30}; do
  if vtysh -c "show version" >/dev/null 2>&1; then
    echo "[FRR Startup] vtysh is responsive!"
    break
  fi
  if [ $i -eq 30 ]; then
    echo "[FRR Startup] ERROR: vtysh not responsive after 30 seconds!"
    exit 1
  fi
  sleep 1
done

echo "[FRR Startup] Loading BGP configuration via vtysh..."
vtysh -b

echo "[FRR Startup] BGP configuration loaded. Waiting for session stabilization..."
sleep 2

echo "[FRR Startup] Verifying BGP configuration..."
vtysh -c "show bgp summary" || true

echo "[FRR Startup] BGP configuration verified. Keeping container alive..."
tail -f /dev/null
