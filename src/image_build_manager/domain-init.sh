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
# domain-init.sh — Initialize image_build_manager domain runtime environment
# =============================================================================
#
# Performs first-time domain setup:
#   1. Installs Python pip packages from requirements.txt
#   2. Installs Ansible Galaxy collections from requirements.yml
#   3. Creates Ansible log directory:  /var/log/omnia/image_build_manager/
#   4. Copies input template files from source tree to runtime data path
#
# Source (flat):   src/image_build_manager/input/
# Destination:     <OMNIA_DATA_PATH>/image_build_manager/input/<project>/
#
# The source input/ directory contains template config files without any
# project subdirectory.  The project directory (e.g. project_default) is
# created ONLY at the runtime destination on the NFS share.
#
# Usage:
#   ./domain-init.sh                       # Uses env vars (must be exported)
#   ./domain-init.sh --force               # Overwrite without prompting
#   ./domain-init.sh --cleanup             # Non-interactive initializer cleanup
#   OMNIA_DATA_PATH=/opt/omnia OMNIA_PROJECT_NAME=prod ./domain-init.sh
#
# Called automatically by: omnia.sh --init  or  omnia.sh --setup-venv
#
# Manual alternative (if not using this script):
#   sudo mkdir -p /var/log/omnia/image_build_manager
#   mkdir -p /opt/omnia/image_build_manager/input/project_default
#   cp -a input/*.yml /opt/omnia/image_build_manager/input/project_default/
# =============================================================================

set -euo pipefail

readonly SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
readonly DOMAIN_NAME="image_build_manager"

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
    OMNIA_PROJECT_NAME="${OMNIA_PROJECT_NAME:-project_default}"
    DOMAIN_INIT_LOG_ROOT="${DOMAIN_INIT_LOG_ROOT:-/var/log/omnia}"
}

cleanup_initializer_artifacts() {
    local configured_data_path="${OMNIA_DATA_PATH%/}"
    local configured_log_root="${DOMAIN_INIT_LOG_ROOT%/}"
    local data_root
    data_root="$(realpath -m -- "$OMNIA_DATA_PATH")"
    local logical_data_root
    logical_data_root="$(realpath -ms -- "$OMNIA_DATA_PATH")"
    local log_root
    log_root="$(realpath -m -- "$DOMAIN_INIT_LOG_ROOT")"
    local logical_log_root
    logical_log_root="$(realpath -ms -- "$DOMAIN_INIT_LOG_ROOT")"
    local domain_data_dir="${data_root}/${DOMAIN_NAME}"
    local cleanup_paths=("${domain_data_dir}/input" "${domain_data_dir}/log" "${log_root}/${DOMAIN_NAME}")
    case "$data_root" in
        ""|/|/boot|/dev|/etc|/home|/media|/mnt|/opt|/proc|/root|/run|/srv|/sys|/tmp|/usr|/var)
            echo -e "${RED}[${DOMAIN_NAME}] Refusing cleanup for unsafe OMNIA_DATA_PATH: ${OMNIA_DATA_PATH}${NC}" >&2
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

