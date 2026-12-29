#!/usr/bin/python3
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
"""Remove selected or complete Pulp content and associated local state."""

import csv
import glob
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

from ansible.module_utils.basic import AnsibleModule
from ansible.module_utils.repo_manager import config
from ansible.module_utils.repo_manager.config import (
    ARCH_SUFFIXES,
    CLEANUP_BASE_PATH_DEFAULT,
    CLEANUP_FILE_TYPES,
    MIRROR_INDEX_FILENAME,
    MIRROR_STATUS_DIR,
    PULP_DISTRIBUTION_ROOT_PARTS,
)
from ansible.module_utils.repo_manager.mirror_status import (
    load_mirror_index,
    remove_repository_sync_state,
    save_mirror_index,
)
from ansible.module_utils.repo_manager.path_resolver import (
    validate_cleanup_child,
    validate_cleanup_root,
)
from ansible.module_utils.repo_manager.registry_utils import (
    get_image_path_for_registry,
)
from ansible.module_utils.repo_manager.security_utils import (
    OS_TYPE_REGEX,
    OS_VERSION_REGEX,
    parse_python_requirement,
    validate_os_type,
    validate_os_version,
    validate_python_repository_id,
)
from ansible.module_utils.repo_manager.shared_artifact_state import (
    SharedArtifactCache,
)
from ansible.module_utils.repo_manager.pulp_commands import (
    build_pulp_entity_command,
    ensure_pulp_command,
    pulp_common_commands,
    pulp_container_commands,
)
from ansible.module_utils.repo_manager.standard_logger import setup_standard_logger

DOCUMENTATION = r"""
---
module: pulp_cleanup
short_description: Clean up Pulp repositories and distributions
description:
  - This module cleans up Pulp repositories, distributions, and remotes.
  - It can selectively remove specific repositories or perform full cleanup.
version_added: "1.0.0"
options:
    cleanup_repos:
      description: Full Pulp RPM repository names, or a single C(all).
      type: list
      elements: str
      default: []
    cleanup_containers:
      description: Tagged or untagged image names, or a single C(all).
      type: list
      elements: str
      default: []
    cleanup_files:
      description: Artifact names or full Pulp File/Python repository names, or a single C(all).
      type: list
      elements: str
      default: []
    registries:
      description: Sanitized configured-registry definitions keyed by registry name.
      type: dict
      default: {}
    base_path:
      description: Base directory for cleanup logs and status files.
      type: path
    repo_store_path:
      description: Repo Manager runtime data directory.
      type: path
    cluster_os_type:
      description: Operating-system family for the cleanup context.
      required: true
      type: str
    cluster_os_version:
      description: Operating-system version for the cleanup context.
      required: true
      type: str
    catalog_execution_contexts:
      description: Catalog OS-version contexts used to select the cleanup log scope.
      type: list
      elements: dict
      default: []
    pulp_repo_file:
      description: Generated DNF repository file to update after cleanup.
      type: path
    repo_status_file:
      description: Consumer status file invalidated after successful cleanup.
      type: path

author:
  - Dell Technologies (@dell)
"""

EXAMPLES = r"""
- name: Clean up all Pulp RPM repositories
  pulp_cleanup:
    cleanup_repos:
      - all

- name: Clean up one image repository and all of its tags
  pulp_cleanup:
    cleanup_containers:
      - registry.k8s.io/pause

- name: Clean up only one image tag
  pulp_cleanup:
    cleanup_containers:
      - docker.io/library/busybox:1.37
"""

RETURN = r"""
results:
  description: Per-object cleanup status and messages.
  type: list
  returned: always
failed_count:
  description: Number of requested cleanup operations that failed.
  type: int
  returned: always
"""
PULP_COMMAND_TIMEOUT = 300
PULP_ORPHAN_CLEANUP_TIMEOUT = 1800


# =============================================================================
# PRETTY TABLE FORMATTING
# =============================================================================

def format_pretty_table(results: List[Dict[str, Any]]) -> str:
    """Format cleanup results into a pretty table."""
    if not results:
        return "No cleanup results to display"

    headers = ["Name", "Type", "Status", "Message"]

    # Calculate column widths
    widths = [len(h) for h in headers]
    for r in results:
        widths[0] = max(widths[0], len(str(r.get('name', ''))))
        widths[1] = max(widths[1], len(str(r.get('type', ''))))
        widths[2] = max(widths[2], len(str(r.get('status', ''))))
        widths[3] = max(widths[3], min(len(str(r.get('message', ''))), 40))

    # Build table
    border = "+" + "+".join("-" * (w + 2) for w in widths) + "+"
    header_row = "|" + "|".join(f" {h.ljust(w)} " for h, w in zip(headers, widths)) + "|"

    lines = [border, header_row, border]

    for r in results:
        msg = str(r.get('message', ''))[:40]
        row = "|" + "|".join([
            f" {str(r.get('name', '')).ljust(widths[0])} ",
            f" {str(r.get('type', '')).ljust(widths[1])} ",
            f" {str(r.get('status', '')).ljust(widths[2])} ",
            f" {msg.ljust(widths[3])} "
        ]) + "|"
        lines.append(row)

    lines.append(border)
    return "\n".join(lines)


# =============================================================================
# COMMAND EXECUTION
# =============================================================================

def run_cmd(cmd: Union[str, Sequence[str]], logger,
            timeout: int = PULP_COMMAND_TIMEOUT) -> Dict[str, Any]:
    """Execute a command without a shell and return its result.

    All callers must pass a list so that user-derived values remain one
    argument and cannot inject additional CLI options via whitespace.
    String commands are rejected to prevent argument/option injection
    (CWE-88, Finding-50).
    """
    if isinstance(cmd, str):
        logger.error("Cleanup command rejected: string commands are not supported")
        return {"rc": 1, "stdout": "", "stderr": "Unable to execute command"}
    try:
        cmd_list = [str(value) for value in cmd]
        result = subprocess.run(
            cmd_list,
            shell=False,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False
        )
        return {"rc": result.returncode, "stdout": result.stdout, "stderr": result.stderr}
    except (subprocess.SubprocessError, OSError):
        logger.error("Cleanup command execution failed")
        return {"rc": 1, "stdout": "", "stderr": "Unable to execute command"}


def run_pulp(command: Sequence[str], logger,
             timeout: int = PULP_COMMAND_TIMEOUT) -> Dict[str, Any]:
    """Run a Pulp CLI command with argument boundaries preserved."""
    return run_cmd(ensure_pulp_command(command), logger, timeout=timeout)


def _atomic_write(path: str, writer_callback) -> None:
    """Write a file through a same-directory temporary file and replace it."""
    directory = os.path.dirname(path) or "."
    os.makedirs(directory, exist_ok=True)
    existing_mode = os.stat(path).st_mode & 0o777 if os.path.exists(path) else None
    descriptor, temporary_path = tempfile.mkstemp(
        prefix=f".{os.path.basename(path)}.", suffix=".tmp", dir=directory
    )
    try:
        with os.fdopen(descriptor, "w", newline="", encoding="utf-8") as stream:
            writer_callback(stream)
            stream.flush()
            os.fsync(stream.fileno())
        if existing_mode is not None:
            os.chmod(temporary_path, existing_mode)
        os.replace(temporary_path, path)
    finally:
        if os.path.exists(temporary_path):
            os.unlink(temporary_path)


def _atomic_write_csv(path: str, fieldnames: Sequence[str],
                      rows: Sequence[Dict[str, Any]],
                      extrasaction: str = "raise") -> None:
    """Atomically replace one CSV file."""
    def _write(stream):
        writer = csv.DictWriter(
            stream, fieldnames=fieldnames, extrasaction=extrasaction
        )
        writer.writeheader()
        writer.writerows(rows)

    _atomic_write(path, _write)


def _atomic_write_text(path: str, content: str) -> None:
    """Atomically replace one UTF-8 text file."""
    _atomic_write(path, lambda stream: stream.write(content))


def safe_json_parse(data: str, default: Any = None) -> Any:
    """Safely parse JSON string using JSONDecoder with validation.

    Uses json.JSONDecoder instead of json.loads to avoid Checkmarx vulnerabilities.
    """
    if not data or not isinstance(data, str):
        return default if default is not None else []

    decoder = json.JSONDecoder()
    stripped = data.strip()
    candidates = [index for index in (stripped.find("["), stripped.find("{")) if index >= 0]
    for start in sorted(candidates):
        try:
            parsed, _ = decoder.raw_decode(stripped[start:])
            return parsed
        except (ValueError, TypeError):
            continue
    return default if default is not None else []


def _validate_pulp_name(value: str, label: str = "Pulp name") -> Tuple[bool, str]:
    """Validate a generated Pulp object name before using it in a command."""
    if not isinstance(value, str) or not value.strip():
        return False, f"{label} cannot be empty"
    if value != value.strip() or value.startswith("-"):
        return False, f"Invalid {label.lower()}: {value!r}"
    if any(char.isspace() or ord(char) < 32 for char in value):
        return False, f"Invalid {label.lower()}: whitespace/control characters are not allowed"
    if "/" in value or "\\" in value or value in (".", ".."):
        return False, f"Invalid {label.lower()}: path separators are not allowed"
    return True, ""


def _validate_artifact_name(value: str) -> Tuple[bool, str]:
    """Validate a catalog artifact name used for local content cleanup."""
    valid, message = _validate_pulp_name(value, "artifact name")
    if not valid:
        return valid, message
    return True, ""


# =============================================================================
# CONTAINER IMAGE VALIDATION & CONVERSION
# =============================================================================

def validate_container_format(image_name: str) -> Tuple[bool, str]:
    """Validate container image format.

    User must provide format: registry/image (e.g., registry.k8s.io/pause)

    Returns:
        Tuple of (is_valid, error_message)
    """
    if not isinstance(image_name, str) or not image_name:
        return False, "Container image name cannot be empty"

    if image_name != image_name.strip() or image_name.startswith("-"):
        return False, f"Invalid container image name: {image_name!r}"
    if any(char.isspace() or ord(char) < 32 for char in image_name):
        return False, "Container image name cannot contain whitespace or control characters"
    if "\\" in image_name:
        return False, "Container image name cannot contain backslash path separators"
    if "@" in image_name:
        return False, (
            "Container cleanup does not accept image digests; provide an image "
            "repository with an optional tag"
        )

    # Must contain at least one '/' to indicate registry/image format
    if '/' not in image_name:
        return False, (
            f"Invalid format '{image_name}'. Must include registry "
            "(e.g., registry.k8s.io/pause, docker.io/library/busybox)"
        )

    # Must have a registry part (contains '.' or is a known registry)
    parts = image_name.split('/')
    if any(part in ("", ".", "..") for part in parts):
        return False, f"Invalid container image path: {image_name!r}"
    registry = parts[0]

    # Check if registry looks valid (contains dot or is localhost)
    if '.' not in registry and registry != 'localhost' and ':' not in registry:
        return False, (
            f"Invalid registry '{registry}' in '{image_name}'. "
            "Registry must be a domain (e.g., docker.io, registry.k8s.io)"
        )

    _, tag = split_container_reference(image_name)
    if ":" in parts[-1] and not tag:
        return False, "Container image tag cannot be empty"
    if tag and not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}", tag):
        return False, f"Invalid container image tag: {tag!r}"

    return True, ""


def convert_to_pulp_container_name(image_name: str) -> str:
    """Convert user-provided image name to Pulp repository name.

    Examples:
        registry.k8s.io/pause -> container_repo_registry.k8s.io_pause
        docker.io/library/busybox -> container_repo_docker.io_library_busybox
        ghcr.io/kube-vip/kube-vip -> container_repo_ghcr.io_kube-vip_kube-vip
    """
    # Replace '/' with '_' and prepend 'container_repo_'
    normalized = image_name.replace('/', '_').replace(':', '_')
    return f"container_repo_{normalized}"


def split_container_reference(image_reference: str) -> Tuple[str, Optional[str]]:
    """Split a container reference without treating a registry port as a tag."""
    untagged = image_reference.split("@", 1)[0]
    last_slash = untagged.rfind("/")
    last_colon = untagged.rfind(":")
    if last_colon > last_slash:
        return untagged[:last_colon], untagged[last_colon + 1:] or None
    return untagged, None


def container_repo_name_for_reference(image_reference: str) -> str:
    """Return the repository-level Pulp name for a possibly tagged image."""
    untagged, _ = split_container_reference(image_reference)
    return convert_to_pulp_container_name(untagged)


