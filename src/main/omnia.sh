#!/bin/bash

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

# =============================================================================
# omnia.sh — Omnia Infrastructure Manager (OIM) CLI
# =============================================================================
#
# Prerequisites:
#   1. For a first-time install, edit src/main/omnia.env with your settings
#   2. Run: ./omnia.sh --setup-venv   (one-time Python + Ansible setup)
#
# During setup, this script:
#   - Installs omnia.env to /etc/omnia/omnia.env on the first run
#   - Preserves /etc/omnia/omnia.env on subsequent runs
#   - Creates /etc/profile.d/omnia-env.sh so all new shells auto-load vars
#   - Creates venv, installs deps, copies domain input files
#
# After setup, environment variables are available system-wide.
# New login shells load them automatically.

# For immediate use in the current shell:
#   source /opt/omnia/activate-omnia.sh
# =============================================================================

set -euo pipefail

# ─────────────────────────────────────────────────────────────────────────────
# Constants
# ─────────────────────────────────────────────────────────────────────────────
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
readonly SCRIPT_DIR
SRC_DIR="$(dirname "$SCRIPT_DIR")"
readonly SRC_DIR
REPO_ROOT="$(dirname "$SRC_DIR")"
readonly REPO_ROOT

# Color definitions
readonly RED='\033[0;31m'
readonly GREEN='\033[0;32m'
readonly BLUE='\033[0;34m'
readonly YELLOW='\033[0;33m'
readonly DIM='\033[2m'
readonly NC='\033[0m'

# Omnia release metadata
readonly OMNIA_RELEASE="2.3.0.0"

# Reserved Podman internal subnets — must not overlap with admin or IPoIB networks.
# The IPv4 subnet is Podman's built-in default; the IPv6 subnet is added by Omnia
# when dual-stack is enabled.  Both are host-local (podman0 bridge) and never
# appear on the wire, but a collision with the admin network causes routing
# ambiguity that silently breaks container or cluster connectivity.
readonly PODMAN_IPV4_SUBNET="10.88.0.0/16"
readonly PODMAN_IPV6_SUBNET="fd00:88::/64"

# Known domain directories (each must provide domain-init.sh)
# Cleanup order: reverse of dependency (telemetry depends on orchestrator, orchestrator depends on discovery)
readonly DOMAINS=(
    "telemetry"
    "orchestrator"
    "discovery"
    "image_build_manager"
    "repo_manager"
    "build_stream"
    "utils"
)

# Core infrastructure domain prepare order for --prepare-base
# Only these three domains are prepared by --prepare-base
readonly PREPARE_ORDER=(
    "repo_manager"          # First: Pulp server for package repos
    "image_build_manager"   # Second: MinIO + Registry for image building
    "orchestrator"          # Third: OpenLDAP, functional groups, credential management
)

# Lifecycle phases to run for each base domain (in order). Repo Manager uses
# precheck for its validation phase; the other base domains use validate.
readonly LIFECYCLE_PHASES=(
    "validate"      # Validate input configuration
    "credentials"   # Collect and encrypt credentials
    "prepare"       # Deploy infrastructure
)

# Variables owned by omnia.env. Clear these before loading the selected file so
# values removed from a config cannot leak in from a previously sourced shell.
readonly OMNIA_ENV_VARIABLES=(
    SYSTEM_ADMIN_NIC_IPV4
    SYSTEM_ADMIN_NIC_IPV6
    OMNIA_DATA_PATH
    OMNIA_PROJECT_NAME
    SYSTEM_HOSTNAME
    SYSTEM_DOMAIN_NAME
    OMNIA_VENV_PATH
    OMNIA_VERSION
    CATALOG_FILE_PATH
    IMAGE_BUILD_MANAGER_DATA_PATH
    REPO_MANAGER_DATA_PATH
    DISCOVERY_DATA_PATH
    ORCHESTRATOR_DATA_PATH
    TELEMETRY_DATA_PATH
    BUILD_STREAM_DATA_PATH
)

# ─────────────────────────────────────────────────────────────────────────────
# Environment Loading
# ─────────────────────────────────────────────────────────────────────────────
source_omnia_env() {
    local env_file="$1"
    local variable
    local allexport_was_set=false

    if [[ "$-" == *a* ]]; then
        allexport_was_set=true
    fi

    for variable in "${OMNIA_ENV_VARIABLES[@]}"; do
        unset -v "$variable"
    done

    set -a
    # shellcheck disable=SC1090
    . "$env_file"
    if [ "$allexport_was_set" = false ]; then
        set +a
    fi

    ACTIVE_ENV_FILE="$env_file"
}

load_env() {
    # Apply defaults for optional variables
    OMNIA_DATA_PATH="${OMNIA_DATA_PATH:-/opt/omnia}"
    OMNIA_PROJECT_NAME="${OMNIA_PROJECT_NAME:-project_default}"
    OMNIA_VENV_PATH="${OMNIA_VENV_PATH:-$OMNIA_DATA_PATH/venv}"
    SYSTEM_HOSTNAME="${SYSTEM_HOSTNAME:-oim}"
    SYSTEM_DOMAIN_NAME="${SYSTEM_DOMAIN_NAME:-omnia.cluster}"

    # Early path safety: refuse values that resolve to protected system
    # directories.  This catches mis-set env files before any operation
    # attempts to read, write, or delete under these paths (CWE-22/CWE-78).
    local _path _resolved
    for _path in "$OMNIA_DATA_PATH" "$OMNIA_VENV_PATH"; do
        _resolved="$(/usr/bin/realpath -m -- "$_path" 2>/dev/null)" || _resolved="$_path"
        if [[ "$_resolved" =~ ^(/|/boot|/dev|/etc|/home|/media|/mnt|/proc|/root|/run|/srv|/sys|/tmp|/usr|/var)$ ]]; then
            echo -e "${RED}ERROR: Refusing unsafe path '${_path}' (resolves to '${_resolved}'). Check omnia.env.${NC}" >&2
            exit 1
        fi
        if [ -L "$_path" ]; then
            echo -e "${RED}ERROR: Path '${_path}' is a symbolic link. Omnia paths must not be symlinks.${NC}" >&2
            exit 1
        fi
    done

    # Derive the OIM FQDN from hostname and domain for dual-stack URL construction.
    # Downstream domains use this as the canonical service hostname in URLs,
    # TLS certificates, and DNS records instead of raw IP addresses.
    SYSTEM_OIM_HOSTNAME="${SYSTEM_HOSTNAME}.${SYSTEM_DOMAIN_NAME}"

    export OMNIA_DATA_PATH OMNIA_PROJECT_NAME OMNIA_VENV_PATH
    export SYSTEM_HOSTNAME SYSTEM_DOMAIN_NAME SYSTEM_OIM_HOSTNAME
    export SYSTEM_ADMIN_NIC_IPV6="${SYSTEM_ADMIN_NIC_IPV6:-}"
}

# --- Podman IPv6 network helpers ---------------------------------------------------
# The default Podman network counts as IPv6-enabled only when it carries an IPv6 subnet,
# whoever added it. The ipv6_enabled flag alone does not count, so a network that has the
# flag but no subnet is prompted for and repaired by setup instead of being skipped. One
# check serves detection, the removal advisory and the setup summary.
podman_ipv6_present() {
    podman network inspect podman 2>/dev/null | python3 -c "
import sys, json
data = json.load(sys.stdin)[0]
print(any(':' in s.get('subnet', '') for s in data.get('subnets', [])))" 2>/dev/null || echo "False"
}

# True when the network has the ipv6_enabled flag; used only to word the prompt note.
podman_ipv6_flag_set() {
    podman network inspect podman 2>/dev/null | python3 -c "
import sys, json
data = json.load(sys.stdin)[0]
print(bool(data.get('ipv6_enabled', False)))" 2>/dev/null || echo "False"
}

podman_ipv6_subnet() {
    podman network inspect podman 2>/dev/null | python3 -c "
import sys, json
data = json.load(sys.stdin)[0]
for s in data.get('subnets', []):
    if ':' in s.get('subnet', ''):
        print(s.get('subnet', ''))
        break
" 2>/dev/null || echo "unknown"
}

podman_ipv6_add_subnet() {
    python3 - "${PODMAN_NETWORK_CONF:-/etc/containers/networks/podman.json}" "${PODMAN_IPV6_SUBNET}" <<'PYEOF'
import json, sys, pathlib, ipaddress
conf_path = pathlib.Path(sys.argv[1])
ipv6_subnet = sys.argv[2]                           # e.g. "fd00:88::/64"
ipv6_gateway = str(ipaddress.ip_network(ipv6_subnet, strict=False).network_address + 1)
if conf_path.exists():
    cfg = json.loads(conf_path.read_text())
else:
    # Inspect the live network to get current settings
    import subprocess
    out = subprocess.check_output(["podman", "network", "inspect", "podman"], text=True)
    cfg = json.loads(out)[0]
# Add IPv6 subnet if not already present
has_ipv6_subnet = any(":" in s.get("subnet", "") for s in cfg.get("subnets", []))
if not has_ipv6_subnet:
    cfg.setdefault("subnets", []).append({
        "subnet": ipv6_subnet,
        "gateway": ipv6_gateway
    })
cfg["ipv6_enabled"] = True
# Remove runtime-only keys that are not valid in the config file
for key in ("created", "containers"):
    cfg.pop(key, None)
conf_path.parent.mkdir(parents=True, exist_ok=True)
conf_path.write_text(json.dumps(cfg, indent=5) + "\n")
print("Podman network config updated:", conf_path)
PYEOF
}

# Sets PODMAN_IPV6_STATE to: unchanged (already enabled), enabled, declined or
# skipped-noninteractive. Only an operator answering on a terminal can enable IPv6;
# a closed or non-terminal stdin never counts as consent.
podman_ipv6_prompt_and_enable() {
    PODMAN_IPV6_STATE="unchanged"
    if [ "$(podman_ipv6_present)" = "True" ]; then
        return 0
    fi
    if [ "$(podman_ipv6_flag_set)" = "True" ]; then
        echo -e "  ${YELLOW}NOTE: IPv6 address configured (${SYSTEM_ADMIN_NIC_IPV6}). The default Podman network"
        echo -e "  has ipv6_enabled set but no IPv6 subnet, so containers cannot get IPv6 addresses yet."
        echo -e "  Omnia needs to add an IPv6 subnet (${PODMAN_IPV6_SUBNET}) to the default Podman network"
        echo -e "  so that published container ports are reachable over both IPv4 and IPv6."
        echo -e "  Existing IPv4 networking is preserved."
    else
        echo -e "  ${YELLOW}NOTE: IPv6 address configured (${SYSTEM_ADMIN_NIC_IPV6}) but the default Podman"
        echo -e "  network does not have IPv6 enabled. Omnia needs to add an IPv6 subnet (${PODMAN_IPV6_SUBNET})"
        echo -e "  to the default Podman network so that published container ports are reachable"
        echo -e "  over both IPv4 and IPv6. Existing IPv4 networking is preserved."
    fi
    echo -e "  WARNING: enabling IPv6 on the container network enables global IPv6 forwarding"
    echo -e "  (net.ipv6.conf.all.forwarding=1) on this host and changes Router Advertisement"
    echo -e "  acceptance on its interfaces, which can drop a Router Advertisement-learned IPv6"
    echo -e "  default route. Omnia does not verify routes or firewall rules; check them manually."
    echo -e "  Existing containers must be redeployed before they receive IPv6.${NC}"
    echo ""
    local _podman_ipv6_confirm=""
    if [ ! -t 0 ] || ! read -r -p "  Enable IPv6 on the default Podman network? [y/N]: " _podman_ipv6_confirm; then
        PODMAN_IPV6_STATE="skipped-noninteractive"
        echo ""
        echo -e "  ${YELLOW}INFO: no terminal answer is available (non-interactive run); the Podman network was not changed.${NC}"
        return 0
    fi
    if [[ "${_podman_ipv6_confirm}" =~ ^[Yy]$ ]]; then
        echo -e "  ${YELLOW}Enabling IPv6 on default Podman network...${NC}"
        podman_ipv6_add_subnet
        PODMAN_IPV6_STATE="enabled"
    else
        PODMAN_IPV6_STATE="declined"
        echo -e "  ${YELLOW}Skipped: Podman IPv6 subnet not added. Containers will not be reachable over IPv6.${NC}"
    fi
}

# --- OIM IPv6 class check -----------------------------------------------------------
# Usage: oim_ipv6_class_check <address>
# Prints "OK:<canonical form>", or "INVALID:<message>" / "REJECTED:<message>". Only global
# unicast (2000::/3) and unique-local (fc00::/7) addresses are accepted (ER-MAIN-002 FR-1.1);
# every other range, including link-local, loopback, multicast, unspecified, IPv4-mapped,
# site-local (fec0::/10) and IETF-reserved blocks, is rejected.
oim_ipv6_class_check() {
    python3 - "$1" <<'PYEOF'
import ipaddress
import sys

raw = sys.argv[1]
ONLY = "only global unicast and unique-local addresses are accepted"
try:
    addr = ipaddress.ip_address(raw)
except ValueError:
    print(f"INVALID:SYSTEM_ADMIN_NIC_IPV6 ({raw}) is not a valid IPv6 address")
    sys.exit(0)
if not isinstance(addr, ipaddress.IPv6Address):
    print(f"INVALID:SYSTEM_ADMIN_NIC_IPV6 ({raw}) is not an IPv6 address")
    sys.exit(0)
for kind, rejected in (("a link-local address", addr.is_link_local),
                       ("a loopback address", addr.is_loopback),
                       ("a multicast address", addr.is_multicast),
                       ("the unspecified address", addr.is_unspecified),
                       ("an IPv4-mapped address", addr.ipv4_mapped is not None)):
    if rejected:
        print(f"REJECTED:SYSTEM_ADMIN_NIC_IPV6 ({raw}) is {kind} — {ONLY}")
        sys.exit(0)
if not (addr in ipaddress.ip_network("2000::/3") or addr in ipaddress.ip_network("fc00::/7")):
    print(f"REJECTED:SYSTEM_ADMIN_NIC_IPV6 ({raw}) is outside the global unicast (2000::/3) "
          f"and unique-local (fc00::/7) ranges — {ONLY}")
    sys.exit(0)
print(f"OK:{addr}")
PYEOF
}

# --- OIM /etc/hosts check -----------------------------------------------------------
# Usage: oim_hosts_check <hosts_file> <marker> <fqdn> <ipv4> [<ipv6>]
# Prints "OK[:v4_match[,v6_match]]" or "CONFLICT" followed by one line per conflicting entry.
# An unmarked line that names the canonical name matches when its address equals a declared
# address (IPv6 compared in canonical form, so FD00::150 equals fd00::150) and the canonical
# name is its first name; a missing or extra short-hostname alias is not a conflict. It is a
# conflict when the address is not declared, or when a declared address lists the canonical
# name only as a later alias of a different first name. Omnia-marked lines are ignored here.
oim_hosts_check() {
    python3 - "$@" <<'PYEOF'
import ipaddress
import sys

hosts_file, marker, fqdn, expected_v4 = sys.argv[1:5]
expected_v6 = sys.argv[5] if len(sys.argv) > 5 else ""


def canonical(address):
    """Return the canonical text of an IP address, or the input when it is not one."""
    try:
        return str(ipaddress.ip_address(address.split("%", 1)[0]))
    except ValueError:
        return address


declared = {canonical(expected_v4): "v4"}
if expected_v6:
    declared[canonical(expected_v6)] = "v6"
expected_text = expected_v4 + (f" or {expected_v6}" if expected_v6 else "")
wanted = fqdn.lower()

try:
    with open(hosts_file, encoding="utf-8") as hosts:
        lines = hosts.readlines()
except FileNotFoundError:
    print("OK")
    sys.exit(0)

conflicts = []
matching = set()
for number, raw in enumerate(lines, 1):
    if marker in raw:
        continue  # Omnia-managed: replaced on every run
    parts = raw.split("#", 1)[0].split()
    if len(parts) < 2:
        continue
    names = [name.lower() for name in parts[1:]]
    if wanted not in names:
        continue
    shown = raw.rstrip()
    kind = declared.get(canonical(parts[0]))
    if kind is None:
        conflicts.append(f"  line {number}: {shown}  (maps {fqdn} to {parts[0]}, expected {expected_text})")
    elif names[0] != wanted:
        conflicts.append(f"  line {number}: {shown}  (lists {fqdn} only as a later alias after "
                         f"{parts[1]}; the canonical name must come first)")
    else:
        matching.add(kind)

if conflicts:
    print("CONFLICT")
    print("\n".join(conflicts))
else:
    print("OK:" + ",".join(f"{kind}_match" for kind in ("v4", "v6") if kind in matching))
PYEOF
}

