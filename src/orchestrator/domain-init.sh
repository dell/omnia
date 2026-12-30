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
# domain-init.sh — Initialize orchestrator domain runtime environment
# =============================================================================
#
# Performs first-time domain setup:
#   1. Installs Python pip packages from requirements.txt
#   2. Installs Ansible Galaxy collections from requirements.yml
#   3. Creates Ansible log directory:  /var/log/omnia/orchestrator/
#   4. Creates runtime data directories (input, output, log)
#   5. Copies input template files from source tree to runtime data path
#   6. Copies example cloud-init template to runtime data path
#
# Source (flat):   src/orchestrator/input/
# Destination:     <ORCHESTRATOR_DATA_PATH>/input/<project>/
#
# The source input/ directory contains template config files without any
# project subdirectory.  The project directory (e.g. project_default) is
# created ONLY at the runtime destination on the NFS share.
#
# Usage:
#   ./domain-init.sh                       # Uses env vars (must be exported)
#   ./domain-init.sh --force               # Overwrite without prompting
#   ./domain-init.sh --cleanup             # Non-interactive initializer cleanup
#   ./domain-init.sh --deps-only           # Install deps only, skip input staging
#   ORCHESTRATOR_DATA_PATH=/data/orchestrator OMNIA_PROJECT_NAME=prod ./domain-init.sh
#
# Called automatically by: omnia.sh --init  or  omnia.sh --setup-venv
#
# Manual alternative (if not using this script):
#   sudo mkdir -p /var/log/omnia/orchestrator
#   mkdir -p "$ORCHESTRATOR_DATA_PATH"/{input,output,log}/"$OMNIA_PROJECT_NAME"
#   cp -a input/*.yml "$ORCHESTRATOR_DATA_PATH/input/$OMNIA_PROJECT_NAME/"
#   cp -a examples/functional_group_cloud_init_template.yml "$ORCHESTRATOR_DATA_PATH/input/$OMNIA_PROJECT_NAME/"
# =============================================================================

set -euo pipefail

readonly SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
readonly DOMAIN_NAME="orchestrator"

# Color definitions
readonly GREEN='\033[0;32m'
readonly YELLOW='\033[0;33m'
readonly RED='\033[0;31m'
readonly NC='\033[0m'

FORCE_OVERWRITE=false
DEPS_ONLY=false
FORCE_DEPS=false
CLEANUP_MODE=false

# ─────────────────────────────────────────────────────────────────────────────
# Parse arguments
# ─────────────────────────────────────────────────────────────────────────────
_parse_args() {
    for arg in "$@"; do
        case "$arg" in
            --force|-f) FORCE_OVERWRITE=true ;;
            --deps-only) DEPS_ONLY=true ;;
            --force-deps) FORCE_DEPS=true ;;
            --cleanup) CLEANUP_MODE=true ;;
            --help|-h)
                echo "Usage: $0 [--force|-f] [--deps-only] [--force-deps] [--cleanup]"
                echo "  --force, -f     Overwrite existing files without prompting"
                echo "  --deps-only     Skip input file staging (only install deps)"
                echo "  --force-deps    Bypass dep cache and force reinstall of pip/Galaxy deps"
                echo "  --cleanup       Non-interactively remove initializer-owned input and log paths"
                exit 0
                ;;
            *)
                echo -e "${RED}Unknown argument: $arg${NC}" >&2
                echo "Usage: $0 [--force|-f] [--deps-only] [--force-deps] [--cleanup]" >&2
                exit 1
                ;;
        esac
    done

    if [ "$CLEANUP_MODE" = true ] && { [ "$FORCE_OVERWRITE" = true ] || [ "$DEPS_ONLY" = true ] || [ "$FORCE_DEPS" = true ]; }; then
        echo -e "${RED}[${DOMAIN_NAME}] ERROR: --cleanup must be used by itself.${NC}" >&2
        echo "Usage: $0 --cleanup" >&2
        exit 1
    fi
}