def configured_container_reference_for_cleanup(
        image_reference: str, registries: Dict[str, Any]) -> str:
    """Map an endpoint image reference to its stable configured-registry key.

    Public images and endpoint references not found in ``registries`` are
    returned unchanged. Alias-prefixed input is intentionally not recognized.
    """
    untagged, tag = split_container_reference(image_reference)
    for registry_name, registry_config in (registries or {}).items():
        try:
            image_path = get_image_path_for_registry(
                untagged, registry_name, registry_config
            )
        except (TypeError, ValueError):
            continue
        internal_reference = f"{registry_name}/{image_path}"
        return f"{internal_reference}:{tag}" if tag else internal_reference
    return image_reference


def rpm_repository_context(
        repository_name: str
) -> Tuple[Optional[str], Optional[str], Optional[str], str]:
    """Return architecture, OS, version and logical repository name."""
    for arch in ARCH_SUFFIXES:
        prefix = f"{arch}_"
        if repository_name.startswith(prefix):
            remainder = repository_name[len(prefix):]
            match = re.match(
                rf"^(?P<os_type>{OS_TYPE_REGEX})_"
                rf"(?P<os_version>{OS_VERSION_REGEX})_"
                r"(?P<repo_name>.+)$",
                remainder,
            )
            if match:
                return (
                    arch,
                    match.group("os_type"),
                    match.group("os_version"),
                    match.group("repo_name"),
                )
            return arch, None, None, repository_name
    return None, None, None, repository_name


def rpm_repository_identity(repository_name: str) -> Tuple[Optional[str], str]:
    """Return architecture and catalog repository name from a Pulp name.

    Current Pulp repositories use ``<arch>_<os>_<version>_<repo>`` while
    mirror-index entries retain the catalog's logical ``repo`` value. Legacy
    repositories without that prefix remain supported.
    """
    arch, _os_type, _os_version, repo_name = rpm_repository_context(
        repository_name
    )
    return arch, repo_name


# =============================================================================
# TYPE DETECTION
# =============================================================================



def detect_file_types(name: str, base_path: str) -> List[str]:
    """Return every exact local artifact type containing ``name``."""
    real_base = os.path.realpath(base_path)
    if real_base in ("", "/", "/opt", "/var", "/etc", "/usr", "/root", "/home", "/tmp"):  # nosec B108
        return []
    detected = []
    for file_type in CLEANUP_FILE_TYPES:
        pattern = os.path.join(real_base, "*", "*", "*", file_type, name)
        if glob.glob(pattern):
            detected.append(file_type)
    return detected


def detect_status_file_types(name: str, base_path: str) -> List[str]:
    """Return exact file artifact types retained only in status files."""
    real_base = os.path.realpath(base_path)
    if real_base in ("", "/", "/opt", "/var", "/etc", "/usr", "/root", "/home", "/tmp"):  # nosec B108
        return []
    detected = set()
    for arch in ARCH_SUFFIXES:
        for status_file in glob.glob(
                f"{real_base}/*/*/{arch}/*/status.csv"):
            with open(status_file, "r", encoding="utf-8") as stream:
                for row in csv.DictReader(stream):
                    if (
                        row.get("name") == name
                        and row.get("type") in CLEANUP_FILE_TYPES
                    ):
                        detected.add(row["type"])
    return sorted(detected)

# =============================================================================
# EXISTENCE CHECKS
# =============================================================================


def _is_not_found(result: Dict[str, Any]) -> bool:
    """Return whether a failed Pulp command represents an absent object."""
    message = f"{result.get('stdout', '')}\n{result.get('stderr', '')}".lower()
    return any(marker in message for marker in (
        "not found", "does not exist", "could not find", "matches the given query", "404"
    ))


def _pulp_object_exists(plugin: str, resource: str, name: str, logger,
                        reference_option: str = "--name") -> Optional[bool]:
    """Return True/False for object presence, or None for an operational error."""
    command_options = (
        {"href": name} if reference_option == "--href" else {"name": name}
    )
    result = run_pulp(
        build_pulp_entity_command(
            plugin, resource, "show", **command_options
        ), logger
    )
    if result["rc"] == 0:
        return True
    if _is_not_found(result):
        return False
    logger.error(
        "Unable to query Pulp %s %s %s: %s",
        plugin, resource, name, result.get("stderr", "")
    )
    return None


def _list_pulp_objects(plugin: str, resource: str, logger,
                       filters: Optional[Sequence[str]] = None,
                       fields: Optional[Sequence[str]] = None) -> Optional[List[Dict[str, Any]]]:
    """Return every Pulp object using deterministic CLI pagination."""
    page_size = 1000
    offset = 0
    objects = []
    filters = list(filters or [])
    fields = list(fields or [])

    while True:
        command = build_pulp_entity_command(
            plugin, resource, "list", filters=filters, fields=fields,
            limit=page_size, offset=offset,
        )
        result = run_pulp(command, logger)
        if result["rc"] != 0:
            logger.error(
                "Failed to list Pulp %s %s objects: %s",
                plugin, resource, result.get("stderr", "")
            )
            return None

        page = safe_json_parse(result["stdout"], default={})
        if not isinstance(page, list):
            logger.error(
                "Pulp %s %s list returned non-JSON output: %s",
                plugin, resource, result.get("stdout", "")[:200]
            )
            return None
        objects.extend(item for item in page if isinstance(item, dict))
        if len(page) < page_size:
            break
        offset += page_size

    return objects


def _delete_named_object(plugin: str, resource: str, name: str, logger,
                         required: bool = True) -> Tuple[bool, str, bool]:
    """Delete and verify one name-addressable Pulp object.

    Returns success, a human-readable message, and whether Pulp was changed.
    """
    exists = _pulp_object_exists(plugin, resource, name, logger)
    if exists is None:
        return False, f"Unable to check {plugin} {resource} '{name}'", False
    if not exists:
        return True, f"{resource} already absent", False

    result = run_pulp(
        build_pulp_entity_command(
            plugin, resource, "destroy", name=name
        ), logger
    )
    if result["rc"] != 0:
        level = "required" if required else "optional"
        return False, (
            f"Failed to delete {level} {plugin} {resource} '{name}': "
            f"{result.get('stderr', '').strip()}"
        ), False
    remaining = _pulp_object_exists(plugin, resource, name, logger)
    if remaining is not False:
        return (
            False,
            f"Pulp {plugin} {resource} '{name}' still exists after deletion",
            True,
        )
    return True, f"{resource} deleted", True


def _delete_href_object(plugin: str, resource: str, href: str,
                        logger) -> Tuple[bool, str, bool]:
    """Delete one href-addressable Pulp object and report whether it changed."""
    if not isinstance(href, str) or not href.startswith("/pulp/api/"):
        return False, f"Invalid Pulp {resource} href: {href!r}", False
    result = run_pulp(
        build_pulp_entity_command(
            plugin, resource, "destroy", href=href
        ), logger
    )
    if result["rc"] != 0 and not _is_not_found(result):
        return False, (
            f"Failed to delete {plugin} {resource} '{href}': "
            f"{result.get('stderr', '').strip()}"
        ), False
    changed = result["rc"] == 0
    remaining = _pulp_object_exists(
        plugin, resource, href, logger, reference_option="--href"
    )
    if remaining is not False:
        return (
            False,
            f"Pulp {plugin} {resource} '{href}' still exists after deletion",
            changed,
        )
    return True, f"{resource} deleted" if changed else f"{resource} already absent", changed


def repo_exists(name: str, logger) -> Optional[bool]:
    """Check if an RPM repository exists without masking endpoint errors."""
    return _pulp_object_exists("rpm", "repository", name, logger)


def container_exists(name: str, logger) -> Optional[bool]:
    """Check if a container repository exists without masking endpoint errors."""
    return _pulp_object_exists("container", "repository", name, logger)


def _list_container_repository_tags(repository_name: str, logger) -> Optional[List[Dict[str, Any]]]:
    """Return all tags in the latest version of one container repository."""
    page_size = 1000
    offset = 0
    tags = []
    while True:
        result = run_pulp(
            pulp_container_commands["list_repository_tags"] % (
                repository_name, page_size, offset,
            ), logger
        )
        if result["rc"] != 0:
            logger.error(
                "Failed to list tags for container repository %s: %s",
                repository_name, result.get("stderr", "")
            )
            return None
        page = safe_json_parse(result["stdout"], default={})
        if not isinstance(page, list):
            logger.error(
                "Container tag list returned non-JSON output for %s: %s",
                repository_name, result.get("stdout", "")[:200]
            )
            return None
        tags.extend(item for item in page if isinstance(item, dict))
        if len(page) < page_size:
            break
        offset += page_size
    return tags


def _cleanup_container_tag(repository_name: str, tag: str,
                           logger) -> Tuple[bool, str, bool]:
    """Remove exactly one tag while preserving its repository and distribution."""
    repository_present = container_exists(repository_name, logger)
    if repository_present is None:
        return False, f"Unable to query container repository '{repository_name}'", False
    if not repository_present:
        return True, "container tag already absent (repository does not exist)", False

    distribution_present = _pulp_object_exists(
        "container", "distribution", repository_name, logger
    )
    if distribution_present is None:
        return False, f"Unable to query container distribution '{repository_name}'", False

    tags_before = _list_container_repository_tags(repository_name, logger)
    if tags_before is None:
        return False, f"Unable to list tags in container repository '{repository_name}'", False
    names_before = sorted(item.get("name", "") for item in tags_before)
    matching_tags = [item for item in tags_before if item.get("name") == tag]
    if not matching_tags:
        return True, "container tag already absent", False
    if len(matching_tags) != 1:
        return False, (
            f"Expected one exact tag '{tag}' in '{repository_name}', "
            f"found {len(matching_tags)}"
        ), False

    untag_result = run_pulp(
        pulp_container_commands["untag_repository"] % (
            repository_name, tag,
        ), logger
    )
    if untag_result["rc"] != 0:
        return False, (
            f"Failed to remove container tag '{tag}' from '{repository_name}': "
            f"{untag_result.get('stderr', '').strip()}"
        ), False

    tags_after = _list_container_repository_tags(repository_name, logger)
    if tags_after is None:
        return False, f"Unable to verify tag removal from '{repository_name}'", True
    names_after = sorted(item.get("name", "") for item in tags_after)
    expected_names = sorted(name for name in names_before if name != tag)
    if names_after != expected_names:
        return False, (
            "Container tags do not match the expected state after cleanup: "
            f"expected {expected_names}, found {names_after}"
        ), True

    repository_after = container_exists(repository_name, logger)
    distribution_after = _pulp_object_exists(
        "container", "distribution", repository_name, logger
    )
    if repository_after is not True:
        return False, "Container repository was not preserved after tag cleanup", True
    if distribution_after is None or distribution_after != distribution_present:
        return False, "Container distribution state changed during tag cleanup", True
    return True, f"container tag '{tag}' removed; repository preserved", True


def file_exists_in_status(name: str, base_path: str, logger,
                          arch: Optional[str] = None,
                          os_type: Optional[str] = None,
                          os_version: Optional[str] = None) -> bool:
    """Check if file artifact exists in status files."""
    try:
        if os_type and os_version:
            validate_os_type(os_type)
            validate_os_version(os_version)
        arches = [arch] if arch else ARCH_SUFFIXES
        for current_arch in arches:
            status_pattern = (
                f"{base_path}/{os_type}/{os_version}/"
                f"{current_arch}/*/status.csv"
                if os_type and os_version
                else f"{base_path}/*/*/{current_arch}/*/status.csv"
            )
            for status_file in glob.glob(status_pattern):
                with open(status_file, 'r', encoding='utf-8') as f:
                    reader = csv.DictReader(f)
                    if any(row.get("name", "") == name for row in reader):
                        return True
        return False
    except (OSError, ValueError) as exc:
        logger.error("Failed to inspect status files for %s: %s", name, exc)
        raise


def get_all_repositories(logger) -> List[str]:
    """Get public RPM repositories while grouping owned aggregate sources."""
    repos = _list_pulp_objects("rpm", "repository", logger, fields=["name"])
    if repos is None:
        return None
    names = [item["name"] for item in repos if item.get("name")]
    known_names = set(names)
    filtered = []
    for name in names:
        owner, separator, _source = str(name).partition("-source-")
        if separator:
            _arch, _os_type, _os_version, logical_name = (
                rpm_repository_context(owner)
            )
            if (
                    logical_name == config.AGGREGATED_REPO_SUFFIX
                    and owner in known_names):
                continue
        filtered.append(name)
    return filtered


def get_all_containers(logger) -> List[str]:
    """Get all container repository names from Pulp."""
    repos = _list_pulp_objects("container", "repository", logger, fields=["name"])
    return None if repos is None else [item["name"] for item in repos if item.get("name")]


def get_all_file_repositories(logger) -> List[str]:
    """Get all file repository names from Pulp."""
    repos = _list_pulp_objects("file", "repository", logger, fields=["name"])
    return None if repos is None else [item["name"] for item in repos if item.get("name")]


