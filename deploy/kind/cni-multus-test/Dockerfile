ARG RUNTIME_IMAGE
FROM ${RUNTIME_IMAGE}
COPY evpn-node-agent evpn-cni *.test /usr/local/bin/
ENTRYPOINT ["/bin/sh", "-lc"]
CMD ["sleep infinity"]