# ─────────────────────────────────────────────────────────────────────────────
# Read env vars (must be exported before running)
# ─────────────────────────────────────────────────────────────────────────────
_load_env() {
    OMNIA_DATA_PATH="${OMNIA_DATA_PATH:-/opt/omnia}"
    ORCHESTRATOR_DATA_PATH="${ORCHESTRATOR_DATA_PATH:-${OMNIA_DATA_PATH}/${DOMAIN_NAME}}"
    OMNIA_PROJECT_NAME="${OMNIA_PROJECT_NAME:-project_default}"
    DOMAIN_INIT_LOG_ROOT="${DOMAIN_INIT_LOG_ROOT:-/var/log/omnia}"
}

cleanup_initializer_artifacts() {
    local configured_data_path="${ORCHESTRATOR_DATA_PATH%/}"
    local configured_log_root="${DOMAIN_INIT_LOG_ROOT%/}"
    local data_root
    data_root="$(realpath -m -- "$ORCHESTRATOR_DATA_PATH")"
    local logical_data_root
    logical_data_root="$(realpath -ms -- "$ORCHESTRATOR_DATA_PATH")"
    local log_root
    log_root="$(realpath -m -- "$DOMAIN_INIT_LOG_ROOT")"
    local logical_log_root
    logical_log_root="$(realpath -ms -- "$DOMAIN_INIT_LOG_ROOT")"
    local domain_data_dir="${data_root}"
    local cleanup_paths=("${domain_data_dir}/input" "${domain_data_dir}/log" "${log_root}/${DOMAIN_NAME}")
    case "$data_root" in
        ""|/|/boot|/dev|/etc|/home|/media|/mnt|/opt|/proc|/root|/run|/srv|/sys|/tmp|/usr|/var)
            echo -e "${RED}[${DOMAIN_NAME}] Refusing cleanup for unsafe ORCHESTRATOR_DATA_PATH: ${ORCHESTRATOR_DATA_PATH}${NC}" >&2
            return 1 ;;
    esac
    case "$log_root" in
        ""|/|/boot|/dev|/etc|/home|/media|/mnt|/opt|/proc|/root|/run|/srv|/sys|/tmp|/usr|/var)
            echo -e "${RED}[${DOMAIN_NAME}] Refusing cleanup for unsafe log root: ${DOMAIN_INIT_LOG_ROOT}${NC}" >&2
            return 1 ;;
    esac
    if [ -L "$configured_data_path" ] || [ -L "$configured_log_root" ] ||
       [ "$data_root" != "$logical_data_root" ] || [ "$log_root" != "$logical_log_root" ]; then
        echo -e "${RED}[${DOMAIN_NAME}] Refusing cleanup because a configured cleanup root is a symbolic link.${NC}" >&2
        return 1
    fi
    if [ -L "$domain_data_dir" ] || { [ -e "$domain_data_dir" ] && [ ! -d "$domain_data_dir" ]; }; then
        echo -e "${RED}[${DOMAIN_NAME}] Refusing cleanup because the domain data path is not a regular directory: ${domain_data_dir}${NC}" >&2
        return 1
    fi
    echo -e "${GREEN}[${DOMAIN_NAME}] Cleaning initializer-owned artifacts...${NC}"
    local path
    for path in "${cleanup_paths[@]}"; do
        if [ -e "$path" ] || [ -L "$path" ]; then
            rm -rf -- "$path"
            echo -e "  ${GREEN}[${DOMAIN_NAME}] Removed: ${path}${NC}"
        fi
    done
    rmdir "$domain_data_dir" 2>/dev/null || true
    echo -e "${GREEN}[${DOMAIN_NAME}] Initializer cleanup complete. Deployed resources and domain output were not changed.${NC}"
}

