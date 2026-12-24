#!/usr/bin/env bash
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

# ****
# Secure code generated utilizing Code Guardian.
# Applicable rules used: CG-SECRETS-001.5, CG-CERT-001.2, CG-CERT-001.4,
# CG-CRYPTO-001.4, CG-INPUT-001.3, CG-PATH-001.1
# ****

# INTERNAL LAB TOOLING (ER-BSM-005 FR-6). Prepares or audits a dedicated RHEL 10
# lab GitLab 19.x host for Build Stream engineering and test. No Omnia playbook
# calls it and it is NOT a supported customer installation path.
#
# Configuration comes only from these environment variables (no arguments, no
# passwords or tokens):
#   GITLAB_PREP_ACTION        check | install
#                             install: host + GitLab + TLS + firewall and identity
#                             check: read-only audit of all of the above
#   GITLAB_PREP_EDITION       ce | ee (default ce)
#   GITLAB_PREP_VERSION       pinned GitLab 19.x.y package version, e.g. 19.6.1
#   GITLAB_PREP_URL           https://<fqdn>[:port] of the lab GitLab
#   GITLAB_PREP_SOURCE_CIDR   the one network allowed to reach HTTPS (never /0)
#   GITLAB_PREP_TLS_MODE      provided | lab
#   GITLAB_PREP_CERT          provided mode: server certificate (PEM, root-owned)
#   GITLAB_PREP_KEY           provided mode: private key (PEM, root-owned, 0600)
#   GITLAB_PREP_CA            provided mode: CA that signs the certificate
#   GITLAB_PREP_LAB_OVERRIDE  1 relaxes the SELinux and firewall checks; lab TLS only
#   GITLAB_PREP_GROUP         top-level group for Build Stream (default omnia)
#   GITLAB_PREP_AUTOMATION_USER   non-admin automation account (default omnia-automation)
#   GITLAB_PREP_AUTOMATION_EMAIL  its e-mail (default <user>@omnia-lab.invalid, unconfirmed)
#   GITLAB_PREP_TOKEN_DAYS    token lifetime in days, 1-365 (default 30)
#   GITLAB_PREP_TOKEN_FILE    root-only file under /root that receives a new token
#                             (default /root/omnia-gitlab-api-token; must not exist)
#   GITLAB_PREP_ROTATE_TOKEN  1 issues a new token and revokes the previous one
#
# The automation user is Owner of the group and gets one personal access token
# named omnia-build-stream with exactly the api and write_repository scopes and
# an expiry date. The token value is written only to GITLAB_PREP_TOKEN_FILE
# (root:0600) and is never printed; GitLab cannot show it again, so an existing
# active token is kept unless GITLAB_PREP_ROTATE_TOKEN=1.
#
# Example:
#   GITLAB_PREP_ACTION=install GITLAB_PREP_VERSION=19.6.1 \
#   GITLAB_PREP_URL=https://gitlab.lab.example GITLAB_PREP_SOURCE_CIDR=10.20.0.0/16 \
#   GITLAB_PREP_TLS_MODE=lab ./prepare_external_gitlab_rhel.sh

set -euo pipefail
umask 077

readonly SSL_DIR="/etc/gitlab/ssl"
readonly LAB_CA_KEY="${SSL_DIR}/omnia-lab-ca.key"
readonly LAB_CA_CRT="${SSL_DIR}/omnia-lab-ca.crt"
readonly GITLAB_RB="/etc/gitlab/gitlab.rb"
readonly BEGIN_MARK="# BEGIN Omnia lab GitLab (prepare_external_gitlab_rhel.sh)"
readonly END_MARK="# END Omnia lab GitLab"
readonly APPROVED_DIRS=("/etc/pki/tls/certs" "/etc/pki/tls/private" "/etc/gitlab/ssl")
readonly CIPHERS="ECDHE-ECDSA-AES256-GCM-SHA384:ECDHE-RSA-AES256-GCM-SHA384:ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-RSA-AES128-GCM-SHA256:ECDHE-ECDSA-CHACHA20-POLY1305:ECDHE-RSA-CHACHA20-POLY1305"
readonly HSTS_MAX_AGE=63072000
readonly GITLAB_RAILS="/opt/gitlab/bin/gitlab-rails"
readonly TOKEN_NAME="omnia-build-stream"

