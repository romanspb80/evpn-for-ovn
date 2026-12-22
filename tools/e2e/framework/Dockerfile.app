ARG RUNTIME_IMAGE
FROM ${RUNTIME_IMAGE}
COPY ovsdb_mgmt /usr/local/bin/ovsdb_mgmt
WORKDIR /app
CMD ["bash"]