validate_env() {
    local errors=0
    local warnings=0
    local env_file="${ACTIVE_ENV_FILE:-/etc/omnia/omnia.env}"

    # --- Required env vars ---
    if [ -z "${SYSTEM_ADMIN_NIC_IPV4:-}" ]; then
        echo -e "${RED}ERROR: SYSTEM_ADMIN_NIC_IPV4 is not set${NC}"
        echo -e "${YELLOW}  export SYSTEM_ADMIN_NIC_IPV4=<your_admin_nic_ip>${NC}"
        errors=$((errors + 1))
    fi

    if [ -z "${SYSTEM_HOSTNAME:-}" ]; then
        echo -e "${RED}ERROR: SYSTEM_HOSTNAME is not set${NC}"
        echo -e "${YELLOW}  export SYSTEM_HOSTNAME=oim${NC}"
        errors=$((errors + 1))
    fi

    if [ -z "${SYSTEM_DOMAIN_NAME:-}" ]; then
        echo -e "${RED}ERROR: SYSTEM_DOMAIN_NAME is not set${NC}"
        echo -e "${YELLOW}  export SYSTEM_DOMAIN_NAME=omnia.cluster${NC}"
        errors=$((errors + 1))
    fi

    if [ "$errors" -gt 0 ]; then
        echo -e "${YELLOW}Set the required variables in ${env_file} and re-run ./omnia.sh --setup-venv${NC}"
        echo -e "${YELLOW}Or export them manually:  export SYSTEM_ADMIN_NIC_IPV4=<ip>${NC}"
        exit 1
    fi

    export SYSTEM_ADMIN_NIC_IPV4

    # --- Validate hostname matches system (hostname -s) ---
    local actual_hostname
    actual_hostname="$(hostname -s 2>/dev/null || hostname 2>/dev/null)"
    if [ -n "$actual_hostname" ] && [ "$actual_hostname" != "$SYSTEM_HOSTNAME" ]; then
        echo -e "${RED}ERROR: SYSTEM_HOSTNAME (${SYSTEM_HOSTNAME}) does not match actual hostname (${actual_hostname})${NC}"
        echo -e "${YELLOW}  Fix the installed configuration: update SYSTEM_HOSTNAME in ${env_file}, then re-run ./omnia.sh -s${NC}"
        if [ "$env_file" = "$SYSTEM_ENV_FILE" ]; then
            echo -e "${YELLOW}  If you corrected ${SCRIPT_DIR}/omnia.env instead, apply it with:${NC}"
            echo -e "${YELLOW}    ./omnia.sh -s --force-env${NC}"
            echo -e "${YELLOW}  Note: --force-env replaces all values in ${SYSTEM_ENV_FILE} with the repository file.${NC}"
        fi
        echo -e "${YELLOW}  Or:  hostnamectl set-hostname ${SYSTEM_HOSTNAME}${NC}"
        errors=$((errors + 1))
    fi

    # --- Validate domain matches system (hostname -d) ---
    local actual_domain
    actual_domain="$(hostname -d 2>/dev/null || true)"
    if [ -n "$actual_domain" ] && [ "$actual_domain" != "$SYSTEM_DOMAIN_NAME" ]; then
        echo -e "${YELLOW}WARNING: SYSTEM_DOMAIN_NAME (${SYSTEM_DOMAIN_NAME}) does not match system domain (${actual_domain})${NC}"
        echo -e "${YELLOW}  Fix: update SYSTEM_DOMAIN_NAME in ${env_file}${NC}"
        echo -e "${YELLOW}  Or:  hostnamectl set-hostname ${SYSTEM_HOSTNAME}.${SYSTEM_DOMAIN_NAME}${NC}"
        warnings=$((warnings + 1))
    fi

    # --- Validate canonical OIM hostname is a valid DNS name (RFC 1123) ---
    local _dns_error
    _dns_error=$(python3 - "${SYSTEM_OIM_HOSTNAME}" <<'PYEOF'
import re, sys
fqdn = sys.argv[1]
if len(fqdn) > 253:
    print(f"canonical hostname '{fqdn}' exceeds 253 characters ({len(fqdn)})")
    sys.exit(0)
label_re = re.compile(r'^[a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?$')
for label in fqdn.split('.'):
    if not label:
        print(f"canonical hostname '{fqdn}' contains an empty label")
        sys.exit(0)
    if not label_re.match(label):
        print(f"canonical hostname '{fqdn}' contains invalid DNS label '{label}' — labels must contain only letters, digits and hyphens (RFC 1123)")
        sys.exit(0)
PYEOF
    )
    if [ -n "$_dns_error" ]; then
        echo -e "${RED}ERROR: ${_dns_error}${NC}"
        echo -e "${YELLOW}  SYSTEM_OIM_HOSTNAME is derived from SYSTEM_HOSTNAME and SYSTEM_DOMAIN_NAME${NC}"
        echo -e "${YELLOW}  Fix: update SYSTEM_HOSTNAME or SYSTEM_DOMAIN_NAME in ${env_file}${NC}"
        errors=$((errors + 1))
    fi

    # --- Validate admin IP is assigned to a local interface ---
    local all_ips
    all_ips="$(hostname -I 2>/dev/null || ip -4 addr show | grep -oP '(?<=inet\s)\d+\.\d+\.\d+\.\d+' 2>/dev/null || true)"
    if [ -n "$all_ips" ]; then
        local ip_found=false
        for ip in $all_ips; do
            if [ "$ip" = "$SYSTEM_ADMIN_NIC_IPV4" ]; then
                ip_found=true
                break
            fi
        done
        if [ "$ip_found" = false ]; then
            echo -e "${RED}ERROR: SYSTEM_ADMIN_NIC_IPV4 (${SYSTEM_ADMIN_NIC_IPV4}) is not assigned to any local interface${NC}"
            echo -e "${YELLOW}  Available IPs: ${all_ips}${NC}"
            echo -e "${YELLOW}  Fix: update SYSTEM_ADMIN_NIC_IPV4 in ${env_file}${NC}"
            errors=$((errors + 1))
        fi
    fi

    # --- Validate and normalize admin IPv6 (syntax, class, canonical form, interface) ---
    if [ -n "${SYSTEM_ADMIN_NIC_IPV6:-}" ]; then
        # Step 1: Parse, validate class, and normalize to canonical (RFC 5952) form.
        # Accepted: global unicast and unique-local.
        # Rejected: link-local, loopback, multicast, unspecified, IPv4-mapped.
        local _ipv6_result
        _ipv6_result=$(oim_ipv6_class_check "${SYSTEM_ADMIN_NIC_IPV6}")
        local _ipv6_status="${_ipv6_result%%:*}"
        local _ipv6_msg="${_ipv6_result#*:}"

        if [ "$_ipv6_status" = "INVALID" ] || [ "$_ipv6_status" = "REJECTED" ]; then
            echo -e "${RED}ERROR: ${_ipv6_msg}${NC}"
            echo -e "${YELLOW}  Fix: update SYSTEM_ADMIN_NIC_IPV6 in ${env_file}, or remove it to disable dual-stack${NC}"
            errors=$((errors + 1))
        elif [ "$_ipv6_status" = "OK" ]; then
            # Normalize to canonical form for all subsequent comparisons
            SYSTEM_ADMIN_NIC_IPV6="$_ipv6_msg"
            export SYSTEM_ADMIN_NIC_IPV6

            # Step 2: Verify the address is assigned to the same NIC as IPv4
            local ipv4_iface
            ipv4_iface="$(ip -o addr show 2>/dev/null | grep "inet ${SYSTEM_ADMIN_NIC_IPV4}/" | awk '{print $2}' | head -1 || true)"
            if [ -z "$ipv4_iface" ]; then
                ipv4_iface=""
            fi

            local ipv6_found=false
            if [ -n "$ipv4_iface" ]; then
                local iface_ipv6
                iface_ipv6="$(ip -6 addr show dev "$ipv4_iface" scope global 2>/dev/null \
                    | grep -oP '(?<=inet6\s)[0-9a-fA-F:]+' || true)"
                if [ -n "$iface_ipv6" ]; then
                    for ip in $iface_ipv6; do
                        if [ "$ip" = "$SYSTEM_ADMIN_NIC_IPV6" ]; then
                            ipv6_found=true
                            break
                        fi
                    done
                fi
                if [ "$ipv6_found" = false ]; then
                    echo -e "${RED}ERROR: SYSTEM_ADMIN_NIC_IPV6 (${SYSTEM_ADMIN_NIC_IPV6}) is not assigned to interface '${ipv4_iface}'${NC}"
                    echo -e "${YELLOW}  The IPv6 address must be on the same NIC as SYSTEM_ADMIN_NIC_IPV4 (${SYSTEM_ADMIN_NIC_IPV4})${NC}"
                    if [ -n "$iface_ipv6" ]; then
                        echo -e "${YELLOW}  IPv6 addresses on ${ipv4_iface}: ${iface_ipv6}${NC}"
                    else
                        echo -e "${YELLOW}  No global IPv6 addresses found on ${ipv4_iface}${NC}"
                    fi
                    echo -e "${YELLOW}  Fix: update SYSTEM_ADMIN_NIC_IPV6 in ${env_file}, or remove it to disable dual-stack${NC}"
                    errors=$((errors + 1))
                fi
            else
                local all_ipv6
                all_ipv6="$(ip -6 addr show scope global 2>/dev/null \
                    | grep -oP '(?<=inet6\s)[0-9a-fA-F:]+' || true)"
                if [ -n "$all_ipv6" ]; then
                    for ip in $all_ipv6; do
                        if [ "$ip" = "$SYSTEM_ADMIN_NIC_IPV6" ]; then
                            ipv6_found=true
                            break
                        fi
                    done
                    if [ "$ipv6_found" = false ]; then
                        echo -e "${RED}ERROR: SYSTEM_ADMIN_NIC_IPV6 (${SYSTEM_ADMIN_NIC_IPV6}) is not assigned to any local interface${NC}"
                        echo -e "${YELLOW}  Available IPv6 addresses: ${all_ipv6}${NC}"
                        echo -e "${YELLOW}  Fix: update SYSTEM_ADMIN_NIC_IPV6 in ${env_file}, or remove it to disable dual-stack${NC}"
                        errors=$((errors + 1))
                    fi
                else
                    echo -e "${RED}ERROR: SYSTEM_ADMIN_NIC_IPV6 is set but no global IPv6 addresses found on any interface${NC}"
                    echo -e "${YELLOW}  Add an IPv6 address to the admin NIC, or remove SYSTEM_ADMIN_NIC_IPV6 from ${env_file}${NC}"
                    errors=$((errors + 1))
                fi
            fi
        fi
    fi

    # --- Validate admin IPv6 subnet does not collide with reserved Podman IPv6 subnet ---
    # The default Podman network uses fd00:88::/64 (IPv6) for container bridging.
    # A collision with the admin IPv6 subnet causes routing ambiguity that silently
    # breaks container or cluster connectivity.
    # Note: IPv4 overlap check is not added here — the existing IPv4 subnet is a
    # pre-existing default and the ER permits only D1-D5 as IPv4-only deltas.
    if [ -n "${SYSTEM_ADMIN_NIC_IPV6:-}" ]; then
        local _collision_errors
        _collision_errors=$(python3 - \
            "${SYSTEM_ADMIN_NIC_IPV6}" \
            "${PODMAN_IPV6_SUBNET}" <<'PYEOF'
import ipaddress, sys

admin_ipv6   = sys.argv[1]  # e.g. "fd00:41:13::150"
podman_ipv6  = sys.argv[2]  # "fd00:88::/64"

podman6 = ipaddress.ip_network(podman_ipv6, strict=False)

try:
    admin6_net = ipaddress.ip_network(f"{admin_ipv6}/64", strict=False)
    if podman6.overlaps(admin6_net):
        print(
            f"SYSTEM_ADMIN_NIC_IPV6 ({admin_ipv6}) is in subnet {admin6_net} "
            f"which overlaps Podman reserved subnet {podman_ipv6}"
        )
except ValueError:
    pass  # Invalid IP — caught by earlier validation
PYEOF
        )
        if [ -n "$_collision_errors" ]; then
            while IFS= read -r _line; do
                echo -e "${RED}ERROR: Subnet collision — ${_line}${NC}"
            done <<< "$_collision_errors"
            echo -e "${YELLOW}  The Podman container bridge uses ${PODMAN_IPV6_SUBNET} (IPv6).${NC}"
            echo -e "${YELLOW}  Choose an admin IPv6 address whose /64 subnet does not overlap with this reserved range.${NC}"
            errors=$((errors + 1))
        fi
    fi

    # --- Check /etc/hosts for FQDN conflicts (validation only — no changes yet) ---
    # Rules (FR-2.2): see oim_hosts_check. Matching operator lines are kept, conflicting
    # ones stop setup, and Omnia never silently deletes operator-owned lines.
    local hosts_file="/etc/hosts"
    local hosts_marker="# Omnia OIM dual-stack hostname"

    local _hosts_result
    _hosts_result=$(oim_hosts_check "$hosts_file" "$hosts_marker" "${SYSTEM_OIM_HOSTNAME}" \
        "${SYSTEM_ADMIN_NIC_IPV4}" "${SYSTEM_ADMIN_NIC_IPV6:-}")

    local _hosts_status="${_hosts_result%%$'\n'*}"
    if [ "$_hosts_status" = "CONFLICT" ]; then
        echo -e "${RED}ERROR: /etc/hosts contains operator-managed entries for ${SYSTEM_OIM_HOSTNAME} that conflict with the declared addresses${NC}"
        while IFS= read -r _line; do
            [ "$_line" = "CONFLICT" ] && continue
            echo -e "${RED}  ${_line}${NC}"
        done <<< "$_hosts_result"
        echo -e "${YELLOW}  Expected: ${SYSTEM_ADMIN_NIC_IPV4} -> ${SYSTEM_OIM_HOSTNAME}${NC}"
        if [ -n "${SYSTEM_ADMIN_NIC_IPV6:-}" ]; then
            echo -e "${YELLOW}  Expected: ${SYSTEM_ADMIN_NIC_IPV6} -> ${SYSTEM_OIM_HOSTNAME}${NC}"
        fi
        echo -e "${YELLOW}  Fix: correct or remove the conflicting lines in ${hosts_file}, then rerun setup${NC}"
        errors=$((errors + 1))
    fi

    # =========================================================================
    # ALL VALIDATION COMPLETE — exit before any change if errors were found.
    # Nothing above this line modifies /etc/hosts, the Podman network, or any
    # other system state (HLD 11.4).
    # =========================================================================
    if [ "$errors" -gt 0 ]; then
        echo -e "${RED}Environment validation failed with ${errors} error(s)${NC}"
        exit 1
    fi

    # =========================================================================
    # PHASE 2: Apply changes — validation passed, safe to modify system state.
    # =========================================================================

    # --- Write /etc/hosts managed entries ---
    if grep -q "$hosts_marker" "$hosts_file" 2>/dev/null; then
        sed -i "/${hosts_marker}/d" "$hosts_file"
    fi

    local _has_v4_match=false _has_v6_match=false
    local _flags="${_hosts_status#OK:}"
    [[ "$_flags" == *"v4_match"* ]] && _has_v4_match=true
    [[ "$_flags" == *"v6_match"* ]] && _has_v6_match=true

    if [ "$_has_v4_match" = false ]; then
        echo "${SYSTEM_ADMIN_NIC_IPV4}  ${SYSTEM_OIM_HOSTNAME} ${SYSTEM_HOSTNAME}  ${hosts_marker}" >> "$hosts_file"
    fi
    if [ -n "${SYSTEM_ADMIN_NIC_IPV6:-}" ] && [ "$_has_v6_match" = false ]; then
        echo "${SYSTEM_ADMIN_NIC_IPV6}  ${SYSTEM_OIM_HOSTNAME} ${SYSTEM_HOSTNAME}  ${hosts_marker}" >> "$hosts_file"
    fi

    # --- Enable IPv6 on the default Podman network for dual-stack containers ---
    if [ -n "${SYSTEM_ADMIN_NIC_IPV6:-}" ]; then
        podman_ipv6_prompt_and_enable
    else
        # IPv6 value not set — check if Podman still has an IPv6 subnet and advise
        if [ "$(podman_ipv6_present)" = "True" ]; then
            local _podman_v6_subnet
            _podman_v6_subnet=$(podman_ipv6_subnet)
            echo -e "  ${YELLOW}NOTE: SYSTEM_ADMIN_NIC_IPV6 is not set but the default Podman network"
            echo -e "  still has an IPv6 subnet (${_podman_v6_subnet:-unknown}). Omnia does not remove"
            echo -e "  this subnet automatically because it cannot determine whether it was added by"
            echo -e "  Omnia or configured independently by the operator."
            echo -e "  State: IPv4 identity with residual IPv6 exposure (not IPv4-only until the subnet is removed)."
            echo -e "  Containers that publish ports stay reachable over IPv6 on this host's addresses:"
            echo -e "    MinIO 9000/9001, container registry 5000, OpenLDAP 389/636, Pulp, Build Stream"
            echo -e "  To remove the exposure: stop the affected containers, re-create the default Podman"
            echo -e "  network with the IPv4 subnet only (or edit /etc/containers/networks/podman.json and"
            echo -e "  restart the containers), redeploy the domains, then verify that no published port"
            echo -e "  answers over IPv6. 'podman network update' changes DNS settings only and does not"
            echo -e "  remove a subnet.${NC}"
        fi
    fi

    echo -e "${GREEN}Environment validated:${NC}"
    echo -e "  Hostname:    ${SYSTEM_HOSTNAME} (actual: ${actual_hostname})"
    echo -e "  Domain:      ${SYSTEM_DOMAIN_NAME}${actual_domain:+ (actual: ${actual_domain})}"
    echo -e "  FQDN:        ${SYSTEM_OIM_HOSTNAME}"
    echo -e "  Admin IPv4:  ${SYSTEM_ADMIN_NIC_IPV4} (verified on interface)"
    if [ -n "${SYSTEM_ADMIN_NIC_IPV6:-}" ]; then
        echo -e "  Admin IPv6:  ${SYSTEM_ADMIN_NIC_IPV6} (verified on interface)"
        if [ "$(podman_ipv6_present)" = "True" ]; then
            local _podman_v6_actual
            _podman_v6_actual=$(podman_ipv6_subnet)
            echo -e "  Podman IPv6: enabled (${_podman_v6_actual:-unknown})"
        else
            case "${PODMAN_IPV6_STATE:-declined}" in
                skipped-noninteractive)
                    echo -e "  Podman IPv6: ${YELLOW}IPv6 is declared but the Podman network was not changed (non-interactive run); containers will not be reachable over IPv6 until the operator confirms enablement${NC}" ;;
                *)
                    echo -e "  Podman IPv6: ${YELLOW}IPv6 is declared but the Podman network was not changed (operator declined); containers will not be reachable over IPv6 until the operator confirms enablement${NC}" ;;
            esac
        fi
    fi
    echo -e "  Data path:   ${OMNIA_DATA_PATH}"
    echo -e "  Project:     ${OMNIA_PROJECT_NAME}"
    if [ "$warnings" -gt 0 ]; then
        echo -e "  ${YELLOW}Warnings: ${warnings}${NC}"
    fi
}