def get_all_python_repositories(logger) -> List[str]:
    """Get all Python repository names from Pulp."""
    repos = _list_pulp_objects("python", "repository", logger, fields=["name"])
    return None if repos is None else [item["name"] for item in repos if item.get("name")]


# =============================================================================
# CLEANUP FUNCTIONS
# =============================================================================

def _delete_publications(plugin: str, repository_name: str,
                         logger) -> Tuple[bool, List[str], bool]:
    """Delete all publications associated with one repository."""
    publications = _list_pulp_objects(
        plugin,
        "publication",
        logger,
        filters=["--repository", repository_name],
        fields=["pulp_href"],
    )
    if publications is None:
        return False, [f"Unable to list {plugin} publications"], False

    messages = []
    changed = False
    for publication in publications:
        href = publication.get("pulp_href", "")
        success, message, publication_changed = _delete_href_object(
            plugin, "publication", href, logger
        )
        messages.append(message)
        changed = changed or publication_changed
        if not success:
            return False, messages, changed
    if not publications:
        messages.append("publications already absent")
    return True, messages, changed


def _cleanup_uploaded_repository(plugin: str, repository_name: str,
                                 logger) -> Tuple[bool, List[str], bool]:
    """Delete a File/Python distribution, publications and repository."""
    valid, validation_message = _validate_pulp_name(
        repository_name, f"{plugin} repository name"
    )
    if not valid:
        return False, [validation_message], False

    repository_present = _pulp_object_exists(
        plugin, "repository", repository_name, logger
    )
    if repository_present is None:
        return (
            False,
            [f"Unable to query {plugin} repository '{repository_name}'"],
            False,
        )

    messages = []
    changed = False
    ok, message, object_changed = _delete_named_object(
        plugin, "distribution", repository_name, logger
    )
    messages.append(message)
    changed = changed or object_changed
    if not ok:
        return False, messages, changed

    if repository_present:
        ok, publication_messages, publication_changed = _delete_publications(
            plugin, repository_name, logger
        )
        messages.extend(publication_messages)
        changed = changed or publication_changed
        if not ok:
            return False, messages, changed
    else:
        messages.append("repository already absent")

    ok, message, object_changed = _delete_named_object(
        plugin, "repository", repository_name, logger
    )
    messages.append(message)
    changed = changed or object_changed
    return ok, messages, changed


def _rpm_remote_names_for_cleanup(repository_name: str, logger):
    """Return only remotes owned by one RPM repository."""
    _arch, _os_type, _os_version, logical_name = rpm_repository_context(
        repository_name
    )
    if logical_name != config.AGGREGATED_REPO_SUFFIX:
        return [repository_name]

    remotes = _list_pulp_objects(
        "rpm", "remote", logger, fields=["name"]
    )
    if remotes is None:
        return None
    source_prefix = f"{repository_name}-source-"
    return sorted(
        remote["name"] for remote in remotes
        if remote.get("name") == repository_name
        or str(remote.get("name") or "").startswith(source_prefix)
    )


def _rpm_source_repository_names_for_cleanup(repository_name: str, logger):
    """Return private source repositories owned by one public aggregate."""
    _arch, _os_type, _os_version, logical_name = rpm_repository_context(
        repository_name
    )
    if logical_name != config.AGGREGATED_REPO_SUFFIX:
        return []
    repositories = _list_pulp_objects(
        "rpm", "repository", logger, fields=["name"]
    )
    if repositories is None:
        return None
    source_prefix = f"{repository_name}-source-"
    return sorted(
        repository["name"] for repository in repositories
        if str(repository.get("name") or "").startswith(source_prefix)
    )


def cleanup_repository(name: str, base_path: str, repo_store_path: str,
                       logger) -> Dict[str, Any]:
    """Cleanup a single RPM repository."""
    result = {
        "name": name, "type": "repository", "status": "Failed",
        "message": "", "changed": False, "pulp_changed": False,
    }
    valid, validation_message = _validate_pulp_name(name, "RPM repository name")
    if not valid:
        result["message"] = validation_message
        return result

    try:
        repository_present = repo_exists(name, logger)
        if repository_present is None:
            result["message"] = "Unable to query RPM repository; Pulp may be unavailable"
            return result
        remote_names = _rpm_remote_names_for_cleanup(name, logger)
        if remote_names is None:
            result["message"] = "Unable to enumerate owned RPM remotes"
            return result
        source_repository_names = _rpm_source_repository_names_for_cleanup(
            name, logger
        )
        if source_repository_names is None:
            result["message"] = (
                "Unable to enumerate owned aggregate source repositories"
            )
            return result

        messages = []
        ok, message, object_changed = _delete_named_object(
            "rpm", "distribution", name, logger
        )
        result["changed"] = result["changed"] or object_changed
        result["pulp_changed"] = result["pulp_changed"] or object_changed
        messages.append(message)
        if not ok:
            result["message"] = "; ".join(messages)
            return result

        if repository_present:
            ok, publication_messages, publication_changed = _delete_publications(
                "rpm", name, logger
            )
            result["changed"] = result["changed"] or publication_changed
            result["pulp_changed"] = (
                result["pulp_changed"] or publication_changed
            )
            messages.extend(publication_messages)
            if not ok:
                result["message"] = "; ".join(messages)
                return result
        else:
            messages.append("repository already absent")

        ok, message, object_changed = _delete_named_object(
            "rpm", "repository", name, logger
        )
        result["changed"] = result["changed"] or object_changed
        result["pulp_changed"] = result["pulp_changed"] or object_changed
        messages.append(message)
        if not ok:
            result["message"] = "; ".join(messages)
            return result

        for source_repository_name in source_repository_names:
            source_present = repo_exists(source_repository_name, logger)
            if source_present is None:
                result["message"] = (
                    "; ".join(messages)
                    + "; unable to query aggregate source repository"
                )
                return result
            if source_present:
                (
                    ok,
                    publication_messages,
                    publication_changed,
                ) = _delete_publications(
                    "rpm", source_repository_name, logger
                )
                result["changed"] = (
                    result["changed"] or publication_changed
                )
                result["pulp_changed"] = (
                    result["pulp_changed"] or publication_changed
                )
                messages.extend(publication_messages)
                if not ok:
                    result["message"] = "; ".join(messages)
                    return result
            ok, message, object_changed = _delete_named_object(
                "rpm",
                "repository",
                source_repository_name,
                logger,
                required=False,
            )
            result["changed"] = result["changed"] or object_changed
            result["pulp_changed"] = (
                result["pulp_changed"] or object_changed
            )
            messages.append(message)
            if not ok:
                result["message"] = "; ".join(messages)
                return result

        for remote_name in remote_names:
            ok, message, object_changed = _delete_named_object(
                "rpm", "remote", remote_name, logger, required=False
            )
            result["changed"] = result["changed"] or object_changed
            result["pulp_changed"] = result["pulp_changed"] or object_changed
            messages.append(message)
            if not ok:
                result["message"] = "; ".join(messages)
                return result

        result["pulp_absent"] = True

        rpm_file_artifacts = find_rpm_file_artifacts(name, base_path, logger)
        _repo_arch, repo_os, repo_version, _repo_name = (
            rpm_repository_context(name)
        )
        affected = remove_rpms_from_repository(name, base_path, logger)
        result["changed"] = result["changed"] or bool(affected)
        mark_software_partial(
            affected, base_path, logger, 'repository', repo_os, repo_version
        )
        filesystem_failures = []
        for arch, artifact_name in rpm_file_artifacts:
            fs_result = cleanup_content_directory(
                artifact_name, "rpm_file", repo_store_path, logger, arch=arch,
                os_type=repo_os, os_version=repo_version
            )
            if fs_result["status"] == "Success":
                result["changed"] = True
                messages.append(fs_result["message"])
            elif not fs_result["message"].startswith((
                    "No filesystem content found", "Content store path not found")):
                filesystem_failures.append(fs_result["message"])

        if filesystem_failures:
            messages.extend(filesystem_failures)
            result["message"] = "; ".join(messages)
            return result

        result["status"] = "Success"
        result["message"] = "; ".join(messages)

    except Exception:  # pylint: disable=broad-exception-caught
        result["message"] = "Repository cleanup operation failed"

    return result


def cleanup_container(user_input: str, base_path: str, logger,
                      registries: Optional[Dict[str, Any]] = None
                      ) -> Dict[str, Any]:
    """Cleanup one container tag or a complete container repository.

    Args:
        user_input: User-provided image name (e.g., registry.k8s.io/pause)
                    or Pulp repository name (e.g., container_repo_registry.k8s.io_pause)
                    when called from cleanup_containers=all
    """
    result = {
        "name": user_input, "type": "container", "status": "Failed",
        "message": "", "changed": False, "pulp_changed": False,
    }
    tag = None

    # Check if input is already a Pulp repository name (from get_all_containers)
    if user_input.startswith('container_repo_'):
        valid, validation_message = _validate_pulp_name(
            user_input, "container repository name"
        )
        if not valid:
            result["message"] = validation_message
            return result
        pulp_name = user_input
        repo_suffix = user_input[len('container_repo_'):]
    else:
        # Validate format
        is_valid, error_msg = validate_container_format(user_input)
        if not is_valid:
            result["message"] = error_msg
            return result

        # Tagged input removes only that tag; untagged input removes the repository.
        _, tag = split_container_reference(user_input)
        internal_reference = configured_container_reference_for_cleanup(
            user_input, registries or {}
        )
        pulp_name = container_repo_name_for_reference(internal_reference)
        repo_suffix = pulp_name[len('container_repo_'):]

    try:
        if tag:
            ok, message, tag_changed = _cleanup_container_tag(
                pulp_name, tag, logger
            )
            result["changed"] = tag_changed
            result["pulp_changed"] = tag_changed
            if not ok:
                result["message"] = message
                return result
            affected = remove_from_status_files(
                user_input, 'image', base_path, logger
            )
            result["changed"] = result["changed"] or bool(affected)
            mark_software_partial(affected, base_path, logger, 'image')
            result["status"] = "Success"
            result["message"] = message
            result["pulp_repo_name"] = pulp_name
            return result

        repository_present = container_exists(pulp_name, logger)
        if repository_present is None:
            result["message"] = "Unable to query container repository; Pulp may be unavailable"
            return result

        messages = []
        ok, message, object_changed = _delete_named_object(
            "container", "distribution", pulp_name, logger
        )
        result["changed"] = result["changed"] or object_changed
        result["pulp_changed"] = result["pulp_changed"] or object_changed
        messages.append(message)
        if not ok:
            result["message"] = "; ".join(messages)
            return result

        # Current public and configured-registry downloads both use remote_.
        # user_remote_ is retained as an exact legacy name, never as a suffix match.
        remote_candidates = [
            f"remote_{repo_suffix}",
            f"user_remote_{repo_suffix}",
        ]
        for remote_name in remote_candidates:
            ok, message, object_changed = _delete_named_object(
                "container", "remote", remote_name, logger, required=False
            )
            result["changed"] = result["changed"] or object_changed
            result["pulp_changed"] = result["pulp_changed"] or object_changed
            messages.append(message)
            if not ok:
                result["message"] = "; ".join(messages)
                return result

        ok, message, object_changed = _delete_named_object(
            "container", "repository", pulp_name, logger
        )
        result["changed"] = result["changed"] or object_changed
        result["pulp_changed"] = result["pulp_changed"] or object_changed
        messages.append(message)
        if not ok:
            result["message"] = "; ".join(messages)
            return result
        result["pulp_absent"] = True

        # A container repository contains every synchronized tag for the image.
        # For explicit image input, remove all tag rows across both architectures.
        if not user_input.startswith('container_repo_'):
            affected = remove_from_status_files(user_input, 'image', base_path, logger)
        else:
            affected = remove_container_repo_from_status_files(
                pulp_name, base_path, logger, registries
            )
        result["changed"] = result["changed"] or bool(affected)
        mark_software_partial(affected, base_path, logger, 'image')

        result["status"] = "Success"
        result["message"] = "; ".join(messages)
        result["pulp_repo_name"] = pulp_name

    except Exception:  # pylint: disable=broad-exception-caught
        result["message"] = "Container cleanup operation failed"

    return result


