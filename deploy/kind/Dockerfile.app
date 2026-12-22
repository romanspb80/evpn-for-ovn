FROM golang:1.27.3-bookworm@sha256:dc0963f32053e4bc451d24d87e3892d42d01021b61f093e98eb95c0352bb84b0 AS builder
WORKDIR /src
COPY go.mod go.sum ./
RUN go mod download
COPY . .
RUN CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -o /out/ovsdb_mgmt ./services/ovsdb_mgmt && \
    CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -o /out/evpn_mgmt ./services/evpn_mgmt && \
    CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -o /out/bgp_ad_handler ./services/bgp_ad_handler

# Keep the OVN and OVS library source pins in sync with Dockerfile.ovn-ovs.
FROM debian:sid-slim@sha256:17d1843dae9ca66f1617c1e464f40d06059ccefb0c606e8b54687f253af1684e AS ovn-tools
ARG OVN_VERSION=26.09.0
ARG BUILD_JOBS=4
SHELL ["/bin/bash", "-o", "pipefail", "-c"]
RUN rm -f /etc/apt/sources.list.d/debian.sources && \
    echo 'deb [check-valid-until=no] http://snapshot.debian.org/archive/debian/20261022T000000Z/ sid main' > /etc/apt/sources.list && \
    apt-get update -o APT::Update::Error-Mode=any && apt-get install -y --no-install-recommends \
      autoconf automake build-essential ca-certificates curl libcap-ng-dev libssl-dev \
      libtool libunbound-dev pkg-config python3 python3-pyparsing && \
    rm -rf /var/lib/apt/lists/*
RUN set -eu; \
    case "$OVN_VERSION" in \
      26.09.0) ovn_commit=da7afdb1bffa5ff752f2e8ae50ffd7aecd2907f3; ovn_sha=b8d02eac5db842c15e886bc70ecef6357f261a5d3cefc5f2b51e609816dbd607; lib_commit=ba8649c1c3aec12a6f93877064c40d63ebbf3545; lib_sha=14f90b3cdd6286970eb24009c4364e2def2899953abe7b2c68eab0c50eb10302 ;; \
      *) echo "Unsupported OVN version: $OVN_VERSION" >&2; exit 1 ;; \
    esac; \
    mkdir -p /build/ovn /build/ovs-lib; \
    curl -fsSL "https://codeload.github.com/ovn-org/ovn/tar.gz/$ovn_commit" -o /build/ovn.tar.gz; \
    echo "$ovn_sha  /build/ovn.tar.gz" | sha256sum -c; \
    curl -fsSL "https://codeload.github.com/openvswitch/ovs/tar.gz/$lib_commit" -o /build/ovs-lib.tar.gz; \
    echo "$lib_sha  /build/ovs-lib.tar.gz" | sha256sum -c; \
    tar -xf /build/ovn.tar.gz -C /build/ovn --strip-components=1; \
    tar -xf /build/ovs-lib.tar.gz -C /build/ovs-lib --strip-components=1; \
    cd /build/ovs-lib; ./boot.sh; ./configure --prefix=/usr --localstatedir=/var --sysconfdir=/etc; make -j"$BUILD_JOBS"; \
    cd /build/ovn; ./boot.sh; ./configure --prefix=/usr --localstatedir=/var --sysconfdir=/etc --with-ovs-source=/build/ovs-lib; \
    make -j"$BUILD_JOBS"; make install; \
    rm -rf /build

FROM debian:sid-slim@sha256:17d1843dae9ca66f1617c1e464f40d06059ccefb0c606e8b54687f253af1684e
RUN rm -f /etc/apt/sources.list.d/debian.sources && \
    echo 'deb [check-valid-until=no] http://snapshot.debian.org/archive/debian/20261022T000000Z/ sid main' > /etc/apt/sources.list && \
    apt-get update -o APT::Update::Error-Mode=any && apt-get install -y --no-install-recommends \
    ca-certificates iproute2 iputils-ping tcpdump netcat-openbsd \
    libcap-ng0 libssl3t64 libunbound8 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY --from=builder /out/ovsdb_mgmt /usr/local/bin/ovsdb_mgmt
COPY --from=builder /out/evpn_mgmt /usr/local/bin/evpn_mgmt
COPY --from=builder /out/bgp_ad_handler /usr/local/bin/bgp_ad_handler
COPY --from=ovn-tools /usr/bin/ovn-nbctl /usr/local/bin/ovn-nbctl
RUN ovn-nbctl --version