# ─────────────────────────────────────────────────────────────────────────────
# Check if destination has existing files and prompt user
# Returns 0 if safe to proceed, 1 if user declined
# ─────────────────────────────────────────────────────────────────────────────
_check_existing_files() {
    local dest_dir="$1"

    # No destination — safe to proceed
    [ -d "$dest_dir" ] || return 0

    local existing_count
    existing_count=$(find "$dest_dir" -type f 2>/dev/null | wc -l)
    [ "$existing_count" -gt 0 ] || return 0

    # Files exist — check if force mode
    if [ "$FORCE_OVERWRITE" = true ]; then
        echo -e "  ${YELLOW}[${DOMAIN_NAME}] Overwriting ${existing_count} existing file(s) in ${dest_dir} (--force)${NC}"
        return 0
    fi

    # Interactive prompt
    echo -e "  ${YELLOW}[${DOMAIN_NAME}] WARNING: ${existing_count} file(s) already exist in ${dest_dir}${NC}"
    echo -e "  ${YELLOW}Existing files may contain user customizations that will be overwritten.${NC}"

    # List files that would be overwritten
    local src_dir="$SCRIPT_DIR/input"
    local overwrite_list
    overwrite_list=$(cd "$src_dir" && find . -type f | sed 's|^\./||' | sort)
    for f in $overwrite_list; do
        if [ -f "$dest_dir/$f" ]; then
            echo -e "    ${YELLOW}→ $f (exists — will be overwritten)${NC}"
        fi
    done

    # Non-interactive check (piped input, cron, etc.)
    if [ ! -t 0 ]; then
        echo -e "  ${RED}[${DOMAIN_NAME}] Non-interactive mode — skipping overwrite. Use --force to override.${NC}"
        return 1
    fi

    echo -en "  ${YELLOW}Overwrite existing files for project '${OMNIA_PROJECT_NAME}'? [y/N]: ${NC}"
    read -r response
    case "$response" in
        [yY]|[yY][eE][sS]) return 0 ;;
        *)
            echo -e "  ${YELLOW}[${DOMAIN_NAME}] Skipped project '${OMNIA_PROJECT_NAME}' — no files overwritten${NC}"
            return 1
            ;;
    esac
}

