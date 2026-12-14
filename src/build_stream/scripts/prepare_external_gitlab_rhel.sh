#!/usr/bin/env bash
# ****
# Secure code generated utilizing Code Guardian.
# Applicable rules used: CG-SECRETS-001.5, CG-SECRETS-001.4, CG-CERT-001.1,
# CG-CERT-001.5, CG-CICD-001.2, CG-CICD-001.6, CG-PATH-001.1,
# CG-PATH-001.2, CG-PATH-001.4
# ****

# Copyright 2026 Dell Inc. or its subsidiaries. All Rights Reserved.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

set -euo pipefail
IFS=$'\n\t'
umask 077

readonly SCRIPT_NAME="${0##*/}"
readonly GITLAB_RB="/etc/gitlab/gitlab.rb"
readonly SSL_DIR="/etc/gitlab/ssl"
readonly CONFIG_BEGIN="# BEGIN OMNIA EXTERNAL GITLAB PREREQUISITES"
readonly CONFIG_END="# END OMNIA EXTERNAL GITLAB PREREQUISITES"
readonly MIN_MEMORY_KIB=7864320
readonly MIN_DISK_KIB=20971520
readonly REQUIRED_OS_MAJOR=10

ACTION="${GITLAB_PREREQ_ACTION:-check}"
EDITION="${GITLAB_EDITION:-ee}"
TLS_MODE="${GITLAB_TLS_MODE:-provided}"
EXTERNAL_URL="${GITLAB_EXTERNAL_URL:-}"
PACKAGE_VERSION="${GITLAB_PACKAGE_VERSION:-}"
TLS_CERT_INPUT="${GITLAB_TLS_CERT_FILE:-}"
TLS_KEY_INPUT="${GITLAB_TLS_KEY_FILE:-}"
TLS_CA_INPUT="${GITLAB_TLS_CA_FILE:-}"
ALLOWED_CIDR="${GITLAB_HTTPS_ALLOWED_CIDR:-}"
RELAX_HOST_CONTROLS="${GITLAB_POC_RELAX_HOST_CONTROLS:-false}"
PACKAGE_NAME=""
REPO_FILE=""
readonly POC_CERT_DIR="/etc/gitlab/poc-ca"

usage() {
    cat <<'USAGE'
Prepare or validate a dedicated RHEL 10 GitLab EE host for Omnia BuildStream.

The script never accepts passwords/tokens or disables TLS. Production uses supplied
PKI. An explicit generate-poc mode can create a private POC CA and SAN-correct server
certificate under /etc/gitlab/poc-ca; those keys are not suitable for production.

Required environment variables:
  GITLAB_PREREQ_ACTION       check or install
  GITLAB_EDITION             ee or ce
  GITLAB_EXTERNAL_URL        HTTPS URL used by OIM, for example https://gitlab.example.com
  GITLAB_PACKAGE_VERSION     Explicit package version, for example 18.6.2-ee.0
  GITLAB_TLS_MODE            provided or generate-poc
  GITLAB_HTTPS_ALLOWED_CIDR  Network permitted to access GitLab HTTPS, for example 100.10.0.0/23

Optional POC-only override:
  GITLAB_POC_RELAX_HOST_CONTROLS=true
    Allows disabled SELinux and preserves the existing firewall. Accepted only with
    GITLAB_TLS_MODE=generate-poc. Never use this override for production.

Required only when GITLAB_TLS_MODE=provided:
  GITLAB_TLS_CERT_FILE       Existing PEM server certificate/full-chain file
  GITLAB_TLS_KEY_FILE        Existing PEM private-key file
  GITLAB_TLS_CA_FILE         Existing PEM CA bundle used by OIM and Runner

Example:
  export GITLAB_PREREQ_ACTION=install
  export GITLAB_EDITION=ee
  export GITLAB_EXTERNAL_URL=https://gitlab.example.com
  export GITLAB_PACKAGE_VERSION=18.6.2-ee.0
  export GITLAB_TLS_MODE=generate-poc
  export GITLAB_HTTPS_ALLOWED_CIDR=100.10.0.0/23
  sudo --preserve-env=GITLAB_PREREQ_ACTION,GITLAB_EDITION,GITLAB_EXTERNAL_URL,\
GITLAB_PACKAGE_VERSION,GITLAB_TLS_MODE,GITLAB_HTTPS_ALLOWED_CIDR \
    ./prepare_external_gitlab_rhel.sh

Run with GITLAB_PREREQ_ACTION=check after installation for a non-mutating audit.
USAGE
}