# ─────────────────────────────────────────────────────────────────────────────
# Install Environment to System
# ─────────────────────────────────────────────────────────────────────────────
readonly SYSTEM_ENV_DIR="/etc/omnia"
readonly SYSTEM_ENV_FILE="${SYSTEM_ENV_DIR}/omnia.env"
readonly PROFILE_DROP_IN="/etc/profile.d/omnia-env.sh"

# Refuse to source an environment file that an untrusted user could have
# tampered with. Sourcing executes the file's contents, so a symbolic link or a
# group-/world-writable file is a privilege-escalation vector (CWE-59,
# CWE-427, CWE-732). We reject symlinks and any file writable by group or
# others, and require the owner to be root or the invoking user (setup is
# commonly run as the admin who owns the checkout, e.g. via sudo).
validate_env_file_trust() {
    local env_file="$1"

    if [ -L "$env_file" ] || [ ! -f "$env_file" ]; then
        echo -e "${RED}ERROR: Environment file must be a regular file (no symbolic links): ${env_file}${NC}"
        return 1
    fi

    local env_owner
    env_owner="$(/usr/bin/stat -c '%u' -- "$env_file" 2>/dev/null)"
    if [ "$env_owner" != "0" ] && [ "$env_owner" != "$(/usr/bin/id -u)" ]; then
        echo -e "${RED}ERROR: Environment file must be owned by root or the invoking user: ${env_file}${NC}"
        return 1
    fi

    if [ -n "$(/usr/bin/find -P "$env_file" -maxdepth 0 -perm /022 2>/dev/null)" ]; then
        echo -e "${RED}ERROR: Environment file must not be group- or world-writable: ${env_file}${NC}"
        echo -e "${YELLOW}  Fix with: chmod go-w ${env_file}${NC}"
        return 1
    fi
}

validate_env_source() {
    local env_file="$1"
    local errors=0

    if [ ! -r "$env_file" ]; then
        echo -e "${RED}ERROR: Environment file is not readable: ${env_file}${NC}"
        return 1
    fi

    if ! validate_env_file_trust "$env_file"; then
        return 1
    fi

    if ! /usr/bin/bash -n "$env_file"; then
        echo -e "${RED}ERROR: Environment file has invalid Bash syntax: ${env_file}${NC}"
        return 1
    fi

    # Read from a clean environment so inherited variables cannot hide a
    # missing value in the file being validated. Resolve the helper binaries
    # from a fixed, trusted PATH (and invoke them by absolute path) so a
    # writable directory in the caller's PATH cannot inject a trojan env/bash
    # that would run with the privileges of this setup, often root (CWE-426).
    local ip_value
    ip_value="$(/usr/bin/env -i PATH="/usr/sbin:/usr/bin:/sbin:/bin" \
        /usr/bin/bash --noprofile --norc -c \
        '. "$1"; printf "%s" "${SYSTEM_ADMIN_NIC_IPV4:-}"' bash "$env_file")"

    if [ -z "$ip_value" ]; then
        echo -e "${RED}ERROR: SYSTEM_ADMIN_NIC_IPV4 is not set in ${env_file}${NC}"
        echo -e "${YELLOW}  Edit ${env_file} and set SYSTEM_ADMIN_NIC_IPV4=<your_admin_nic_ip>${NC}"
        errors=$((errors + 1))
    fi

    # Validate all four IPv4 octets, including their numeric range.
    if [ -n "$ip_value" ]; then
        local octets
        local octet
        IFS='.' read -ra octets <<< "$ip_value"
        if [ "${#octets[@]}" -ne 4 ]; then
            echo -e "${RED}ERROR: SYSTEM_ADMIN_NIC_IPV4 ('${ip_value}') is not a valid IPv4 address in ${env_file}${NC}"
            echo -e "${YELLOW}  Edit ${env_file} and fix SYSTEM_ADMIN_NIC_IPV4${NC}"
            errors=$((errors + 1))
        else
            for octet in "${octets[@]}"; do
                if [[ ! "$octet" =~ ^[0-9]{1,3}$ ]] || [ "$((10#$octet))" -gt 255 ]; then
                    echo -e "${RED}ERROR: SYSTEM_ADMIN_NIC_IPV4 ('${ip_value}') is not a valid IPv4 address in ${env_file}${NC}"
                    echo -e "${YELLOW}  Edit ${env_file} and fix SYSTEM_ADMIN_NIC_IPV4${NC}"
                    errors=$((errors + 1))
                    break
                fi
            done
        fi
    fi

    if [ "$errors" -gt 0 ]; then
        echo -e "${RED}Environment file validation failed. Fix ${env_file} before running setup.${NC}"
        return 1
    fi
}

install_system_env() {
    local source_env_file="${1:-$SCRIPT_DIR/omnia.env}"
    local system_env_file="${2:-$SYSTEM_ENV_FILE}"
    local profile_drop_in="${3:-$PROFILE_DROP_IN}"
    local system_env_dir
    system_env_dir="$(dirname "$system_env_file")"
    local env_file

    echo -e "${BLUE}Configuring system environment...${NC}"

    if [ -f "$system_env_file" ] && [ "${FORCE_ENV:-false}" != true ]; then
        env_file="$system_env_file"
        echo -e "  ${GREEN}Using existing: ${system_env_file}${NC}"
        if [ -f "$source_env_file" ] && ! diff -q "$source_env_file" "$system_env_file" >/dev/null 2>&1; then
            echo -e "  ${YELLOW}Repository omnia.env differs; preserving the system configuration.${NC}"
            echo -e "  ${YELLOW}To apply changes made in ${source_env_file}, run:${NC}"
            echo -e "    ${YELLOW}./omnia.sh -s --force-env${NC}"
            echo -e "  ${DIM}This replaces all values in ${system_env_file} with the repository file.${NC}"
        fi
    else
        if [ ! -f "$source_env_file" ]; then
            echo -e "${RED}ERROR: Bootstrap environment file not found: ${source_env_file}${NC}"
            return 1
        fi

        validate_env_source "$source_env_file"
        mkdir -p "$system_env_dir"
        install -m 0644 "$source_env_file" "$system_env_file"
        env_file="$system_env_file"
        if [ "${FORCE_ENV:-false}" = true ]; then
            echo -e "  ${GREEN}Replaced: ${system_env_file} (--force-env)${NC}"
        else
            echo -e "  ${GREEN}Installed: ${system_env_file}${NC}"
        fi
    fi

    # Validate the file that setup will actually use before loading it.
    validate_env_source "$env_file"

    local quoted_system_env_file
    printf -v quoted_system_env_file '%q' "$system_env_file"
    mkdir -p "$(dirname "$profile_drop_in")"
    cat > "$profile_drop_in" <<PROFILE_EOF
#!/bin/bash
#
# Omnia environment variables
#

if [ -f ${quoted_system_env_file} ]; then
    unset SYSTEM_ADMIN_NIC_IPV4 SYSTEM_ADMIN_NIC_IPV6 OMNIA_DATA_PATH \
        OMNIA_PROJECT_NAME SYSTEM_HOSTNAME SYSTEM_DOMAIN_NAME \
        SYSTEM_OIM_HOSTNAME OMNIA_VENV_PATH OMNIA_VERSION \
        CATALOG_FILE_PATH IMAGE_BUILD_MANAGER_DATA_PATH REPO_MANAGER_DATA_PATH \
        DISCOVERY_DATA_PATH ORCHESTRATOR_DATA_PATH TELEMETRY_DATA_PATH \
        BUILD_STREAM_DATA_PATH
    _omnia_allexport_was_set=false
    if [[ "\$-" == *a* ]]; then
        _omnia_allexport_was_set=true
    fi
    set -a
    . ${quoted_system_env_file}
    SYSTEM_OIM_HOSTNAME="\${SYSTEM_HOSTNAME:-oim}.\${SYSTEM_DOMAIN_NAME:-omnia.cluster}"
    if [ "\$_omnia_allexport_was_set" = false ]; then
        set +a
    fi
    unset _omnia_allexport_was_set
fi
PROFILE_EOF

    chmod 0644 "$profile_drop_in"

    echo -e "  ${GREEN}Installed: ${profile_drop_in}${NC}"

    #
    # Load into current script execution
    #
    source_omnia_env "$env_file"

    echo -e "${GREEN}System environment ready.${NC}"
}

# ─────────────────────────────────────────────────────────────────────────────
# Base Directory Creation
# ─────────────────────────────────────────────────────────────────────────────
create_base_dirs() {
    echo -e "${BLUE}Creating base directory structure at ${OMNIA_DATA_PATH}...${NC}"
    mkdir -p "${OMNIA_DATA_PATH}"
    mkdir -p "${OMNIA_DATA_PATH}/.data"
    echo -e "${GREEN}Base directories created. Domain directories will be created by respective playbooks.${NC}"
}

# ─────────────────────────────────────────────────────────────────────────────
# Venv Setup
# ─────────────────────────────────────────────────────────────────────────────
setup_venv() {
    local start_time=$SECONDS
    local setup_complete=false

    cleanup_on_failure() {
        if [ "$setup_complete" = false ]; then
            echo -e "\n${RED}Setup interrupted. Venv may be incomplete.${NC}"
            echo -e "${YELLOW}Re-run: ./omnia.sh -s${NC}"
            deactivate 2>/dev/null || true
        fi
    }
    # A signal handler that only prints would let setup carry on after Ctrl-C: INT and TERM
    # exit, and the EXIT trap then reports the interruption once.
    trap cleanup_on_failure EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM

    install_system_env
    load_env
    validate_env
    create_base_dirs

    echo -e "${BLUE}================================================================================${NC}"
    echo -e "${BLUE}               Omnia Virtual Environment Setup${NC}"
    echo -e "${BLUE}================================================================================${NC}"
    echo ""
    echo -e "  Venv path:   ${GREEN}$OMNIA_VENV_PATH${NC}"
    echo -e "  Source dir:  ${GREEN}$SRC_DIR${NC}"
    echo ""

    # ── Find Python 3.11+ ──
    local python_cmd=""
    for candidate in python3.12 python3.11 python3; do
        if command -v "$candidate" >/dev/null 2>&1; then
            python_cmd="$candidate"
            break
        fi
    done

    if [ -z "$python_cmd" ]; then
        echo -e "${RED}ERROR: Python 3.11+ is required but not found.${NC}"
        echo -e "${YELLOW}Install: dnf install -y python3.12${NC}"
        exit 1
    fi

    local py_ver
    py_ver=$($python_cmd --version 2>&1 | awk '{print $2}')
    local py_major py_minor
    py_major=$(echo "$py_ver" | cut -d. -f1)
    py_minor=$(echo "$py_ver" | cut -d. -f2)

    if [ "$py_major" -lt 3 ] || { [ "$py_major" -eq 3 ] && [ "$py_minor" -lt 11 ]; }; then
        echo -e "${RED}ERROR: Python >= 3.11 required. Found: $py_ver${NC}"
        exit 1
    fi
    echo -e "${GREEN}Using Python: $python_cmd ($py_ver)${NC}"

    # ── Create or update venv ──
    if [ -d "$OMNIA_VENV_PATH" ]; then
        echo -e "${YELLOW}Venv exists at $OMNIA_VENV_PATH — updating...${NC}"
    else
        echo -e "${GREEN}Creating venv at $OMNIA_VENV_PATH ...${NC}"
        mkdir -p "$(dirname "$OMNIA_VENV_PATH")"
        $python_cmd -m venv "$OMNIA_VENV_PATH"
    fi

    # shellcheck disable=SC1091
    source "$OMNIA_VENV_PATH/bin/activate"

    echo -e "${BLUE}Upgrading pip...${NC}"
    pip install --upgrade pip setuptools wheel --quiet

    #
    # Reload latest environment
    #
    if [ -f "$SYSTEM_ENV_FILE" ]; then
        set -a
        # shellcheck disable=SC1090
        . "$SYSTEM_ENV_FILE"
        set +a
    fi

    #
    # Create convenience activation script
    #
    cat > "${OMNIA_DATA_PATH}/activate-omnia.sh" <<'ACTIVATE_EOF'
#!/bin/bash
#
# Convenience script to load Omnia environment and activate venv
# Usage: source /opt/omnia/activate-omnia.sh
#

if [ -f /etc/omnia/omnia.env ]; then
    unset SYSTEM_ADMIN_NIC_IPV4 SYSTEM_ADMIN_NIC_IPV6 OMNIA_DATA_PATH \
        OMNIA_PROJECT_NAME SYSTEM_HOSTNAME SYSTEM_DOMAIN_NAME \
        SYSTEM_OIM_HOSTNAME OMNIA_VENV_PATH OMNIA_VERSION \
        CATALOG_FILE_PATH IMAGE_BUILD_MANAGER_DATA_PATH REPO_MANAGER_DATA_PATH \
        DISCOVERY_DATA_PATH ORCHESTRATOR_DATA_PATH TELEMETRY_DATA_PATH \
        BUILD_STREAM_DATA_PATH
    _omnia_allexport_was_set=false
    if [[ "$-" == *a* ]]; then
        _omnia_allexport_was_set=true
    fi
    set -a
    . /etc/omnia/omnia.env
    SYSTEM_OIM_HOSTNAME="${SYSTEM_HOSTNAME:-oim}.${SYSTEM_DOMAIN_NAME:-omnia.cluster}"
    if [ "$_omnia_allexport_was_set" = false ]; then
        set +a
    fi
    unset _omnia_allexport_was_set
fi

if [ -f "${OMNIA_VENV_PATH}/bin/activate" ]; then
    source "${OMNIA_VENV_PATH}/bin/activate"
else
    echo "ERROR: Virtual environment not found at ${OMNIA_VENV_PATH}"
    return 1 2>/dev/null || exit 1
fi

# Load the shared omnia-cli and omnia.sh Bash completion
if [ -f /etc/bash_completion.d/omnia-bash-completion ]; then
    source /etc/bash_completion.d/omnia-bash-completion
fi
ACTIVATE_EOF
    chmod +x "${OMNIA_DATA_PATH}/activate-omnia.sh"

    # ── Summary ──
    echo ""
    echo -e "${GREEN}================================================================================${NC}"
    echo -e "${GREEN}                Omnia Venv Created${NC}"
    echo -e "${GREEN}================================================================================${NC}"
    echo ""
    echo -e "  Venv:    ${GREEN}$OMNIA_VENV_PATH${NC}"
    echo -e "  Python:  ${GREEN}$(python --version)${NC}"
    echo ""
    echo -e "${BLUE}Dependencies will be installed by each domain's domain-init.sh.${NC}"
    echo ""

    local elapsed=$(( SECONDS - start_time ))
    local mins=$(( elapsed / 60 ))
    local secs=$(( elapsed % 60 ))
    echo -e "  ${GREEN}Setup completed in ${mins}m ${secs}s${NC}"
    echo ""

    setup_complete=true
    trap - EXIT INT TERM

    deactivate 2>/dev/null || true
}