_stage_new_files() {
    local src="$1"
    local dest="$2"
    mkdir -p -m 0750 "$dest"
    for item in "$src"/*; do
        [ -e "$item" ] || [ -L "$item" ] || continue
        local fname
        fname="$(basename "$item")"
        if [ ! -e "$dest/$fname" ] && [ ! -L "$dest/$fname" ]; then
            cp -a "$item" "$dest/$fname"
        fi
    done
}

# ─────────────────────────────────────────────────────────────────────────────
# Copy flat input/ files to the runtime project directory
# Source:  src/<domain>/input/            (flat — no project subdirectory)
# Dest:   <ORCHESTRATOR_DATA_PATH>/input/<project>/
# ─────────────────────────────────────────────────────────────────────────────
copy_input_files() {
    local src_dir="$SCRIPT_DIR/input"
    local dest_dir="${ORCHESTRATOR_DATA_PATH}/input/${OMNIA_PROJECT_NAME}"

    if [ ! -d "$src_dir" ]; then
        echo -e "  ${YELLOW}[${DOMAIN_NAME}] No input directory at ${src_dir} — skipping${NC}"
        return 0
    fi

    # Check that source has files (ignore subdirectories)
    local src_count
    src_count=$(find "$src_dir" -maxdepth 1 -type f 2>/dev/null | wc -l)
    if [ "$src_count" -eq 0 ]; then
        echo -e "  ${YELLOW}[${DOMAIN_NAME}] No input files in ${src_dir} — skipping${NC}"
        return 0
    fi

    # Check for existing files and prompt if needed
    if ! _check_existing_files "$dest_dir"; then
        echo -e "  ${YELLOW}[${DOMAIN_NAME}] Staging only new/missing template files in ${dest_dir}${NC}"
        _stage_new_files "$src_dir" "$dest_dir"
        local cloud_init_template="$SCRIPT_DIR/examples/functional_group_cloud_init_template.yml"
        if [ -f "$cloud_init_template" ] && [ ! -e "$dest_dir/functional_group_cloud_init_template.yml" ] && [ ! -L "$dest_dir/functional_group_cloud_init_template.yml" ]; then
            cp -a "$cloud_init_template" "$dest_dir/"
        fi
        return 0
    fi

    mkdir -p -m 0750 "$dest_dir"

    # Use rsync if available (preserves permissions, only copies changed files)
    if command -v rsync >/dev/null 2>&1; then
        rsync -a "$src_dir/" "$dest_dir/" --exclude='.*'
    else
        cp -a "$src_dir"/. "$dest_dir/"
    fi

    local count
    count=$(find "$dest_dir" -type f | wc -l)
    echo -e "  ${GREEN}[${DOMAIN_NAME}] Copied ${count} file(s) → ${dest_dir}${NC}"

    # Copy the reference cloud-init template to the input directory
    local cloud_init_template="$SCRIPT_DIR/examples/functional_group_cloud_init_template.yml"
    if [ -f "$cloud_init_template" ]; then
        cp -a "$cloud_init_template" "$dest_dir/"
        echo -e "  ${GREEN}[${DOMAIN_NAME}] Copied functional_group_cloud_init_template.yml → ${dest_dir}${NC}"
    else
        echo -e "  ${YELLOW}[${DOMAIN_NAME}] Cloud-init template not found at ${cloud_init_template} — skipping${NC}"
    fi
}

# ─────────────────────────────────────────────────────────────────────────────
# Harden permissions on the runtime project input directory.
# Always runs when the directory exists, regardless of whether files were
# copied in this invocation.  This catches files that the user replaced
# after a previous domain-init run (e.g. copying a discovery CSV with
# default 0644 permissions).
#
# Directories 0750; files lose group-write and all "other" access, so
# 0644 becomes 0640 while stricter modes such as 0600 are preserved.
# ─────────────────────────────────────────────────────────────────────────────
harden_input_permissions() {
    local dest_dir="${ORCHESTRATOR_DATA_PATH}/input/${OMNIA_PROJECT_NAME}"

    [ -d "$dest_dir" ] || return 0

    chmod 0750 "$dest_dir"
    find "$dest_dir" -mindepth 1 -type d -exec chmod 0750 {} +
    find "$dest_dir" -type f -exec chmod g-w,o-rwx {} +
}

# ─────────────────────────────────────────────────────────────────────────────
# Create runtime data directories (output + log) and Ansible log directory
# ─────────────────────────────────────────────────────────────────────────────
create_runtime_directories() {
    local output_dir="${ORCHESTRATOR_DATA_PATH}/output/${OMNIA_PROJECT_NAME}"
    local runtime_log_dir="${ORCHESTRATOR_DATA_PATH}/log/${OMNIA_PROJECT_NAME}"
    local ansible_log_dir="/var/log/omnia/${DOMAIN_NAME}"

    for dir in "$output_dir" "$runtime_log_dir" "$ansible_log_dir"; do
        if [ ! -d "$dir" ]; then
            mkdir -p "$dir"
            echo -e "  ${GREEN}[${DOMAIN_NAME}] Created directory: ${dir}${NC}"
        fi
    done

    # Logs and outputs may contain node identities; keep them owner/group only.
    chmod 0750 "$output_dir" "$runtime_log_dir" "$ansible_log_dir"
    # Ansible playbook logs may contain sensitive task output (CWE-532). Ansible appends
    # to an existing log_path file and keeps its mode, so pre-create every phase log_path
    # (top-level and playbooks/*/ansible.cfg) before the chmod.
    local log_file
    while IFS= read -r log_file; do
        if [[ "$log_file" == "${ansible_log_dir}/"* && ! -e "$log_file" ]]; then
            install -m 0640 /dev/null "$log_file"
        fi
    done < <(sed -n 's/^log_path[[:space:]]*=[[:space:]]*//p' \
        "$SCRIPT_DIR"/ansible.cfg "$SCRIPT_DIR"/playbooks/ansible.cfg "$SCRIPT_DIR"/playbooks/*/ansible.cfg 2>/dev/null)
    find "$ansible_log_dir" -maxdepth 1 -type f -name '*.log*' -exec chmod 0640 {} +
}

# ─────────────────────────────────────────────────────────────────────────────
# Install domain-specific pip + Galaxy dependencies
# Expects the shared Omnia venv to be activated before calling this script.
#
# Checksum-based skip: stores a SHA-256 hash of the requirements file after a
# successful install.  On re-run, if the hash matches, the install is skipped
# entirely — saving 10-30 seconds per domain on re-runs.
# Use --force-deps to bypass the cache and force a fresh install.
# ─────────────────────────────────────────────────────────────────────────────
_checksum_file() {
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum "$1" | awk '{print $1}'
    elif command -v shasum >/dev/null 2>&1; then
        shasum -a 256 "$1" | awk '{print $1}'
    else
        echo "no-sha256"
    fi
}

_deps_cache_dir() {
    local cache_dir="${OMNIA_DATA_PATH}/.data/deps-cache"
    mkdir -p "$cache_dir"
    echo "$cache_dir"
}

install_dependencies() {
    local req_txt="$SCRIPT_DIR/requirements.txt"
    local req_yml="$SCRIPT_DIR/requirements.yml"
    local cache_dir
    cache_dir="$(_deps_cache_dir)"

    # pip packages
    if [ -f "$req_txt" ]; then
        if command -v pip >/dev/null 2>&1; then
            local pip_hash pip_cache_file
            pip_hash="$(_checksum_file "$req_txt")"
            pip_cache_file="${cache_dir}/${DOMAIN_NAME}.pip.sha256"

            if [ "$FORCE_DEPS" = false ] && [ -f "$pip_cache_file" ] && [ "$(cat "$pip_cache_file")" = "$pip_hash" ]; then
                echo -e "  ${GREEN}[${DOMAIN_NAME}] pip deps unchanged (cached) — skipped${NC}"
            else
                echo -e "  ${GREEN}[${DOMAIN_NAME}] Installing pip packages ...${NC}"
                if pip install -r "$req_txt" --quiet; then
                    echo "$pip_hash" > "$pip_cache_file"
                else
                    echo -e "  ${YELLOW}[${DOMAIN_NAME}] WARNING: pip install failed — continuing${NC}"
                fi
            fi
        else
            echo -e "  ${YELLOW}[${DOMAIN_NAME}] pip not found (venv not activated?) — skipping pip install${NC}"
        fi
    fi

    # Galaxy collections
    if [ -f "$req_yml" ]; then
        if command -v ansible-galaxy >/dev/null 2>&1; then
            local galaxy_hash galaxy_cache_file
            galaxy_hash="$(_checksum_file "$req_yml")"
            galaxy_cache_file="${cache_dir}/${DOMAIN_NAME}.galaxy.sha256"

            if [ "$FORCE_DEPS" = false ] && [ -f "$galaxy_cache_file" ] && [ "$(cat "$galaxy_cache_file")" = "$galaxy_hash" ]; then
                echo -e "  ${GREEN}[${DOMAIN_NAME}] Galaxy deps unchanged (cached) — skipped${NC}"
            else
                echo -e "  ${GREEN}[${DOMAIN_NAME}] Installing Galaxy collections ...${NC}"
                if ansible-galaxy collection install -r "$req_yml" --force 2>&1 | tail -1; then
                    echo "$galaxy_hash" > "$galaxy_cache_file"
                else
                    echo -e "  ${YELLOW}[${DOMAIN_NAME}] WARNING: Galaxy install failed — continuing${NC}"
                fi
            fi
        else
            echo -e "  ${YELLOW}[${DOMAIN_NAME}] ansible-galaxy not found — skipping Galaxy install${NC}"
        fi
    fi
}

# ─────────────────────────────────────────────────────────────────────────────
# Main
# ─────────────────────────────────────────────────────────────────────────────
main() {
    _parse_args "$@"
    _load_env

    if [ "$CLEANUP_MODE" = true ]; then
        cleanup_initializer_artifacts
        return 0
    fi

    echo -e "${GREEN}[${DOMAIN_NAME}] Initializing domain...${NC}"

    # 1. Install domain-specific dependencies
    install_dependencies

    # 2. Create runtime directories (output, log, ansible log)
    create_runtime_directories

    # 3. Copy flat input files to the runtime project directory (skip if --deps-only)
    if [ "$DEPS_ONLY" = false ]; then
        copy_input_files
    else
        echo -e "  ${YELLOW}[${DOMAIN_NAME}] Skipping input file staging (--deps-only)${NC}"
    fi

    # 4. Harden permissions on all input files — runs unconditionally so
    #    files replaced after a previous init (e.g. discovery CSV copied
    #    with default 0644) are corrected before orchestrator validation.
    #    Runs even with --deps-only since insecure files may already exist.
    harden_input_permissions

    echo -e "${GREEN}[${DOMAIN_NAME}] Domain initialization complete.${NC}"
}

if [ "${BASH_SOURCE[0]}" = "$0" ]; then
    main "$@"
fi
