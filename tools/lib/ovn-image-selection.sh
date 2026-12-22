#!/usr/bin/env bash

select_ovn_image() {
  local legacy_ref="evpn4ovn/ovn-ovs:kind-26.09"
  local legacy_id="sha256:c593278d6b9fffcd51a7b355bd80efca291eda4bc7848c3dd838078ef5109505"
  if [[ ! ${EVPN_OVN_IMAGE+x} && ! ${EVPN_OVN_IMAGE_ID+x} ]]; then
    OVN_IMAGE="${legacy_ref}"
    OVN_ID="${legacy_id}"
  elif [[ -z "${EVPN_OVN_IMAGE:-}" || -z "${EVPN_OVN_IMAGE_ID:-}" ]]; then
    echo "EVPN_OVN_IMAGE and EVPN_OVN_IMAGE_ID must be set together" >&2
    return 1
  else
    OVN_IMAGE="${EVPN_OVN_IMAGE}"
    OVN_ID="${EVPN_OVN_IMAGE_ID}"
  fi
  if [[ ! "${OVN_IMAGE}" =~ ^([a-z0-9][a-z0-9.-]*:[0-9]+/)?[a-z0-9][a-z0-9._/-]*:[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}$ ||
        ! "${OVN_ID}" =~ ^sha256:[0-9a-f]{64}$ ]]; then
    echo "invalid OVN image reference or image ID" >&2
    return 1
  fi
  export OVN_IMAGE OVN_ID
}

load_ovn_kind_image() {
  python3 "${ROOT}/tools/e2e/ovn_image.py" \
    --reference "${OVN_IMAGE}" --image-id "${OVN_ID}" --cluster "${KIND_CLUSTER}" \
    --evidence "${EVIDENCE_DIR}/ovn-kind-image-identity.json" \
    "${KIND_CLUSTER}-control-plane" "${KIND_CLUSTER}-worker"
}

record_e2e_build_inputs() {
  PYTHONDONTWRITEBYTECODE=1 python3 "${ROOT}/tools/e2e/build_provenance.py" \
    --directory "${EVIDENCE_DIR}"
}

build_e2e_image() {
  local reference="$1" recipe="$2" context="$3" identity iidfile
  iidfile="$(mktemp "${EVIDENCE_DIR}/image-build-iid.XXXXXXXX")" || return $?
  docker build --quiet --iidfile "${iidfile}" --build-arg "RUNTIME_IMAGE=${OVN_ID}" -t "${reference}" \
    -f "${recipe}" "${context}" || return $?
  identity="$(cat "${iidfile}")" || return $?
  if [[ ! "${identity}" =~ ^sha256:[0-9a-f]{64}$ ]]; then
    echo "builder did not record an exact image identity: ${reference}" >&2
    return 1
  fi
  test_image_record_created "${reference}" "${identity}" || return $?
  PYTHONDONTWRITEBYTECODE=1 python3 "${ROOT}/tools/e2e/build_provenance.py" \
    --directory "${EVIDENCE_DIR}" --derived "${reference}" "${identity}" "${recipe}" "${context}"
}

load_e2e_image() {
  local reference="$1" identity="${TEST_IMAGE_TAG_ID[$1]:-}"
  if [[ ! "${identity}" =~ ^sha256:[0-9a-f]{64}$ ]]; then
    echo "missing owned image identity for Kind transfer: ${reference}" >&2
    return 1
  fi
  PYTHONDONTWRITEBYTECODE=1 python3 "${ROOT}/tools/e2e/ovn_image.py" \
    --reference "${reference}" --image-id "${identity}" --cluster "${KIND_CLUSTER}" \
    --evidence "${EVIDENCE_DIR}/kind-image-${identity#sha256:}.json" \
    "${KIND_CLUSTER}-control-plane" "${KIND_CLUSTER}-worker"
}
