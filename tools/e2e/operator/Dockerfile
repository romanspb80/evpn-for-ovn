ARG RUNTIME_IMAGE
FROM ${RUNTIME_IMAGE}
COPY operator /usr/local/bin/evpn-core-operator
COPY evpn-node-agent /usr/local/bin/evpn-node-agent
COPY provider-grpc-proxy /usr/local/bin/provider-grpc-proxy
COPY core-resources.yaml /core-resources.yaml
COPY ovsdb_mgmt evpn_mgmt bgp_ad_handler /usr/local/bin/
ENTRYPOINT ["/usr/local/bin/evpn-core-operator"]