FAILURES=0
TOKEN_WRITTEN=0

log() { printf '[gitlab-prep] %s\n' "$*"; }
die() { printf '[gitlab-prep] ERROR: %s\n' "$*" >&2; exit 1; }
result() {
  if [[ "$2" == "pass" ]]; then
    printf '[gitlab-prep] PASS  %s\n' "$1"
  else
    printf '[gitlab-prep] FAIL  %s: %s\n' "$1" "$3"
    FAILURES=$((FAILURES + 1))
  fi
}

# verdict <label> <1|0> <failure detail>
verdict() {
  if [[ "$2" == "1" ]]; then result "$1" pass; else result "$1" fail "$3"; fi
}

# --- Input validation (nothing changes before all of it passes) --------------

read_inputs() {
  ACTION="${GITLAB_PREP_ACTION:-}"
  EDITION="${GITLAB_PREP_EDITION:-ce}"
  GL_VERSION="${GITLAB_PREP_VERSION:-}"
  URL="${GITLAB_PREP_URL:-}"
  SOURCE_CIDR="${GITLAB_PREP_SOURCE_CIDR:-}"
  TLS_MODE="${GITLAB_PREP_TLS_MODE:-}"
  OVERRIDE="${GITLAB_PREP_LAB_OVERRIDE:-0}"
  [[ "${ACTION}" =~ ^(check|install)$ ]] \
    || die "GITLAB_PREP_ACTION must be 'check' or 'install'"
  [[ "${EDITION}" == "ce" || "${EDITION}" == "ee" ]] || die "GITLAB_PREP_EDITION must be ce or ee"
  [[ "${GL_VERSION}" =~ ^19\.[0-9]+\.[0-9]+$ ]] \
    || die "GITLAB_PREP_VERSION must be a pinned GitLab 19.x.y version; other majors are refused"
  [[ "${URL}" =~ ^https://([A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?)(:([0-9]{1,5}))?/?$ ]] \
    || die "GITLAB_PREP_URL must be https://<fqdn>[:port]"
  HOST="${BASH_REMATCH[1]}"
  PORT="${BASH_REMATCH[4]:-443}"
  SAN_KIND="DNS"
  if [[ "${HOST}" =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}$ ]]; then
    SAN_KIND="IP"
    validate_ipv4 "${HOST}" "GITLAB_PREP_URL host"
  fi
  ((PORT >= 1 && PORT <= 65535)) || die "GITLAB_PREP_URL port is out of range"
  validate_cidr "${SOURCE_CIDR}"
  [[ "${TLS_MODE}" == "provided" || "${TLS_MODE}" == "lab" ]] \
    || die "GITLAB_PREP_TLS_MODE must be 'provided' or 'lab'"
  [[ "${OVERRIDE}" == "0" || "${OVERRIDE}" == "1" ]] || die "GITLAB_PREP_LAB_OVERRIDE must be 0 or 1"
  if [[ "${OVERRIDE}" == "1" && "${TLS_MODE}" != "lab" ]]; then
    die "GITLAB_PREP_LAB_OVERRIDE=1 is allowed only with GITLAB_PREP_TLS_MODE=lab"
  fi
  if [[ "${TLS_MODE}" == "provided" ]]; then
    CERT="$(checked_file GITLAB_PREP_CERT "${GITLAB_PREP_CERT:-}" 644)"
    KEY="$(checked_file GITLAB_PREP_KEY "${GITLAB_PREP_KEY:-}" 600)"
    CA="$(checked_file GITLAB_PREP_CA "${GITLAB_PREP_CA:-}" 644)"
  else
    CERT="${SSL_DIR}/${HOST}.crt"
    KEY="${SSL_DIR}/${HOST}.key"
    CA="${LAB_CA_CRT}"
  fi
  read_identity_inputs
}

read_identity_inputs() {
  GROUP="${GITLAB_PREP_GROUP:-omnia}"
  AUTOMATION_USER="${GITLAB_PREP_AUTOMATION_USER:-omnia-automation}"
  AUTOMATION_EMAIL="${GITLAB_PREP_AUTOMATION_EMAIL:-${AUTOMATION_USER}@omnia-lab.invalid}"
  TOKEN_DAYS="${GITLAB_PREP_TOKEN_DAYS:-30}"
  TOKEN_FILE="${GITLAB_PREP_TOKEN_FILE:-/root/omnia-gitlab-api-token}"
  ROTATE="${GITLAB_PREP_ROTATE_TOKEN:-0}"
  # The values are embedded as single-quoted Ruby literals, so these patterns
  # must never admit a quote or a backslash.
  [[ "${GROUP}" =~ ^[A-Za-z0-9][A-Za-z0-9_-]{0,62}$ ]] \
    || die "GITLAB_PREP_GROUP must be a top-level group path (letters, digits, '_' and '-')"
  [[ "${AUTOMATION_USER}" =~ ^[a-z][a-z0-9_-]{1,62}$ && "${AUTOMATION_USER}" != "root" ]] \
    || die "GITLAB_PREP_AUTOMATION_USER must be a non-root username (a-z, 0-9, '_' and '-')"
  [[ "${AUTOMATION_EMAIL}" =~ ^[A-Za-z0-9._+-]{1,64}@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$ ]] \
    || die "GITLAB_PREP_AUTOMATION_EMAIL is not a valid e-mail address"
  if [[ ! "${TOKEN_DAYS}" =~ ^[1-9][0-9]{0,2}$ ]] || ((TOKEN_DAYS > 365)); then
    die "GITLAB_PREP_TOKEN_DAYS must be 1-365"
  fi
  [[ "${TOKEN_FILE}" =~ ^/root/[A-Za-z0-9][A-Za-z0-9._-]{0,127}$ ]] \
    || die "GITLAB_PREP_TOKEN_FILE must be a file name directly under /root"
  [[ "${ROTATE}" == "0" || "${ROTATE}" == "1" ]] || die "GITLAB_PREP_ROTATE_TOKEN must be 0 or 1"
}

validate_ipv4() {
  local address="$1" label="$2" IFS=. octets octet
  read -r -a octets <<<"${address}"
  [[ "${#octets[@]}" == 4 ]] || die "${label} is not a valid IPv4 address"
  for octet in "${octets[@]}"; do
    if [[ ! "${octet}" =~ ^(0|[1-9][0-9]{0,2})$ ]] || ((10#${octet} > 255)); then
      die "${label} is not a valid IPv4 address"
    fi
  done
}

validate_cidr() {
  local cidr="$1" prefix ipv4='^(([0-9]{1,3}\.){3}[0-9]{1,3})/([0-9]{1,2})$' ipv6='^[0-9A-Fa-f:]+/([0-9]{1,3})$'
  if [[ "${cidr}" =~ ${ipv4} ]]; then
    prefix="${BASH_REMATCH[3]}"
    validate_ipv4 "${BASH_REMATCH[1]}" "GITLAB_PREP_SOURCE_CIDR network"
    FAMILY="ipv4"
    ((prefix >= 1 && prefix <= 32)) || die "GITLAB_PREP_SOURCE_CIDR prefix must be 1-32"
  elif [[ "${cidr}" =~ ${ipv6} ]]; then
    FAMILY="ipv6"
    ((BASH_REMATCH[1] >= 1 && BASH_REMATCH[1] <= 128)) || die "GITLAB_PREP_SOURCE_CIDR prefix must be 1-128"
  else
    die "GITLAB_PREP_SOURCE_CIDR must be one IPv4 or IPv6 network; an unrestricted source is refused"
  fi
}

# Canonical, root-owned, non-symlink regular file under an approved directory.
checked_file() {
  local name="$1" path="$2" max_mode="$3" real dir owner mode
  [[ -n "${path}" ]] || die "${name} is required with GITLAB_PREP_TLS_MODE=provided"
  [[ ! -L "${path}" ]] || die "${name} must not be a symbolic link"
  real="$(realpath -e -- "${path}" 2>/dev/null)" || die "${name} does not exist"
  [[ -f "${real}" ]] || die "${name} must be a regular file"
  for dir in "${APPROVED_DIRS[@]}"; do
    if [[ "${real}" == "${dir}"/* ]]; then
      owner="$(stat -c '%u' -- "${real}")"
      mode="$(stat -c '%a' -- "${real}")"
      [[ "${owner}" == "0" ]] || die "${name} must be owned by root"
      ((8#${mode} & ~8#${max_mode} & 8#777)) && die "${name} mode ${mode} is wider than ${max_mode}"
      printf '%s' "${real}"
      return 0
    fi
  done
  die "${name} must be under ${APPROVED_DIRS[*]}"
}

# --- Host prerequisites ------------------------------------------------------

check_host() {
  local id version_id cpus mem_kib var_kib
  id="$(awk -F= '$1 == "ID" {gsub(/\"/, "", $2); print $2}' /etc/os-release)"
  version_id="$(awk -F= '$1 == "VERSION_ID" {gsub(/\"/, "", $2); print $2}' /etc/os-release)"
  if [[ "${id}" == "rhel" && "${version_id}" == 10* ]]; then
    result "RHEL 10.x" pass
  else
    die "this lab tool runs on RHEL 10.x only (found ${id} ${version_id})"
  fi
  if [[ "$(getenforce 2>/dev/null || true)" == "Enforcing" ]]; then
    result "SELinux enforcing" pass
  elif [[ "${OVERRIDE}" == "1" ]]; then
    log "WARNING: SELinux is not enforcing (lab override)"
  else
    result "SELinux enforcing" fail "SELinux is not enforcing"
  fi
  if [[ "$(timedatectl show -p NTPSynchronized --value 2>/dev/null || true)" == "yes" ]]; then
    result "Clock synchronized" pass
  else
    result "Clock synchronized" fail "enable chronyd and wait for synchronization"
  fi
  cpus="$(nproc)"
  mem_kib="$(awk '/^MemTotal:/ {print $2}' /proc/meminfo)"
  var_kib="$(df --output=avail -k /var | tail -n 1 | tr -d ' ')"
  verdict "4 or more CPUs" "$((cpus >= 4))" "found ${cpus}"
  verdict "8 GiB memory" "$((mem_kib >= 8 * 1024 * 1024 - 262144))" "found $((mem_kib / 1024)) MiB"
  verdict "20 GiB free under /var" "$((var_kib >= 20 * 1024 * 1024))" \
    "found $((var_kib / 1024 / 1024)) GiB"
}

# --- Install steps (idempotent) ----------------------------------------------

install_repository() {
  local repo="/etc/yum.repos.d/gitlab_gitlab-${EDITION}.repo" base
  base="https://packages.gitlab.com/gitlab/gitlab-${EDITION}"
  cat > "${repo}" <<EOF
[gitlab_gitlab-${EDITION}]
name=GitLab ${EDITION^^} (Omnia lab)
baseurl=${base}/el/10/\$basearch
repo_gpgcheck=1
gpgcheck=1
enabled=1
gpgkey=${base}/gpgkey
sslverify=1
sslcacert=/etc/pki/tls/certs/ca-bundle.crt
EOF
  chmod 0644 "${repo}"
  log "GPG-verified GitLab ${EDITION^^} repository configured"
}

install_package() {
  local installed
  installed=""
  if rpm -q "gitlab-${EDITION}" >/dev/null 2>&1; then
    installed="$(rpm -q --qf '%{VERSION}' "gitlab-${EDITION}")"
  fi
  if [[ "${installed}" == "${GL_VERSION}" ]]; then
    log "gitlab-${EDITION} ${GL_VERSION} already installed"
    return 0
  fi
  [[ -z "${installed}" || "${installed}" == 19.* ]] \
    || die "gitlab-${EDITION} ${installed} is installed; only 19.x is supported"
  dnf -y install "gitlab-${EDITION}-${GL_VERSION}"
}

install_lab_tls() {
  install -d -m 0700 -o root -g root "${SSL_DIR}"
  if [[ ! -s "${LAB_CA_KEY}" ]]; then
    openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:4096 -out "${LAB_CA_KEY}"
    openssl req -x509 -new -sha256 -days 825 -key "${LAB_CA_KEY}" -out "${LAB_CA_CRT}" \
      -subj "/CN=Omnia Lab GitLab CA" -addext "basicConstraints=critical,CA:TRUE" \
      -addext "keyUsage=critical,keyCertSign,cRLSign"
  fi
  if [[ ! -s "${KEY}" ]] || ! openssl x509 -checkend 2592000 -noout -in "${CERT}" >/dev/null 2>&1; then
    local csr
    csr="$(mktemp)"
    openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072 -out "${KEY}"
    openssl req -new -sha256 -key "${KEY}" -subj "/CN=${HOST}" -out "${csr}"
    openssl x509 -req -sha256 -days 397 -in "${csr}" -CA "${LAB_CA_CRT}" -CAkey "${LAB_CA_KEY}" \
      -CAcreateserial -out "${CERT}" -extfile <(printf '%s\n' \
        "subjectAltName=${SAN_KIND}:${HOST}" "extendedKeyUsage=serverAuth" "basicConstraints=CA:FALSE")
    rm -f "${csr}"
  fi
  chmod 0600 "${LAB_CA_KEY}" "${KEY}"
  chmod 0644 "${LAB_CA_CRT}" "${CERT}"
  log "Lab-only CA (RSA 4096) and server certificate (RSA 3072, SHA-256) in ${SSL_DIR}"
}

install_provided_tls() {
  install -d -m 0700 -o root -g root "${SSL_DIR}"
  [[ "${CERT}" == "${SSL_DIR}/${HOST}.crt" ]] || install -m 0644 -o root -g root "${CERT}" "${SSL_DIR}/${HOST}.crt"
  [[ "${KEY}" == "${SSL_DIR}/${HOST}.key" ]] || install -m 0600 -o root -g root "${KEY}" "${SSL_DIR}/${HOST}.key"
  CERT="${SSL_DIR}/${HOST}.crt"
  KEY="${SSL_DIR}/${HOST}.key"
}

ensure_runsvdir() {
  if ! systemctl is-enabled --quiet gitlab-runsvdir.service; then
    log "Enabling gitlab-runsvdir.service"
    systemctl enable gitlab-runsvdir.service
  fi
  if ! systemctl is-active --quiet gitlab-runsvdir.service; then
    log "Starting gitlab-runsvdir.service"
    systemctl start gitlab-runsvdir.service
  fi
}

configure_gitlab() {
  local block tmp
  block="$(cat <<EOF
${BEGIN_MARK}
external_url '${URL%/}'
letsencrypt['enable'] = false
nginx['listen_port'] = ${PORT}
nginx['listen_https'] = true
nginx['redirect_http_to_https'] = false
nginx['ssl_certificate'] = '${CERT}'
nginx['ssl_certificate_key'] = '${KEY}'
nginx['ssl_protocols'] = 'TLSv1.2 TLSv1.3'
nginx['ssl_ciphers'] = '${CIPHERS}'
nginx['ssl_prefer_server_ciphers'] = 'on'
nginx['hsts_max_age'] = ${HSTS_MAX_AGE}
${END_MARK}
EOF
)"
  tmp="$(mktemp)"
  if [[ -f "${GITLAB_RB}" ]]; then
    sed "/^${BEGIN_MARK//\//\\/}\$/,/^${END_MARK}\$/d" "${GITLAB_RB}" > "${tmp}"
  fi
  printf '%s\n' "${block}" >> "${tmp}"
  install -m 0600 -o root -g root "${tmp}" "${GITLAB_RB}"
  rm -f "${tmp}"
  ensure_runsvdir
  gitlab-ctl reconfigure >/dev/null
  log "GitLab configured for HTTPS only (TLS 1.2+, HSTS)"
}

configure_firewall() {
  local rule="rule family=${FAMILY} source address=${SOURCE_CIDR} port port=${PORT} protocol=tcp accept"
  if [[ "${OVERRIDE}" == "1" ]] && ! systemctl is-active --quiet firewalld; then
    log "WARNING: firewalld is not active (lab override); HTTPS is not source-restricted"
    return 0
  fi
  systemctl is-active --quiet firewalld || die "firewalld must be active"
  firewall-cmd --permanent --remove-service=https >/dev/null 2>&1 || true
  firewall-cmd --permanent --remove-port="${PORT}/tcp" >/dev/null 2>&1 || true
  firewall-cmd --permanent --query-rich-rule="${rule}" >/dev/null 2>&1 \
    || firewall-cmd --permanent --add-rich-rule="${rule}" >/dev/null
  firewall-cmd --reload >/dev/null
  log "HTTPS allowed only from ${SOURCE_CIDR}"
}

# --- GitLab group, automation user and token (gitlab-rails runner) ----------

# Ruby body; the validated inputs are prepended as constants by identity_script.
# Status lines go to stderr; a new token goes to stdout as one OMNIA_PAT= line.
read -r -d '' IDENTITY_RUBY <<'RUBY' || true
SCOPES = %w[api write_repository].freeze
$failures = 0

def say(line)
  warn("[gitlab-prep] #{line}")
end

def fail!(line)
  abort("[gitlab-prep] ERROR: #{line}")
end

def verdict(label, passed, detail)
  if passed
    say("PASS  #{label}")
  else
    say("FAIL  #{label}: #{detail}")
    $failures += 1
  end
end

def owner?(group, user)
  group.present? && user.present? && group.member?(user, Gitlab::Access::OWNER)
end

def valid_token?(token)
  token.present? && token.scopes.map(&:to_s).sort == SCOPES.sort && token.expires_at.present?
end

user = User.find_by_username(USERNAME)
group = Group.find_by_full_path(GROUP_PATH)
active = user ? user.personal_access_tokens.active.where(name: TOKEN_NAME).order(:expires_at).to_a : []

if MODE == 'check'
  verdict("Automation user #{USERNAME}", user.present? && user.active? && !user.admin?,
          'missing, blocked or an administrator')
  verdict("Private group #{GROUP_PATH}", group.present? && group.private?, 'missing or not private')
  verdict("#{USERNAME} is Owner of #{GROUP_PATH}", owner?(group, user), 'membership missing or below Owner')
  verdict("Active token #{TOKEN_NAME} (api, write_repository, expiry)", valid_token?(active.last),
          'missing, expired, revoked or with other scopes')
  say("Token #{TOKEN_NAME} expires on #{active.last.expires_at}") if active.last
  exit($failures.zero? ? 0 : 2)
end

admin = User.find_by_username('root')
admin = User.where(admin: true, state: 'active').order(:id).first unless admin&.active? && admin.admin?
fail!('no active GitLab administrator account was found') unless admin
organization = Organizations::Organization.default_organization || Organizations::Organization.order(:id).first
fail!('no GitLab organization was found') unless organization

if user
  fail!("#{USERNAME} is blocked; unblock it or choose another GITLAB_PREP_AUTOMATION_USER") unless user.active?
  fail!("#{USERNAME} is an administrator; use a non-admin automation account") if user.admin?
  say("Reusing automation user #{USERNAME}")
else
  response = Users::CreateService.new(
    admin,
    name: 'Omnia Build Stream automation', username: USERNAME, email: EMAIL,
    force_random_password: true, skip_confirmation: true, organization_id: organization.id
  ).execute
  fail!("creating user #{USERNAME} failed: #{response.message}") unless response.success?
  user = response.payload[:user]
  say("Created automation user #{USERNAME} (random password, never stored or shown)")
end

if group
  say("Reusing group #{GROUP_PATH}")
else
  response = Groups::CreateService.new(
    admin,
    name: GROUP_PATH, path: GROUP_PATH, visibility_level: Gitlab::VisibilityLevel::PRIVATE,
    organization_id: organization.id
  ).execute
  unless response.success?
    errors = response.payload[:group]&.errors&.full_messages&.to_sentence
    fail!("creating group #{GROUP_PATH} failed: #{errors.presence || response.message}")
  end
  group = response.payload[:group]
  say("Created private group #{GROUP_PATH}")
end

unless owner?(group, user)
  group.add_owner(user)
  fail!("could not make #{USERNAME} Owner of #{GROUP_PATH}") unless owner?(group.reset, user)
  say("Granted #{USERNAME} the Owner role on #{GROUP_PATH}")
end

if active.any? && !ROTATE
  say("Kept active token #{TOKEN_NAME} (expires #{active.last.expires_at}). GitLab cannot show its value " \
      'again; set GITLAB_PREP_ROTATE_TOKEN=1 to issue a new one.')
  exit(0)
end

response = PersonalAccessTokens::CreateService.new(
  current_user: user, target_user: user, organization_id: organization.id,
  params: { name: TOKEN_NAME, scopes: SCOPES, expires_at: Date.current + TOKEN_DAYS,
            description: 'Omnia Build Stream external GitLab automation' }
).execute
fail!("creating token #{TOKEN_NAME} failed: #{response.message}") unless response.success?
token = response.payload[:personal_access_token]
$stdout.puts("OMNIA_PAT=#{token.token}")
$stdout.flush
active.each(&:revoke!)
say("Revoked #{active.size} previous #{TOKEN_NAME} token(s)") if active.any?
say("Created token #{TOKEN_NAME} (api, write_repository) expiring on #{token.expires_at}")
RUBY

# identity_script <check|apply> <path>: write the runner script (no secret in it).
identity_script() {
  {
    printf '# frozen_string_literal: true\n'
    printf "MODE = '%s'\nGROUP_PATH = '%s'\nUSERNAME = '%s'\nEMAIL = '%s'\n" \
      "$1" "${GROUP}" "${AUTOMATION_USER}" "${AUTOMATION_EMAIL}"
    printf "TOKEN_NAME = '%s'\nTOKEN_DAYS = %d\nROTATE = %s\n" \
      "${TOKEN_NAME}" "${TOKEN_DAYS}" "$([[ "${ROTATE}" == "1" ]] && echo true || echo false)"
    printf '%s\n' "${IDENTITY_RUBY}"
  } > "$2"
}

# run_identity <check|apply>; the runner executes as the GitLab service user,
# so the script lives in a traversable directory and holds no secret.
run_identity() {
  local mode="$1" workdir script token_tmp rc=0
  [[ -x "${GITLAB_RAILS}" ]] || die "${GITLAB_RAILS} not found; install GitLab first"
  ensure_runsvdir
  workdir="$(mktemp -d)"
  chmod 0711 "${workdir}"
  script="${workdir}/omnia_identity.rb"
  identity_script "${mode}" "${script}"
  chmod 0644 "${script}"
  if [[ "${mode}" == "check" ]]; then
    "${GITLAB_RAILS}" runner "${script}" >/dev/null || rc=$?
    rm -rf "${workdir}"
    verdict "GitLab group, automation user and token" "$((rc == 0))" "see the FAIL lines above"
    return 0
  fi
  [[ ! -e "${TOKEN_FILE}" && ! -L "${TOKEN_FILE}" ]] \
    || die "${TOKEN_FILE} already exists; import it into the Omnia credential vault, remove it, and rerun"
  token_tmp="$(mktemp "${TOKEN_FILE}.XXXXXX")"
  "${GITLAB_RAILS}" runner "${script}" | sed -n 's/^OMNIA_PAT=//p' > "${token_tmp}" || rc=$?
  rm -rf "${workdir}"
  if ((rc != 0)); then
    rm -f "${token_tmp}"
    die "GitLab group, automation user or token setup failed (see above)"
  fi
  if [[ -s "${token_tmp}" ]]; then
    [[ "$(wc -l < "${token_tmp}")" == 1 ]] || { rm -f "${token_tmp}"; die "unexpected token output"; }
    chmod 0600 "${token_tmp}"
    mv -T -- "${token_tmp}" "${TOKEN_FILE}"
    TOKEN_WRITTEN=1
    log "New token written to ${TOKEN_FILE} (root:0600); its value is not printed"
  else
    rm -f "${token_tmp}"
  fi
}

# --- Read-only audit ---------------------------------------------------------

audit() {
  local installed headers rule
  installed=""
  if rpm -q "gitlab-${EDITION}" >/dev/null 2>&1; then
    installed="$(rpm -q --qf '%{VERSION}' "gitlab-${EDITION}")"
  fi
  verdict "gitlab-${EDITION} ${GL_VERSION}" "$([[ "${installed}" == "${GL_VERSION}" ]] && echo 1)" \
    "installed: ${installed:-none}"
  verdict "Managed gitlab.rb settings" "$(grep -qxF "${BEGIN_MARK}" "${GITLAB_RB}" 2>/dev/null \
    && echo 1)" "run the install action"
  verdict "Private key root-only" "$([[ "$(stat -c '%u %a' "${KEY}" 2>/dev/null)" == "0 600" ]] \
    && echo 1)" "${KEY} must be root:0600"
  rule="rule family=${FAMILY} source address=${SOURCE_CIDR} port port=${PORT} protocol=tcp accept"
  if firewall-cmd --query-rich-rule="${rule}" >/dev/null 2>&1 \
      && ! firewall-cmd --query-service=https >/dev/null 2>&1; then
    result "HTTPS source-restricted" pass
  elif [[ "${OVERRIDE}" == "1" ]]; then
    log "WARNING: HTTPS is not source-restricted (lab override)"
  else
    result "HTTPS source-restricted" fail "expected only ${SOURCE_CIDR} on port ${PORT}"
  fi
  local retries=3
  [[ "${ACTION}" == "install" ]] && retries=18
  if headers="$(curl -fsS --retry "${retries}" --retry-delay 10 --retry-all-errors --cacert "${CA}" \
      -D - -o /dev/null "${URL%/}/-/health" 2>/dev/null)"; then
    result "Health over verified TLS" pass
    verdict "HSTS header" "$(grep -qi '^strict-transport-security:' <<<"${headers}" && echo 1)" \
      "Strict-Transport-Security is missing"
  else
    result "Health over verified TLS" fail "GitLab did not answer over HTTPS with ${CA}"
  fi
  if curl -fsS --cacert "${CA}" --tlsv1.0 --tls-max 1.0 -o /dev/null "${URL%/}/-/health" 2>/dev/null; then
    result "TLS 1.0 refused" fail "TLS 1.0 was accepted"
  else
    result "TLS 1.0 refused" pass
  fi
}

handoff() {
  local token_line="kept the existing active token (set GITLAB_PREP_ROTATE_TOKEN=1 for a new one)"
  ((TOKEN_WRITTEN == 1)) && token_line="new value in ${TOKEN_FILE} (root:0600)"
  [[ "${ACTION}" == "check" ]] && token_line="not changed (check)"
  cat <<EOF
[gitlab-prep] ---------------------------------------------------------------
[gitlab-prep] Lab GitLab ready for Build Stream (no secret is printed here).
[gitlab-prep]   gitlab_external_url      : ${URL%/}
[gitlab-prep]   gitlab_project_namespace : ${GROUP}
[gitlab-prep]   gitlab_ca_cert_path      : copy ${CA} to the OIM (root:0644)
[gitlab-prep]   GitLab server            : ${EDITION^^} ${GL_VERSION} (oim Runner mode needs 19.x)
[gitlab-prep]   Automation account       : ${AUTOMATION_USER} (Owner of ${GROUP}, not an administrator)
[gitlab-prep]   gitlab_api_token         : ${token_line}
[gitlab-prep]                              scopes api and write_repository, ${TOKEN_DAYS}-day expiry
[gitlab-prep] Next steps on the OIM:
[gitlab-prep]   - enter the token at the hidden gitlab_api_token prompt of the Build Stream
[gitlab-prep]     credential step, then delete ${TOKEN_FILE} on this host
[gitlab-prep]   - gitlab_runner_mode external: an online project Runner with the configured
[gitlab-prep]     gitlab_runner_tags that reaches the BSM HTTPS endpoint
[gitlab-prep]   - gitlab_runner_mode oim: HTTPS from ${SOURCE_CIDR} (the OIM) to this host and
[gitlab-prep]     egress from the OIM to the Alpine package repository
[gitlab-prep] ---------------------------------------------------------------
EOF
}

main() {
  (($# == 0)) || die "command-line configuration is not accepted; use the GITLAB_PREP_* variables"
  # Allow root in CI for automated testing; production use requires non-root
  [[ "${CI:-}" == "true" ]] || ((EUID == 0)) || die "run as root"
  read_inputs
  check_host
  if [[ "${ACTION}" == "install" ]]; then
    ((FAILURES == 0)) || die "${FAILURES} host prerequisite(s) failed; nothing was changed"
    install_repository
    install_package
    if [[ "${TLS_MODE}" == "lab" ]]; then install_lab_tls; else install_provided_tls; fi
    configure_gitlab
    configure_firewall
  fi
  audit
  ((FAILURES == 0)) || die "${FAILURES} prerequisite(s) failed"
  if [[ "${ACTION}" == "check" ]]; then run_identity check; else run_identity apply; fi
  ((FAILURES == 0)) || die "${FAILURES} prerequisite(s) failed"
  handoff
}

main "$@"