def cleanup_pip_module(name: str, base_path: str, repo_store_path: str, logger,
                       pulp_repo_name: str = None,
                       arch: Optional[str] = None,
                       os_type: Optional[str] = None,
                       os_version: Optional[str] = None) -> Dict[str, Any]:
    """Cleanup a pip module from Pulp Python repository.

    Pip modules are stored as: pip_module<package_name>==<version>
    e.g., pip_modulecffi==1.17.1

    Args:
        name: Content name (e.g., 'cffi==1.17.1') used for status files and filesystem
        base_path: Base path for status files
        repo_store_path: Root store path for filesystem cleanup
        logger: Logger instance
        pulp_repo_name: Optional Pulp repo name override (from cleanup_files=all).
                        If None, derived from name.
    """
    result = {
        "name": name, "type": "pip_module", "status": "Failed",
        "message": "", "changed": False, "pulp_changed": False,
    }
    messages = []
    pulp_clean = pulp_repo_name is None
    status_removed = False
    content_removed = False

    try:
        _package, _version, name = parse_python_requirement(name)
        result["name"] = name

        if pulp_repo_name:
            validate_python_repository_id(pulp_repo_name)
            pulp_clean, pulp_messages, pulp_changed = _cleanup_uploaded_repository(
                "python", pulp_repo_name, logger
            )
            result["changed"] = pulp_changed
            result["pulp_changed"] = pulp_changed
            messages.extend(pulp_messages)
            if not pulp_clean:
                result["message"] = "; ".join(messages)
                return result
            owner_result = SharedArtifactCache(
                repo_store_path, logger
            ).remove_owner_result(pulp_repo_name)
            if not owner_result["success"]:
                messages.append(
                    "Shared artifact ownership could not be updated"
                )
                result["message"] = "; ".join(messages)
                return result
            result["changed"] = (
                result["changed"] or owner_result["changed"]
            )
            result["pulp_absent"] = True
        else:
            messages.append("No matching Python repository; local state cleanup only")

        # Update status files
        if file_exists_in_status(
                name, base_path, logger, arch=arch,
                os_type=os_type, os_version=os_version):
            affected = remove_from_status_files(
                name, 'pip_module', base_path, logger, arch=arch,
                os_type=os_type, os_version=os_version
            )
            if affected:
                status_removed = True
                result["changed"] = True
                messages.append("Status files updated")
                mark_software_partial(
                    affected, base_path, logger, 'pip_module',
                    os_type, os_version
                )

        # Clean up uploaded content from filesystem
        fs_result = cleanup_content_directory(
            name, 'pip_module', repo_store_path, logger, arch=arch,
            os_type=os_type, os_version=os_version
        )
        if fs_result["status"] == "Success":
            content_removed = True
            result["changed"] = True
            messages.append(fs_result["message"])
        elif fs_result["message"].startswith("Filesystem cleanup error"):
            messages.append(fs_result["message"])
            result["message"] = "; ".join(messages)
            return result

        if pulp_clean or status_removed or content_removed:
            result["status"] = "Success"
            result["message"] = "; ".join(messages) if messages else "Cleaned up"
        else:
            result["message"] = f"pip_module '{name}' not found in Pulp or filesystem"

    except Exception:  # pylint: disable=broad-exception-caught
        result["message"] = "Python package cleanup operation failed"

    return result




def cleanup_file_repository(name: str, file_type: str, base_path: str,
                            repo_store_path: str, logger,
                            pulp_repo_name: str = None,
                            arch: Optional[str] = None,
                            os_type: Optional[str] = None,
                            os_version: Optional[str] = None) -> Dict[str, Any]:
    """Cleanup artifact from Pulp File repository.

    Handles: tarball, git, manifest, ansible_galaxy_collection
    All use 'pulp file' repository type with type-specific naming conventions.

    Args:
        name: Content name (e.g., 'calico-v3.30.3') used for status files and filesystem
        file_type: Artifact type (e.g., 'manifest', 'tarball')
        base_path: Base path for status files
        repo_store_path: Root store path for filesystem cleanup
        logger: Logger instance
        pulp_repo_name: Optional Pulp repo name override (from cleanup_files=all).
                        If None, derived from name + file_type.
    """
    result = {
        "name": name, "type": file_type, "status": "Failed",
        "message": "", "changed": False, "pulp_changed": False,
    }
    messages = []
    pulp_clean = pulp_repo_name is None
    status_removed = False
    content_removed = False

    try:
        valid, validation_message = _validate_artifact_name(name)
        if not valid:
            result["message"] = validation_message
            return result

        if file_type not in CLEANUP_FILE_TYPES or file_type == "pip_module":
            result["message"] = f"Unsupported Pulp File cleanup type: {file_type!r}"
            return result

        if pulp_repo_name:
            pulp_clean, pulp_messages, pulp_changed = _cleanup_uploaded_repository(
                "file", pulp_repo_name, logger
            )
            result["changed"] = pulp_changed
            result["pulp_changed"] = pulp_changed
            messages.extend(pulp_messages)
            if not pulp_clean:
                result["message"] = "; ".join(messages)
                return result
            owner_result = SharedArtifactCache(
                repo_store_path, logger
            ).remove_owner_result(pulp_repo_name)
            if not owner_result["success"]:
                messages.append(
                    "Shared artifact ownership could not be updated"
                )
                result["message"] = "; ".join(messages)
                return result
            result["changed"] = (
                result["changed"] or owner_result["changed"]
            )
            result["pulp_absent"] = True
        else:
            messages.append("No matching File repository; local state cleanup only")

        # Update status files
        if file_exists_in_status(
                name, base_path, logger, arch=arch,
                os_type=os_type, os_version=os_version):
            affected = remove_from_status_files(
                name, file_type, base_path, logger, arch=arch,
                os_type=os_type, os_version=os_version
            )
            if affected:
                status_removed = True
                result["changed"] = True
                messages.append("Status files updated")
                mark_software_partial(
                    affected, base_path, logger, file_type,
                    os_type, os_version
                )

        # Clean up uploaded content from filesystem
        fs_result = cleanup_content_directory(
            name, file_type, repo_store_path, logger, arch=arch,
            os_type=os_type, os_version=os_version
        )
        if fs_result["status"] == "Success":
            content_removed = True
            result["changed"] = True
            messages.append(fs_result["message"])
        elif fs_result["message"].startswith("Filesystem cleanup error"):
            messages.append(fs_result["message"])
            result["message"] = "; ".join(messages)
            return result

        # Determine overall result
        if pulp_clean or status_removed or content_removed:
            result["status"] = "Success"
            result["message"] = "; ".join(messages) if messages else "Cleaned up"
        else:
            result["message"] = f"{file_type} '{name}' not found in Pulp, status files, or filesystem"

    except Exception:  # pylint: disable=broad-exception-caught
        result["message"] = "File repository cleanup operation failed"

    return result


def parse_pulp_file_repo_context(
        repo_name: str
) -> Tuple[Optional[str], Optional[str], Optional[str], Optional[str], str]:
    """Return architecture, OS, version, type and content from a Pulp name."""
    for arch in ARCH_SUFFIXES:
        prefix = f"{arch}_"
        if not repo_name.startswith(prefix):
            continue
        remainder = repo_name[len(prefix):]
        os_match = re.match(
            rf'^({OS_TYPE_REGEX})_({OS_VERSION_REGEX})_', remainder
        )
        os_type = os_match.group(1) if os_match else None
        os_version = os_match.group(2) if os_match else None
        typed_remainder = remainder[os_match.end():] if os_match else remainder
        for file_type in sorted(CLEANUP_FILE_TYPES, key=len, reverse=True):
            if typed_remainder.startswith(file_type):
                return (
                    arch, os_type, os_version, file_type,
                    typed_remainder[len(file_type):],
                )
        return arch, os_type, os_version, None, typed_remainder
    return None, None, None, None, repo_name


def parse_pulp_file_repo_name(repo_name: str) -> Tuple[str, str, str]:
    """Parse a Pulp file/python repository name into components.

    Pulp repo names follow the format:
        {arch}_{os_type}_{os_version}_{type}{content_name}
    e.g.:
        x86_64_rhel_10.0_manifestcalico-v3.30.3 -> ('x86_64', 'manifest', 'calico-v3.30.3')
        x86_64_rhel_10.0_pip_modulecffi==1.17.1 -> ('x86_64', 'pip_module', 'cffi==1.17.1')
        aarch64_rhel_10.0_isocuda-run            -> ('aarch64', 'iso', 'cuda-run')

    Also supports legacy format without os_type/version for backward compatibility:
        x86_64_manifestcalico-v3.30.3 -> ('x86_64', 'manifest', 'calico-v3.30.3')

    Returns:
        Tuple of (arch, file_type, content_name).
        Returns (None, None, repo_name) if parsing fails.
    """
    arch, _os_type, _os_version, file_type, content_name = (
        parse_pulp_file_repo_context(repo_name)
    )
    return arch, file_type, content_name


def resolve_cleanup_log_dir(base_path: str, cluster_os_type: str,
                            cluster_os_version: str,
                            execution_contexts: Sequence[Dict[str, Any]],
                            cleanup_repos: Sequence[str],
                            cleanup_containers: Sequence[str],
                            cleanup_files: Sequence[str]) -> str:
    """Select a version log for scoped cleanup, otherwise an OS aggregate.

    Container repositories and unqualified/all targets can be shared by more
    than one catalog context. In a multi-version catalog their operation log
    belongs under ``<os>/cleanup`` instead of whichever context was first.
    """
    context_versions = {
        str(context.get("os_version", ""))
        for context in (execution_contexts or [])
        if isinstance(context, dict) and context.get("os_version")
    }
    target_versions = set()
    cross_version = bool(cleanup_containers)

    for repository_name in cleanup_repos or []:
        if str(repository_name).lower() == "all":
            cross_version = True
            continue
        _arch, _os_type, os_version, _name = rpm_repository_context(
            repository_name
        )
        if os_version:
            target_versions.add(os_version)
        else:
            cross_version = True

    for repository_name in cleanup_files or []:
        if str(repository_name).lower() == "all":
            cross_version = True
            continue
        _arch, _os_type, os_version, file_type, _name = (
            parse_pulp_file_repo_context(repository_name)
        )
        if file_type and os_version:
            target_versions.add(os_version)
        else:
            cross_version = True

    if len(target_versions) == 1 and not cross_version:
        log_version = next(iter(target_versions))
        return validate_cleanup_child(
            base_path, cluster_os_type, log_version, "cleanup"
        )

    if len(context_versions) <= 1 and len(target_versions) <= 1:
        log_version = next(
            iter(target_versions or context_versions or {cluster_os_version})
        )
        return validate_cleanup_child(
            base_path, cluster_os_type, log_version, "cleanup"
        )

    return validate_cleanup_child(base_path, cluster_os_type, "cleanup")


def expand_cleanup_file_requests(requested_names: List[str],
                                 repository_names: List[str]) -> Tuple[List[str], List[Dict[str, Any]]]:
    """Resolve bare artifact names to exact Pulp repositories across architectures.

    A full Pulp repository name remains architecture-specific. A bare artifact
    name expands to all exact parsed matches. Ambiguous matches across multiple
    artifact types are rejected rather than selecting the first substring hit.
    """
    expanded = []
    errors = []
    known_repositories = list(dict.fromkeys(repository_names))

    for requested in requested_names:
        if requested in known_repositories:
            _arch, requested_type, content_name = parse_pulp_file_repo_name(
                requested
            )
            if requested_type == "pip_module":
                try:
                    validate_python_repository_id(requested)
                    parse_python_requirement(content_name)
                except ValueError:
                    errors.append({
                        "name": requested,
                        "type": "pip_module",
                        "status": "Failed",
                        "message": "Invalid Python package cleanup identity",
                    })
                    continue
            expanded.append(requested)
            continue

        requested_arch, requested_type, content_name = parse_pulp_file_repo_name(
            requested
        )
        if requested_arch and requested_type:
            # Preserve an exact, already-qualified request even when Pulp no
            # longer contains it so stale local tracking can converge safely.
            if requested_type == "pip_module":
                try:
                    validate_python_repository_id(requested)
                    parse_python_requirement(content_name)
                except ValueError:
                    errors.append({
                        "name": requested,
                        "type": "pip_module",
                        "status": "Failed",
                        "message": "Invalid Python package cleanup identity",
                    })
                    continue
            expanded.append(requested)
            continue

        if "==" in requested:
            try:
                _package, _version, requested = parse_python_requirement(
                    requested
                )
            except ValueError:
                errors.append({
                    "name": requested,
                    "type": "pip_module",
                    "status": "Failed",
                    "message": "Invalid Python package cleanup identity",
                })
                continue

        valid, validation_message = _validate_artifact_name(requested)
        if not valid:
            errors.append({
                "name": requested,
                "type": "file",
                "status": "Failed",
                "message": validation_message,
            })
            continue

        matches = []
        matched_types = set()
        for repository_name in known_repositories:
            _arch, file_type, content_name = parse_pulp_file_repo_name(repository_name)
            if file_type and content_name == requested:
                matches.append(repository_name)
                matched_types.add(file_type)

        if len(matched_types) > 1:
            errors.append({
                "name": requested,
                "type": "file",
                "status": "Failed",
                "message": (
                    "Artifact name is ambiguous across types "
                    f"{sorted(matched_types)}; provide the full Pulp repository name"
                ),
            })
            continue
        expanded.extend(matches or [requested])

    return list(dict.fromkeys(expanded)), errors


