#!/bin/sh
set -eu

namespace="$1"
host_if="$2"
peer_if="$3"

namespace_exists() {
  while read -r name remainder; do
    [ "$name" != "$namespace" ] || return 0
  done <<EOF
$namespaces
EOF
  return 1
}

if namespaces="$(ip netns list)"; then
  :
else
  rc=$?
  echo "cannot inspect network namespaces before creating $namespace" >&2
  exit "$rc"
fi
if namespace_exists; then
  echo "unexpected existing network namespace: $namespace" >&2
  exit 1
fi

if links="$(ip -o link show)"; then
  :
else
  rc=$?
  echo "cannot inspect interfaces before creating endpoint $namespace" >&2
  exit "$rc"
fi
while IFS= read -r link; do
  link_name="${link#*: }"
  link_name="${link_name%%: *}"
  link_name="${link_name%%@*}"
  if [ "$link_name" = "$host_if" ] || [ "$link_name" = "$peer_if" ]; then
    echo "unexpected existing interface $link_name for endpoint $namespace" >&2
    exit 1
  fi
done <<EOF
$links
EOF

if ip netns add "$namespace"; then
  :
else
  rc=$?
  echo "failed to create network namespace $namespace" >&2
  exit "$rc"
fi

if namespaces="$(ip netns list)"; then
  :
else
  rc=$?
  echo "cannot verify network namespace $namespace after creation" >&2
  exit "$rc"
fi
if ! namespace_exists; then
  echo "network namespace $namespace missing after creation" >&2
  exit 1
fi

if ip link add "$host_if" type veth peer name "$peer_if"; then
  :
else
  rc=$?
  echo "failed to create endpoint interfaces $host_if and $peer_if for $namespace" >&2
  exit "$rc"
fi
if ip link set "$peer_if" netns "$namespace"; then
  :
else
  rc=$?
  echo "failed to move interface $peer_if into network namespace $namespace" >&2
  exit "$rc"
fi