# ─────────────────────────────────────────────────────────────────────────────
# Copy flat input/ files to the runtime project directory
# Source:  src/image_build_manager/input/            (flat — no project subdirectory)
# Dest:   <OMNIA_DATA_PATH>/image_build_manager/input/<project>/
# ─────────────────────────────────────────────────────────────────────────────
copy_input_files() {
    local src_dir="$SCRIPT_DIR/input"
    local dest_dir="${OMNIA_DATA_PATH}/${DOMAIN_NAME}/input/${OMNIA_PROJECT_NAME}"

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
        return 0
    fi

    mkdir -p "$dest_dir"

    # Use rsync if available (preserves permissions, only copies changed files)
    if command -v rsync >/dev/null 2>&1; then
        rsync -a "$src_dir/" "$dest_dir/" --exclude='.*'
    else
        cp -a "$src_dir"/. "$dest_dir/"
    fi

    # Resolve template placeholders in staged config files
    # __OMNIA_DATA_PATH__ → actual OMNIA_DATA_PATH value
    # __PROJECT_NAME__    → actual OMNIA_PROJECT_NAME value
    for yml_file in "$dest_dir"/*.yml; do
        [ -f "$yml_file" ] || continue
        if grep -q '__OMNIA_DATA_PATH__\|__PROJECT_NAME__' "$yml_file" 2>/dev/null; then
            sed -i \
                -e "s|__OMNIA_DATA_PATH__|${OMNIA_DATA_PATH}|g" \
                -e "s|__PROJECT_NAME__|${OMNIA_PROJECT_NAME}|g" \
                "$yml_file"
        fi
    done

    local count
    count=$(find "$dest_dir" -type f | wc -l)
    echo -e "  ${GREEN}[${DOMAIN_NAME}] Copied ${count} file(s) → ${dest_dir}${NC}"
}

# ─────────────────────────────────────────────────────────────────────────────
# Create runtime data directories (output + log) and Ansible log directory
# ─────────────────────────────────────────────────────────────────────────────
create_runtime_directories() {
    local output_dir="${OMNIA_DATA_PATH}/${DOMAIN_NAME}/output/${OMNIA_PROJECT_NAME}"
    local runtime_log_dir="${OMNIA_DATA_PATH}/${DOMAIN_NAME}/log/${OMNIA_PROJECT_NAME}"
    local ansible_log_dir="/var/log/omnia/${DOMAIN_NAME}"

    for dir in "$output_dir" "$runtime_log_dir" "$ansible_log_dir"; do
        if [ ! -d "$dir" ]; then
            mkdir -p "$dir"
            echo -e "  ${GREEN}[${DOMAIN_NAME}] Created directory: ${dir}${NC}"
        fi
    done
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
    # Portable SHA-256: sha256sum (Linux) or shasum (macOS)
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum "$1" | awk '{print $1}'
    elif command -v shasum >/dev/null 2>&1; then
        shasum -a 256 "$1" | awk '{print $1}'
    else
        # Fallback: always install
        echo "no-sha256"
    fi
}

_deps_cache_dir() {
    local cache_dir="${OMNIA_DATA_PATH}/.data/deps-cache"
    mkdir -p "$cache_dir"
    echo "$cache_dir"
}

_collections_installed() {
    local req_yml="$1"
    local collections_dir="${HOME}/.ansible/collections/ansible_collections"
    local missing=0 line name ns nm version installed_version manifest
    local version_re='version:[[:space:]]*"?([^[:space:]"]+)'

    while IFS= read -r line; do
        if [[ "$line" =~ ^[[:space:]]*-[[:space:]]*name:[[:space:]]*([^[:space:]]+) ]]; then
            if [[ -n "$name" ]]; then
                ns="${name%%.*}"
                nm="${name#*.}"
                manifest="${collections_dir}/${ns}/${nm}/MANIFEST.json"
                installed_version=""
                if [[ -f "$manifest" ]]; then
                    installed_version=$(python3 -c "import json; print(json.load(open('$manifest'))['collection_info']['version'])" 2>/dev/null || echo "")
                fi
                if [[ "$version" == "" ]] || [[ "$installed_version" == "$version" ]] || [[ "$version" == "*" ]]; then
                    if [[ -d "${collections_dir}/${ns}/${nm}/plugins" ]] || [[ -d "${collections_dir}/${ns}/${nm}/roles" ]]; then
                        : # ok
                    else
                        echo "  ${YELLOW}[${DOMAIN_NAME}] collection ${name} is installed but missing plugins/roles${NC}" >&2
                        missing=1
                    fi
                else
                    echo "  ${YELLOW}[${DOMAIN_NAME}] collection ${name} version mismatch (need ${version}, have ${installed_version})${NC}" >&2
                    missing=1
                fi
            fi
            name="${BASH_REMATCH[1]}"
            version=""
        elif [[ "$line" =~ $version_re ]]; then
            version="${BASH_REMATCH[1]}"
        fi
    done < "$req_yml"

    if [[ -n "$name" ]]; then
        ns="${name%%.*}"
        nm="${name#*.}"
        manifest="${collections_dir}/${ns}/${nm}/MANIFEST.json"
        installed_version=""
        if [[ -f "$manifest" ]]; then
            installed_version=$(python3 -c "import json; print(json.load(open('$manifest'))['collection_info']['version'])" 2>/dev/null || echo "")
        fi
        if [[ "$version" == "" ]] || [[ "$installed_version" == "$version" ]] || [[ "$version" == "*" ]]; then
            if [[ -d "${collections_dir}/${ns}/${nm}/plugins" ]] || [[ -d "${collections_dir}/${ns}/${nm}/roles" ]]; then
                : # ok
            else
                echo "  ${YELLOW}[${DOMAIN_NAME}] collection ${name} is installed but missing plugins/roles${NC}" >&2
                missing=1
            fi
        else
            echo "  ${YELLOW}[${DOMAIN_NAME}] collection ${name} version mismatch (need ${version}, have ${installed_version})${NC}" >&2
            missing=1
        fi
    fi
    return $missing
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
                    echo -e "  ${RED}[${DOMAIN_NAME}] ERROR: pip install failed${NC}" >&2
                    return 1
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
            elif _collections_installed "$req_yml"; then
                echo -e "  ${GREEN}[${DOMAIN_NAME}] Galaxy deps already installed at pinned versions — skipping${NC}"
                echo "$galaxy_hash" > "$galaxy_cache_file"
            else
                echo -e "  ${GREEN}[${DOMAIN_NAME}] Installing Galaxy collections ...${NC}"
                local attempts=0
                local max_attempts=3
                while [ $attempts -lt $max_attempts ]; do
                    if ansible-galaxy collection install -r "$req_yml" --force 2>&1 | tail -1; then
                        echo "$galaxy_hash" > "$galaxy_cache_file"
                        break
                    else
                        attempts=$((attempts + 1))
                        if [ $attempts -lt $max_attempts ]; then
                            echo -e "  ${YELLOW}[${DOMAIN_NAME}] Galaxy install failed (attempt $attempts/$max_attempts), retrying in 10s...${NC}" >&2
                            sleep 10
                        else
                            echo -e "  ${RED}[${DOMAIN_NAME}] ERROR: Galaxy collection install failed after $max_attempts attempts${NC}" >&2
                            return 1
                        fi
                    fi
                done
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

    echo -e "${GREEN}[${DOMAIN_NAME}] Domain initialization complete.${NC}"
}

main "$@"