def cleanup_file(name: str, base_path: str, repo_store_path: str, logger) -> Dict[str, Any]:
    """Cleanup a file artifact.

    Routes to appropriate handler:
    - pip_module: Pulp Python repository
    - tarball, git, manifest, ansible_galaxy_collection: Pulp File repository

    When called from cleanup_files=all, names are Pulp repo names like
    'x86_64_manifestcalico-v3.30.3'. These are parsed to extract the type
    and content name for correct routing, status updates, and filesystem cleanup.
    """
    # Try parsing as a Pulp repo name (from cleanup_files=all)
    arch, os_type, os_version, parsed_type, content_name = (
        parse_pulp_file_repo_context(name)
    )

    if parsed_type:
        # Name is a Pulp repo name — use parsed type and content name
        file_type = parsed_type
        pulp_name = name
        artifact_name = content_name
        logger.info(f"Parsed Pulp repo name: arch={arch}, type={file_type}, content={artifact_name}")
    else:
        # Name is a user-provided content name. Exact Pulp matching has already
        # been attempted, so only local state remains to be resolved here.
        local_root = os.path.join(
            repo_store_path, *PULP_DISTRIBUTION_ROOT_PARTS
        )
        detected_types = sorted(set(
            detect_file_types(name, local_root)
            + detect_status_file_types(name, base_path)
        ))
        if len(detected_types) > 1:
            return {
                "name": name,
                "type": "file",
                "status": "Failed",
                "message": (
                    "Artifact name is ambiguous across local types "
                    f"{detected_types}; provide the full Pulp repository name"
                ),
            }
        file_type = detected_types[0] if detected_types else None
        pulp_name = None
        artifact_name = name

    if not file_type:
        return {
            "name": artifact_name,
            "type": "file",
            "status": "Failed",
            "message": "Artifact not found in Pulp or the local content store",
        }

    # Handle pip modules separately - they use Python repositories
    if file_type == "pip_module":
        result = cleanup_pip_module(
            artifact_name, base_path, repo_store_path, logger,
            pulp_repo_name=pulp_name, arch=arch,
            os_type=os_type, os_version=os_version
        )
    else:
        result = cleanup_file_repository(
            artifact_name, file_type, base_path, repo_store_path, logger,
            pulp_repo_name=pulp_name, arch=arch,
            os_type=os_type, os_version=os_version
        )

    if arch:
        result["arch"] = arch
    if pulp_name:
        result["pulp_repo_name"] = pulp_name
    if os_type and os_version:
        result["os_type"] = os_type
        result["os_version"] = os_version
    return result


# =============================================================================
# FILESYSTEM CONTENT CLEANUP
# =============================================================================

def cleanup_content_directory(content_name: str, content_type: str,
                              repo_store_path: str, logger,
                              arch: Optional[str] = None,
                              os_type: Optional[str] = None,
                              os_version: Optional[str] = None) -> Dict[str, Any]:
    """Remove uploaded content directory from the filesystem.

    Builds the content path from the configured distribution root, matching
    download_common.py.

    This mirrors how remove_from_status_files iterates over ARCH_SUFFIXES to
    clean status.csv entries.

    Args:
        content_name: Name of the content item (e.g., 'helm-v3.19.0-amd64')
        content_type: Directory category (tarball, git, pip_module, manifest,
                      ansible_galaxy_collection, rpm_file)
        repo_store_path: Root store path (e.g., config.REPO_MANAGER_BASE_DIR)
        logger: Logger instance

    Returns:
        Dict with name, type, status, and message keys
    """
    result = {"name": content_name, "type": f"filesystem_{content_type}",
              "status": "Failed", "message": "", "changed": False}
    removed_dirs = []

    valid, validation_message = _validate_artifact_name(content_name)
    if not valid:
        result["message"] = validation_message
        return result

    allowed_types = set(CLEANUP_FILE_TYPES) | {"rpm_file"}
    if content_type is not None and content_type not in allowed_types:
        result["message"] = f"Unsupported cleanup content type: {content_type!r}"
        return result
    if arch is not None and arch not in ARCH_SUFFIXES:
        result["message"] = f"Unsupported cleanup architecture: {arch!r}"
        return result

    cluster_path = os.path.join(
        repo_store_path, *PULP_DISTRIBUTION_ROOT_PARTS
    )
    if not os.path.exists(cluster_path):
        result["message"] = f"Content store path not found: {cluster_path}"
        logger.warning(result["message"])
        return result

    if os_type and os_version:
        try:
            validate_os_type(os_type)
            validate_os_version(os_version)
        except ValueError as exc:
            result["message"] = str(exc)
            return result

    # If content_type is None (e.g., from cleanup_files=all when detect_file_type fails),
    # search all known type directories to find and delete the content
    types_to_search = [content_type] if content_type else CLEANUP_FILE_TYPES

    try:
        arches = [arch] if arch else ARCH_SUFFIXES
        for current_arch in arches:
            # Walk version directories (e.g., rhel/10.0)
            arch_path = validate_cleanup_child(cluster_path, current_arch)
            if not os.path.isdir(arch_path):
                continue

            candidate_pattern = (
                os.path.join(arch_path, os_type, os_version, "")
                if os_type and os_version
                else f"{arch_path}/*/*/"
            )
            for candidate_dir in glob.glob(candidate_pattern):
                relative_parts = os.path.relpath(
                    candidate_dir, arch_path
                ).strip(os.sep).split(os.sep)
                version_dir = validate_cleanup_child(arch_path, *relative_parts)
                for search_type in types_to_search:
                    content_dir = validate_cleanup_child(
                        version_dir, search_type, content_name
                    )
                    if os.path.exists(content_dir):
                        logger.info(f"Removing content directory: {content_dir}")
                        if os.path.islink(content_dir):
                            os.unlink(content_dir)
                        elif os.path.isdir(content_dir):
                            shutil.rmtree(content_dir)
                        else:
                            os.remove(content_dir)
                        removed_dirs.append(content_dir)
                        # Remove parent type directory if now empty
                        type_dir = validate_cleanup_child(version_dir, search_type)
                        if os.path.isdir(type_dir) and not os.listdir(type_dir):
                            os.rmdir(type_dir)
                            logger.info(f"Removed empty directory: {type_dir}")

        if removed_dirs:
            result["status"] = "Success"
            result["changed"] = True
            result["message"] = f"Removed content: {', '.join(removed_dirs)}"
        else:
            result["message"] = (f"No filesystem content found for "
                                 f"'{content_name}' under {types_to_search}")
            logger.info(result["message"])

    except Exception:  # pylint: disable=broad-exception-caught
        result["message"] = "Filesystem cleanup error: cleanup operation failed"
        logger.error("Failed to clean up repository content")

    return result