fail() {
    printf 'ERROR: %s\n' "$*" >&2
    exit 1
}

log() {
    printf '[%s] %s\n' "${SCRIPT_NAME}" "$*"
}

require_command() {
    command -v "$1" >/dev/null 2>&1 || fail "Required command is unavailable: $1"
}

validate_scalar_inputs() {
    local cidr_address octet
    local -a cidr_octets

    [[ "${ACTION}" == "check" || "${ACTION}" == "install" ]] || \
        fail "GITLAB_PREREQ_ACTION must be check or install"
    [[ "${EDITION}" == "ee" || "${EDITION}" == "ce" ]] || fail "GITLAB_EDITION must be ee or ce"
    [[ "${TLS_MODE}" == "provided" || "${TLS_MODE}" == "generate-poc" ]] || \
        fail "GITLAB_TLS_MODE must be provided or generate-poc"
    [[ "${RELAX_HOST_CONTROLS}" == "true" || "${RELAX_HOST_CONTROLS}" == "false" ]] || \
        fail "GITLAB_POC_RELAX_HOST_CONTROLS must be true or false"
    [[ "${RELAX_HOST_CONTROLS}" != "true" || "${TLS_MODE}" == "generate-poc" ]] || \
        fail "Host-control relaxation is accepted only with generate-poc TLS"
    [[ "${EXTERNAL_URL}" =~ ^https://[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?/?$ ]] || \
        fail "GITLAB_EXTERNAL_URL must be an HTTPS origin on port 443 without a path, query, credentials or fragment"
    [[ "${PACKAGE_VERSION}" =~ ^[0-9]+\.[0-9]+\.[0-9]+-(ee|ce)\.[0-9]+$ ]] || \
        fail "GITLAB_PACKAGE_VERSION must be an explicit GitLab package version"
    [[ "${PACKAGE_VERSION}" == *"-${EDITION}."* ]] || \
        fail "GITLAB_PACKAGE_VERSION edition suffix must match GITLAB_EDITION"
    PACKAGE_NAME="gitlab-${EDITION}"
    REPO_FILE="/etc/yum.repos.d/gitlab_gitlab-${EDITION}.repo"
    [[ "${ALLOWED_CIDR}" =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}/([0-9]|[12][0-9]|3[0-2])$ ]] || \
        fail "GITLAB_HTTPS_ALLOWED_CIDR must be one IPv4 CIDR and cannot be empty"
    cidr_address="${ALLOWED_CIDR%/*}"
    IFS='.' read -r -a cidr_octets <<<"${cidr_address}"
    for octet in "${cidr_octets[@]}"; do
        (( 10#${octet} <= 255 )) || fail "GITLAB_HTTPS_ALLOWED_CIDR contains an invalid IPv4 octet"
    done
    [[ "${ALLOWED_CIDR}" != "0.0.0.0/0" ]] || fail "Unrestricted HTTPS exposure is prohibited"
}

canonicalize_input_file() {
    local input="$1"
    local label="$2"
    local resolved

    [[ -n "${input}" ]] || fail "${label} is required"
    [[ "${input}" != *".."* ]] || fail "${label} contains a prohibited path sequence"
    [[ ! -L "${input}" ]] || fail "${label} must not be a symbolic link"
    resolved="$(realpath -e -- "${input}")" || fail "${label} cannot be resolved"
    [[ -f "${resolved}" && ! -L "${resolved}" ]] || fail "${label} must resolve to a regular, non-symlink file"
    case "${resolved}" in
        /etc/pki/*|/etc/gitlab/*|/root/gitlab-certs/*) ;;
        *) fail "${label} must be below /etc/pki, /etc/gitlab, or /root/gitlab-certs" ;;
    esac
    [[ "$(stat -c '%u' -- "${resolved}")" == "0" ]] || fail "${label} must be owned by root"
    printf '%s' "${resolved}"
}

validate_host_prerequisites() {
    local os_major memory_kib disk_kib cpu_count selinux_mode

    [[ "${EUID}" -eq 0 ]] || fail "Run this script as root"
    [[ -r /etc/os-release ]] || fail "/etc/os-release is unavailable"
    # shellcheck disable=SC1091
    source /etc/os-release
    [[ "${ID:-}" == "rhel" ]] || fail "This POC script supports RHEL only"
    os_major="${VERSION_ID%%.*}"
    [[ "${os_major}" == "${REQUIRED_OS_MAJOR}" ]] || fail "RHEL ${REQUIRED_OS_MAJOR} is required"

    cpu_count="$(getconf _NPROCESSORS_ONLN)"
    memory_kib="$(awk '/^MemTotal:/ {print $2}' /proc/meminfo)"
    disk_kib="$(df -Pk /var | awk 'NR == 2 {print $4}')"
    (( cpu_count >= 4 )) || fail "At least 4 CPU cores are required"
    (( memory_kib >= MIN_MEMORY_KIB )) || fail "At least 8 GiB RAM is required"
    (( disk_kib >= MIN_DISK_KIB )) || fail "At least 20 GiB free under /var is required"

    selinux_mode="$(getenforce 2>/dev/null || true)"
    if [[ "${RELAX_HOST_CONTROLS}" == "true" ]]; then
        log "WARNING: POC override accepts SELinux state '${selinux_mode}'"
    else
        [[ "${selinux_mode}" == "Enforcing" ]] || fail "SELinux must be enforcing"
    fi
    timedatectl show -p NTPSynchronized --value 2>/dev/null | grep -Eqx 'yes|true' || \
        fail "System clock is not synchronized"
}

generate_poc_certificates() {
    local host san_type ext_file csr_file
    host="${EXTERNAL_URL#https://}"
    host="${host%%/}"
    san_type="DNS"
    [[ "${host}" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]] && san_type="IP"

    install -d -o root -g root -m 0700 "${POC_CERT_DIR}"
    TLS_CA_INPUT="${POC_CERT_DIR}/omnia-poc-ca.crt"
    TLS_CERT_INPUT="${POC_CERT_DIR}/${host}.crt"
    TLS_KEY_INPUT="${POC_CERT_DIR}/${host}.key"

    if [[ -e "${POC_CERT_DIR}/omnia-poc-ca.key" || -e "${TLS_CA_INPUT}" ]]; then
        [[ -f "${POC_CERT_DIR}/omnia-poc-ca.key" && -f "${TLS_CA_INPUT}" ]] || \
            fail "Incomplete POC CA state exists under ${POC_CERT_DIR}; inspect it manually"
    else
        openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:4096 \
            -out "${POC_CERT_DIR}/omnia-poc-ca.key"
        chmod 0600 "${POC_CERT_DIR}/omnia-poc-ca.key"
        openssl req -x509 -new -sha256 -days 3650 \
            -key "${POC_CERT_DIR}/omnia-poc-ca.key" \
            -subj "/O=Omnia POC/OU=BuildStream/CN=Omnia BuildStream POC CA" \
            -addext "basicConstraints=critical,CA:TRUE" \
            -addext "keyUsage=critical,keyCertSign,cRLSign" \
            -out "${TLS_CA_INPUT}"
        chmod 0644 "${TLS_CA_INPUT}"
    fi

    if [[ -e "${TLS_CERT_INPUT}" || -e "${TLS_KEY_INPUT}" ]]; then
        [[ -f "${TLS_CERT_INPUT}" && -f "${TLS_KEY_INPUT}" ]] || \
            fail "Incomplete POC server certificate state exists under ${POC_CERT_DIR}; inspect it manually"
    else
        ext_file="$(mktemp "${POC_CERT_DIR}/server-ext.XXXXXX")"
        csr_file="$(mktemp "${POC_CERT_DIR}/server-csr.XXXXXX")"
        trap 'rm -f -- "${ext_file:-}" "${csr_file:-}"' RETURN
        cat >"${ext_file}" <<EXT
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
subjectAltName=${san_type}:${host}
EXT
        chmod 0600 "${ext_file}" "${csr_file}"
        openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072 -out "${TLS_KEY_INPUT}"
        chmod 0600 "${TLS_KEY_INPUT}"
        openssl req -new -sha256 -key "${TLS_KEY_INPUT}" -subj "/CN=${host}" -out "${csr_file}"
        openssl x509 -req -sha256 -days 825 -in "${csr_file}" \
            -CA "${TLS_CA_INPUT}" -CAkey "${POC_CERT_DIR}/omnia-poc-ca.key" -CAcreateserial \
            -extfile "${ext_file}" -out "${TLS_CERT_INPUT}"
        chmod 0644 "${TLS_CERT_INPUT}"
        rm -f -- "${ext_file}" "${csr_file}"
        trap - RETURN
    fi

    log "Generated or reused POC-only certificate material under ${POC_CERT_DIR}"
    log "Copy ${TLS_CA_INPUT} to OIM; never copy either private key"
}

resolve_certificate_inputs() {
    if [[ "${TLS_MODE}" == "generate-poc" ]]; then
        if [[ "${ACTION}" == "install" ]]; then
            generate_poc_certificates
        else
            local host
            host="${EXTERNAL_URL#https://}"
            host="${host%%/}"
            TLS_CA_INPUT="${POC_CERT_DIR}/omnia-poc-ca.crt"
            TLS_CERT_INPUT="${POC_CERT_DIR}/${host}.crt"
            TLS_KEY_INPUT="${POC_CERT_DIR}/${host}.key"
        fi
    fi
}

validate_certificates() {
    local host cert_modulus key_modulus cert_mode key_mode

    TLS_CERT_INPUT="$(canonicalize_input_file "${TLS_CERT_INPUT}" GITLAB_TLS_CERT_FILE)"
    TLS_KEY_INPUT="$(canonicalize_input_file "${TLS_KEY_INPUT}" GITLAB_TLS_KEY_FILE)"
    TLS_CA_INPUT="$(canonicalize_input_file "${TLS_CA_INPUT}" GITLAB_TLS_CA_FILE)"

    cert_mode="$(stat -c '%a' -- "${TLS_CERT_INPUT}")"
    key_mode="$(stat -c '%a' -- "${TLS_KEY_INPUT}")"
    (( (8#${cert_mode} & 8#022) == 0 )) || fail "The server certificate must not be group/world writable"
    (( (8#${key_mode} & 8#077) == 0 )) || fail "The private key must be root-only"

    grep -q -- 'BEGIN CERTIFICATE' "${TLS_CERT_INPUT}" || fail "Server certificate is not PEM"
    grep -q -- 'BEGIN CERTIFICATE' "${TLS_CA_INPUT}" || fail "CA bundle is not PEM"
    grep -Eq -- 'BEGIN (RSA |EC |ENCRYPTED )?PRIVATE KEY' "${TLS_KEY_INPUT}" || \
        fail "Private key is not PEM"
    ! grep -q -- 'PRIVATE KEY' "${TLS_CERT_INPUT}" || fail "Server certificate file contains a private key"
    ! grep -q -- 'PRIVATE KEY' "${TLS_CA_INPUT}" || fail "CA bundle contains a private key"

    openssl verify -CAfile "${TLS_CA_INPUT}" "${TLS_CERT_INPUT}" >/dev/null || \
        fail "Server certificate does not validate against the supplied CA bundle"
    openssl x509 -checkend 2592000 -noout -in "${TLS_CERT_INPUT}" >/dev/null || \
        fail "Server certificate expires within 30 days"

    cert_modulus="$(openssl x509 -in "${TLS_CERT_INPUT}" -pubkey -noout | openssl sha256)"
    key_modulus="$(openssl pkey -in "${TLS_KEY_INPUT}" -pubout | openssl sha256)"
    [[ "${cert_modulus}" == "${key_modulus}" ]] || fail "Server certificate and private key do not match"

    host="${EXTERNAL_URL#https://}"
    host="${host%%:*}"
    if [[ "${host}" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
        openssl x509 -checkip "${host}" -noout -in "${TLS_CERT_INPUT}" >/dev/null || \
            fail "Server certificate SAN does not contain IP ${host}"
    else
        openssl x509 -checkhost "${host}" -noout -in "${TLS_CERT_INPUT}" >/dev/null || \
            fail "Server certificate SAN does not contain DNS name ${host}"
    fi
}

install_prerequisites() {
    dnf -y install curl openssl policycoreutils policycoreutils-python-utils firewalld chrony dnf-utils
    systemctl enable --now chronyd firewalld
}

configure_gitlab_repository() {
    cat >"${REPO_FILE}" <<REPO
[gitlab_gitlab-${EDITION}]
name=gitlab_gitlab-${EDITION}
baseurl=https://packages.gitlab.com/gitlab/gitlab-${EDITION}/el/10/\$basearch
enabled=1
gpgcheck=1
repo_gpgcheck=1
gpgkey=https://packages.gitlab.com/gpgkey/gpg.key
       https://packages.gitlab.com/gpgkey/gitlab/3D645A26AB9FBD22.pub.gpg
       https://packages.gitlab.com/gpgkey/gitlab/CB947AD886C8E8FD.pub.gpg
sslverify=1
sslcacert=/etc/pki/tls/certs/ca-bundle.crt
metadata_expire=300
REPO
    chmod 0644 "${REPO_FILE}"
    dnf -q makecache --disablerepo='*' --enablerepo="gitlab_gitlab-${EDITION}"
    dnf -q repoquery --available "${PACKAGE_NAME}-${PACKAGE_VERSION}*" | grep -q . || \
        fail "Requested pinned GitLab package is unavailable in the verified repository"
}

install_gitlab_package() {
    local installed_version
    dnf -y install "${PACKAGE_NAME}-${PACKAGE_VERSION}*"
    installed_version="$(rpm -q --qf '%{VERSION}-%{RELEASE}' "${PACKAGE_NAME}" 2>/dev/null || true)"
    [[ "${installed_version}" == "${PACKAGE_VERSION}"* ]] || fail "Pinned GitLab package was not installed"
    systemctl enable --now gitlab-runsvdir.service
}

install_certificates() {
    local host
    host="${EXTERNAL_URL#https://}"
    host="${host%%:*}"
    install -d -o root -g root -m 0700 "${SSL_DIR}"
    install -o root -g root -m 0644 "${TLS_CERT_INPUT}" "${SSL_DIR}/${host}.crt"
    install -o root -g root -m 0600 "${TLS_KEY_INPUT}" "${SSL_DIR}/${host}.key"
    install -d -o root -g root -m 0755 /etc/gitlab/trusted-certs
    install -o root -g root -m 0644 "${TLS_CA_INPUT}" /etc/gitlab/trusted-certs/omnia-external-gitlab-ca.crt
}

configure_gitlab() {
    local host temp_config
    host="${EXTERNAL_URL#https://}"
    host="${host%%:*}"
    temp_config="$(mktemp /etc/gitlab/gitlab.rb.omnia.XXXXXX)"
    trap 'rm -f -- "${temp_config:-}"' EXIT

    if [[ -f "${GITLAB_RB}" ]]; then
        awk -v begin="${CONFIG_BEGIN}" -v end="${CONFIG_END}" '
            $0 == begin {skip=1; next}
            $0 == end {skip=0; next}
            !skip {print}
        ' "${GITLAB_RB}" >"${temp_config}"
    fi

    cat >>"${temp_config}" <<CONFIG
${CONFIG_BEGIN}
external_url '${EXTERNAL_URL}'
letsencrypt['enable'] = false
gitlab_rails['monitoring_whitelist'] = ['127.0.0.0/8', '::1/128', '${ALLOWED_CIDR}']
gitlab_rails['prometheus_address'] = 'http://127.0.0.1:9091'
prometheus['listen_address'] = '127.0.0.1:9091'
nginx['ssl_certificate'] = '${SSL_DIR}/${host}.crt'
nginx['ssl_certificate_key'] = '${SSL_DIR}/${host}.key'
nginx['redirect_http_to_https'] = true
nginx['ssl_protocols'] = 'TLSv1.2 TLSv1.3'
nginx['ssl_ciphers'] = 'ECDHE-ECDSA-AES256-GCM-SHA384:ECDHE-RSA-AES256-GCM-SHA384:ECDHE-ECDSA-CHACHA20-POLY1305:ECDHE-RSA-CHACHA20-POLY1305:ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-RSA-AES128-GCM-SHA256'
nginx['ssl_prefer_server_ciphers'] = 'off'
nginx['hsts_max_age'] = 0
nginx['custom_gitlab_server_config'] = 'add_header Strict-Transport-Security "max-age=63072000; includeSubDomains; preload" always;'
${CONFIG_END}
CONFIG

    install -o root -g root -m 0600 "${temp_config}" "${GITLAB_RB}"
    rm -f -- "${temp_config}"
    trap - EXIT
    gitlab-ctl reconfigure
}

configure_firewall() {
    local rule
    rule="rule family=ipv4 source address=${ALLOWED_CIDR} port port=443 protocol=tcp accept"
    firewall-cmd --permanent --query-rich-rule="${rule}" >/dev/null || \
        firewall-cmd --permanent --add-rich-rule="${rule}"
    firewall-cmd --reload
}

validate_firewall() {
    local expected_rule
    expected_rule="rule family=ipv4 source address=${ALLOWED_CIDR} port port=443 protocol=tcp accept"
    firewall-cmd --query-service=https >/dev/null 2>&1 && \
        fail "The active zone exposes the HTTPS service without source restriction"
    firewall-cmd --query-port=443/tcp >/dev/null 2>&1 && \
        fail "The active zone exposes port 443 without source restriction"
    firewall-cmd --list-rich-rules | grep -Eq 'source address="?0\.0\.0\.0/0"?.*accept' && \
        fail "A rich rule permits unrestricted IPv4 traffic; review it manually"
    firewall-cmd --query-rich-rule="${expected_rule}" >/dev/null || \
        fail "The expected source-restricted HTTPS firewall rule is absent"
}

validate_installation() {
    local attempt package host health_response ready
    package="$(rpm -q --qf '%{VERSION}-%{RELEASE}' "${PACKAGE_NAME}" 2>/dev/null || true)"
    [[ "${package}" == "${PACKAGE_VERSION}"* ]] || fail "Installed GitLab version differs from the requested version"
    [[ -f "${GITLAB_RB}" ]] || fail "GitLab configuration is absent"

    ready=false
    for attempt in $(seq 1 60); do
        health_response="$(curl --fail --silent --show-error --cacert "${TLS_CA_INPUT}" \
            --connect-timeout 10 --max-time 30 "${EXTERNAL_URL}/-/health" 2>/dev/null || true)"
        if gitlab-ctl status >/dev/null 2>&1 && [[ "${health_response}" == "GitLab OK" ]]; then
            ready=true
            break
        fi
        sleep 5
    done
    [[ "${ready}" == "true" ]] || fail "GitLab services did not become healthy over verified TLS"

    host="${EXTERNAL_URL#https://}"
    host="${host%%:*}"
    curl --fail --silent --show-error --cacert "${TLS_CA_INPUT}" \
        --connect-timeout 10 --max-time 30 -D - -o /dev/null "${EXTERNAL_URL}/users/sign_in" | \
        grep -Eiq '^strict-transport-security:.*max-age=63072000.*includeSubDomains.*preload' || \
        fail "Required HSTS header is absent or incomplete"
    if openssl s_client -connect "${host}:443" -servername "${host}" -tls1 \
        </dev/null >/dev/null 2>&1; then
        fail "TLS 1.0 was accepted"
    fi
}

print_handoff() {
    cat <<HANDOFF

Remote GitLab ${EDITION^^} prerequisite validation passed.
TLS mode: ${TLS_MODE}
CA bundle to copy to OIM: ${TLS_CA_INPUT}

GitLab administrator handoff:
  1. Retrieve the temporary root password locally from /etc/gitlab/initial_root_password.
  2. Sign in through ${EXTERNAL_URL} and immediately replace the temporary password.
  3. Create or select the namespace that will contain the BuildStream project.
  4. Create a dedicated automation user with Maintainer or Owner access to that namespace.
  5. Create an expiring personal access token with api and write_repository scopes.
  6. Transfer only the CA bundle to OIM; never transfer the GitLab private key.
  7. Record backup, monitoring, SMTP, upgrade and token-rotation ownership.

Omnia inputs after handoff:
  gitlab_mode: external
  gitlab_runner_mode: oim
  gitlab_external_url: ${EXTERNAL_URL}
  gitlab_ca_cert_path: <OIM path to the copied CA bundle>
  gitlab_project_namespace: <administrator-approved namespace>

Store gitlab_api_token only through the encrypted BuildStream credential utility.
HANDOFF
}

main() {
    if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
        usage
        exit 0
    fi
    [[ "$#" -eq 0 ]] || fail "This script accepts no command-line configuration; use documented environment variables"

    require_command realpath
    require_command openssl
    require_command awk
    require_command grep
    require_command stat
    require_command timedatectl
    require_command getenforce
    validate_scalar_inputs
    validate_host_prerequisites
    resolve_certificate_inputs
    validate_certificates

    if [[ "${ACTION}" == "install" ]]; then
        install_prerequisites
        configure_gitlab_repository
        install_gitlab_package
        install_certificates
        configure_gitlab
        if [[ "${RELAX_HOST_CONTROLS}" == "true" ]]; then
            log "WARNING: POC override preserves the existing firewall exposure"
        else
            configure_firewall
        fi
    fi

    require_command curl
    require_command gitlab-ctl
    if [[ "${RELAX_HOST_CONTROLS}" != "true" ]]; then
        require_command firewall-cmd
        validate_firewall
    fi
    validate_installation
    print_handoff
}

main "$@"