# ─────────────────────────────────────────────────────────────────────────────
# Initialize Domain Input Files
# Accepts an optional comma-separated domain filter (e.g. "repo_manager,telemetry").
# If empty or "all", initializes every domain.
# ─────────────────────────────────────────────────────────────────────────────
init_domains() {
    local domain_filter="${1:-}"
    local start_time=$SECONDS
    load_env

    # Activate venv so domain-init.sh can install pip/galaxy deps
    if [ -f "$OMNIA_VENV_PATH/bin/activate" ]; then
        # shellcheck disable=SC1091
        source "$OMNIA_VENV_PATH/bin/activate"
    else
        echo -e "${RED}ERROR: Venv not found at ${OMNIA_VENV_PATH}${NC}"
        echo -e "${YELLOW}Run './omnia.sh -s' first to create the venv${NC}"
        exit 1
    fi

    # ── Build skip set ──
    declare -A skip_set
    if [ -n "$SKIP_DOMAINS" ]; then
        IFS=',' read -ra skip_list <<< "$SKIP_DOMAINS"
        for skip in "${skip_list[@]}"; do
            skip="$(echo "$skip" | xargs)"  # trim whitespace
            # Validate that the skipped domain actually exists
            local valid=false
            for d in "${DOMAINS[@]}"; do
                if [ "$d" = "$skip" ]; then
                    valid=true
                    break
                fi
            done
            if [ "$valid" = false ]; then
                echo -e "${RED}ERROR: Unknown domain in --skip: '$skip'${NC}"
                echo -e "${YELLOW}Available domains: ${DOMAINS[*]}${NC}"
                exit 1
            fi
            skip_set["$skip"]=1
        done
    fi

    # ── Build the list of domains to initialize ──
    local target_domains=()

    if [ -z "$domain_filter" ] || [ "$domain_filter" = "all" ]; then
        # Start with all domains, then apply skip filter
        for d in "${DOMAINS[@]}"; do
            if [ -z "${skip_set[$d]+_}" ]; then
                target_domains+=("$d")
            else
                echo -e "${YELLOW}Skipping domain: $d (--skip)${NC}"
            fi
        done
    else
        # Explicit include list — skip filter not allowed (validated earlier)
        IFS=',' read -ra requested <<< "$domain_filter"
        for req in "${requested[@]}"; do
            req="$(echo "$req" | xargs)"
            local found=false
            for d in "${DOMAINS[@]}"; do
                if [ "$d" = "$req" ]; then
                    found=true
                    break
                fi
            done
            if [ "$found" = true ]; then
                target_domains+=("$req")
            else
                echo -e "${RED}ERROR: Unknown domain '$req'${NC}"
                echo -e "${YELLOW}Available domains: ${DOMAINS[*]}${NC}"
                exit 1
            fi
        done
    fi

    # ── Bail if nothing to init ──
    if [ ${#target_domains[@]} -eq 0 ]; then
        echo -e "${YELLOW}No domains to initialize (all were skipped).${NC}"
        deactivate 2>/dev/null || true
        return 0
    fi

    local domain_init_args=()
    if [ "$DEPS_ONLY" = true ]; then
        domain_init_args+=(--deps-only)
        echo -e "${BLUE}Initializing domains (deps only, skipping input staging) ...${NC}"
    else
        echo -e "${BLUE}Initializing domains (deps + log dirs + input files) ...${NC}"
    fi
    if [ "$FORCE_DEPS" = true ]; then
        domain_init_args+=(--force-deps)
    fi

    # Show target list (always useful when skipping)
    echo -e "${BLUE}  Targets: ${target_domains[*]}${NC}"
    if [ -n "$SKIP_DOMAINS" ]; then
        echo -e "${YELLOW}  Skipped: ${SKIP_DOMAINS}${NC}"
    fi

    # ── Dry-run mode ──
    if [ "$DRY_RUN" = true ]; then
        echo -e "${BLUE}DRY RUN — would initialize these domains:${NC}"
        for domain in "${target_domains[@]}"; do
            local init_script="$SRC_DIR/$domain/domain-init.sh"
            local has_script=" (no domain-init.sh)"
            [ -f "$init_script" ] && has_script=""
            echo -e "  ${GREEN}${domain}${has_script}${NC}"
        done
        if [ -n "$SKIP_DOMAINS" ]; then
            echo -e "${YELLOW}  Skipped: ${SKIP_DOMAINS}${NC}"
        fi
        deactivate 2>/dev/null || true
        return 0
    fi

    local initialized=0
    local failed=0
    local failed_domains=()
    for domain in "${target_domains[@]}"; do
        local init_script="$SRC_DIR/$domain/domain-init.sh"
        if [ -f "$init_script" ]; then
            chmod +x "$init_script"
            if bash "$init_script" "${domain_init_args[@]}"; then
                initialized=$((initialized + 1))
            else
                failed=$((failed + 1))
                failed_domains+=("$domain")
                echo -e "${RED}ERROR: domain-init.sh failed for $domain${NC}"
            fi
        fi
    done

    if [ "$initialized" -eq 0 ] && [ "$failed" -eq 0 ]; then
        echo -e "${YELLOW}No domain-init.sh scripts found in any domain${NC}"
    else
        echo -e "${GREEN}Domain init: ${initialized} succeeded, ${failed} failed${NC}"
    fi

    if [ "$failed" -gt 0 ]; then
        echo -e "${RED}Failed domains: ${failed_domains[*]}${NC}"
        echo -e "${YELLOW}Fix the errors above and re-run: ./omnia.sh --init ${failed_domains[*]}${NC}"
        deactivate 2>/dev/null || true
        return 1
    fi

    # Show installed summary
    if command -v ansible >/dev/null 2>&1; then
        echo ""
        echo -e "${GREEN}Ansible: $(ansible --version | head -1)${NC}"
        echo -e "${BLUE}Installed collections:${NC}"
        ansible-galaxy collection list 2>/dev/null | grep -E "^(ansible\.|containers\.|community\.|kubernetes\.|omnia\.)" || true
    fi

    local elapsed=$(( SECONDS - start_time ))
    local mins=$(( elapsed / 60 ))
    local secs=$(( elapsed % 60 ))
    echo -e "  ${GREEN}Domain init completed in ${mins}m ${secs}s${NC}"

    deactivate 2>/dev/null || true
}

# ─────────────────────────────────────────────────────────────────────────────
# Stage-Order Warning (non-blocking)
# ─────────────────────────────────────────────────────────────────────────────
_check_status_file() {
    # Check that a status file exists and reports overall_status: success.
    # Returns 0 (ok), 1 (missing), or 2 (present but not successful).
    local status_file="$1"
    if [ ! -f "$status_file" ]; then
        return 1
    fi
    local status_value
    status_value="$(grep -m1 '^overall_status:' "$status_file" 2>/dev/null | sed 's/^overall_status:[[:space:]]*//' | tr -d '"'"'" || true)"
    if [ "$status_value" != "success" ]; then
        return 2
    fi
    return 0
}

warn_stage_order() {
    local domain="$1"
    local project="${OMNIA_PROJECT_NAME:-project_default}"
    local data_path="${OMNIA_DATA_PATH:-/opt/omnia}"
    local repo_manager_root="${REPO_MANAGER_DATA_PATH:-${data_path}/repo_manager}"
    local image_build_manager_root="${IMAGE_BUILD_MANAGER_DATA_PATH:-${data_path}/image_build_manager}"

    case "$domain" in
        image_build_manager)
            # image_build_manager reads repo_status.yml from repo_manager
            local repo_status="${repo_manager_root}/output/${project}/repo_status.yml"
            local rc=0
            _check_status_file "$repo_status" || rc=$?
            if [ "$rc" -eq 1 ]; then
                echo -e "${YELLOW}WARNING: repo_manager has not been run yet (no repo_status.yml found).${NC}"
                echo -e "${YELLOW}  Recommended order: repo_manager -> image_build_manager -> orchestrator${NC}"
                echo -e "${YELLOW}  Run: ./omnia.sh --run repo_manager${NC}"
                echo ""
            elif [ "$rc" -eq 2 ]; then
                echo -e "${YELLOW}WARNING: repo_status.yml exists but overall_status is not 'success'.${NC}"
                echo -e "${YELLOW}  Re-run repo_manager to completion: ./omnia.sh --run repo_manager${NC}"
                echo ""
            fi
            ;;
        orchestrator)
            # orchestrator reads build_status.yml from image_build_manager
            local build_status="${image_build_manager_root}/output/${project}/build_status.yml"
            local rc=0
            _check_status_file "$build_status" || rc=$?
            if [ "$rc" -eq 1 ]; then
                echo -e "${YELLOW}WARNING: image_build_manager has not been run yet (no build_status.yml found).${NC}"
                echo -e "${YELLOW}  Recommended order: repo_manager -> image_build_manager -> orchestrator${NC}"
                echo -e "${YELLOW}  Run: ./omnia.sh --run image_build_manager${NC}"
                echo ""
            elif [ "$rc" -eq 2 ]; then
                echo -e "${YELLOW}WARNING: build_status.yml exists but overall_status is not 'success'.${NC}"
                echo -e "${YELLOW}  Re-run image_build_manager: ./omnia.sh --run image_build_manager${NC}"
                echo ""
            fi
            ;;
    esac
}