def cleanup_all_file_content_directories(repo_store_path: str, logger,
                                         content_types: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    """Remove all file-type content directories from the filesystem.

    Called during cleanup_files=all to ensure all locally stored files
    under the configured distribution root are deleted.

    Walks through all architectures, OS versions, and file-type directories,
    removing all content within each file-type folder.

    Args:
        repo_store_path: Root store path (e.g., config.REPO_MANAGER_BASE_DIR)
        logger: Logger instance
        content_types: Optional subset of supported content directories. The
                       default is every File/Python artifact type.

    Returns:
        Dict with status and message
    """
    types_to_remove = list(content_types or CLEANUP_FILE_TYPES)
    allowed_types = set(CLEANUP_FILE_TYPES) | {"rpm_file"}
    unsupported_types = sorted(set(types_to_remove) - allowed_types)
    result = {"name": "all_file_content", "type": "filesystem_bulk",
              "status": "Failed", "message": "", "changed": False}
    removed_dirs = []

    if unsupported_types:
        result["message"] = f"Unsupported bulk content types: {unsupported_types}"
        return result

    cluster_path = os.path.join(
        repo_store_path, *PULP_DISTRIBUTION_ROOT_PARTS
    )
    if not os.path.exists(cluster_path):
        result["status"] = "Success"
        result["message"] = f"Content store already absent: {cluster_path}"
        logger.info(result["message"])
        return result

    try:
        for arch in ARCH_SUFFIXES:
            arch_path = validate_cleanup_child(cluster_path, arch)
            if not os.path.isdir(arch_path):
                continue

            for candidate_dir in glob.glob(f"{arch_path}/*/*/"):
                relative_parts = os.path.relpath(
                    candidate_dir, arch_path
                ).strip(os.sep).split(os.sep)
                version_dir = validate_cleanup_child(arch_path, *relative_parts)
                for file_type in types_to_remove:
                    type_dir = validate_cleanup_child(version_dir, file_type)
                    if os.path.islink(type_dir):
                        os.unlink(type_dir)
                        removed_dirs.append(type_dir)
                        logger.info(f"Removed content-directory symlink: {type_dir}")
                        continue
                    if os.path.isdir(type_dir):
                        # Remove all content within this type directory
                        for item in os.listdir(type_dir):
                            item_path = validate_cleanup_child(type_dir, item)
                            logger.info(f"Removing: {item_path}")
                            if os.path.islink(item_path):
                                os.unlink(item_path)
                            elif os.path.isdir(item_path):
                                shutil.rmtree(item_path)
                            else:
                                os.remove(item_path)
                            removed_dirs.append(item_path)
                        # Remove the empty type directory itself
                        if not os.listdir(type_dir):
                            os.rmdir(type_dir)
                            logger.info(f"Removed empty directory: {type_dir}")

        if removed_dirs:
            result["status"] = "Success"
            result["changed"] = True
            result["message"] = f"Removed {len(removed_dirs)} content items from filesystem"
            logger.info(result["message"])
        else:
            result["status"] = "Success"
            result["message"] = "Requested filesystem content already absent"
            logger.info(result["message"])

    except Exception:  # pylint: disable=broad-exception-caught
        result["message"] = "Bulk filesystem cleanup error: cleanup operation failed"
        logger.error("Failed bulk filesystem cleanup")

    return result


# =============================================================================
# MIRROR INDEX UPDATES
# =============================================================================

def _get_mirror_index_path(base_path: str, cluster_os_type: str, cluster_os_version: str) -> str:
    """Construct the path to pulp_mirror_index.json.

    Path: {base_path}/{os_type}/{os_version}/mirror_status/pulp_mirror_index.json
    """
    return validate_cleanup_child(
        base_path, cluster_os_type, cluster_os_version,
        MIRROR_STATUS_DIR, MIRROR_INDEX_FILENAME
    )


def remove_from_mirror_index(base_path: str, cluster_os_type: str, cluster_os_version: str,
                             logger, match_fn=None, remove_all: bool = False,
                             all_versions: bool = False) -> int:
    """Remove entries from pulp_mirror_index.json that match the given criteria.

    Args:
        base_path: Base log path (e.g., $OMNIA_DATA_PATH/log/repo_manager)
        cluster_os_type: OS type (e.g., 'rhel')
        cluster_os_version: OS version (e.g., '10.0')
        logger: Logger instance
        match_fn: Callable(identity_key, entry) -> bool.
                  Returns True for entries that should be removed.
        remove_all: If True, remove ALL entries (used by cleanup_repos=all etc.)

    Returns:
        int: Number of entries removed
    """
    if all_versions:
        mirror_index_paths = sorted(glob.glob(os.path.join(
            glob.escape(validate_cleanup_child(base_path, cluster_os_type)),
            "*", MIRROR_STATUS_DIR,
            MIRROR_INDEX_FILENAME
        )))
        return sum(
            remove_from_mirror_index(
                base_path, cluster_os_type,
                Path(index_path).parents[1].name, logger,
                match_fn=match_fn, remove_all=remove_all
            )
            for index_path in mirror_index_paths
        )

    mirror_index_path = _get_mirror_index_path(
        base_path, cluster_os_type, cluster_os_version
    )

    if not os.path.isfile(mirror_index_path):
        logger.info("Mirror index not found at %s, nothing to update", mirror_index_path)
        return 0

    try:
        with open(mirror_index_path, "r", encoding="utf-8") as stream:
            mirror_data = json.load(stream)
    except (OSError, json.JSONDecodeError, ValueError) as error:
        raise RuntimeError(
            "Cannot safely update the mirror index"
        ) from error

    mirror_root = mirror_data.get("MirrorIndex")
    packages = mirror_root.get("packages") if isinstance(mirror_root, dict) else None
    if not isinstance(packages, dict):
        raise RuntimeError(
            f"Cannot safely update malformed mirror index {mirror_index_path}"
        )

    if not packages:
        logger.info("Mirror index has no packages, nothing to remove")
        return 0

    if remove_all:
        removed_count = len(packages)
        mirror_data["MirrorIndex"]["packages"] = {}
        logger.info("Removed all %d entries from mirror index", removed_count)
    else:
        keys_to_remove = [
            identity_key for identity_key, entry in packages.items()
            if match_fn and match_fn(identity_key, entry)
        ]
        removed_count = len(keys_to_remove)
        for key in keys_to_remove:
            del packages[key]
            logger.info("Removed '%s' from mirror index", key)

    if removed_count > 0:
        save_mirror_index(mirror_index_path, mirror_data, logger)
        logger.info("Saved mirror index after removing %d entries", removed_count)

    return removed_count


def remove_repo_from_mirror_index(repo_name: str, base_path: str,
                                  cluster_os_type: str, cluster_os_version: str,
                                  logger) -> int:
    """Remove all mirror index entries whose repo_name matches the deleted repository.

    Args:
        repo_name: Repository name (e.g., 'x86_64_rhel_10.0_appstream')
        base_path: Base log path
        cluster_os_type: OS type
        cluster_os_version: OS version
        logger: Logger instance

    Returns:
        int: Number of entries removed
    """
    repo_arch, catalog_repo_name = rpm_repository_identity(repo_name)

    def match_by_repo(_identity_key, entry):
        entry_repo_name = entry.get("repo_name", "")
        return (
            entry_repo_name in (repo_name, catalog_repo_name)
            and (not repo_arch or entry.get("arch") in ("", repo_arch))
        )

    _repo_arch, _repo_os, parsed_version, _repo_name = rpm_repository_context(
        repo_name
    )
    repository_version = parsed_version or cluster_os_version
    removed = remove_from_mirror_index(
        base_path, cluster_os_type, repository_version, logger,
        match_fn=match_by_repo
    )
    mirror_index_path = _get_mirror_index_path(
        base_path, cluster_os_type, repository_version
    )
    repository_state_removed = False
    if os.path.isfile(mirror_index_path):
        mirror_data = load_mirror_index(mirror_index_path, logger)
        repository_state_removed = remove_repository_sync_state(
            mirror_data, repo_name
        )
        if repository_state_removed:
            save_mirror_index(mirror_index_path, mirror_data, logger)
    total_removed = removed + int(repository_state_removed)
    logger.info(
        "Removed %d mirror entries for repo '%s'",
        total_removed, repo_name,
    )
    return total_removed


def remove_artifact_from_mirror_index(artifact_name: str, artifact_type: str,
                                      base_path: str, cluster_os_type: str,
                                      cluster_os_version: str, logger,
                                      arch: Optional[str] = None,
                                      os_version: Optional[str] = None) -> int:
    """Remove a specific artifact entry from pulp_mirror_index.json.

    For containers, matches with or without tag.
    For other types, uses exact name match.

    Args:
        artifact_name: Name of the artifact
        artifact_type: Type (image, tarball, git, pip_module, etc.)
        base_path: Base log path
        cluster_os_type: OS type
        cluster_os_version: OS version
        logger: Logger instance

    Returns:
        int: Number of entries removed
    """
    def match_artifact(_identity_key, entry):
        if entry.get("type") != artifact_type:
            return False
        if arch and entry.get("arch") != arch:
            return False
        package_name = entry.get("package_name", "")
        if artifact_type == 'image':
            version = entry.get("version", "")
            tagged_name = f"{package_name}:{version}" if version else package_name
            return artifact_name in (package_name, tagged_name)
        return package_name == artifact_name

    removed = remove_from_mirror_index(
        base_path, cluster_os_type,
        os_version or cluster_os_version, logger,
        match_fn=match_artifact, all_versions=os_version is None
    )
    logger.info("Removed %d entries from mirror index for %s '%s'",
                removed, artifact_type, artifact_name)
    return removed


def remove_container_repo_from_mirror_index(
        pulp_repo_name: str, base_path: str, cluster_os_type: str,
        cluster_os_version: str, logger,
        registries: Optional[Dict[str, Any]] = None) -> int:
    """Remove every tag/architecture identity stored in one container repo."""
    def match_container_repo(_identity_key, entry):
        internal_reference = configured_container_reference_for_cleanup(
            entry.get("package_name", ""), registries or {}
        )
        return (
            entry.get("type") == "image"
            and container_repo_name_for_reference(internal_reference)
            == pulp_repo_name
        )

    return remove_from_mirror_index(
        base_path, cluster_os_type, cluster_os_version, logger,
        match_fn=match_container_repo, all_versions=True
    )


def remove_all_type_from_mirror_index(artifact_type: str, base_path: str,
                                      cluster_os_type: str, cluster_os_version: str,
                                      logger) -> int:
    """Remove all mirror index entries of a given type.

    Args:
        artifact_type: Type to remove (e.g., 'rpm', 'image', 'tarball')
        base_path: Base log path
        cluster_os_type: OS type
        cluster_os_version: OS version
        logger: Logger instance

    Returns:
        int: Number of entries removed
    """
    def match_by_type(_pkg_name, entry):
        return entry.get("type", "") == artifact_type

    removed = remove_from_mirror_index(
        base_path, cluster_os_type, cluster_os_version, logger,
        match_fn=match_by_type, all_versions=True
    )
    logger.info("Removed %d '%s' entries from mirror index", removed, artifact_type)
    return removed


# =============================================================================
# STATUS FILE UPDATES
# =============================================================================

def _record_affected_software(affected_software: Dict[Any, List[str]],
                              status_file: str, base_path: str,
                              software_name: str) -> None:
    """Record an affected group with its exact OS/version/architecture."""
    relative_parts = Path(os.path.relpath(status_file, base_path)).parts
    if len(relative_parts) < 5:
        raise RuntimeError(
            f"Status file is outside the expected context layout: {status_file}"
        )
    context_key = tuple(relative_parts[:3])
    affected_software.setdefault(context_key, [])
    if software_name not in affected_software[context_key]:
        affected_software[context_key].append(software_name)

def find_rpm_file_artifacts(repo_name: str, base_path: str,
                            logger) -> List[Tuple[str, str]]:
    """Return architecture/name pairs for rpm_file rows owned by a repository."""
    artifacts = []
    repo_arch, repo_os, repo_version, catalog_repo_name = (
        rpm_repository_context(repo_name)
    )
    # repo_os / repo_version are produced by rpm_repository_context's regex
    # which already constrains them to safe characters; no extra validation
    # needed here.
    try:
        for arch in ARCH_SUFFIXES:
            if repo_arch and arch != repo_arch:
                continue
            status_pattern = (
                f"{base_path}/{repo_os}/{repo_version}/{arch}/*/status.csv"
                if repo_os and repo_version
                else f"{base_path}/*/*/{arch}/*/status.csv"
            )
            for status_file in glob.glob(status_pattern):
                with open(status_file, 'r', encoding='utf-8') as stream:
                    for row in csv.DictReader(stream):
                        if (
                            row.get("type", "") == "rpm_file"
                            and row.get("repo_name", "")
                            in (repo_name, catalog_repo_name)
                            and row.get("name", "")
                        ):
                            artifacts.append((arch, row["name"]))
    except OSError:
        logger.error("Failed to inspect RPM file status")
        raise
    return list(dict.fromkeys(artifacts))


def remove_rpms_from_repository(repo_name: str, base_path: str,
                                logger) -> Dict[Any, List[str]]:
    """Remove RPMs that belong to a specific repository from status files.

    Uses the repo_name column in status.csv to accurately identify RPMs from the repository.

    Args:
        repo_name: Repository name (e.g., 'x86_64_rhel_10.0_appstream', 'aarch64_rhel_10.0_epel')
        base_path: Base path for status files
        logger: Logger instance

    Returns:
        Dict mapping (OS, version, architecture) to affected software names
    """
    affected_software = {}
    logger.info(f"Removing RPMs from status.csv for repository: {repo_name}")

    # Current names select one architecture; legacy unprefixed names select all.
    target_arch, repo_os, repo_version, catalog_repo_name = (
        rpm_repository_context(repo_name)
    )
    target_arches = [target_arch] if target_arch else ARCH_SUFFIXES

    try:
        for current_arch in target_arches:
            logger.info(f"Processing architecture: {current_arch}")
            status_pattern = (
                f"{base_path}/{repo_os}/{repo_version}/"
                f"{current_arch}/*/status.csv"
                if repo_os and repo_version
                else f"{base_path}/*/*/{current_arch}/*/status.csv"
            )
            for status_file in glob.glob(status_pattern):
                rows = []
                removed = False

                with open(status_file, 'r', encoding='utf-8') as f:
                    reader = csv.DictReader(f)
                    fieldnames = reader.fieldnames
                    has_repo_column = bool(
                        fieldnames and "repo_name" in fieldnames
                    )
                    for row in reader:
                        name = row.get('name', '')
                        row_type = row.get('type', '')
                        rpm_repo = row.get('repo_name', '')

                        if (
                            row_type in ('rpm', 'rpm_repo', 'rpm_file')
                            and has_repo_column
                            and rpm_repo in (repo_name, catalog_repo_name)
                        ):
                            removed = True
                            logger.info(
                                f"Removing RPM '{name}' from {status_file} "
                                f"(repo {repo_name} deleted)"
                            )
                        else:
                            rows.append(row)

                if removed and fieldnames:
                    _atomic_write_csv(status_file, fieldnames, rows)
                    software_name = os.path.basename(
                        os.path.dirname(status_file)
                    )
                    _record_affected_software(
                        affected_software, status_file, base_path,
                        software_name
                    )

        return affected_software
    except Exception:
        logger.error("Failed to remove RPMs from repository status")
        raise


def remove_from_status_files(artifact_name: str, artifact_type: str,
                             base_path: str, logger,
                             arch: Optional[str] = None,
                             os_type: Optional[str] = None,
                             os_version: Optional[str] = None
                             ) -> Dict[Any, List[str]]:
    """Remove artifact entries from status.csv files and return affected software names.

    Removes entries so they are re-downloaded on next local_repo run
    (local_repo processes packages that are Failed or not present in status.csv).

    Args:
        artifact_name: Name of the artifact to remove
        artifact_type: Type of artifact (git, tarball, pip_module, image)
        base_path: Base path for status files
        logger: Logger instance

    Returns:
        Dict mapping (OS, version, architecture) to affected software names
    """
    affected_software = {}
    try:
        if os_type and os_version:
            validate_os_type(os_type)
            validate_os_version(os_version)
        arches = [arch] if arch else ARCH_SUFFIXES
        for current_arch in arches:
            status_pattern = (
                f"{base_path}/{os_type}/{os_version}/"
                f"{current_arch}/*/status.csv"
                if os_type and os_version
                else f"{base_path}/*/*/{current_arch}/*/status.csv"
            )
            for status_file in glob.glob(status_pattern):
                rows = []
                removed = False
                with open(status_file, 'r', encoding='utf-8') as f:
                    reader = csv.DictReader(f)
                    fieldnames = reader.fieldnames
                    for row in reader:
                        name = row.get('name', '')
                        row_type = row.get('type', '')
                        # Match logic based on type
                        should_remove = False
                        if artifact_type == 'image':
                            # Container images: match with or without tag
                            should_remove = (
                                row_type == artifact_type
                                and (name == artifact_name or name.startswith(f"{artifact_name}:"))
                            )
                        else:
                            # Other types: exact match
                            should_remove = (
                                row_type == artifact_type and name == artifact_name
                            )

                        if should_remove:
                            removed = True
                            logger.info(f"Removing '{name}' from {status_file}")
                        else:
                            rows.append(row)

                if removed and fieldnames:
                    _atomic_write_csv(status_file, fieldnames, rows)

                    # Track affected software
                    software_name = os.path.basename(os.path.dirname(status_file))
                    _record_affected_software(
                        affected_software, status_file, base_path,
                        software_name
                    )

        logger.info(f"remove_from_status_files returning: {affected_software}")
        return affected_software
    except (OSError, ValueError) as exc:
        logger.error("Failed to remove entries from status files: %s", exc)
        raise


def remove_container_repo_from_status_files(
        pulp_repo_name: str, base_path: str, logger,
        registries: Optional[Dict[str, Any]] = None) -> Dict[Any, List[str]]:
    """Remove all status rows whose image belongs to one Pulp repository."""
    affected_software = {}
    try:
        for arch in ARCH_SUFFIXES:
            for status_file in glob.glob(
                    f"{base_path}/*/*/{arch}/*/status.csv"):
                with open(status_file, 'r', encoding='utf-8') as stream:
                    reader = csv.DictReader(stream)
                    fieldnames = reader.fieldnames
                    rows = []
                    removed = False
                    for row in reader:
                        internal_reference = (
                            configured_container_reference_for_cleanup(
                                row.get("name", ""), registries or {}
                            )
                        )
                        should_remove = (
                            row.get("type") == "image"
                            and container_repo_name_for_reference(
                                internal_reference
                            ) == pulp_repo_name
                        )
                        if should_remove:
                            removed = True
                        else:
                            rows.append(row)
                if removed and fieldnames:
                    _atomic_write_csv(status_file, fieldnames, rows)
                    software_name = os.path.basename(os.path.dirname(status_file))
                    _record_affected_software(
                        affected_software, status_file, base_path,
                        software_name
                    )
        return affected_software
    except OSError as error:
        logger.error(
            "Failed to remove container status for %s: %s",
            pulp_repo_name, error
        )
        raise


def mark_software_partial(affected_software, base_path: str, logger,
                          artifact_type: str = None,
                          os_type: Optional[str] = None,
                          os_version: Optional[str] = None):
    """Mark software entries as partial in groups_status.csv.

    Args:
        affected_software: Either a List[str] of software names (legacy support)
                          or a mapping from context tuple to software names
        base_path: Base path for groups_status.csv
        logger: Logger instance
        artifact_type: Type of artifact being removed (for logging purposes)
    """
    logger.info(f"mark_software_partial called with affected_software: {affected_software}")
    if not affected_software:
        logger.info("No affected software to mark as partial")
        return

    # Normalize input: convert to arch_software_map if needed
    if isinstance(affected_software, list):
        logger.warning("Received list input to mark_software_partial, applying to all architectures (legacy behavior)")
        arch_software_map = {arch: affected_software for arch in ARCH_SUFFIXES}
    else:
        arch_software_map = affected_software

    # Validate caller-supplied os_type / os_version once, up-front.
    if os_type and os_version:
        validate_os_type(os_type)
        validate_os_version(os_version)

    try:
        for context_key, software_names in arch_software_map.items():
            if not software_names:
                continue

            if isinstance(context_key, tuple) and len(context_key) == 3:
                context_os, context_version, arch = context_key
                try:
                    validate_os_type(context_os)
                    validate_os_version(context_version)
                except ValueError:
                    logger.warning(
                        "Skipping invalid OS context discovered on disk: "
                        "%s/%s", context_os, context_version,
                    )
                    continue
                status_pattern = (
                    f"{base_path}/{context_os}/{context_version}/"
                    f"{arch}/groups_status.csv"
                )
            else:
                arch = context_key
                status_pattern = (
                    f"{base_path}/{os_type}/{os_version}/"
                    f"{arch}/groups_status.csv"
                    if os_type and os_version
                    else f"{base_path}/*/*/{arch}/groups_status.csv"
                )
            for software_file in glob.glob(status_pattern):
                logger.info(f"Looking for software file: {software_file}")

                rows = []
                updated = False
                with open(software_file, 'r', encoding='utf-8') as f:
                    reader = csv.DictReader(f)
                    fieldnames = reader.fieldnames
                    for row in reader:
                        if row.get('name') in software_names:
                            row['status'] = 'partial'
                            updated = True
                            logger.info(f"Marked '{row.get('name')}' as partial in {software_file} ({artifact_type} cleanup)")
                        rows.append(row)

                if fieldnames and rows and updated:
                    _atomic_write_csv(software_file, fieldnames, rows)
                    logger.info(f"Successfully wrote updated {software_file}")
    except OSError:
        logger.error("Failed to update groups_status.csv")
        raise






def remove_all_from_status_files(artifact_type: str, base_path: str,
                                 logger) -> Dict[Any, List[str]]:
    """Remove all entries of a given type from status.csv files.

    Used by cleanup_containers=all and cleanup_files=all to bulk-remove
    all entries of a specific artifact type from all status.csv files.
    Removed entries will be re-downloaded on next local_repo run.

    Args:
        artifact_type: Type of artifact to remove (e.g., 'image', 'tarball', 'git', 'pip_module')
        base_path: Base path for status files
        logger: Logger instance

    Returns:
        Dict mapping (OS, version, architecture) to affected software names
    """
    affected_software = {}
    try:
        for arch in ARCH_SUFFIXES:
            for status_file in glob.glob(f"{base_path}/*/*/{arch}/*/status.csv"):
                rows = []
                removed = False
                with open(status_file, 'r', encoding='utf-8') as f:
                    reader = csv.DictReader(f)
                    fieldnames = reader.fieldnames
                    for row in reader:
                        if row.get('type', '') == artifact_type:
                            removed = True
                            logger.info(f"Removing '{row.get('name', '')}' ({artifact_type}) from {status_file}")
                        else:
                            rows.append(row)

                if removed and fieldnames:
                    _atomic_write_csv(status_file, fieldnames, rows)

                    software_name = os.path.basename(os.path.dirname(status_file))
                    _record_affected_software(
                        affected_software, status_file, base_path,
                        software_name
                    )

        logger.info(f"remove_all_from_status_files({artifact_type}) returning: {affected_software}")
        return affected_software
    except OSError:
        logger.error("Failed to remove artifact entries from status files")
        raise


def write_cleanup_status(results: List[Dict], base_path: str):
    """Write cleanup results to status file."""
    status_file = f"{base_path}/cleanup_status.csv"
    os.makedirs(os.path.dirname(status_file), exist_ok=True)

    _atomic_write_csv(
        status_file,
        ['name', 'type', 'status', 'message'],
        results,
        extrasaction="ignore",
    )

    return status_file


def invalidate_repo_status(repo_status_file: str, repo_store_path: str,
                           logger) -> bool:
    """Remove stale consumer output after a successful artifact cleanup."""
    if not repo_status_file or not os.path.lexists(repo_status_file):
        return False
    normalized_path = os.path.abspath(repo_status_file)
    output_root = os.path.abspath(os.path.join(repo_store_path, "output"))
    resolved_parent = os.path.realpath(os.path.dirname(normalized_path))
    resolved_output_root = os.path.realpath(output_root)
    if (
        os.path.basename(normalized_path) != "repo_status.yml"
        or os.path.commonpath((normalized_path, output_root)) != output_root
        or os.path.commonpath((resolved_parent, resolved_output_root))
        != resolved_output_root
    ):
        raise ValueError(
            "Refusing to invalidate repo status outside the output directory: "
            f"{repo_status_file}"
        )
    os.unlink(normalized_path)
    logger.info("Invalidated stale repository status: %s", normalized_path)
    return True


def remove_repos_from_pulp_repo_file(cleaned_repos: List[str], pulp_repo_file: str,
                                     logger, cleanup_all: bool = False
                                     ) -> Tuple[bool, bool]:
    """Remove cleaned repository stanzas from a yum repo file (pulp.repo).

    The pulp repo file is an INI-like file with sections such as:
        [repo_name]
        name=...
        baseurl=...

    For each repo in cleaned_repos, remove the entire stanza block.
    If the file becomes empty (no sections remain), remove the file.
    """
    if not pulp_repo_file or (not cleaned_repos and not cleanup_all):
        return True, False

    if not os.path.exists(pulp_repo_file):
        logger.info(f"pulp repo file not found: {pulp_repo_file}, skipping")
        return True, False

    try:
        if cleanup_all:
            os.remove(pulp_repo_file)
            logger.info(f"Removed Pulp repo file after complete RPM cleanup: {pulp_repo_file}")
            return True, True

        repo_names = {r.replace('-', '_') for r in cleaned_repos if isinstance(r, str) and r}
        if not repo_names:
            return True, False

        with open(pulp_repo_file, 'r', encoding='utf-8') as f:
            content = f.read()

        # Split into sections keeping headers. Regex finds section headers like [name].
        header_re = re.compile(r'^\[([^\]]+)\]\s*$', re.MULTILINE)
        matches = list(header_re.finditer(content))
        if not matches:
            logger.info(f"No repo sections found in {pulp_repo_file}, skipping")
            return True, False

        kept_blocks: List[str] = []
        removed = 0
        found_normalized = set()
        for idx, m in enumerate(matches):
            section_name = m.group(1).strip()
            start = m.start()
            end = matches[idx + 1].start() if idx + 1 < len(matches) else len(content)
            block = content[start:end]

            # Section names in pulp.repo are expected to match Pulp distribution names.
            # Compare normalized (hyphens -> underscores) for safety.
            normalized_section = section_name.replace('-', '_')
            if normalized_section in repo_names:
                removed += 1
                found_normalized.add(normalized_section)
                logger.info(f"Removed repo stanza [{section_name}] from {pulp_repo_file}")
                continue

            kept_blocks.append(block.rstrip() + "\n\n")

        # Log repos that were cleaned but had no stanza in pulp.repo
        missing = repo_names - found_normalized
        for m_name in sorted(missing):
            logger.info(f"No stanza found for [{m_name}] in {pulp_repo_file} (repo had no distribution)")

        new_content = "".join(kept_blocks).strip() + "\n" if kept_blocks else ""
        if not new_content.strip():
            os.remove(pulp_repo_file)
            logger.info(f"Removed empty pulp repo file: {pulp_repo_file}")
            return True, True

        if removed == 0:
            return True, False

        _atomic_write_text(pulp_repo_file, new_content)
        logger.info(f"Updated pulp repo file: {pulp_repo_file}")
        return True, True

    except PermissionError:
        logger.error(
            f"Permission denied while updating {pulp_repo_file}. Run with elevated privileges."
        )
        return False, False
    except Exception:  # pylint: disable=broad-exception-caught
        logger.error("Failed to update the Pulp repository file after cleanup")
        return False, False


# =============================================================================
# MAIN MODULE
# =============================================================================

def run_module():
    """Main module execution."""
    module = AnsibleModule(
        argument_spec=dict(
            cleanup_repos=dict(type='list', elements='str', default=[]),
            cleanup_containers=dict(type='list', elements='str', default=[]),
            cleanup_files=dict(type='list', elements='str', default=[]),
            registries=dict(type='dict', default={}),
            base_path=dict(
                type='str', default=CLEANUP_BASE_PATH_DEFAULT
            ),
            repo_store_path=dict(
                type='str', default=config.REPO_MANAGER_RUNTIME_DIR
            ),
            cluster_os_type=dict(
                type='str', required=True
            ),
            cluster_os_version=dict(
                type='str', required=True
            ),
            catalog_execution_contexts=dict(
                type='list', elements='dict', default=[]
            ),
            pulp_repo_file=dict(
                type='str', required=False,
                default=config.PULP_REPO_FILE_PATH
            ),
            repo_status_file=dict(
                type='path', required=False, default=''
            )
        ),
        # Destructive cleanup is intentionally skipped by Ansible check mode.
        # Claiming check-mode support without a complete dry-run path caused
        # real deletions during ``--check``.
        supports_check_mode=False
    )

    cleanup_repos = module.params['cleanup_repos']
    cleanup_containers = module.params['cleanup_containers']
    cleanup_files = module.params['cleanup_files']
    registries = module.params['registries']
    base_path = module.params['base_path']
    repo_store_path = module.params['repo_store_path']
    cluster_os_type = module.params['cluster_os_type']
    cluster_os_version = module.params['cluster_os_version']
    catalog_execution_contexts = module.params['catalog_execution_contexts']
    pulp_repo_file = module.params['pulp_repo_file']
    repo_status_file = module.params['repo_status_file']

    try:
        base_path = validate_cleanup_root(
            base_path, source_root=config.REPO_MANAGER_BASE_DIR
        )
        repo_store_path = validate_cleanup_root(
            repo_store_path, source_root=config.REPO_MANAGER_BASE_DIR
        )
        log_dir = resolve_cleanup_log_dir(
            base_path,
            cluster_os_type,
            cluster_os_version,
            catalog_execution_contexts,
            cleanup_repos,
            cleanup_containers,
            cleanup_files,
        )
    except ValueError:
        module.fail_json(msg="Invalid cleanup path or catalog context")

    # Setup logger - setup_standard_logger expects a directory, creates standard.log inside
    os.makedirs(log_dir, exist_ok=True)
    logger = setup_standard_logger(log_dir)

    # Handle 'all' keyword for repositories
    cleanup_all_repos = (
        cleanup_repos and len(cleanup_repos) == 1 and
        cleanup_repos[0].lower() == 'all'
    )
    if cleanup_all_repos:
        logger.info("cleanup_repos='all' - fetching all repositories from Pulp")
        cleanup_repos = get_all_repositories(logger)
        if cleanup_repos is None:
            module.fail_json(
                msg="Failed to retrieve repository list from Pulp. "
                "Please check if Pulp services are running."
            )
        if not cleanup_repos:
            logger.info("No RPM repositories found in Pulp - nothing to cleanup")
        else:
            logger.info(f"Found {len(cleanup_repos)} repositories to cleanup: {cleanup_repos}")

    # Handle 'all' keyword for containers
    cleanup_all_containers = (
        cleanup_containers and len(cleanup_containers) == 1 and
        cleanup_containers[0].lower() == 'all'
    )
    if cleanup_all_containers:
        logger.info("cleanup_containers='all' - fetching all container repositories from Pulp")
        cleanup_containers = get_all_containers(logger)
        if cleanup_containers is None:
            module.fail_json(
                msg="Failed to retrieve container repository list from Pulp. "
                "Please check if Pulp services are running."
            )
        if not cleanup_containers:
            logger.info("No container repositories found in Pulp - nothing to cleanup")
        else:
            logger.info(f"Found {len(cleanup_containers)} containers to cleanup: {cleanup_containers}")

    resolution_errors = []

    # Handle file/Python cleanup and resolve bare names to exact repository
    # identities. This removes the previous substring/first-match behavior.
    cleanup_all_files = (
        cleanup_files and len(cleanup_files) == 1 and
        cleanup_files[0].lower() == 'all'
    )
    if cleanup_files:
        logger.info("Fetching File and Python repositories from Pulp")
        file_repos = get_all_file_repositories(logger)
        python_repos = get_all_python_repositories(logger)
        if file_repos is None or python_repos is None:
            module.fail_json(
                msg="Failed to retrieve file/Python repository list from Pulp. "
                "Please check if Pulp services are running."
            )
        known_file_repositories = file_repos + python_repos
        if cleanup_all_files:
            cleanup_files = known_file_repositories
        else:
            cleanup_files, resolution_errors = expand_cleanup_file_requests(
                cleanup_files, known_file_repositories
            )
        if not cleanup_files:
            logger.info("No file/Python repositories found in Pulp - nothing to cleanup")
        else:
            logger.info(f"Found {len(cleanup_files)} file repos to cleanup: {cleanup_files}")

    logger.info(
        f"Starting cleanup - repos: {cleanup_repos}, "
        f"containers: {cleanup_containers}, files: {cleanup_files}"
    )

    all_results = list(resolution_errors)
    state_changed = False
    verified_pulp_changed = False

    # Process repositories
    repo_results = []
    for repo in cleanup_repos:
        result = cleanup_repository(repo, base_path, repo_store_path, logger)
        all_results.append(result)
        repo_results.append(result)
        state_changed = state_changed or result.get("changed", False)
        verified_pulp_changed = (
            verified_pulp_changed or result.get("pulp_changed", False)
        )
        if result['status'] == 'Success' or result.get('pulp_absent'):
            try:
                removed = remove_repo_from_mirror_index(
                    repo, base_path, cluster_os_type, cluster_os_version, logger)
                state_changed = state_changed or removed > 0
                logger.info(f"Removed {removed} entries from pulp_mirror_index.json for repo '{repo}'")
            except Exception:  # pylint: disable=broad-exception-caught
                all_results.append({
                    "name": repo,
                    "type": "local_state",
                    "status": "Failed",
                    "message": "Pulp repository was removed but mirror tracking could not be updated",
                })
        logger.info(f"Repository {repo}: {result['status']} - {result['message']}")

    repo_all_complete = (
        cleanup_all_repos
        and all(item['status'] == 'Success' for item in repo_results)
    )
    if repo_all_complete:
        try:
            affected_by_context: Dict[Any, List[str]] = {}
            for rpm_type in ('rpm', 'rpm_repo', 'rpm_file'):
                affected = remove_all_from_status_files(
                    rpm_type, base_path, logger
                )
                state_changed = state_changed or bool(affected)
                for context_key, software_names in affected.items():
                    affected_by_context.setdefault(context_key, [])
                    affected_by_context[context_key].extend(
                        name for name in software_names
                        if name not in affected_by_context[context_key]
                    )
            mark_software_partial(
                affected_by_context, base_path, logger, 'repository'
            )
            for rpm_type in ('rpm', 'rpm_repo', 'rpm_file'):
                removed = remove_all_type_from_mirror_index(
                    rpm_type, base_path, cluster_os_type,
                    cluster_os_version, logger
                )
                state_changed = state_changed or removed > 0
            rpm_fs_result = cleanup_all_file_content_directories(
                repo_store_path, logger, content_types=('rpm_file',)
            )
            if rpm_fs_result['status'] != 'Success':
                raise RuntimeError(rpm_fs_result['message'])
            state_changed = (
                state_changed or rpm_fs_result.get("changed", False)
            )
        except Exception:  # pylint: disable=broad-exception-caught
            all_results.append({
                "name": "all_rpm_state",
                "type": "local_state",
                "status": "Failed",
                "message": "All Pulp RPM repositories were removed but local state cleanup failed",
            })

    # Process containers
    container_results = []
    for container in cleanup_containers:
        result = cleanup_container(container, base_path, logger, registries)
        all_results.append(result)
        container_results.append(result)
        state_changed = state_changed or result.get("changed", False)
        verified_pulp_changed = (
            verified_pulp_changed or result.get("pulp_changed", False)
        )
        if result['status'] == 'Success' or result.get('pulp_absent'):
            try:
                if container.startswith("container_repo_"):
                    removed = remove_container_repo_from_mirror_index(
                        container, base_path, cluster_os_type,
                        cluster_os_version, logger, registries
                    )
                else:
                    removed = remove_artifact_from_mirror_index(
                        container, 'image', base_path, cluster_os_type,
                        cluster_os_version, logger)
                state_changed = state_changed or removed > 0
            except Exception:  # pylint: disable=broad-exception-caught
                all_results.append({
                    "name": container,
                    "type": "local_state",
                    "status": "Failed",
                    "message": "Pulp container was removed but mirror tracking could not be updated",
                })
        logger.info(f"Container {container}: {result['status']} - {result['message']}")

    # Bulk state cleanup is safe only after every discovered Pulp object was
    # verified absent. all([]) is intentional when Pulp contains no objects.
    container_all_complete = (
        cleanup_all_containers
        and all(item['status'] == 'Success' for item in container_results)
    )
    if container_all_complete:
        try:
            affected = remove_all_from_status_files('image', base_path, logger)
            state_changed = state_changed or bool(affected)
            mark_software_partial(affected, base_path, logger, 'container')
            removed = remove_all_type_from_mirror_index(
                'image', base_path, cluster_os_type, cluster_os_version, logger)
            state_changed = state_changed or removed > 0
        except Exception:  # pylint: disable=broad-exception-caught
            all_results.append({
                "name": "all_container_state",
                "type": "local_state",
                "status": "Failed",
                "message": "All Pulp containers were removed but local state cleanup failed",
            })

    # Process files
    file_results = []
    for file in cleanup_files:
        result = cleanup_file(file, base_path, repo_store_path, logger)
        all_results.append(result)
        file_results.append(result)
        state_changed = state_changed or result.get("changed", False)
        verified_pulp_changed = (
            verified_pulp_changed or result.get("pulp_changed", False)
        )
        if result['status'] == 'Success' or result.get('pulp_absent'):
            try:
                file_type = result.get('type', 'file')
                removed = remove_artifact_from_mirror_index(
                    result['name'], file_type, base_path, cluster_os_type,
                    cluster_os_version, logger, arch=result.get('arch'),
                    os_version=result.get('os_version'))
                state_changed = state_changed or removed > 0
            except Exception:  # pylint: disable=broad-exception-caught
                all_results.append({
                    "name": result['name'],
                    "type": "local_state",
                    "status": "Failed",
                    "message": "Pulp file repository was removed but mirror tracking could not be updated",
                })
        logger.info(f"File {file}: {result['status']} - {result['message']}")

    # If cleanup_files=all, bulk-remove all file-type entries from status files,
    # clean all local file content directories, and mark software partial
    file_all_complete = (
        cleanup_all_files
        and all(item['status'] == 'Success' for item in file_results)
    )
    if file_all_complete:
        try:
            cache_result = SharedArtifactCache(
                repo_store_path, logger
            ).remove_artifact_types(CLEANUP_FILE_TYPES)
            if not cache_result["success"]:
                raise RuntimeError(
                    "Shared artifact cache reconciliation failed"
                )
            state_changed = state_changed or cache_result["changed"]
            affected_by_context: Dict[Any, List[str]] = {}
            for ftype in CLEANUP_FILE_TYPES:
                affected = remove_all_from_status_files(
                    ftype, base_path, logger
                )
                state_changed = state_changed or bool(affected)
                for context_key, software_names in affected.items():
                    affected_by_context.setdefault(context_key, [])
                    affected_by_context[context_key].extend(
                        name for name in software_names
                        if name not in affected_by_context[context_key]
                    )
            mark_software_partial(
                affected_by_context, base_path, logger, 'file'
            )
            for ftype in CLEANUP_FILE_TYPES:
                removed = remove_all_type_from_mirror_index(
                    ftype, base_path, cluster_os_type, cluster_os_version, logger)
                state_changed = state_changed or removed > 0
            file_fs_result = cleanup_all_file_content_directories(
                repo_store_path, logger
            )
            if file_fs_result['status'] != 'Success':
                raise RuntimeError(file_fs_result['message'])
            state_changed = (
                state_changed or file_fs_result.get("changed", False)
            )
        except Exception:  # pylint: disable=broad-exception-caught
            all_results.append({
                "name": "all_file_state",
                "type": "local_state",
                "status": "Failed",
                "message": "All Pulp file repositories were removed but local state cleanup failed",
            })

    # Collect exact successfully cleaned repositories for consumer state updates.
    cleaned_repo_names = [
        result['name'] for result in all_results
        if result.get('type') == 'repository'
        and (result['status'] == 'Success' or result.get('pulp_absent'))
    ]
    all_requested_repos_clean = repo_all_complete
    # Update yum repo file (pulp.repo) to remove stanzas for successfully cleaned repositories
    if (cleaned_repo_names or all_requested_repos_clean) and pulp_repo_file:
        repo_file_updated, repo_file_changed = remove_repos_from_pulp_repo_file(
            cleaned_repo_names, pulp_repo_file, logger,
            cleanup_all=all_requested_repos_clean
        )
        state_changed = state_changed or repo_file_changed
        if not repo_file_updated:
            all_results.append({
                "name": pulp_repo_file,
                "type": "local_state",
                "status": "Failed",
                "message": "Pulp objects were removed but pulp.repo could not be updated",
            })

    # Run orphan cleanup once after all deletions to reclaim disk space
    if verified_pulp_changed:
        logger.info("Running global orphan cleanup to reclaim disk space...")
        orphan_result = run_pulp(
            pulp_common_commands["orphan_cleanup"], logger,
            timeout=PULP_ORPHAN_CLEANUP_TIMEOUT,
        )
        if orphan_result["rc"] == 0:
            logger.info("Orphan cleanup completed successfully")
        else:
            orphan_failure = {
                "name": "pulp_orphans",
                "type": "orphan_cleanup",
                "status": "Failed",
                "message": (
                    "Logical objects were deleted, but orphan cleanup failed"
                ),
            }
            all_results.append(orphan_failure)
            logger.error(orphan_failure["message"])

    handled_success = any(
        result.get("status") == "Success"
        for result in all_results
        if result.get("type") not in ("local_state", "orphan_cleanup")
    )
    cleanup_request_completed = (
        handled_success
        or cleanup_all_repos
        or cleanup_all_containers
        or cleanup_all_files
    )
    if cleanup_request_completed or state_changed:
        try:
            state_changed = (
                invalidate_repo_status(
                    repo_status_file, repo_store_path, logger
                )
                or state_changed
            )
        except (OSError, ValueError):
            all_results.append({
                "name": repo_status_file,
                "type": "local_state",
                "status": "Failed",
                "message": "Could not invalidate stale repo_status.yml",
            })

    # Write status file
    status_file = write_cleanup_status(all_results, log_dir)

    # Calculate summary
    total = len(all_results)
    success = len([r for r in all_results if r['status'] == 'Success'])
    failed = len([r for r in all_results if r['status'] == 'Failed'])

    # Generate pretty table
    pretty_table = format_pretty_table(all_results)

    logger.info(f"Cleanup completed - Total: {total}, Success: {success}, Failed: {failed}")

    response = dict(
        changed=state_changed,
        results=all_results,
        total=total,
        success_count=success,
        failed_count=failed,
        summary=f"Total: {total}, Success: {success}, Failed: {failed}",
        pretty_table=pretty_table,
        pretty_table_lines=pretty_table.split('\n'),
        status_file=status_file
    )
    if failed:
        module.fail_json(msg=response["summary"], **response)
    module.exit_json(**response)


if __name__ == '__main__':
    run_module()