# ─────────────────────────────────────────────────────────────────────────────
# Normalize Extra Args for Ansible
# Converts short-form sink parameters to proper Ansible format:
#   -e kafka                              → -e kafka=true
#   -e kafka,victoria_metrics             → -e sinks=kafka,victoria_metrics
#   -e kafka -e victoria_metrics          → -e kafka=true -e victoria_metrics=true
# ─────────────────────────────────────────────────────────────────────────────
normalize_extra_args() {
    local -n args_ref=$1
    local normalized_args=()
    local i=0

    while [ $i -lt ${#args_ref[@]} ]; do
        local arg="${args_ref[$i]}"
        
        # Check if this is a -e flag followed by a value
        if [ "$arg" = "-e" ] && [ $((i + 1)) -lt ${#args_ref[@]} ]; then
            local next_arg="${args_ref[$((i + 1))]}"
            
            # Check if next arg contains comma-separated sink names (e.g., kafka,victoria_metrics)
            if [[ "$next_arg" =~ ^[a-zA-Z_,]+$ ]] && [[ "$next_arg" =~ , ]] && [[ ! "$next_arg" =~ = ]]; then
                # Validate that all parts are valid sink names
                local valid=true
                local invalid_sink=""
                IFS=',' read -ra sinks <<< "$next_arg"
                for sink in "${sinks[@]}"; do
                    if [[ ! "$sink" =~ ^(kafka|Kafka|victoria_metrics|Victoria_metrics|victoria_logs|Victoria_logs)$ ]]; then
                        valid=false
                        invalid_sink="$sink"
                        break
                    fi
                done
                
                if [ "$valid" = true ]; then
                    # Convert -e kafka,victoria_metrics to -e sinks=kafka,victoria_metrics
                    normalized_args+=("-e" "sinks=${next_arg}")
                    i=$((i + 2))
                    continue
                else
                    # Error: invalid sink name in comma-separated list
                    echo -e "${RED}ERROR: Invalid telemetry sink '${invalid_sink}' in '${next_arg}'${NC}"
                    echo -e "${YELLOW}Valid sinks: kafka, victoria_metrics, victoria_logs${NC}"
                    exit 1
                fi
            fi
            
            # Check if next arg is a single sink name without = sign
            if [[ "$next_arg" =~ ^(kafka|Kafka|victoria_metrics|Victoria_metrics|victoria_logs|Victoria_logs)$ ]] && [[ ! "$next_arg" =~ = ]]; then
                # Convert -e kafka to -e kafka=true
                normalized_args+=("-e" "${next_arg}=true")
                i=$((i + 2))
                continue
            fi
            
            # Check if next arg looks like a sink name but is invalid (no = sign, not a valid sink)
            if [[ ! "$next_arg" =~ = ]] && [[ "$next_arg" =~ ^[a-zA-Z_]+$ ]]; then
                # It looks like a sink name but doesn't match valid pattern
                echo -e "${RED}ERROR: Invalid telemetry sink '${next_arg}'${NC}"
                echo -e "${YELLOW}Valid sinks: kafka, victoria_metrics, victoria_logs${NC}"
                exit 1
            fi
        fi
        
        # Otherwise, keep the arg as-is
        normalized_args+=("$arg")
        i=$((i + 1))
    done
    
    # Update the array reference with normalized args
    args_ref=("${normalized_args[@]}")
}

# ─────────────────────────────────────────────────────────────────────────────
# Run Domain Playbook
# ─────────────────────────────────────────────────────────────────────────────
run_domain() {
    local domain="$1"
    shift
    local tags=""
    local extra_args=()

    # Parse remaining args for --tags
    while [ $# -gt 0 ]; do
        case "$1" in
            --tags|-t)
                if [ $# -lt 2 ]; then
                    echo -e "${RED}ERROR: --tags requires a value${NC}"
                    exit 1
                fi
                tags="$2"
                shift 2
                ;;
            *)
                extra_args+=("$1")
                shift
                ;;
        esac
    done

    # The telemetry deploy_sinks and cleanup_sinks flows accept sink names as a concise -e value:
    #   -e kafka
    #   -e kafka,victoria_metrics
    #   -e kafka -e victoria_logs
    # Convert that shorthand into the "sinks" list consumed by Ansible while
    # leaving ordinary extra-vars (key=value, JSON/YAML, and @file) untouched.
    if [ "$domain" = "telemetry" ] && ([[ ",${tags}," == *",deploy_sinks,"* ]] || [[ ",${tags}," == *",cleanup_sinks,"* ]]); then
        local normalized_args=()
        local selected_sinks=()
        local arg_index=0
        local extra_value=""
        local sink_name=""
        local sink_is_valid=false

        while [ "$arg_index" -lt "${#extra_args[@]}" ]; do
            if [ "${extra_args[$arg_index]}" != "-e" ] && [ "${extra_args[$arg_index]}" != "--extra-vars" ]; then
                normalized_args+=("${extra_args[$arg_index]}")
                arg_index=$((arg_index + 1))
                continue
            fi

            if [ $((arg_index + 1)) -ge "${#extra_args[@]}" ]; then
                echo -e "${RED}ERROR: ${extra_args[$arg_index]} requires a value${NC}"
                exit 1
            fi

            extra_value="${extra_args[$((arg_index + 1))]}"
            if [[ "$extra_value" == *=* || "$extra_value" == @* || "$extra_value" == \{* || "$extra_value" == \[* ]]; then
                normalized_args+=("${extra_args[$arg_index]}" "$extra_value")
                arg_index=$((arg_index + 2))
                continue
            fi

            IFS=',' read -ra sink_candidates <<< "$extra_value"
            for sink_name in "${sink_candidates[@]}"; do
                sink_name="${sink_name//[[:space:]]/}"
                sink_is_valid=false
                case "$sink_name" in
                    kafka|victoria_metrics|victoria_logs)
                        sink_is_valid=true
                        ;;
                esac
                if [ "$sink_is_valid" = false ]; then
                    echo -e "${RED}ERROR: Invalid telemetry sink '${sink_name}'${NC}"
                    echo -e "${YELLOW}Valid sinks: kafka, victoria_metrics, victoria_logs${NC}"
                    exit 1
                fi
                if [[ " ${selected_sinks[*]} " != *" ${sink_name} "* ]]; then
                    selected_sinks+=("$sink_name")
                fi
            done
            arg_index=$((arg_index + 2))
        done

        if [ "${#selected_sinks[@]}" -gt 0 ]; then
            local sinks_json="["
            for sink_name in "${selected_sinks[@]}"; do
                [ "$sinks_json" = "[" ] || sinks_json+=","
                sinks_json+="\"${sink_name}\""
            done
            sinks_json+="]"
            normalized_args+=("-e" "sinks=${sinks_json}")
        fi
        extra_args=("${normalized_args[@]}")
    fi

    # Normalize any remaining sink shorthand (runs after the deploy_sinks/
    # cleanup_sinks conversion above so it cannot turn -e kafka into kafka=true
    # before that conversion produces the "sinks" list the playbooks consume).
    normalize_extra_args extra_args

    # Validate domain exists
    local domain_found=false
    for d in "${DOMAINS[@]}"; do
        if [ "$d" = "$domain" ]; then
            domain_found=true
            break
        fi
    done

    if [ "$domain_found" = false ]; then
        echo -e "${RED}ERROR: Unknown domain '$domain'${NC}"
        echo -e "${YELLOW}Available domains: ${DOMAINS[*]}${NC}"
        exit 1
    fi

    # Find the domain playbook
    local playbook="$SRC_DIR/$domain/playbooks/${domain}.yml"
    if [ ! -f "$playbook" ]; then
        echo -e "${RED}ERROR: No playbook found for domain '$domain'${NC}"
        echo -e "${YELLOW}Expected: src/$domain/playbooks/${domain}.yml${NC}"
        exit 1
    fi

    # Activate venv
    load_env
    if [ ! -f "$OMNIA_VENV_PATH/bin/activate" ]; then
        echo -e "${RED}ERROR: Venv not found at $OMNIA_VENV_PATH${NC}"
        echo -e "${YELLOW}Run './omnia.sh -s' first to create the venv${NC}"
        exit 1
    fi

    # shellcheck disable=SC1091
    source "$OMNIA_VENV_PATH/bin/activate"

    # --- Stage-order warnings (non-blocking) ---
    warn_stage_order "$domain"

    # Build ansible-playbook command
    local cmd=("ansible-playbook" "$playbook")
    if [ -n "$tags" ]; then
        cmd+=("--tags" "$tags")
    fi
    if [ ${#extra_args[@]} -gt 0 ]; then
        cmd+=("${extra_args[@]}")
    fi

    echo -e "${BLUE}Running: ${cmd[*]}${NC}"
    echo -e "${BLUE}Domain:  $domain${NC}"
    echo -e "${BLUE}Playbook: $playbook${NC}"
    [ -n "$tags" ] && echo -e "${BLUE}Tags:    $tags${NC}"
    echo ""

    cd "$SRC_DIR/$domain"
    "${cmd[@]}"
    local rc=$?

    deactivate 2>/dev/null || true
    return $rc
}

# ─────────────────────────────────────────────────────────────────────────────
# Prepare Base Domains
# Orchestrates prepare steps of core infrastructure domains in dependency order
# ─────────────────────────────────────────────────────────────────────────────
prepare_tag_for_phase() {
    local domain="$1"
    local phase="$2"

    if [ "$domain" = "repo_manager" ] && [ "$phase" = "validate" ]; then
        printf '%s' "precheck"
    else
        printf '%s' "$phase"
    fi
}

prepare_base_domains() {
    local skip_filter="${SKIP_DOMAINS:-}"
    local dry_run="${DRY_RUN:-false}"
    local start_time=$SECONDS

    load_env

    echo -e "${BLUE}================================================================================${NC}"
    echo -e "${BLUE}               Prepare Base Infrastructure Domains${NC}"
    echo -e "${BLUE}================================================================================${NC}"
    echo ""

    # Activate venv
    if [ ! -f "$OMNIA_VENV_PATH/bin/activate" ]; then
        echo -e "${RED}ERROR: Venv not found at $OMNIA_VENV_PATH${NC}"
        echo -e "${YELLOW}Run './omnia.sh -s' first to create the venv${NC}"
        exit 1
    fi

    # shellcheck disable=SC1091
    source "$OMNIA_VENV_PATH/bin/activate"

    # ── Build target domain list from PREPARE_ORDER ──
    local target_domains=()
    for domain in "${PREPARE_ORDER[@]}"; do
        target_domains+=("$domain")
    done

    # ── Apply skip filter ──
    if [ -n "$skip_filter" ]; then
        IFS=',' read -ra skip_list <<< "$skip_filter"
        local filtered_domains=()

        # Validate skip domains
        for skip_domain in "${skip_list[@]}"; do
            skip_domain="$(echo "$skip_domain" | xargs)"
            local valid=false
            for domain in "${PREPARE_ORDER[@]}"; do
                if [ "$domain" = "$skip_domain" ]; then
                    valid=true
                    break
                fi
            done
            if [ "$valid" = false ]; then
                echo -e "${RED}ERROR: Unknown domain in --skip: '$skip_domain'${NC}"
                echo -e "${YELLOW}Valid domains for --prepare-base: ${PREPARE_ORDER[*]}${NC}"
                exit 1
            fi
        done

        for domain in "${target_domains[@]}"; do
            local skip=false
            for skip_domain in "${skip_list[@]}"; do
                skip_domain="$(echo "$skip_domain" | xargs)"
                if [ "$domain" = "$skip_domain" ]; then
                    skip=true
                    break
                fi
            done
            if [ "$skip" = false ]; then
                filtered_domains+=("$domain")
            else
                echo -e "${YELLOW}Skipping domain: $domain${NC}"
            fi
        done
        target_domains=("${filtered_domains[@]}")
    fi

    # ── Bail if nothing to prepare ──
    if [ ${#target_domains[@]} -eq 0 ]; then
        echo -e "${YELLOW}No domains to prepare (all were skipped).${NC}"
        deactivate 2>/dev/null || true
        return 0
    fi

    # ── Show prepare order ──
    echo -e "${BLUE}Preparing domains in order:${NC}"
    for domain in "${target_domains[@]}"; do
        echo -e "  ${GREEN}${domain}${NC}"
    done
    echo ""

    # ── Dry-run mode ──
    if [ "$dry_run" = true ]; then
        echo -e "${BLUE}DRY RUN — would prepare these domains (phase-by-phase, fail-fast):${NC}"
        echo ""
        for phase in "${LIFECYCLE_PHASES[@]}"; do
            echo -e "  ${BLUE}Phase: $phase${NC}"
            for domain in "${target_domains[@]}"; do
                local domain_tag
                domain_tag="$(prepare_tag_for_phase "$domain" "$phase")"
                echo -e "    ${GREEN}${domain}${NC} ${DIM}(--tags ${domain_tag})${NC}"
            done
            echo ""
        done
        echo -e "${YELLOW}Note: Execution stops immediately if any domain fails in any phase.${NC}"
        deactivate 2>/dev/null || true
        return 0
    fi

    # ── Run phases across all domains (phase-by-phase, not domain-by-domain) ──
    for phase in "${LIFECYCLE_PHASES[@]}"; do
        echo -e "${BLUE}================================================================================${NC}"
        echo -e "${BLUE}Phase: $phase (all domains)${NC}"
        echo -e "${BLUE}================================================================================${NC}"
        echo ""

        for domain in "${target_domains[@]}"; do
            local playbook="$SRC_DIR/$domain/playbooks/${domain}.yml"
            local domain_tag
            domain_tag="$(prepare_tag_for_phase "$domain" "$phase")"

            if [ ! -f "$playbook" ]; then
                echo -e "${RED}  ERROR: No playbook found for $domain at $playbook${NC}"
                echo -e "${YELLOW}  Fix the issue above and re-run: ./omnia.sh --prepare-base${NC}"
                deactivate 2>/dev/null || true
                return 1
            fi

            echo -e "${BLUE}  Running: $domain --tags $domain_tag${NC}"

            # Build ansible-playbook command
            local cmd=("ansible-playbook" "$playbook" "--tags" "$domain_tag")

            echo -e "${DIM}    ${cmd[*]}${NC}"

            cd "$SRC_DIR/$domain"
            if "${cmd[@]}"; then
                echo -e "${GREEN}    ✓ $domain $domain_tag completed${NC}"
            else
                local rc=$?
                echo -e "${RED}    ✗ $domain $domain_tag failed (exit code: $rc)${NC}"
                echo ""
                echo -e "${RED}================================================================================${NC}"
                echo -e "${RED}  FAILED: $domain failed in $phase phase. Stopping --prepare-base.${NC}"
                echo -e "${RED}================================================================================${NC}"
                echo -e "${YELLOW}  Fix the issue above and re-run: ./omnia.sh --prepare-base${NC}"
                deactivate 2>/dev/null || true
                return 1
            fi
            echo ""
        done

        echo -e "${GREEN}Phase $phase completed${NC}"
        echo ""
    done

    # ── Summary (only reached on full success due to fail-fast) ──
    echo -e "${BLUE}================================================================================${NC}"
    echo -e "${BLUE}               Prepare Summary${NC}"
    echo -e "${BLUE}================================================================================${NC}"
    echo ""
    echo -e "  Prepared: ${GREEN}${#target_domains[@]}${NC}"
    echo -e "  Failed:   ${RED}0${NC}"
    echo ""
    echo -e "${GREEN}Prepared domains: ${target_domains[*]}${NC}"

    deactivate 2>/dev/null || true
}

# ─────────────────────────────────────────────────────────────────────────────
# Cleanup
# ─────────────────────────────────────────────────────────────────────────────
validate_full_cleanup_state() {
    local data_root
    local logical_data_root
    local configured_data_path="${OMNIA_DATA_PATH%/}"
    local domain domain_dir entry entry_name source_entry runtime_content
    local blockers=()

    if ! data_root="$(realpath -m -- "$OMNIA_DATA_PATH")"; then
        echo -e "${RED}ERROR: Cannot resolve OMNIA_DATA_PATH: ${OMNIA_DATA_PATH}${NC}" >&2
        return 1
    fi
    logical_data_root="$(realpath -ms -- "$OMNIA_DATA_PATH")"
    if [[ "$data_root" != /* ]] || [[ "$data_root" =~ ^(/|/boot|/dev|/etc|/home|/media|/mnt|/opt|/proc|/root|/run|/srv|/sys|/tmp|/usr|/var)$ ]]; then
        echo -e "${RED}ERROR: Refusing full cleanup for unsafe OMNIA_DATA_PATH: ${OMNIA_DATA_PATH}${NC}" >&2
        return 1
    fi
    if [ -L "$configured_data_path" ] || [ "$data_root" != "$logical_data_root" ]; then
        echo -e "${RED}ERROR: Refusing full cleanup because OMNIA_DATA_PATH contains a symbolic link: ${OMNIA_DATA_PATH}${NC}" >&2
        return 1
    fi

    for domain in "${DOMAINS[@]}"; do
        domain_dir="${data_root}/${domain}"
        [ -e "$domain_dir" ] || [ -L "$domain_dir" ] || continue

        if [ -L "$domain_dir" ] || [ ! -d "$domain_dir" ]; then
            blockers+=("${domain_dir} (not a regular directory)")
            continue
        fi
        if [ ! -r "$domain_dir" ] || [ ! -x "$domain_dir" ]; then
            blockers+=("${domain_dir} (cannot be fully inspected)")
            continue
        fi

        while IFS= read -r -d '' entry; do
            entry_name="$(basename "$entry")"
            case "$entry_name" in
                input) ;;
                log|output)
                    if [ -L "$entry" ] || [ ! -d "$entry" ]; then
                        blockers+=("${entry} (must be a regular directory containing no files or links)")
                    elif [ ! -r "$entry" ] || [ ! -x "$entry" ]; then
                        blockers+=("${entry} (cannot be fully inspected)")
                    elif ! runtime_content="$(find -P "$entry" -mindepth 1 ! -type d -print -quit 2>/dev/null)"; then
                        blockers+=("${entry} (cannot be fully inspected)")
                    elif [ -n "$runtime_content" ]; then
                        blockers+=("${entry} (contains a file or symbolic link: ${runtime_content})")
                    fi
                    ;;
                *)
                    # Build Stream stages its application beside input/output/log.
                    # Accept only entries that match the current app payload type,
                    # plus the legacy initializer-owned examples/config names.
                    if [ "$domain" = "build_stream" ]; then
                        source_entry="${SRC_DIR}/build_stream/app/${entry_name}"
                        if [ -L "$entry" ]; then
                            blockers+=("${entry} (symbolic links are not allowed)")
                        elif [ -d "$source_entry" ] && [ -d "$entry" ]; then
                            continue
                        elif [ -f "$source_entry" ] && [ -f "$entry" ]; then
                            continue
                        elif [ "$entry_name" = "examples" ] && [ -d "$entry" ]; then
                            continue
                        elif [ "$entry_name" = "playbook_paths.yml" ] && [ -f "$entry" ]; then
                            continue
                        else
                            blockers+=("${entry} (not recognized as Build Stream initializer content)")
                        fi
                    else
                        blockers+=("$entry")
                    fi
                    ;;
            esac
        done < <(find -P "$domain_dir" -mindepth 1 -maxdepth 1 -print0)
    done

    if [ "${#blockers[@]}" -gt 0 ]; then
        echo -e "${RED}ERROR: --cleanup --all cannot continue because domain cleanup is incomplete.${NC}"
        echo -e "${RED}The following paths contain deployed, generated, non-empty, or unrecognized state:${NC}"
        printf '  - %s\n' "${blockers[@]}"
        echo ""
        echo -e "${YELLOW}No files were removed. Run the matching domain cleanup first, for example:${NC}"
        echo "  ./omnia.sh --run <domain> --tags cleanup"
        echo ""
        echo -e "${YELLOW}For telemetry, include delete_sinks_volume=true to also remove log, input, and output directories:${NC}"
        echo "  ./omnia.sh --run telemetry --tags cleanup -e delete_sinks_volume=true"
        echo ""

        # Check if telemetry blockers exist and add kube_vip hint
        local has_telemetry_blockers=false
        for blocker in "${blockers[@]}"; do
            if [[ "$blocker" == *"/telemetry/"* ]]; then
                has_telemetry_blockers=true
                break
            fi
        done
        if [ "$has_telemetry_blockers" = true ]; then
            local orchestrator_root="${ORCHESTRATOR_DATA_PATH:-${OMNIA_DATA_PATH}/orchestrator}"
            echo -e "${YELLOW}If telemetry cleanup skips due to missing kube_vip, ensure cluster_inventory is set in telemetry_config.yml:${NC}"
            echo "  cluster_inventory: \"${orchestrator_root}/output/${OMNIA_PROJECT_NAME}/orchestrator_inventory.yml\""
        fi
        echo ""
        echo -e "${YELLOW}Log/output trees containing only empty directories and Build Stream initializer files are allowed.${NC}"
        echo -e "${YELLOW}Remove any intentionally retained paths reported above and retry.${NC}"
        echo ""
        return 1
    fi
}

cleanup_domain_initializer_artifacts() {
    local domain init_script

    for domain in "${DOMAINS[@]}"; do
        init_script="${SRC_DIR}/${domain}/domain-init.sh"
        if [ ! -x "$init_script" ]; then
            echo -e "${RED}ERROR: Domain cleanup helper is missing or not executable: ${init_script}${NC}" >&2
            return 1
        fi
        DOMAIN_INIT_LOG_ROOT="/var/log/omnia" "$init_script" --cleanup
    done
}

# Safely remove a directory tree during cleanup. Guards every recursive delete
# against symlink/TOCTOU and unvalidated-path mistakes (CWE-59, CWE-367,
# CWE-73): it refuses an empty path, refuses a path whose final component is a
# symbolic link, resolves the path, refuses the same deny-list of system
# directories as validate_full_cleanup_state(), and passes --one-file-system so
# a swapped-in mount/symlink parent cannot carry the delete into another tree.
safe_rm_dir() {
    local target="$1"
    local resolved

    if [ -z "$target" ]; then
        echo -e "${RED}ERROR: Refusing to remove an empty path.${NC}" >&2
        return 1
    fi
    if [ -L "$target" ]; then
        echo -e "${RED}ERROR: Refusing to remove a symbolic link: ${target}${NC}" >&2
        return 1
    fi
    if ! resolved="$(/usr/bin/realpath -m -- "$target")"; then
        echo -e "${RED}ERROR: Cannot resolve path for removal: ${target}${NC}" >&2
        return 1
    fi
    if [[ "$resolved" != /* ]] || [[ "$resolved" =~ ^(/|/boot|/dev|/etc|/home|/media|/mnt|/opt|/proc|/root|/run|/srv|/sys|/tmp|/usr|/var)$ ]]; then
        echo -e "${RED}ERROR: Refusing to remove unsafe system path: ${resolved} (from ${target})${NC}" >&2
        return 1
    fi

    # Only paths inside the configured data path, or the configured venv itself,
    # may be removed (CWE-73). Both anchors are resolved the same way.
    local data_root venv_root
    data_root="$(/usr/bin/realpath -m -- "${OMNIA_DATA_PATH:-/nonexistent}")"
    venv_root="$(/usr/bin/realpath -m -- "${OMNIA_VENV_PATH:-/nonexistent}")"
    if [ "$resolved" != "$data_root" ] && [[ "$resolved" != "$data_root"/* ]] \
        && [ "$resolved" != "$venv_root" ]; then
        echo -e "${RED}ERROR: Refusing to remove a path outside the Omnia data/venv paths: ${resolved}${NC}" >&2
        return 1
    fi

    /usr/bin/rm -rf --one-file-system -- "$resolved"
}

cleanup_omnia() {
    local cleanup_all="${1:-false}"
    local skip_approval="${2:-false}"
    local confirm=""
    load_env

    echo -e "${BLUE}================================================================================${NC}"
    echo -e "${BLUE}               Omnia Cleanup${NC}"
    echo -e "${BLUE}================================================================================${NC}"
    echo ""

    if [ "$cleanup_all" = true ]; then
        # Refuse before prompting or deleting if lifecycle cleanup is pending.
        validate_full_cleanup_state || return 1

        echo -e "${RED}WARNING: This will remove ALL Omnia data including:${NC}"
        echo -e "  - Python venv:          ${OMNIA_VENV_PATH}"
        echo -e "  - System env:           ${SYSTEM_ENV_FILE}"
        echo -e "  - Profile drop-in:      ${PROFILE_DROP_IN}"
        echo -e "  - omnia-cli:            /usr/local/bin/omnia-cli"
        echo -e "  - Bash completion:      /etc/bash_completion.d/omnia-bash-completion"
        echo -e "  - Activation script:    ${OMNIA_DATA_PATH}/activate-omnia.sh"
        echo -e "  - Initializer input data: ${OMNIA_DATA_PATH}/<domain>/input"
        echo -e "  - Remaining Omnia data:      ${OMNIA_DATA_PATH}/"
    else
        echo -e "${YELLOW}This will remove the Omnia venv, system environment files, omnia-cli, and dependency cache:${NC}"
        echo -e "  - Python venv:          ${OMNIA_VENV_PATH}"
        echo -e "  - System env:           ${SYSTEM_ENV_FILE}"
        echo -e "  - Profile drop-in:      ${PROFILE_DROP_IN}"
        echo -e "  - omnia-cli:            /usr/local/bin/omnia-cli"
        echo -e "  - Bash completion:      /etc/bash_completion.d/omnia-bash-completion"
        echo -e "  - Activation script:    ${OMNIA_DATA_PATH}/activate-omnia.sh"
        echo -e "  - Dependency cache:     ${OMNIA_DATA_PATH}/.data/deps-cache/"
        echo ""
        echo -e "${GREEN}Runtime data at ${OMNIA_DATA_PATH}/ (input, output, logs) will be preserved.${NC}"
        echo -e "${YELLOW}Use --cleanup --all for a guarded full reset.${NC}"
    fi

    echo ""
    if [ "$skip_approval" = true ]; then
        echo -e "${YELLOW}Confirmation skipped by --skip-approval. Cleanup will start immediately.${NC}"
    else
        if [ "$cleanup_all" = true ]; then
            if ! read -r -p "Type 'yes' to permanently remove the Omnia environment and all remaining data: " confirm; then
                echo -e "${RED}ERROR: Confirmation input was not available. No files were removed.${NC}" >&2
                echo -e "${YELLOW}Run interactively, or use --skip-approval only in trusted automation.${NC}" >&2
                return 1
            fi
        elif ! read -r -p "Type 'yes' to remove the Omnia environment while preserving runtime data: " confirm; then
            echo -e "${RED}ERROR: Confirmation input was not available. No files were removed.${NC}" >&2
            echo -e "${YELLOW}Run interactively, or use --skip-approval only in trusted automation.${NC}" >&2
            return 1
        fi
        if [ "$confirm" != "yes" ]; then
            echo -e "${YELLOW}Cleanup cancelled. No files were removed.${NC}"
            return 0
        fi
    fi

    echo ""

    if [ "$cleanup_all" = true ]; then
        echo -e "${BLUE}Removing domain initializer input and log artifacts${NC}"
        cleanup_domain_initializer_artifacts
        # Close the preflight-to-delete race before global cleanup starts.
        validate_full_cleanup_state || return 1
    fi

    # Remove venv — require pyvenv.cfg to confirm this is actually a Python
    # virtual environment and not a mis-configured path (CWE-73).
    if [ -d "$OMNIA_VENV_PATH" ]; then
        if [ ! -f "$OMNIA_VENV_PATH/pyvenv.cfg" ]; then
            echo -e "${RED}ERROR: ${OMNIA_VENV_PATH} exists but does not contain pyvenv.cfg — refusing to remove (not a Python venv).${NC}" >&2
            return 1
        fi
        echo -e "${BLUE}Removing venv: ${OMNIA_VENV_PATH}${NC}"
        safe_rm_dir "$OMNIA_VENV_PATH" || return 1
        echo -e "  ${GREEN}Removed.${NC}"
    else
        echo -e "  ${YELLOW}Venv not found at ${OMNIA_VENV_PATH} — skipping.${NC}"
    fi

    # Remove activation script
    if [ -f "${OMNIA_DATA_PATH}/activate-omnia.sh" ]; then
        echo -e "${BLUE}Removing activation script${NC}"
        rm -f "${OMNIA_DATA_PATH}/activate-omnia.sh"
        echo -e "  ${GREEN}Removed.${NC}"
    fi

    # Remove system env file
    if [ -f "$SYSTEM_ENV_FILE" ]; then
        echo -e "${BLUE}Removing system env: ${SYSTEM_ENV_FILE}${NC}"
        rm -f "$SYSTEM_ENV_FILE"
        echo -e "  ${GREEN}Removed.${NC}"
    fi
    # Remove empty /etc/omnia dir
    if [ -d "$SYSTEM_ENV_DIR" ]; then
        rmdir "$SYSTEM_ENV_DIR" 2>/dev/null || true
    fi

    # Remove profile drop-in
    if [ -f "$PROFILE_DROP_IN" ]; then
        echo -e "${BLUE}Removing profile drop-in: ${PROFILE_DROP_IN}${NC}"
        rm -f "$PROFILE_DROP_IN"
        echo -e "  ${GREEN}Removed.${NC}"
    fi

    # Remove omnia-cli from /usr/local/bin
    if [ -f "/usr/local/bin/omnia-cli" ]; then
        echo -e "${BLUE}Removing omnia-cli from /usr/local/bin/omnia-cli${NC}"
        rm -f /usr/local/bin/omnia-cli
        echo -e "  ${GREEN}Removed.${NC}"
    fi

    # Remove Bash completion
    if [ -f "/etc/bash_completion.d/omnia-bash-completion" ]; then
        echo -e "${BLUE}Removing Bash completion from /etc/bash_completion.d/omnia-bash-completion${NC}"
        rm -f /etc/bash_completion.d/omnia-bash-completion
        echo -e "  ${GREEN}Removed.${NC}"
    fi

    # Remove dependency cache (tied to venv, not user data)
    local deps_cache_dir="${OMNIA_DATA_PATH}/.data/deps-cache"
    if [ -d "$deps_cache_dir" ]; then
        echo -e "${BLUE}Removing dependency cache: ${deps_cache_dir}${NC}"
        safe_rm_dir "$deps_cache_dir" || return 1
        echo -e "  ${GREEN}Removed.${NC}"
    fi

    # The full-cleanup preflight proved that no deployed domain state existed
    # before deletion began.
    if [ "$cleanup_all" = true ]; then
        if [ -d "$OMNIA_DATA_PATH" ]; then
            echo -e "${BLUE}Removing all data: ${OMNIA_DATA_PATH}${NC}"
            safe_rm_dir "$OMNIA_DATA_PATH" || return 1
            echo -e "  ${GREEN}Removed.${NC}"
        fi
    fi

    echo ""
    echo -e "${GREEN}================================================================================${NC}"
    echo -e "${GREEN}               Cleanup Complete${NC}"
    echo -e "${GREEN}================================================================================${NC}"
    if [ "$cleanup_all" = true ]; then
        echo -e "  ${GREEN}All Omnia data, venv, and system env files have been removed.${NC}"
    else
        echo -e "  ${GREEN}Venv, system env files, and dependency cache removed. Runtime data at ${OMNIA_DATA_PATH}/ preserved.${NC}"
    fi
    echo ""
}

# ─────────────────────────────────────────────────────────────────────────────
# Catalog Selection and Copy
# ─────────────────────────────────────────────────────────────────────────────
_catalog_sources() {
    local default_catalog="${SCRIPT_DIR}/samples/catalog_rhel.json"
    local variants_dir="${SCRIPT_DIR}/samples/catalogs"

    [ -f "$default_catalog" ] && printf '%s\n' "$default_catalog"
    if [ -d "$variants_dir" ]; then
        find "$variants_dir" -type f -name '*.json' -print 2>/dev/null | sort
    fi
}

_catalog_selector() {
    local source="$1"

    if [ "$source" = "${SCRIPT_DIR}/samples/catalog_rhel.json" ]; then
        printf '%s' "default"
    else
        printf '%s' "${source#"${SCRIPT_DIR}/samples/catalogs/"}"
    fi
}

_catalog_metadata() {
    local source="$1"

    if ! command -v python3 >/dev/null 2>&1; then
        printf '%s\n' \
            "$(basename "$source")" \
            "Catalog description unavailable because python3 is not installed." \
            "Catalog analysis unavailable because python3 is not installed."
        return 0
    fi

    python3 - "$source" <<'PY'
import json
import re
import sys
from pathlib import Path


source = Path(sys.argv[1])


def one_line(value, fallback):
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return text or fallback


try:
    with source.open(encoding="utf-8") as stream:
        document = json.load(stream)
    catalog = document.get("catalog", {})
    layers = catalog.get("functionallayer", [])
    if not isinstance(layers, list):
        layers = []

    layer_names = [
        str(layer.get("name", ""))
        for layer in layers
        if isinstance(layer, dict)
    ]
    components = [
        str(component)
        for layer in layers
        if isinstance(layer, dict)
        for component in layer.get("components", [])
    ]
    groups = catalog.get("groups", {})
    group_names = list(groups) if isinstance(groups, dict) else []

    workloads = []
    if any(name.startswith("slurm_") for name in layer_names):
        workloads.append("Slurm")
    if any(
        name.startswith(("service_kube_", "service_k8s_"))
        for name in layer_names
    ):
        workloads.append("service Kubernetes")
    if not workloads:
        workloads.append("base OS only")

    versions = {
        (int(match.group(1)), int(match.group(2)))
        for name in layer_names
        for match in [re.search(r"_rhel_(\d+)_(\d+)(?:_|$)", name)]
        if match
    }
    version_text = " + ".join(
        f"{major}.{minor}" for major, minor in sorted(versions)
    ) or "not detected"

    architectures = [
        architecture
        for architecture in ("x86_64", "aarch64")
        if any(architecture in name for name in layer_names)
    ]
    architecture_text = " + ".join(architectures) or "not detected"
    vast_included = any(
        "vast" in value.lower() for value in group_names + components
    )

    name = one_line(catalog.get("name"), source.name)
    description = one_line(
        catalog.get("description"), "No catalog description is defined."
    )
    analysis = " | ".join(
        (
            f"RHEL {version_text}",
            f"Workloads: {' + '.join(workloads)}",
            f"Architectures: {architecture_text}",
            f"VAST client: {'included' if vast_included else 'not included'}",
            f"Functional layers: {len(layers)}",
        )
    )
except (AttributeError, OSError, ValueError, TypeError) as error:
    name = source.name
    description = one_line(
        f"Unable to read catalog metadata: {error}",
        "Unable to read catalog metadata.",
    )
    analysis = "Catalog analysis unavailable."

print(name)
print(description)
print(analysis)
PY
}

_print_catalog_details() {
    local source="$1"
    local prefix="${2:-  }"
    local details=()
    mapfile -t details < <(_catalog_metadata "$source")

    printf '%sName:        %s\n' "$prefix" "${details[0]:-$(basename "$source")}"
    printf '%sDescription: %s\n' "$prefix" "${details[1]:-No catalog description is defined.}"
    printf '%sAnalysis:    %s\n' "$prefix" "${details[2]:-Catalog analysis unavailable.}"
}

list_catalogs() {
    local sources=()
    mapfile -t sources < <(_catalog_sources)

    echo -e "${BLUE}================================================================================${NC}"
    echo -e "${BLUE}               Bundled Catalogs${NC}"
    echo -e "${BLUE}================================================================================${NC}"
    echo ""

    if [ "${#sources[@]}" -eq 0 ]; then
        echo -e "${RED}ERROR: No bundled catalog JSON files were found under ${SCRIPT_DIR}/samples${NC}"
        return 1
    fi

    local idx=0 source selector
    for source in "${sources[@]}"; do
        idx=$((idx + 1))
        selector=$(_catalog_selector "$source")
        printf '  %2d) %s\n' "$idx" "$selector"
        _print_catalog_details "$source" "      "
        printf '      Source:      %s\n\n' "$source"
    done
    echo -e "${DIM}Use the selector or number with: ./omnia.sh --select-catalog <selection>${NC}"
}

_resolve_catalog_source() {
    local selection="$1"
    local sources=()
    mapfile -t sources < <(_catalog_sources)

    # Preserve legacy selectors after catalogs moved below the rhel directory.
    case "$selection" in
        10.0/*|10.2/*)
            selection="rhel/${selection}"
            ;;
    esac

    if [[ "$selection" =~ ^[0-9]+$ ]]; then
        if [ "$selection" -lt 1 ] || [ "$selection" -gt "${#sources[@]}" ]; then
            return 1
        fi
        printf '%s' "${sources[$((selection - 1))]}"
        return 0
    fi

    local source selector matched="" matches=0
    for source in "${sources[@]}"; do
        selector=$(_catalog_selector "$source")
        if [ "$selection" = "$selector" ] || [ "$selection" = "$(basename "$source")" ]; then
            matched="$source"
            matches=$((matches + 1))
        fi
    done

    if [ "$matches" -ne 1 ]; then
        return 1
    fi

    printf '%s' "$matched"
}

_validate_catalog_json() {
    local source="$1"

    if command -v python3 >/dev/null 2>&1; then
        python3 -m json.tool "$source" >/dev/null
    elif command -v jq >/dev/null 2>&1; then
        jq empty "$source" >/dev/null
    else
        echo -e "${YELLOW}WARNING: python3/jq not found; skipping JSON syntax validation.${NC}"
    fi
}

select_catalog() {
    local selection="${1:-}"
    load_env

    if [ -z "$selection" ]; then
        list_catalogs
        echo ""
        echo -n "Select a catalog by number or name (q to cancel): "
        if ! read -r selection; then
            echo -e "${RED}ERROR: A catalog selection is required.${NC}"
            return 1
        fi
    fi

    case "$selection" in
        q|Q|quit|cancel)
            echo -e "${DIM}Catalog selection cancelled.${NC}"
            return 0
            ;;
    esac

    local catalog_source
    if ! catalog_source=$(_resolve_catalog_source "$selection"); then
        echo -e "${RED}ERROR: Unknown or ambiguous catalog selection: ${selection}${NC}"
        echo -e "${YELLOW}Run './omnia.sh --list-catalogs' and use an exact selector.${NC}"
        return 1
    fi

    local default_target="${OMNIA_DATA_PATH}/catalog/catalog_rhel.json"
    local catalog_target="${CATALOG_FILE_PATH:-$default_target}"
    local target_dir
    target_dir=$(dirname "$catalog_target")

    if [[ "$catalog_target" != /* ]] || [[ "$catalog_target" != *.json ]]; then
        echo -e "${RED}ERROR: CATALOG_FILE_PATH must be an absolute .json path: ${catalog_target}${NC}"
        return 1
    fi
    if [ -L "$catalog_target" ]; then
        echo -e "${RED}ERROR: Refusing to replace a symbolic-link catalog target: ${catalog_target}${NC}"
        return 1
    fi
    if [ -e "$catalog_target" ] && [ ! -f "$catalog_target" ]; then
        echo -e "${RED}ERROR: Catalog target exists but is not a regular file: ${catalog_target}${NC}"
        return 1
    fi
    if ! _validate_catalog_json "$catalog_source"; then
        echo -e "${RED}ERROR: Selected catalog is not valid JSON: ${catalog_source}${NC}"
        return 1
    fi

    echo -e "${BLUE}Selected catalog:${NC} $(_catalog_selector "$catalog_source")"
    _print_catalog_details "$catalog_source" "  "
    echo -e "${BLUE}Source:${NC}           ${catalog_source}"
    echo -e "${BLUE}Active target:${NC}    ${catalog_target}"

    mkdir -p "$target_dir"

    if [ -f "$catalog_target" ] && cmp -s "$catalog_source" "$catalog_target"; then
        echo -e "${GREEN}Catalog is already active: $(_catalog_selector "$catalog_source")${NC}"
        echo -e "  ${GREEN}${catalog_target}${NC}"
        return 0
    fi

    local backup_file=""
    if [ -f "$catalog_target" ]; then
        echo ""
        echo -n "Replace the active catalog and keep a timestamped backup? [yes/no]: "
        local answer
        if ! read -r answer; then
            echo -e "${RED}ERROR: Confirmation is required to replace the active catalog.${NC}"
            return 1
        fi
        case "$answer" in
            yes|YES|Yes|y|Y) ;;
            *)
                echo -e "${DIM}Catalog selection cancelled.${NC}"
                return 0
                ;;
        esac

        backup_file="${catalog_target}.backup.$(date -u +%Y%m%dT%H%M%S%NZ)"
        cp -p -- "$catalog_target" "$backup_file"
        echo -e "${GREEN}Backup:${NC}          ${backup_file}"
    fi

    local temporary_file
    temporary_file=$(mktemp "${target_dir}/.omnia-catalog.XXXXXX")
    if ! install -m 0644 "$catalog_source" "$temporary_file"; then
        rm -f -- "$temporary_file"
        return 1
    fi
    if ! mv -f -- "$temporary_file" "$catalog_target"; then
        rm -f -- "$temporary_file"
        return 1
    fi

    echo -e "${GREEN}Catalog selected and activated successfully.${NC}"
    echo -e "  ${GREEN}CATALOG_FILE_PATH=${catalog_target}${NC}"
    if command -v sha256sum >/dev/null 2>&1; then
        echo -e "  ${DIM}SHA256: $(sha256sum "$catalog_target" | awk '{print $1}')${NC}"
    fi
}

copy_catalog() {
    load_env

    local catalog_source="${SCRIPT_DIR}/samples/catalog_rhel.json"
    local default_target="${OMNIA_DATA_PATH}/catalog/catalog_rhel.json"
    local catalog_target="${CATALOG_FILE_PATH:-$default_target}"
    local target_dir
    target_dir=$(dirname "$catalog_target")

    echo -e "${BLUE}================================================================================${NC}"
    echo -e "${BLUE}               Catalog Setup${NC}"
    echo -e "${BLUE}================================================================================${NC}"
    echo ""

    if [ ! -f "$catalog_source" ]; then
        echo -e "${RED}ERROR: Catalog source not found: ${catalog_source}${NC}"
        return 1
    fi
    if [[ "$catalog_target" != /* ]] || [[ "$catalog_target" != *.json ]]; then
        echo -e "${RED}ERROR: CATALOG_FILE_PATH must be an absolute .json path: ${catalog_target}${NC}"
        return 1
    fi

    mkdir -p "$target_dir"
    if [ -e "$catalog_target" ] || [ -L "$catalog_target" ]; then
        echo -e "${GREEN}Preserving existing active catalog:${NC}"
        echo -e "  ${GREEN}${catalog_target}${NC}"
    else
        install -m 0644 "$catalog_source" "$catalog_target"
        echo -e "${GREEN}Installed default catalog:${NC}"
        echo -e "  ${GREEN}${catalog_target}${NC}"
    fi

    echo ""
    echo -e "${DIM}List bundled variants: ./omnia.sh --list-catalogs${NC}"
    echo -e "${DIM}Select or replace one: ./omnia.sh --select-catalog [selection]${NC}"
    echo ""
}


# ─────────────────────────────────────────────────────────────────────────────
# Check Dependency Version Mismatches Across Domains
# Scans all domain requirements.txt and requirements.yml for the same
# package/collection pinned at different versions.  Exits non-zero if
# mismatches are found.
# ─────────────────────────────────────────────────────────────────────────────
check_deps() {
    echo -e "${BLUE}================================================================================${NC}"
    echo -e "${BLUE}               Dependency Version Audit${NC}"
    echo -e "${BLUE}================================================================================${NC}"
    echo ""

    local has_mismatch=false

    # ── pip requirements.txt ──
    echo -e "${BLUE}Scanning pip requirements.txt across domains...${NC}"
    declare -A pip_versions  # key = normalized_pkg, value = "domain:spec domain:spec ..."
    for domain in "${DOMAINS[@]}"; do
        local req_txt="$SRC_DIR/$domain/requirements.txt"
        [ -f "$req_txt" ] || continue
        while IFS= read -r line; do
            # Skip comments and blanks
            [[ "$line" =~ ^[[:space:]]*# ]] && continue
            [[ "$line" =~ ^[[:space:]]*$ ]] && continue
            # Extract package name and version spec
            local pkg spec
            pkg="$(echo "$line" | sed -E 's/([a-zA-Z0-9_-]+).*/\1/' | tr '[:upper:]' '[:lower:]' | tr '_' '-')"
            spec="$(echo "$line" | sed -E 's/[a-zA-Z0-9_-]+//')"
            pip_versions["$pkg"]+="${domain}:${spec} "
        done < "$req_txt"
    done

    local pip_mismatches=0
    if [ ${#pip_versions[@]} -gt 0 ]; then
        for pkg in $(echo "${!pip_versions[@]}" | tr ' ' '\n' | sort); do
            local entries="${pip_versions[$pkg]}"
            # Extract unique version specs
            local unique_specs
            unique_specs=$(echo "$entries" | tr ' ' '\n' | grep -v '^$' | sed 's/^[^:]*://' | sort -u | wc -l)
            if [ "$unique_specs" -gt 1 ]; then
                echo -e "  ${RED}MISMATCH: ${pkg}${NC}"
                for entry in $entries; do
                    local d="${entry%%:*}"
                    local v="${entry#*:}"
                    echo -e "    ${YELLOW}${d}: ${v}${NC}"
                done
                pip_mismatches=$((pip_mismatches + 1))
                has_mismatch=true
            fi
        done
    fi

    if [ "$pip_mismatches" -eq 0 ]; then
        echo -e "  ${GREEN}No pip version mismatches found.${NC}"
    else
        echo -e "  ${RED}${pip_mismatches} pip package(s) have version mismatches.${NC}"
    fi
    echo ""

    # ── Galaxy requirements.yml ──
    echo -e "${BLUE}Scanning Galaxy requirements.yml across domains...${NC}"
    declare -A galaxy_versions  # key = collection_name, value = "domain:version ..."
    for domain in "${DOMAINS[@]}"; do
        local req_yml="$SRC_DIR/$domain/requirements.yml"
        [ -f "$req_yml" ] || continue
        # Parse YAML manually (name/version pairs)
        local current_name=""
        while IFS= read -r line; do
            [[ "$line" =~ ^[[:space:]]*# ]] && continue
            if [[ "$line" =~ name:[[:space:]]*(.+) ]]; then
                current_name="${BASH_REMATCH[1]}"
                current_name="$(echo "$current_name" | tr -d '"' | tr -d "'" | xargs)"
            elif [[ "$line" =~ version:[[:space:]]*(.+) ]] && [ -n "$current_name" ]; then
                local ver="${BASH_REMATCH[1]}"
                ver="$(echo "$ver" | tr -d '"' | tr -d "'" | xargs)"
                galaxy_versions["$current_name"]+="${domain}:${ver} "
                current_name=""
            fi
        done < "$req_yml"
    done

    local galaxy_mismatches=0
    if [ ${#galaxy_versions[@]} -gt 0 ]; then
        for col in $(echo "${!galaxy_versions[@]}" | tr ' ' '\n' | sort); do
            local entries="${galaxy_versions[$col]}"
            local unique_specs
            unique_specs=$(echo "$entries" | tr ' ' '\n' | grep -v '^$' | sed 's/^[^:]*://' | sort -u | wc -l)
            if [ "$unique_specs" -gt 1 ]; then
                echo -e "  ${RED}MISMATCH: ${col}${NC}"
                for entry in $entries; do
                    local d="${entry%%:*}"
                    local v="${entry#*:}"
                    echo -e "    ${YELLOW}${d}: ${v}${NC}"
                done
                galaxy_mismatches=$((galaxy_mismatches + 1))
                has_mismatch=true
            fi
        done
    fi

    if [ "$galaxy_mismatches" -eq 0 ]; then
        echo -e "  ${GREEN}No Galaxy version mismatches found.${NC}"
    else
        echo -e "  ${RED}${galaxy_mismatches} Galaxy collection(s) have version mismatches.${NC}"
    fi
    echo ""

    # ── Summary ──
    local total=$((pip_mismatches + galaxy_mismatches))
    if [ "$has_mismatch" = true ]; then
        echo -e "${RED}================================================================================${NC}"
        echo -e "${RED}  ${total} mismatch(es) found — align versions across domains to avoid conflicts.${NC}"
        echo -e "${RED}================================================================================${NC}"
        return 1
    else
        echo -e "${GREEN}================================================================================${NC}"
        echo -e "${GREEN}  All dependency versions are consistent across domains.${NC}"
        echo -e "${GREEN}================================================================================${NC}"
        return 0
    fi
}


# ─────────────────────────────────────────────────────────────────────────────
# Help
# ─────────────────────────────────────────────────────────────────────────────
show_help() {
    cat <<EOF
Omnia Infrastructure Manager (OIM) — v${OMNIA_RELEASE}

PREREQUISITE:
  Before the first --setup-venv, edit src/main/omnia.env.
  After the first setup, edit /etc/omnia/omnia.env; setup preserves it.

USAGE:
  $0 <command> [options]

SETUP COMMANDS (run once, in order):
  --setup-venv, -s      Create/update the shared Python venv, then run all
                        domain-init.sh scripts (pip deps, Galaxy collections,
                        log dirs, input file staging) and install the default
                        catalog only when no active catalog exists.
  --init, -i [domain,...]
                        Re-run domain-init.sh scripts only (no venv rebuild).
                        Optionally specify comma-separated domains to init.
                        Default: all domains.  Runs automatically with -s.
                        Examples:
                          ./omnia.sh -i                  # all domains
                          ./omnia.sh -i telemetry        # single domain
                          ./omnia.sh -i repo_manager,telemetry  # specific set

EXECUTION COMMANDS:
  --prepare-base [options]
                        Prepare three base infrastructure domains in dependency order.
                        Runs validation → credentials → prepare. Validation uses
                        precheck for repo_manager and validate for the other domains.
                        Domains: repo_manager, image_build_manager, orchestrator
                        Options:
                          --skip <list>       Comma-separated domains to skip
                          --dry-run           Show what would be prepared
                        Example:
                          ./omnia.sh --prepare-base
                          ./omnia.sh --prepare-base --skip orchestrator
                          ./omnia.sh --prepare-base --dry-run

  --run, -r <domain> [--tags <tags>] [extra ansible args]
                        Activate venv and run the specified domain's playbook.
                        Passes --tags, -e/--extra-vars, and any other arguments
                        to ansible-playbook.

CATALOG COMMANDS:
  --list-catalogs       List bundled catalogs with descriptions and
                        content-derived summaries.
  --select-catalog [selection]
                        Select a bundled catalog interactively, or provide its
                        list number/name, then copy it atomically to
                        CATALOG_FILE_PATH. Existing content is backed up after
                        confirmation.

RECOMMENDED EXECUTION ORDER:
  Domains should be run in this order (each reads the previous domain's output):

    Step 1. repo_manager          Mirror packages, images, pip (writes repo_status.yml)
    Step 2. image_build_manager   Build OS images              (reads repo_status.yml, writes build_status.yml)
    Step 3. discovery [optional]  Discover servers             (writes bmc_pxe_mapping_file.csv)
    Step 4. orchestrator          Deploy cluster + K8s/Slurm   (reads build_status.yml + discovery output)
    Step 5. telemetry             Deploy telemetry on K8s      (requires K8s from step 4)
    Step 6. utils     [optional]  Utility playbooks            (run anytime)

  WARNING: Running a later step without completing earlier steps may fail.
           The CLI will warn you if prerequisite outputs are missing.

  Public tags by domain (use --tags <tag> to select a stage):
    build_stream:        precheck validate credentials prepare execute build cleanup cleanup_hosted_gitlab cleanup_external_gitlab cleanup_build_stream
    discovery:           precheck validate credentials prepare execute cleanup cleanup_credentials
    image_build_manager: precheck validate credentials prepare execute build cleanup cleanup_images
    orchestrator:        precheck validate credentials prepare deploy provision execute validate-deployment pxeboot verify_node_registration manage-functional-group cleanup cleanup_credentials
    repo_manager:        precheck credentials prepare deploy execute download status cleanup cleanup_pulp cleanup_repos catalog_generate catalog_add catalog_delete catalog_validate
    telemetry:           precheck validate validation prepare credentials execute deploy deploy_sinks cleanup cleanup_sinks cleanup_idrac cleanup_ldms cleanup_ome cleanup_powerscale cleanup_ufm cleanup_vast external_kafka external_victoria
    utils:               precheck setup collect install_os oci_image_ingest backup_oim_logs slurm_config_backup slurm_config_cleanup slurm_config_rollback cleanup cleanup_logs cleanup_install_os cleanup_oci_image_ingest cleanup_backup_oim_logs cleanup_slurm_config_backups upgrade rollback

  Flexible functional groups use the single dedicated tag 'manage-functional-group'
  for add, remove, and configure operations; they also publish under default,
  provision, and execute lifecycle flows.

  Without --tags, each playbook runs its full default flow. Tags marked with
  Ansible's "never" tag run only when explicitly selected. Domain playbooks
  validate supported tags and combinations.

DIAGNOSTIC COMMANDS:
  --check-deps          Audit all domain requirements.txt and requirements.yml
                        for version mismatches (e.g. pyyaml>=5.4 vs >=6.0.3).
                        Exits non-zero if any mismatch is found.

CLEANUP COMMANDS:
  --cleanup             Remove venv, system env files (/etc/omnia/omnia.env,
                        /etc/profile.d/omnia-env.sh), omnia-cli, shared Bash
                        completion, activation script, and dependency cache.
                        Runtime data at \$OMNIA_DATA_PATH/ (input, output, logs)
                        is preserved.
  --cleanup --all       Guarded full reset. Refuses to start when a domain has
                        uncleared state; log/output trees containing only empty
                        directories and known Build Stream initializer files are
                        allowed. Run the matching domain cleanup (or remove
                        reported paths) first. Then removes domain input/log
                        paths, the venv, system env, cache, and remaining
                        \$OMNIA_DATA_PATH data.

OPTIONS:
  --deps-only           With -s or -i: install pip/Galaxy deps but skip input file staging.
                        Cannot be used standalone; requires -s or -i.
  --force-deps          With -s or -i: bypass the dependency cache and force a
                        fresh pip install + Galaxy collection install.
  --force-env           With -s: replace /etc/omnia/omnia.env with the repository
                        omnia.env. Existing system configuration is preserved by default.
  --skip <domain,...>   With -s or -i: skip specific domains during init.
                        With --prepare-base: skip only repo_manager,
                        image_build_manager, or orchestrator.
                        Cannot be combined with an explicit -i domain list.
                        Examples:
                          ./omnia.sh -i --skip telemetry
                          ./omnia.sh -s --skip telemetry,utils
                          ./omnia.sh -i --skip build_stream --deps-only
  --dry-run             With -s or -i: show which domains would be initialized.
                        With --prepare-base: show which base domains and phases
                        would run. Does not initialize or prepare domains; other
                        setup steps still run when used with -s.
  --skip-catalog        With -s: skip installation of a missing default catalog.
                        Setup preserves an existing active catalog; use
                        --select-catalog to intentionally replace it.
  --skip-omnia-cli      With -s: skip installing omnia-cli and shared bash completion
                        to /usr/local/bin/ and /etc/bash_completion.d/.
  --skip-approval       With --cleanup: skip the confirmation prompt. Intended
                        only for trusted, unattended automation.
  --help, -h            Show this help message.

DOMAINS:
  ${DOMAINS[*]}

DEPENDENCY CACHING:
  On first run, each domain's requirements.txt and requirements.yml are hashed
  (SHA-256).  On subsequent runs, if the file hasn't changed the install step is
  skipped entirely — saving 10-30 seconds per domain.  Use --force-deps to
  bypass the cache.  Cache files are stored at \$OMNIA_DATA_PATH/.data/deps-cache/.

DIAGNOSTICS (see omnia-cli):
  omnia-cli status [--project <name>]         All domain statuses
  omnia-cli repo_manager [--project <name>]   Repo manager details
  omnia-cli image_build_manager [--project <name>] Image build details
  omnia-cli <domain> [--project <name>]       Any domain status
  omnia-cli output <domain> [file]             List/view domain outputs
  omnia-cli version                           Version info
  omnia-cli help [<domain>]                   CLI help

INSTALL omnia-cli TO PATH (automatic during --setup-venv):
  omnia-cli and shared completion for omnia-cli and omnia.sh are installed automatically.
  To skip: omnia.sh -s --skip-omnia-cli
  Manual: sudo cp omnia-cli /usr/local/bin/ && sudo chmod +x /usr/local/bin/omnia-cli

SYSTEM ENVIRONMENT:
  On the first --setup-venv, the repository omnia.env is installed to:
    /etc/omnia/omnia.env           — system-wide env file
    /etc/profile.d/omnia-env.sh    — auto-sourced on login

  On later runs, /etc/omnia/omnia.env is authoritative and is not overwritten.
  Edit that file for normal changes. Use -s --force-env only to replace it
  intentionally from the repository copy.

  Variables:
    SYSTEM_ADMIN_NIC_IPV4  Admin NIC IPv4 (REQUIRED)
    SYSTEM_ADMIN_NIC_IPV6  Admin NIC IPv6 (optional, enables dual-stack)
    OMNIA_DATA_PATH        Root data directory (default: /opt/omnia)
    OMNIA_PROJECT_NAME     Project name (default: project_default)
    SYSTEM_HOSTNAME        OIM hostname (default: oim)
    SYSTEM_DOMAIN_NAME     Domain name (default: omnia.cluster)
    SYSTEM_OIM_HOSTNAME    Derived FQDN (SYSTEM_HOSTNAME.SYSTEM_DOMAIN_NAME)
    OMNIA_VENV_PATH        Python venv path (default: /opt/omnia/venv)

EXAMPLES:
  # First-time setup:
  vi src/main/omnia.env                        # Set SYSTEM_ADMIN_NIC_IPV4 and other vars
  ./omnia.sh -s                                # Installs env + venv + deps + input files + catalog
  vi /etc/omnia/omnia.env                      # Make environment changes after first setup
  ./omnia.sh -s --force-env                    # Explicitly replace system env from repository
  ./omnia.sh -s --deps-only                    # Installs env + venv + deps (skips input staging)
  ./omnia.sh -s --skip-catalog                 # Do not install a missing default catalog

  # Select the active catalog:
  ./omnia.sh --list-catalogs
  ./omnia.sh --select-catalog                   # Interactive selection
  ./omnia.sh --select-catalog rhel/10.0/slurm_x86_64_no_vast.json

  # Init specific domains (re-stage input files or reinstall deps):
  ./omnia.sh -i                                # All domains
  ./omnia.sh -i telemetry                      # Single domain
  ./omnia.sh -i repo_manager,telemetry         # Comma-separated
  ./omnia.sh -i --force-deps                   # Force reinstall even if cached
  ./omnia.sh -i telemetry --deps-only          # Only deps for telemetry

  # Skip specific domains during init:
  ./omnia.sh -i --skip telemetry               # All except telemetry
  ./omnia.sh -i --skip telemetry,utils         # All except telemetry and utils
  ./omnia.sh -s --skip build_stream            # Full setup, skip build_stream init
  ./omnia.sh -i --skip telemetry --deps-only   # Deps only, skip telemetry

  # Dry-run to preview init:
  ./omnia.sh -i --dry-run                      # Preview which domains would be initialized
  ./omnia.sh -i --dry-run --skip telemetry     # Preview with skip filter

  # Check dependency versions across all domains:
  ./omnia.sh --check-deps                      # Lists any pip/Galaxy version mismatches

  # Prepare base infrastructure domains:
  ./omnia.sh --prepare-base                     # Prepare repo_manager, image_build_manager, orchestrator
  ./omnia.sh --prepare-base --skip orchestrator # Skip orchestrator if not needed
  ./omnia.sh --prepare-base --dry-run           # Preview what would be prepared

  # Run a domain playbook:
  ./omnia.sh --run image_build_manager --tags prepare
  ./omnia.sh -r repo_manager                   # Run the default Repo Manager flow
  ./omnia.sh -r telemetry                      # Run the default Telemetry flow
  ./omnia.sh -r telemetry --tags cleanup -e delete_sinks_volume=true

  # Validate domain input:
  ./omnia.sh --run image_build_manager --tags validate
  ./omnia.sh -r repo_manager --tags precheck

  # Cleanup (remove environment + CLI integration, preserve runtime data):
  ./omnia.sh --cleanup

  # Guarded full cleanup (requires domain lifecycle state to be cleaned first):
  ./omnia.sh --cleanup --all

  # Unattended cleanup (no confirmation prompt):
  ./omnia.sh --cleanup --skip-approval
  ./omnia.sh --cleanup --all --skip-approval

  # Diagnostics:
  omnia-cli status               # All domains
  omnia-cli repo_manager         # Repo manager details
  omnia-cli output telemetry telemetry_status.yml
EOF
}

# ─────────────────────────────────────────────────────────────────────────────
# Main Dispatch
# ─────────────────────────────────────────────────────────────────────────────
main() {
    DEPS_ONLY=false    # Global — used by init_domains()
    FORCE_DEPS=false   # Global — passed to domain-init.sh
    FORCE_ENV=false    # Global — explicitly replace the installed environment
    SKIP_DOMAINS=""    # Global — comma-separated domains to skip during init
    DRY_RUN=false      # Global — preview mode for init
    local CLEANUP_ALL=false
    local CLEANUP_SKIP_APPROVAL=false
    local SKIP_CATALOG=false
    local SKIP_OMNIA_CLI=false
    local catalog_selection=""
    local command=""
    local init_domain_filter=""
    local run_domain_name=""
    local run_extra_args=()

    if [ $# -eq 0 ]; then
        show_help
        exit 0
    fi

    # Parse arguments — first pass to identify the command
    while [ $# -gt 0 ]; do
        case "$1" in
            --setup-venv|-s)
                command="setup-venv"
                shift
                ;;
            --prepare-base)
                command="prepare-base"
                shift
                ;;
            --deps-only)
                DEPS_ONLY=true
                shift
                ;;
            --force-deps)
                FORCE_DEPS=true
                shift
                ;;
            --force-env)
                FORCE_ENV=true
                shift
                ;;
            --skip-catalog)
                SKIP_CATALOG=true
                shift
                ;;
            --skip-omnia-cli)
                SKIP_OMNIA_CLI=true
                shift
                ;;
            --list-catalogs)
                command="list-catalogs"
                shift
                ;;
            --select-catalog)
                command="select-catalog"
                shift
                if [ $# -gt 0 ] && [[ "$1" != --* ]]; then
                    catalog_selection="$1"
                    shift
                fi
                ;;
            --skip)
                if [ $# -lt 2 ] || [[ "$2" == --* ]]; then
                    echo -e "${RED}ERROR: --skip requires a comma-separated list of domains${NC}"
                    echo -e "${YELLOW}Usage: $0 -i --skip telemetry,utils${NC}"
                    echo -e "${YELLOW}Domains: ${DOMAINS[*]}${NC}"
                    exit 1
                fi
                SKIP_DOMAINS="$2"
                shift 2
                ;;
            --dry-run)
                DRY_RUN=true
                shift
                ;;
            --init|-i)
                command="init"
                shift
                # Next arg may be a domain filter (not starting with --)
                if [ $# -gt 0 ] && [[ "$1" != --* ]]; then
                    init_domain_filter="$1"
                    shift
                fi
                ;;
            --check-deps)
                command="check-deps"
                shift
                ;;
            --cleanup)
                command="cleanup"
                shift
                ;;
            --all)
                CLEANUP_ALL=true
                shift
                ;;
            --skip-approval)
                CLEANUP_SKIP_APPROVAL=true
                shift
                ;;
            --run|-r)
                command="run"
                if [ $# -lt 2 ]; then
                    echo -e "${RED}ERROR: --run requires a domain name${NC}"
                    echo -e "${YELLOW}Usage: $0 --run <domain> [--tags <tags>]${NC}"
                    echo -e "${YELLOW}Domains: ${DOMAINS[*]}${NC}"
                    exit 1
                fi
                run_domain_name="$2"
                shift 2
                # Collect remaining args for ansible-playbook
                while [ $# -gt 0 ]; do
                    run_extra_args+=("$1")
                    shift
                done
                ;;
            --help|-h)
                command="help"
                shift
                ;;
            *)
                echo -e "${RED}Unknown option: $1${NC}"
                echo -e "${YELLOW}For status & diagnostics, use: omnia-cli${NC}"
                echo ""
                show_help
                exit 1
                ;;
        esac
    done

    # Setup selects and validates its environment in install_system_env(). Other
    # commands load the already-installed configuration before using defaults.
    if [ "$command" != "setup-venv" ] && [ -f "$SYSTEM_ENV_FILE" ]; then
        source_omnia_env "$SYSTEM_ENV_FILE"
    fi

    # Validate flag combinations
    if [ "$DEPS_ONLY" = true ] && [ "$command" != "setup-venv" ] && [ "$command" != "init" ]; then
        echo -e "${RED}ERROR: --deps-only requires --setup-venv (-s) or --init (-i)${NC}"
        echo -e "${YELLOW}Usage: $0 -s --deps-only or $0 -i --deps-only${NC}"
        exit 1
    fi
    if [ "$FORCE_DEPS" = true ] && [ "$command" != "setup-venv" ] && [ "$command" != "init" ]; then
        echo -e "${RED}ERROR: --force-deps requires --setup-venv (-s) or --init (-i)${NC}"
        echo -e "${YELLOW}Usage: $0 -s --force-deps or $0 -i --force-deps${NC}"
        exit 1
    fi
    if [ "$FORCE_ENV" = true ] && [ "$command" != "setup-venv" ]; then
        echo -e "${RED}ERROR: --force-env requires --setup-venv (-s)${NC}"
        echo -e "${YELLOW}Usage: $0 -s --force-env${NC}"
        exit 1
    fi
    if [ -n "$SKIP_DOMAINS" ] && [ "$command" != "setup-venv" ] && [ "$command" != "init" ] && [ "$command" != "prepare-base" ]; then
        echo -e "${RED}ERROR: --skip requires --setup-venv (-s), --init (-i), or --prepare-base${NC}"
        echo -e "${YELLOW}Usage: $0 -s --skip telemetry or $0 -i --skip telemetry or $0 --prepare-base --skip orchestrator${NC}"
        exit 1
    fi
    if [ -n "$SKIP_DOMAINS" ] && [ -n "$init_domain_filter" ]; then
        echo -e "${RED}ERROR: Cannot use --skip with an explicit domain list${NC}"
        echo -e "${YELLOW}Use either: $0 -i telemetry  OR  $0 -i --skip telemetry${NC}"
        echo -e "${YELLOW}Not both.${NC}"
        exit 1
    fi
    if [ "$DRY_RUN" = true ] && [ "$command" != "init" ] && [ "$command" != "setup-venv" ] && [ "$command" != "prepare-base" ]; then
        echo -e "${RED}ERROR: --dry-run requires --init (-i), --setup-venv (-s), or --prepare-base${NC}"
        echo -e "${YELLOW}Usage: $0 -i --dry-run or $0 --prepare-base --dry-run${NC}"
        exit 1
    fi
    if [ "$CLEANUP_ALL" = true ] && [ "$command" != "cleanup" ]; then
        echo -e "${RED}ERROR: --all is only valid with --cleanup${NC}"
        echo -e "${YELLOW}Usage: $0 --cleanup --all${NC}"
        exit 1
    fi
    if [ "$CLEANUP_SKIP_APPROVAL" = true ] && [ "$command" != "cleanup" ]; then
        echo -e "${RED}ERROR: --skip-approval is only valid with --cleanup${NC}"
        echo -e "${YELLOW}Usage: $0 --cleanup [--all] --skip-approval${NC}"
        exit 1
    fi
    if [ "$SKIP_CATALOG" = true ] && [ "$command" != "setup-venv" ]; then
        echo -e "${RED}ERROR: --skip-catalog requires --setup-venv (-s)${NC}"
        echo -e "${YELLOW}Use --list-catalogs or --select-catalog to manage the active catalog.${NC}"
        exit 1
    fi

    case "$command" in
        setup-venv)
            setup_venv
            init_domains ""

            # Ensure an active catalog exists unless --skip-catalog.
            if [ "$SKIP_CATALOG" = false ]; then
                copy_catalog
            fi

            # Install omnia-cli and shared completion unless --skip-omnia-cli
            if [ "$SKIP_OMNIA_CLI" = false ]; then
                local cli_src="${SCRIPT_DIR}/omnia-cli"
                local completion_src="${SCRIPT_DIR}/omnia-bash-completion"
                local completion_dest="/etc/bash_completion.d/omnia-bash-completion"
                if [ -f "$cli_src" ]; then
                    cp "$cli_src" /usr/local/bin/omnia-cli
                    chmod +x /usr/local/bin/omnia-cli
                    echo -e "${GREEN}Installed omnia-cli to /usr/local/bin/omnia-cli${NC}"
                fi
                if [ -f "$completion_src" ]; then
                    mkdir -p /etc/bash_completion.d
                    cp "$completion_src" "$completion_dest"
                    echo -e "${GREEN}Installed Bash completion for omnia-cli and omnia.sh to ${completion_dest}${NC}"
                fi
            else
                echo -e "${DIM}Skipping omnia-cli install (--skip-omnia-cli)${NC}"
            fi

            # ── Post-setup activation instructions (shown LAST) ──
            echo ""
            echo -e "${GREEN}================================================================================${NC}"
            echo -e "${GREEN}               Setup Complete${NC}"
            echo -e "${GREEN}================================================================================${NC}"
            echo ""
            echo -e "${GREEN}Environment helper created:${NC}"
            echo -e "  ${GREEN}${OMNIA_DATA_PATH}/activate-omnia.sh${NC}"
            echo ""
            echo -e "${YELLOW}Activate in your shell:${NC}"
            echo -e "  ${GREEN}source ${OMNIA_DATA_PATH}/activate-omnia.sh${NC}"
            echo ""
            ;;
        prepare-base)
            prepare_base_domains
            ;;
        init)
            init_domains "$init_domain_filter"
            ;;
        check-deps)
            check_deps
            ;;
        list-catalogs)
            list_catalogs
            ;;
        select-catalog)
            select_catalog "$catalog_selection"
            ;;
        cleanup)
            cleanup_omnia "$CLEANUP_ALL" "$CLEANUP_SKIP_APPROVAL"
            ;;
        run)
            run_domain "$run_domain_name" "${run_extra_args[@]}"
            ;;
        help)
            show_help
            ;;
    esac
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
    main "$@"
fi
