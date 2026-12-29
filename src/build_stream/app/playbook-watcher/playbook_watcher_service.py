#!/usr/bin/env python3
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
"""Playbook Watcher Service for OIM Core Container.
This service monitors the NFS playbook request queue, executes Ansible playbooks,
and writes results back to the results queue. It is designed to be stateless and
run as a systemd service in the OIM Core container.
Architecture:
- Polls /opt/omnia/build_stream/playbook_queue/requests/ every 2 seconds
- Moves requests to processing/ to prevent duplicate execution
- Executes ansible-playbook with timeout and error handling
- Writes structured results to /opt/omnia/build_stream/playbook_queue/results/
- Supports max 5 concurrent playbook executions
"""
import json
import logging
import os
import re
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from threading import Event, Thread, Semaphore
from typing import Dict, Optional, Any, List, NoReturn

# Make the shared BuildStream ``app`` package importable when this service runs
# standalone under systemd. The directory that contains ``core/`` is this
# file's grandparent in both the source tree (``src/build_stream/app/``) and
# the deployed tree (``<OMNIA_DATA_PATH>/build_stream/``). Write-time log
# redaction (ER-BSM-003 FR-3.1, HLD 5.3.4) reuses the same tiered
# ``RedactionService`` as the API response-time path so there is a single
# pattern registry.
_APP_ROOT = str(Path(__file__).resolve().parent.parent)
if _APP_ROOT not in sys.path:
    sys.path.insert(0, _APP_ROOT)

from core.logs.redaction import (  # noqa: E402  pylint: disable=wrong-import-position
    RedactionService,
    RedactionTier,
)
from core.logs.redaction_policy import (  # noqa: E402  pylint: disable=wrong-import-position
    load_policy,
)
from orchestrator.cleanup.retention_config import (  # noqa: E402  pylint: disable=wrong-import-position
    build_stream_config_path,
)


# Keys that decide the binaries, paths and playbook mapping the root watcher
# uses. omnia.env must never set them, whether or not the systemd unit does,
# otherwise it could redirect what the watcher executes. Prefixed keys (loader
# and interpreter controls) are never taken from omnia.env either.
_PROTECTED_ENV_KEYS = frozenset({
    "PATH",
    "OMNIA_VENV_PATH",
    "OMNIA_SRC_PATH",
    "OMNIA_DATA_PATH",
    "PLAYBOOK_QUEUE_BASE",
    "PLAYBOOK_PATHS_CONFIG",
    "NFS_SHARE_PATH",
    "NFS_ARTIFACT_BASE",
    "POLL_INTERVAL_SECONDS",
    "MAX_CONCURRENT_JOBS",
    "DEFAULT_TIMEOUT_MINUTES",
    "LOG_LEVEL",
})
_PROTECTED_ENV_PREFIXES = ("LD_", "PYTHON")


def _is_protected_env_key(key: str) -> bool:
    """Return True if omnia.env must not set *key* for the watcher."""
    if key.startswith(_PROTECTED_ENV_PREFIXES):
        return True
    return key in _PROTECTED_ENV_KEYS


def _resolve_omnia_env():
    """Read /etc/omnia/omnia.env and resolve variable references.
    systemd ``EnvironmentFile`` does not expand ``${VAR}`` references,
    so values like ``CATALOG_FILE_PATH=${OMNIA_DATA_PATH}/catalog/...``
    remain literal.  This function parses the file, resolves references
    against already-set environment variables (including those set by the
    systemd ``Environment=`` directives), and exports the resolved values
    into ``os.environ``.
    Called once at module load time, before any playbook is executed.
    """
    env_file = Path("/etc/omnia/omnia.env")
    if not env_file.exists():
        return

    # Collect raw key=value pairs (preserve order for forward references)
    raw_vars: Dict[str, str] = {}
    try:
        with open(env_file, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key = key.strip()
                value = value.strip().strip('"').strip("'")
                if _is_protected_env_key(key):
                    print(
                        f"WARNING: [omnia.env] ignoring protected key {key}",
                        file=sys.stderr,
                    )
                    continue
                raw_vars[key] = value
    except OSError:
        return

    # Build a resolution context: start with current os.environ, then
    # layer the raw vars on top so later entries can reference earlier ones.
    context: Dict[str, str] = dict(os.environ)
    for key, value in raw_vars.items():
        resolved = os.path.expandvars(value)
        # os.path.expandvars uses os.environ; update context progressively
        os.environ[key] = resolved
        context[key] = resolved

    # Log key variables for debugging (stderr goes to journalctl)
    catalog = os.environ.get("CATALOG_FILE_PATH", "<not set>")
    print(f"INFO: [omnia.env] CATALOG_FILE_PATH={catalog}", file=sys.stderr)


_resolve_omnia_env()


# Implicit logging utilities for secure logging
def log_secure_info(
    level: str,
    message: str,
    identifier: Optional[str] = None,
    exc_info: bool = False,
) -> None:
    """Log information securely with optional identifier truncation.
    This function provides consistent secure logging across all modules.
    When an identifier is provided, only the first 8 characters are logged
    to prevent exposure of sensitive data while maintaining debugging capability.
    Args:
        level: Log level ('info', 'warning', 'error', 'debug', 'critical')
        message: Log message template
        identifier: Optional identifier (job_id, request_id, etc.) - first 8 chars logged
        exc_info: If True, append current exception traceback (replaces logger.exception())
    """
    logger = logging.getLogger(__name__)
    if identifier:
        # Always log first 8 characters for identification
        log_message = f"{message}: {identifier[:8]}..."
    else:
        # Generic message when no identifier context
        log_message = message

    log_func = getattr(logger, level)
    log_func(log_message, exc_info=exc_info)


def _build_redaction_service() -> RedactionService:
    """Build the shared write-time redaction service from the redaction policy.

    The service is thread-safe and stateless across calls. A broken baseline
    raises here, so the watcher does not start with fewer rules.
    """
    try:
        config_path = build_stream_config_path()
    except ValueError:
        log_secure_info("error", "Invalid OMNIA_PROJECT_NAME; redaction additions ignored")
        config_path = None
    policy = load_policy(config_path)
    for message in policy.operator_errors:
        log_secure_info("error", message)
    return RedactionService(policy.secret_rules, policy.identifier_rules)


_REDACTION_SERVICE = _build_redaction_service()


# Configuration
QUEUE_BASE = Path(os.getenv("PLAYBOOK_QUEUE_BASE", ""))
REQUESTS_DIR = QUEUE_BASE / "requests"
RESULTS_DIR = QUEUE_BASE / "results"
PROCESSING_DIR = QUEUE_BASE / "processing"
ARCHIVE_DIR = QUEUE_BASE / "archive"
QUEUE_DIR_MODE = 0o700
QUEUE_FILE_MODE = 0o600
# GID of the unprivileged API container. When set, only the queue directories
# the container must use are opened to that group; all files stay owner/group
# restricted and the processing directory remains root-only.
_QUEUE_SHARED_GID_RAW = os.getenv("QUEUE_SHARED_GID", "").strip()
QUEUE_SHARED_GID: Optional[int] = (
    int(_QUEUE_SHARED_GID_RAW) if _QUEUE_SHARED_GID_RAW.isdigit() else None
)
QUEUE_SHARED_DIR_MODE = 0o2770
QUEUE_TRAVERSE_DIR_MODE = 0o710
QUEUE_SHARED_RESULT_FILE_MODE = 0o640
# Umask of the ansible-playbook process. The service umask (0002) only exists so
# the watcher's own files in the shared setgid directories stay group-writable.
# Playbooks of every domain run through this watcher, and a file or directory
# they create without an explicit mode must not become group-writable.
PLAYBOOK_UMASK = 0o022

# Environment configuration (sourced from omnia.env)
OMNIA_DATA_PATH = os.getenv("OMNIA_DATA_PATH", "/opt/omnia")
OMNIA_VENV_PATH = os.getenv("OMNIA_VENV_PATH", "/opt/omnia/venv")

# BuildStream job log directory. After every execution the stage log is
# copied to <data>/build_stream/log/<job_id>/ and that copy is reported as
# the stage log_file_path.
HOST_LOG_BASE_DIR = Path(f"{OMNIA_DATA_PATH}/build_stream/log")

# Playbook log directory: /var/log/omnia/<domain>/, the same location used
# when an operator runs the playbook manually. Ansible writes here while the
# playbook runs; the domain is extracted from the playbook path.
PLAYBOOK_LOG_BASE_DIR = Path("/var/log/omnia")
DEFAULT_LOG_DOMAIN = "build_stream"
# Test automation run by the validate stage is the Orchestrator test suite.
VALIDATE_LOG_DOMAIN = "orchestrator"

# Upper bound for stage attempt numbers accepted from queue requests.
MAX_STAGE_ATTEMPT = 1000

# Build Stream artifacts directory
BUILD_STREAM_ROOT = Path(OMNIA_DATA_PATH) / "build_stream" / "build_stream_root"
ARTIFACTS_DIR = BUILD_STREAM_ROOT / "artifacts"

POLL_INTERVAL_SECONDS = int(os.getenv("POLL_INTERVAL_SECONDS", "2"))
MAX_CONCURRENT_JOBS = int(os.getenv("MAX_CONCURRENT_JOBS", "1"))
DEFAULT_TIMEOUT_MINUTES = int(os.getenv("DEFAULT_TIMEOUT_MINUTES", "30"))

# Playbook name to full path mapping - prevents injection from user input.
# Loaded once at startup from playbook_paths.conf (single source of truth).
# The mapping file lives alongside the watcher in the NFS deployment path.
PLAYBOOK_PATHS_CONFIG = Path(os.getenv(
    "PLAYBOOK_PATHS_CONFIG",
    str(Path(__file__).resolve().parent.parent / "playbook_paths.conf"),
))

# Auto-detect: this file is at src/build_stream/app/playbook-watcher/
# so .parent x4 gives src/
_AUTO_DETECTED_SRC_PATH = str(
    Path(__file__).resolve().parent.parent.parent.parent
)


def _get_omnia_src_path() -> str:
    """Return OMNIA_SRC_PATH from env, or auto-detect from source tree."""
    return os.environ.get("OMNIA_SRC_PATH") or _AUTO_DETECTED_SRC_PATH


def _resolve_path(relative_path: str) -> str:
    """Resolve a relative playbook path to an absolute path.
    If the path is already absolute it is returned as-is (backward compat).
    Otherwise it is joined with OMNIA_SRC_PATH.
    """
    if os.path.isabs(relative_path):
        return relative_path
    return str(Path(_get_omnia_src_path()) / relative_path)


def _resolve_orchestrator_report_dir(test_dir: Path) -> Path:
    """Resolve the report directory from Orchestrator's test configuration."""
    config_path = test_dir / "test_config.yml"
    try:
        import yaml  # pylint: disable=import-outside-toplevel
        with open(config_path, "r", encoding="utf-8") as config_file:
            config = yaml.safe_load(config_file)
    except (OSError, yaml.YAMLError) as exc:
        raise ValueError(
            f"Unable to load Orchestrator test configuration: {config_path}"
        ) from exc

    if not isinstance(config, dict):
        raise ValueError("Orchestrator test configuration must be a mapping")

    report_path = config.get("report_path")
    if not isinstance(report_path, str) or not report_path.strip():
        raise ValueError(
            "Orchestrator test configuration must define report_path"
        )

    report_dir = Path(report_path)
    if not report_dir.is_absolute():
        report_dir = test_dir / report_dir
    return report_dir.resolve()


def _collect_report_run_ids(report_json_path: str) -> set:
    """Return the set of run_ids already present in a report JSON file.

    The Orchestrator report file is cumulative: every run appends a new entry
    keyed by ``run_id`` under ``servers[<ip>]["runs"]``. Snapshotting the
    existing run_ids lets the caller tell which run a fresh attempt added
    versus stale runs left over from earlier attempts or pipelines.

    Returns an empty set when the file is missing or unparseable, so a brand
    new report (every run is new) is handled naturally.
    """
    run_ids = set()
    if not os.path.exists(report_json_path):
        return run_ids
    try:
        with open(report_json_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError):
        return run_ids
    for server_data in (data.get("servers") or {}).values():
        for run in server_data.get("runs", []):
            run_id = run.get("run_id")
            if run_id is not None:
                run_ids.add(run_id)
    return run_ids


def _load_playbook_paths(config_path: Path) -> dict:
    """Load playbook path mapping from YAML config file.
    Relative paths are resolved against OMNIA_SRC_PATH.
    Falls back to an empty dict if the file is missing or malformed,
    which will cause every playbook request to be rejected by the
    whitelist check — a safe default.
    """
    try:
        import yaml  # pylint: disable=import-outside-toplevel
        with open(config_path, "r", encoding="utf-8") as fh:
            data = yaml.safe_load(fh)
        if isinstance(data, dict) and isinstance(data.get("playbook_paths"), dict):
            raw = data["playbook_paths"]
            return {name: _resolve_path(p) for name, p in raw.items()}
        log_secure_info("error", "playbook_paths config missing 'playbook_paths' key")
        return {}
    except FileNotFoundError:
        log_secure_info("error", "playbook_paths config not found",
                        str(config_path)[:8])
        return {}
    except Exception:  # pylint: disable=broad-except
        log_secure_info("error", "Failed to load playbook_paths config",
                        exc_info=True)
        return {}


PLAYBOOK_NAME_TO_PATH = _load_playbook_paths(PLAYBOOK_PATHS_CONFIG)

# Logging configuration
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
logging.basicConfig(
    level=getattr(logging, LOG_LEVEL),
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout)
    ]
)

# Global state
SHUTDOWN_REQUESTED = False
_cadence_thread = None  # Set by run_watcher_loop for SIGUSR1 access
job_semaphore = Semaphore(MAX_CONCURRENT_JOBS)


def signal_handler(signum, _) -> None:
    """Handle shutdown signals gracefully."""
    global SHUTDOWN_REQUESTED
    log_secure_info(
        "info",
        "Received signal",
        str(signum)
    )
    SHUTDOWN_REQUESTED = True


def _sigusr1_handler(signum, _):
    """Handle SIGUSR1 to trigger an immediate cadence cycle."""
    if _cadence_thread is not None:
        log_secure_info(
            "info", "SIGUSR1 received — triggering cadence cycle"
        )
        _cadence_thread.trigger()
    else:
        log_secure_info(
            "warning",
            "SIGUSR1 received but cadence polling is not active"
        )


def ensure_directories() -> None:
    """Ensure all required directories exist with proper permissions.

    Queue directories are restricted to the owner (root) because their
    contents drive privileged playbook execution. When QUEUE_SHARED_GID is
    set, the requests, results and archive/results directories are shared
    with that group (the unprivileged API container) and the base and
    archive directories become traversable by it.
    """
    queue_directories = [QUEUE_BASE] if QUEUE_BASE.is_absolute() else []
    queue_directories += [
        REQUESTS_DIR,
        RESULTS_DIR,
        PROCESSING_DIR,
        ARCHIVE_DIR,
        ARCHIVE_DIR / "requests",
        ARCHIVE_DIR / "results",
    ]
    directories = queue_directories + [
        HOST_LOG_BASE_DIR,  # NFS log directory
    ]
    shared_dirs = {REQUESTS_DIR, RESULTS_DIR, ARCHIVE_DIR / "results"}
    traverse_dirs = {QUEUE_BASE, ARCHIVE_DIR}
    for directory in directories:
        try:
            directory.mkdir(parents=True, exist_ok=True)
            if directory in queue_directories:
                mode = QUEUE_DIR_MODE
                if QUEUE_SHARED_GID is not None and directory in shared_dirs | traverse_dirs:
                    os.chown(directory, -1, QUEUE_SHARED_GID)
                    mode = (
                        QUEUE_SHARED_DIR_MODE if directory in shared_dirs
                        else QUEUE_TRAVERSE_DIR_MODE
                    )
                os.chmod(directory, mode)
            log_secure_info(
                "debug",
                "Ensured directory exists"
            )
        except (OSError, IOError):
            log_secure_info(
                "error",
                "Failed to create directory"
            )
            raise


def validate_playbook_name(playbook_name: str) -> bool:
    """Validate playbook name against the allowed whitelist.
    Args:
        playbook_name: Name of the playbook file (without path)
    Returns:
        True if name is in the whitelist, False otherwise
    """
    # Ensure it's a playbook name (no slash)
    if '/' in playbook_name:
        log_secure_info(
            "error",
            "Playbook name cannot contain path separators",
            playbook_name[:8] if playbook_name else None
        )
        return False

    # Check if it's in our mapping
    if playbook_name in PLAYBOOK_NAME_TO_PATH:
        return True

    # Log the rejection
    log_secure_info(
        "error",
        "Playbook name not in allowed whitelist",
        playbook_name[:8] if playbook_name else None
    )
    return False


def map_playbook_name_to_path(playbook_name: str) -> Optional[str]:
    """Validate playbook name and map it to the full path.
    Args:
        playbook_name: Name of the playbook file (untrusted input)
    Returns:
        The full path if valid, None if invalid
    """
    # Validate the playbook name
    if not validate_playbook_name(playbook_name):
        return None

    # Map the name to full path
    full_path = PLAYBOOK_NAME_TO_PATH[playbook_name]

    # Return a new string instance to break the taint chain
    return str(full_path)


def validate_job_id(job_id: str) -> bool:
    """Validate job ID format.
    Args:
        job_id: Job identifier
    Returns:
        True if valid, False otherwise
    """
    # Allow UUID format or alphanumeric with hyphens/underscores
    uuid_pattern = r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}'
    alnum_pattern = r'[a-zA-Z0-9_-]{1,64}'
    return bool(
        re.fullmatch(uuid_pattern, job_id) or re.fullmatch(alnum_pattern, job_id)
    )


def validate_stage_name(stage_name: str) -> bool:
    """Validate stage name to prevent injection.
    Args:
        stage_name: Name of the stage
    Returns:
        True if valid, False otherwise
    """
    # Only allow alphanumeric, spaces, hyphens, and underscores
    pattern = r'[a-zA-Z0-9 _-]{1,64}'
    return bool(re.fullmatch(pattern, stage_name))


# Checkmarx: Constant alphabet used to re-derive identifiers taken from request
# files.  Every character of the returned string is indexed out of this constant,
# so the result carries no data-flow edge back to the request file.  This is the
# same "replace, don't just check" principle as the PLAYBOOK_NAME_TO_PATH lookup
# in map_playbook_name_to_path().
_SAFE_ID_ALPHABET = (
    "abcdefghijklmnopqrstuvwxyz"
    "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    "0123456789-_"
)
_MAX_IDENTIFIER_LENGTH = 64


def sanitize_identifier(value: str) -> str:
    """Re-derive an identifier from a constant alphabet to break the taint chain.

    ``validate_job_id`` and ``validate_stage_name`` only _check_ a value — the
    original untrusted string keeps flowing on to the caller, so a static
    analyser still treats it as attacker-controlled all the way to
    ``subprocess.run``.  This function instead _rebuilds_ the identifier: each
    character is located in :data:`_SAFE_ID_ALPHABET` and that constant's own
    character is appended, so the result originates entirely from trusted
    module-level data.

    Use this for any request-file value that ends up in a command argument,
    an environment variable, or a filesystem path.

    Args:
        value: Untrusted identifier (e.g. ``job_id`` read from a request file).

    Returns:
        A new string containing only whitelisted characters, truncated to
        :data:`_MAX_IDENTIFIER_LENGTH` characters.

    Raises:
        ValueError: If *value* is empty or contains a non-whitelisted character.
    """
    rebuilt: List[str] = []
    for char in str(value)[:_MAX_IDENTIFIER_LENGTH]:
        index = _SAFE_ID_ALPHABET.find(char)
        if index < 0:
            raise ValueError("Identifier contains unsupported characters")
        rebuilt.append(_SAFE_ID_ALPHABET[index])
    if not rebuilt:
        raise ValueError("Identifier is empty")
    return "".join(rebuilt)


# ── NEW: Constant alphabets and sanitize functions for stage names and paths ──
# These re-derive values character-by-character from module-level constants,
# severing the data-flow edge from the request file to subprocess.run().

_SAFE_STAGE_ALPHABET = (
    "abcdefghijklmnopqrstuvwxyz"
    "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    "0123456789-_ "
)


def sanitize_stage_name(value: str) -> str:
    """Re-derive a stage name from a constant alphabet to break the taint chain.

    Args:
        value: Untrusted stage name from request data.

    Returns:
        A new string built from :data:`_SAFE_STAGE_ALPHABET`.

    Raises:
        ValueError: If the value is empty or contains unsupported characters.
    """
    rebuilt: List[str] = []
    for char in str(value)[:_MAX_IDENTIFIER_LENGTH]:
        index = _SAFE_STAGE_ALPHABET.find(char)
        if index < 0:
            raise ValueError("Stage name contains unsupported characters")
        rebuilt.append(_SAFE_STAGE_ALPHABET[index])
    if not rebuilt:
        raise ValueError("Stage name is empty")
    return "".join(rebuilt)


_SAFE_PATH_ALPHABET = (
    "abcdefghijklmnopqrstuvwxyz"
    "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    "0123456789-_./"
)
_MAX_PATH_LENGTH = 4096


def sanitize_path(value: str, allowed_base: str) -> str:
    """Re-derive a filesystem path from a constant alphabet to break the taint chain.

    Validates that the path starts with ``allowed_base``, contains no path
    traversal or shell-dangerous characters, and rebuilds every character
    from :data:`_SAFE_PATH_ALPHABET`.

    Args:
        value: Untrusted path string from request data.
        allowed_base: Required prefix (e.g. ``OMNIA_DATA_PATH``).

    Returns:
        A new string built entirely from trusted constant data.

    Raises:
        ValueError: If the path is empty, contains unsupported characters,
                    path traversal sequences, or does not start with *allowed_base*.
    """
    path_str = str(value)
    if not path_str or ".." in path_str:
        raise ValueError("Path is empty or contains traversal sequence")
    if not path_str.startswith(allowed_base):
        raise ValueError("Path does not start with allowed base directory")

    # Reject shell metacharacters before rebuilding
    for dangerous in (";", "|", "&", "$", "`", "\n", "\r", "\0", "'", '"'):
        if dangerous in path_str:
            raise ValueError("Path contains dangerous characters")

    rebuilt: List[str] = []
    for char in path_str[:_MAX_PATH_LENGTH]:
        index = _SAFE_PATH_ALPHABET.find(char)
        if index < 0:
            raise ValueError("Path contains unsupported character")
        rebuilt.append(_SAFE_PATH_ALPHABET[index])

    if not rebuilt:
        raise ValueError("Path is empty after sanitization")

    return "".join(rebuilt)


_VALIDATE_CONFIG_PARTS = ("build_stream", "validate", "config.yml")
_LEGACY_VALIDATE_CONFIG_PARTS = ("automation", "omnia_test_config.yml")


def normalize_validate_config_path(value: str) -> str:
    """Map the API container path to the watcher's Omnia data root.

    The API and host watcher can see the shared data under different absolute
    mount points. Validate the fixed relative contract from the request, then
    rebuild the path from the watcher's ``OMNIA_DATA_PATH``.
    """
    safe_path = Path(sanitize_path(value, "/"))
    is_current_path = safe_path.parts[-3:] == _VALIDATE_CONFIG_PARTS
    is_legacy_path = safe_path.parts[-2:] == _LEGACY_VALIDATE_CONFIG_PARTS
    if not safe_path.is_absolute() or not (is_current_path or is_legacy_path):
        raise ValueError("Unexpected validation configuration path")
    return str(Path(OMNIA_DATA_PATH).joinpath(*_VALIDATE_CONFIG_PARTS))


def sanitize_extra_vars(extra_vars: Any, job_id: str) -> dict:
    """Sanitize extra_vars dictionary values to break taint chain.

    Re-derives each key and string value from safe alphabets.  Non-string
    scalar values (int, float, bool, None) are passed through as-is since
    they carry no injection risk.  Nested dicts/lists are recursively
    sanitized.

    The ``job_id`` key is always overwritten with the already-sanitized
    *job_id* parameter.

    Args:
        extra_vars: Untrusted extra_vars from request data.
        job_id: Already-sanitized job_id.

    Returns:
        A new dict with all string values re-derived from safe constants.

    Raises:
        ValueError: If any key or value contains unsupported characters.
    """
    if not isinstance(extra_vars, dict):
        return {"job_id": job_id}

    # Alphabet for extra_vars values — broader to support JSON-like content
    safe_value_alphabet = (
        "abcdefghijklmnopqrstuvwxyz"
        "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        "0123456789"
        "-_./,:=@ {}[]\"'"
    )

    def _sanitize_value(val: Any) -> Any:
        if val is None or isinstance(val, (bool, int, float)):
            return val
        if isinstance(val, str):
            rebuilt: List[str] = []
            for char in val[:_MAX_PATH_LENGTH]:
                index = safe_value_alphabet.find(char)
                if index < 0:
                    raise ValueError(
                        "extra_vars value contains unsupported character"
                    )
                rebuilt.append(safe_value_alphabet[index])
            return "".join(rebuilt)
        if isinstance(val, list):
            return [_sanitize_value(item) for item in val]
        if isinstance(val, dict):
            return {
                sanitize_identifier(str(k)): _sanitize_value(v)
                for k, v in val.items()
            }
        raise ValueError("Unsupported type in extra_vars")

    sanitized: dict = {}
    for key, value in extra_vars.items():
        safe_key = sanitize_identifier(str(key))
        sanitized[safe_key] = _sanitize_value(value)

    # Always overwrite job_id with the trusted value
    sanitized["job_id"] = job_id
    return sanitized


_IMAGE_GROUP_ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,255}")


def _is_attempt(value: Any) -> bool:
    return (
        isinstance(value, int)
        and not isinstance(value, bool)
        and 1 <= value <= MAX_STAGE_ATTEMPT
    )


def _is_image_group_id(value: Any) -> bool:
    return isinstance(value, str) and bool(_IMAGE_GROUP_ID_PATTERN.fullmatch(value))


def _is_image_group_id_or_empty(value: Any) -> bool:
    return value == "" or _is_image_group_id(value)


_EXTRA_VAR_VALIDATORS = {
    "job_id": lambda value: isinstance(value, str) and validate_job_id(value),
    "attempt": _is_attempt,
    "image_key": _is_image_group_id,
    "image_group_id": _is_image_group_id_or_empty,
    "composite_image_group_id": _is_image_group_id,
    "cleanup_image_pattern": _is_image_group_id,
    "cadence_sync": lambda value: isinstance(value, bool),
    "enable_build_stream": lambda value: isinstance(value, bool),
    "skip_approval": lambda value: value == "true",
}

# Every request a BuildStream producer writes to the queue, keyed by
# (playbook name, stage name) -> (required tags or None, allowed extra_vars).
REQUEST_CONTRACT = {
    ("repo_manager.yml", "create-local-repository"): (
        "execute", frozenset({"job_id", "attempt"})),
    ("repo_sync.yml", "cadence-repo-sync"): (
        None, frozenset({"job_id", "cadence_sync"})),
    ("image_build_manager.yml", "build-image"): (
        "execute", frozenset({"job_id", "attempt"})),
    ("image_build_manager.yml", "cleanup"): (
        "cleanup_images", frozenset({
            "job_id", "cleanup_image_pattern", "composite_image_group_id",
            "attempt", "skip_approval",
        })),
    ("orchestrator.yml", "deploy"): (
        "provision", frozenset({
            "job_id", "image_key", "image_group_id",
            "composite_image_group_id", "attempt",
        })),
    ("restart.yml", "restart"): (
        None, frozenset({
            "job_id", "image_group_id", "attempt", "enable_build_stream",
        })),
}

_FORBIDDEN_REQUEST_FIELDS = ("inventory_file_path", "extra_args")


def validate_request_contract(request_data: Dict[str, Any]) -> None:
    """Reject an ansible-playbook request that no BuildStream producer sends.

    The queue file carries no authenticity, so the watcher accepts only the
    exact shapes listed in :data:`REQUEST_CONTRACT`: a known playbook and
    stage pair, its fixed tags, and a fixed set of extra-var keys whose values
    pass a typed check. Inventory overrides and free-form variables are never
    accepted, so a forged request cannot do more than the API can.

    Args:
        request_data: Parsed request dictionary.

    Raises:
        ValueError: If the request does not match the contract.
    """
    for field in _FORBIDDEN_REQUEST_FIELDS:
        if field in request_data:
            raise ValueError(f"Request field not allowed: {field}")

    playbook_name = str(
        request_data.get("playbook_name", request_data.get("playbook_path", ""))
    )
    stage_name = str(request_data.get("stage_name", ""))
    contract = REQUEST_CONTRACT.get((playbook_name, stage_name))
    if contract is None:
        raise ValueError("Playbook and stage combination is not allowed")
    allowed_tags, allowed_keys = contract

    if (request_data.get("tags") or None) != allowed_tags:
        raise ValueError("Tags are not allowed for this stage")

    extra_vars = request_data.get("extra_vars", {})
    if not isinstance(extra_vars, dict):
        raise ValueError("extra_vars must be a dictionary")
    if not set(extra_vars).issubset(allowed_keys):
        raise ValueError("extra_vars contains keys not allowed for this stage")
    for key, value in extra_vars.items():
        if not _EXTRA_VAR_VALIDATORS[key](value):
            raise ValueError(f"Invalid value for extra_vars key: {key}")


# ── END NEW sanitization functions ──


def validate_command(cmd: list, playbook_path: str) -> bool:
    """Validate command structure and arguments to prevent injection.

    Domain-segregated (Omnia 2.3+): the command runs ansible-playbook
    directly on the host via the shared venv — no podman/container.

    Expected structure:
        [<venv>/bin/ansible-playbook, <playbook_path>, ...]

    Args:
        cmd: Command list to validate
        playbook_path: Expected playbook path (already validated)

    Returns:
        True if valid, raises ValueError with detailed message if invalid
    """
    # Define the minimum required command structure
    MIN_REQUIRED_STRUCTURE = [
        {"value": "ansible-playbook", "suffix": True},
        {"value": None, "fixed": False},
    ]

    # Define allowed additional arguments
    ALLOWED_EXTRA_ARGS = [
        "-v",
        "--extra-vars",
        "--tags",
    ]

    # 1. Check minimum command length
    min_required_length = len(MIN_REQUIRED_STRUCTURE)
    if len(cmd) < min_required_length:
        log_secure_info(
            "error",
            "Command structure too short",
            f"Expected at least {min_required_length}, got {len(cmd)}"
        )
        raise ValueError("Invalid command structure")

    # 2. Structure validation
    for i, (arg, allowed) in enumerate(zip(cmd[:min_required_length], MIN_REQUIRED_STRUCTURE)):
        # Type check - must be string
        if not isinstance(arg, str):
            log_secure_info(
                "error",
                "Non-string argument in command",
                f"Position: {i}"
            )
            raise ValueError("Invalid command argument type")

        # Length check - prevent excessively long arguments
        if len(arg) > 4096:
            log_secure_info(
                "error",
                "Command argument exceeds maximum allowed length",
                f"Position: {i}, Length: {len(arg)}"
            )
            raise ValueError("Command argument too long")

        # Suffix check (ansible-playbook binary — may include venv prefix)
        if allowed.get("suffix") and not arg.endswith(allowed.get("value", "")):
            log_secure_info(
                "error",
                f"Command argument at position {i} does not end with required suffix",
                f"Expected suffix '{allowed.get('value', '')}', got '{arg}'"
            )
            raise ValueError(f"Invalid command argument at position {i}")

        # Playbook path position validation
        if not allowed.get("suffix") and allowed.get("value") is None and i == 1:
            if arg != playbook_path:
                log_secure_info(
                    "error",
                    "Playbook path in command does not match validated path"
                )
                raise ValueError("Playbook path mismatch")

    # 3. Validate additional arguments (after the minimum required structure)
    if len(cmd) > min_required_length:
        i = min_required_length
        while i < len(cmd):
            arg = cmd[i]
            if arg in ["--extra-vars", "--tags"] and i + 1 < len(cmd):
                i += 2
            elif arg == "-v" or arg.startswith("-v"):
                i += 1
            else:
                log_secure_info(
                    "error",
                    "Unknown additional argument",
                    f"Position: {i}, Value: {arg}"
                )
                raise ValueError(f"Unknown additional argument: {arg}")

    # 4. Character validation - check for dangerous characters in all arguments
    DANGEROUS_CHARS = [
        '\n', '\r', '\0', '\t', '\v', '\f', '\a', '\b',
        '\\', '`', '$', '&', '|', ';', '<', '>', '(', ')',
        '*', '?', '~', '#'
    ]

    # Skip validation for playbook path position and value arguments
    SKIP_POSITIONS = [1]  # Position of playbook_path
    i = min_required_length
    while i < len(cmd):
        if cmd[i] in ("--extra-vars", "--tags") and i + 1 < len(cmd):
            SKIP_POSITIONS.append(i + 1)
            i += 2
        else:
            i += 1

    for i, arg in enumerate(cmd):
        if i in SKIP_POSITIONS:
            continue
        for char in DANGEROUS_CHARS:
            if char in arg:
                log_secure_info(
                    "error",
                    "Dangerous character detected in command argument",
                    f"Position: {i}, Character: {repr(char)}"
                )
                raise ValueError("Invalid command argument content")

    # 5. Shell binary check - prevent shell execution
    SHELL_BINARIES = ["sh", "bash", "dash", "zsh", "ksh", "csh", "tcsh", "fish"]
    for i, arg in enumerate(cmd):
        if arg in SHELL_BINARIES:
            log_secure_info(
                "error",
                "Shell binary detected in command argument",
                f"Position: {i}, Value: {arg}"
            )
            raise ValueError("Shell binary not allowed in command")

    # 6. URL check - prevent remote resource fetching
    for i, arg in enumerate(cmd):
        if re.search(r'(https?|ftp|file)://', arg):
            log_secure_info(
                "error",
                "URL detected in command argument",
                f"Position: {i}, Value: {arg[:8]}"
            )
            raise ValueError("URLs not allowed in command arguments")

    return True


def parse_request_file(request_path: Path) -> Optional[Dict[str, Any]]:
    """Parse and validate request file.
    Args:
        request_path: Path to the request JSON file
    Returns:
        Parsed request dictionary or None if invalid
    """
    try:
        # Validate file path to prevent directory traversal
        request_path_str = str(request_path)
        if '..' in request_path_str or not request_path_str.startswith('/'):
            log_secure_info(
                "error",
                "Invalid request file path: possible directory traversal",
                request_path_str[:8]
            )
            return None

        # Ensure file exists and is a regular file
        if not os.path.isfile(request_path):
            log_secure_info(
                "error",
                "Request path is not a regular file",
                request_path_str[:8]
            )
            return None

        with open(request_path, 'r', encoding='utf-8') as f:
            try:
                request_data = json.JSONDecoder().decode(f.read())
            except (json.JSONDecodeError, ValueError):
                log_secure_info(
                    "error",
                    "Invalid JSON in request file",
                    request_path_str[:8]
                )
                return None

        # Validate data type
        if not isinstance(request_data, dict):
            log_secure_info(
                "error",
                "Request data is not a dictionary",
                request_path_str[:8]
            )
            return None

        # Validate required fields - different for molecule vs ansible-playbook
        command_type = request_data.get("command_type", "ansible-playbook")
        if command_type == "test_automation":
            required_fields = [
                "job_id", "stage_type", "command_type",
                "scenario_names", "config_path"
            ]
        else:
            required_fields = ["job_id", "stage_name", "playbook_path"]

        missing_fields = [
            field for field in required_fields if field not in request_data
        ]
        if missing_fields:
            log_secure_info(
                'error',
                f"Request file missing required fields: {', '.join(missing_fields)}"
            )
            return None

        # Validate inputs to prevent injection
        job_id = str(request_data["job_id"])
        if not validate_job_id(job_id):
            log_secure_info("error", "Invalid job_id format in request", job_id[:8])
            return None

        if command_type == "test_automation":
            # Validate molecule-specific fields
            stage_type = str(request_data["stage_type"])
            scenario_names = request_data["scenario_names"]
            config_path = str(request_data["config_path"])

            if not validate_stage_name(stage_type):
                log_secure_info(
                    "error", "Invalid stage_type format in request",
                    stage_type[:8]
                )
                return None

            # Validate scenario names
            if not isinstance(scenario_names, list) or not scenario_names:
                log_secure_info(
                    "error", "scenario_names must be a non-empty list",
                    job_id[:8]
                )
                return None
            for scenario in scenario_names:
                if not isinstance(scenario, str) or not validate_stage_name(scenario):
                    log_secure_info(
                        "error", "Invalid scenario name format",
                        str(scenario)[:8]
                    )
                    return None

            # Normalize the API container path to the host-side Omnia root.
            try:
                request_data["config_path"] = normalize_validate_config_path(
                    config_path
                )
            except ValueError:
                log_secure_info("error", "Invalid config_path", config_path[:8])
                return None
        else:
            # Original ansible-playbook validation
            stage_name = str(request_data["stage_name"])
            playbook_name = str(request_data["playbook_path"])

            if not validate_stage_name(stage_name):
                log_secure_info(
                    "error", "Invalid stage_name format in request",
                    stage_name[:8]
                )
                return None

            full_playbook_path = map_playbook_name_to_path(playbook_name)
            if full_playbook_path is None:
                log_secure_info(
                    "error",
                    "Invalid or unknown playbook name in request",
                    playbook_name[:8]
                )
                return None

            # Store both the original playbook name and the mapped full path
            request_data["playbook_name"] = playbook_name
            request_data["full_playbook_path"] = full_playbook_path

        # Set defaults
        request_data.setdefault("correlation_id", job_id)

        # Check for extra_vars field
        if "extra_vars" in request_data:
            if not isinstance(request_data["extra_vars"], dict):
                log_secure_info(
                    "error", "extra_vars must be a dictionary", job_id[:8]
                )
                return None
            log_secure_info(
                "info",
                "Found extra_vars in request",
                job_id[:8]
            )

        log_secure_info(
            "info",
            "Parsed request for job",
            job_id
        )
        return request_data

    except json.JSONDecodeError:
        log_secure_info(
            "error",
            "Invalid JSON in request file"
        )
        return None
    except (KeyError, TypeError, ValueError):
        log_secure_info(
            "error",
            "Error parsing request file"
        )
        return None


def extract_playbook_name(full_playbook_path: str) -> str:
    """Extract the playbook name from the full path.
    Args:
        full_playbook_path: Full path to the playbook file
    Returns:
        The playbook name (filename without path)
    """
    return os.path.basename(full_playbook_path)


def sanitize_attempt(value: Any) -> int:
    """Return a bounded stage attempt number, defaulting to 1.

    Args:
        value: Untrusted attempt value from the request.

    Returns:
        An integer in ``1..MAX_STAGE_ATTEMPT``.
    """
    if isinstance(value, bool) or not isinstance(value, int):
        return 1
    if not 1 <= value <= MAX_STAGE_ATTEMPT:
        return 1
    return int(f"{value:d}")


def _extract_domain_from_playbook_path(playbook_path: str) -> str:
    """Extract the domain name from a playbook's absolute path.
    Convention: ``src/<domain>/playbooks/<playbook>.yml``
    """
    try:
        parts = Path(playbook_path).resolve().parts
        for idx, part in enumerate(parts):
            if part == "playbooks" and idx > 0:
                return parts[idx - 1]
    except Exception:  # pylint: disable=broad-except
        pass
    return DEFAULT_LOG_DOMAIN


def build_stage_log_path(  # pylint: disable=too-many-arguments,too-many-positional-arguments
    domain: str,
    stage_name: str,
    executable_name: str,
    started_at: datetime,
    attempt: int,
) -> Path:
    """Return the per-attempt playbook log path under ``/var/log/omnia/<domain>/``.

    File name format:
    ``<stage>_<executable>_<YYYYmmdd_HHMMSS>_attempt<N>.log``

    Args:
        domain: Owning domain of the executed playbook.
        stage_name: Sanitized stage name.
        executable_name: Playbook file name or test runner name.
        started_at: Execution start time.
        attempt: Sanitized stage attempt number.

    Returns:
        Absolute log file path. The parent directory is created.
    """
    log_dir = PLAYBOOK_LOG_BASE_DIR / domain
    log_dir.mkdir(parents=True, exist_ok=True)
    timestamp = started_at.strftime("%Y%m%d_%H%M%S")
    return log_dir / (
        f"{stage_name}_{executable_name}_{timestamp}_attempt{attempt}.log"
    )


def _relabel_like_parent(path: Path) -> None:
    """Give ``path`` the SELinux label of its directory (no-op without SELinux)."""
    try:
        label = os.getxattr(path.parent, "security.selinux")
        os.setxattr(path, "security.selinux", label)
    except (OSError, AttributeError):
        pass


def publish_stage_log(
    domain_log_path: Path, job_id: str, summary_lines: List[str]
) -> str:
    """Finalize a stage log and copy it to the BuildStream job log directory.

    The execution summary is appended to the ``/var/log/omnia/<domain>/``
    log, which stays in place, and the log is then copied to
    ``<HOST_LOG_BASE_DIR>/<job_id>/`` under the same file name.

    Args:
        domain_log_path: Log written under ``/var/log/omnia/<domain>/``.
        job_id: Sanitized job identifier.
        summary_lines: Execution summary lines to append.

    Returns:
        Path of the job directory copy, or of the domain log when the copy
        fails, so the reported path always exists.
    """
    append_execution_summary(domain_log_path, summary_lines)
    job_log_path = HOST_LOG_BASE_DIR / job_id / domain_log_path.name
    try:
        job_log_path.parent.mkdir(parents=True, exist_ok=True)
        # copyfile (not copy2): copy2 carries over the source SELinux label
        # (var_log_t) and 0600 mode, which the BSM container cannot read.
        # Logs are redacted at write time (Tier 1), so 0644 is acceptable, but
        # note they still contain operational data such as IPs and hostnames.
        shutil.copyfile(str(domain_log_path), str(job_log_path))
        os.chmod(job_log_path, 0o644)
        _relabel_like_parent(job_log_path)
    except (OSError, shutil.Error):
        log_secure_info(
            "error",
            f"Failed to copy stage log to job directory; reporting "
            f"{domain_log_path}",
            job_id,
        )
        return str(domain_log_path)
    return str(job_log_path)


def append_execution_summary(log_file_path: Path, lines: List[str]) -> None:
    """Append watcher execution metadata to a stage log.

    The file is created when the executed command did not produce one, so the
    ``log_file_path`` reported in every result points to an existing file.

    Args:
        log_file_path: Stage log file path.
        lines: Summary lines to append.
    """
    try:
        with open(log_file_path, "a", encoding="utf-8") as log_file:
            for line in lines:
                log_file.write(f"[playbook-watcher] {line}\n")
    except OSError:
        log_secure_info(
            "warning", "Failed to append execution summary to stage log"
        )


def extract_dictionary_hits(log_file_path: Path) -> List[Dict[str, str]]:
    """Extract unique image dictionary reuse events from an Ansible log."""
    try:
        log_content = log_file_path.read_text(encoding="utf-8")
    except OSError:
        return []

    matches = re.findall(
        r"DICTIONARY_HIT\s+functional_group=([^\s\"']+)\s+"
        r"image_group_id=([^\s\"']+)",
        log_content,
    )
    return [
        {
            "functional_group": functional_group,
            "image_group_id": image_group_id,
        }
        for functional_group, image_group_id in dict.fromkeys(matches)
    ]


READER_JOIN_TIMEOUT_SECONDS = 5


def _run_playbook_with_redaction(  # pylint: disable=too-many-arguments,too-many-positional-arguments
    cmd: List[str],
    playbook_dir: str,
    env: Dict[str, str],
    timeout_seconds: int,
    log_file_path: Path,
    timestamps: bool = False,
) -> int:
    """Run ansible-playbook, capturing output and redacting Tier 1 secrets at write time.

    Implements ER-BSM-003 FR-3.1 (HLD 5.3.4). The previous model set
    ``ANSIBLE_LOG_PATH`` and used ``subprocess.run(capture_output=False)``,
    letting Ansible write its own log file and bypassing any stream filtering.
    This function instead:

    1. Launches ``subprocess.Popen`` with ``stdout=PIPE, stderr=STDOUT`` so the
       merged stream preserves interleaved task ordering.
    2. Reads the stream line-by-line in a daemon thread (``errors='replace'``
       handles non-UTF-8 bytes; the final partial line is flushed on exit).
    3. Redacts every line through the shared :data:`_REDACTION_SERVICE`
       (Tier 1 secrets only — operational IPs/host names are preserved) before
       writing it to ``log_file_path``.

    No unsanitized byte is ever written to disk. Redaction fails closed: a line
    that cannot be processed is replaced with a suppression marker.

    Args:
        cmd: Fully built, validated command (``shell=False``).
        playbook_dir: Working directory (the playbook's parent).
        env: Subprocess environment; MUST NOT contain ``ANSIBLE_LOG_PATH``.
        timeout_seconds: Hard wall-clock timeout for the subprocess.
        log_file_path: Sanitized absolute domain log path to write.
        timestamps: Prefix every line with ``<time> p=<pid> | `` (the Ansible log
            format). Only for Ansible playbook runs: the validate report parser
            reads the log with line-anchored patterns and needs unprefixed lines.

    Returns:
        The subprocess exit code.

    Raises:
        subprocess.TimeoutExpired: Execution exceeded ``timeout_seconds``. The
            output buffered up to the timeout is still redacted and persisted.
    """
    log_file_path.parent.mkdir(parents=True, exist_ok=True)
    state = _REDACTION_SERVICE.new_stream_state()
    suppressed = {"count": 0}

    with open(log_file_path, "w", encoding="utf-8") as log_file:
        proc = subprocess.Popen(  # pylint: disable=consider-using-with
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            shell=False,
            cwd=playbook_dir,
            env=env,
            start_new_session=True,
            umask=PLAYBOOK_UMASK,
            bufsize=1,
            text=True,
            encoding="utf-8",
            errors="replace",
        )

        stop = Event()

        def _drain() -> None:
            """Read, redact, and write every line from the merged output stream."""
            if proc.stdout is None:
                return
            try:
                for raw_line in proc.stdout:
                    if stop.is_set():
                        return
                    sanitized, line_suppressed = _REDACTION_SERVICE.redact_stream_line(
                        raw_line.rstrip("\n"), state, RedactionTier.SECRETS_ONLY
                    )
                    if line_suppressed:
                        suppressed["count"] += 1
                    prefix = _log_prefix(getattr(proc, "pid", 0)) if timestamps else ""
                    log_file.write(f"{prefix}{sanitized}\n")
                    log_file.flush()
                    _echo_to_journal(sanitized)
                log_file.flush()
            except (ValueError, OSError):
                pass

        reader = Thread(target=_drain, name="watcher-log-reader", daemon=True)
        reader.start()
        try:
            proc.wait(timeout=timeout_seconds)
        except subprocess.TimeoutExpired:
            _kill_process_group(proc)
            proc.wait()
            _finish_reader(reader, stop, proc)
            _log_suppressed_lines(suppressed["count"])
            _log_redaction_summary(state.redacted_patterns, log_file_path)
            raise
        _finish_reader(reader, stop, proc)

    _log_suppressed_lines(suppressed["count"])
    _log_redaction_summary(state.redacted_patterns, log_file_path)
    return proc.returncode


def _log_prefix(pid: int) -> str:
    """Return the timestamp and pid prefix of a stage log line.

    Ansible's own log file carried ``<time> p=<pid> | ``; the captured stdout does not,
    so the watcher adds it (ER-BSM-003 FR-3.1: logs keep timestamps). Added after
    redaction, so it never reaches the redaction service.
    """
    now = datetime.now()
    return f"{now:%Y-%m-%d %H:%M:%S},{now.microsecond // 1000:03d} p={pid} | "


def _echo_to_journal(line: str) -> None:
    """Mirror an already-redacted line to the unit's stdout (journald).

    Restores ``journalctl -u playbook-watcher`` visibility of playbook output
    that the pipe capture would otherwise hide. Only sanitized text is echoed.
    """
    try:
        sys.stdout.write(f"{line}\n")
        sys.stdout.flush()
    except (ValueError, OSError):
        pass


def _kill_process_group(proc: "subprocess.Popen") -> None:
    """SIGKILL the whole session so ansible workers and ssh children die too."""
    pid = getattr(proc, "pid", None)
    if not isinstance(pid, int) or pid <= 1:
        proc.kill()
        return
    try:
        os.killpg(pid, signal.SIGKILL)
    except OSError:
        proc.kill()


def _finish_reader(reader: Thread, stop: Event, proc: "subprocess.Popen") -> None:
    """Wait a bounded time for the log reader; never block on orphaned pipe holders."""
    reader.join(READER_JOIN_TIMEOUT_SECONDS)
    if reader.is_alive():
        stop.set()
        _kill_process_group(proc)
        reader.join(READER_JOIN_TIMEOUT_SECONDS)
        log_secure_info(
            "warning", "Log reader did not drain after process exit; output truncated"
        )


def _log_redaction_summary(count: int, log_file_path: Path) -> None:
    """Audit event: how many patterns write-time redaction replaced in one log file.

    Only the count and the file name are logged, never the redacted content.
    """
    if count:
        log_secure_info(
            "info",
            f"Write-time redaction applied: log_file={log_file_path.name}, "
            f"redacted_patterns={count}",
        )


def _log_suppressed_lines(count: int) -> None:
    """Emit a security event when write-time redaction withheld one or more lines."""
    if count:
        log_secure_info(
            "warning",
            f"Security event: write-time redaction withheld {count} "
            f"unsanitizable line(s) from the stage log",
        )


# Directories (below OMNIA_DATA_PATH) that the API container uploads playbook
# inputs into. Playbooks run as root and trust these files, so they must not
# stay owned or writable by the unprivileged API user.
_UPLOAD_INPUT_DOMAINS = ("repo_manager", "image_build_manager", "orchestrator")
_INPUT_FILE_KEEP_MODE = 0o740


def _secure_input_file(path: Path) -> None:
    """Make one uploaded input root-owned with no group-write or other access.

    Opens with O_NOFOLLOW and works on the descriptor, so a symlink or hard link
    planted by the container cannot redirect the chown/chmod to another file.
    """
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except OSError:
        return
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            return
        if info.st_uid != 0:
            os.fchown(fd, 0, -1)
        mode = stat.S_IMODE(info.st_mode)
        if mode & ~_INPUT_FILE_KEEP_MODE:
            os.fchmod(fd, mode & _INPUT_FILE_KEEP_MODE)
    except OSError:
        log_secure_info("warning", "Could not secure an uploaded playbook input")
    finally:
        os.close(fd)


def secure_uploaded_inputs() -> None:
    """Secure every file in the API upload directories before a playbook runs."""
    project = os.getenv("OMNIA_PROJECT_NAME", "project_default")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,254}", project):
        project = "project_default"
    base = Path(OMNIA_DATA_PATH)
    directories = [base / "catalog", base / "build_stream" / "build_stream_root" / "input" / project]
    directories += [base / domain / "input" / project for domain in _UPLOAD_INPUT_DOMAINS]
    for directory in directories:
        try:
            names = os.listdir(directory)
        except OSError:
            continue
        for name in names:
            _secure_input_file(directory / name)


def execute_playbook(request_data: Dict[str, Any]) -> Dict[str, Any]:
    """Execute Ansible playbook directly on the host via the shared venv.

    Domain-segregated (Omnia 2.3+): no podman / container.  The watcher
    invokes ``<OMNIA_VENV_PATH>/bin/ansible-playbook`` with the working
    directory set to the playbook's parent so that ``ansible.cfg`` and
    relative role paths are picked up correctly.

    Playbook logs are written to ``/var/log/omnia/<domain>/`` (the same
    location as a manual run) and copied to
    ``<OMNIA_DATA_PATH>/build_stream/log/<job_id>/`` on every outcome; the
    copy is returned as ``log_file_path``.

    Args:
        request_data: Parsed request dictionary

    Returns:
        Result dictionary with execution details
    """
    # ── Phase 1: Extract and SANITIZE every value from request_data ──────
    # After this block, request_data must NOT be referenced for command
    # or env construction.  Each value is re-derived from a constant
    # alphabet so no taint edge survives to the subprocess.run() call.

    validate_request_contract(request_data)
    secure_uploaded_inputs()

    if not validate_job_id(str(request_data["job_id"])):
        raise ValueError("Invalid job_id format")
    job_id = sanitize_identifier(request_data["job_id"])

    if not validate_stage_name(str(request_data["stage_name"])):
        raise ValueError("Invalid stage_name format")
    stage_name = sanitize_stage_name(request_data["stage_name"])

    # Perform a fresh whitelist lookup to break taint chain
    playbook_name_raw = str(
        request_data.get("playbook_name", request_data.get("playbook_path", ""))
    )
    playbook_path = map_playbook_name_to_path(playbook_name_raw)
    if playbook_path is None:
        raise ValueError(f"Invalid playbook name: {playbook_name_raw[:8]}")
    # playbook_path is now from PLAYBOOK_NAME_TO_PATH (trusted constant)

    # Sanitize correlation_id / request_id (used only in result JSON but
    # sanitize anyway to prevent future edits from leaking them)
    try:
        correlation_id = sanitize_identifier(
            request_data.get("correlation_id", str(request_data["job_id"]))
        )
    except ValueError:
        correlation_id = job_id
    try:
        request_id_safe = sanitize_identifier(
            request_data.get("request_id", str(request_data["job_id"]))
        )
    except ValueError:
        request_id_safe = job_id

    # Sanitize extra_vars
    raw_extra_vars = request_data.get("extra_vars", {})
    extra_vars = sanitize_extra_vars(raw_extra_vars, job_id)

    # Sanitize tags if present
    tags_str = None
    if "tags" in request_data and request_data["tags"]:
        tags_str = sanitize_stage_name(str(request_data["tags"]))

    # Extract attempt from extra_vars (already sanitized)
    attempt = sanitize_attempt(extra_vars.get("attempt", 1))

    timeout_minutes = DEFAULT_TIMEOUT_MINUTES

    # ── Phase 2: Discard request_data — no further reads allowed ─────────
    del request_data

    log_secure_info("info", "Executing playbook for job", job_id)
    log_secure_info("debug", "Stage name", stage_name)

    started_at = datetime.now(timezone.utc)

    # Ansible writes to /var/log/omnia/<domain>/ (same as a manual run); the
    # log is copied to <data>/build_stream/log/<job_id>/ on every outcome.
    log_file_path = build_stage_log_path(
        _extract_domain_from_playbook_path(playbook_path),
        stage_name,
        extract_playbook_name(playbook_path),
        started_at,
        attempt,
    )
    log_path_str = str(log_file_path)

    # Strict validation for log path
    if not log_path_str.startswith('/') or '..' in log_path_str:
        log_secure_info(
            "error",
            "Log path must be absolute and cannot contain path traversal",
            log_path_str[:8]
        )
        raise ValueError("Invalid log path")
    if not re.match(r'^[a-zA-Z0-9_\-/.]+$', log_path_str):
        log_secure_info(
            "error", "Log path contains invalid characters",
            log_path_str[:8]
        )
        raise ValueError("Invalid log path format")

    # Resolve ansible-playbook binary from venv
    ansible_playbook_bin = f"{OMNIA_VENV_PATH}/bin/ansible-playbook"

    # Build command — direct invocation, no podman/container
    cmd = [
        ansible_playbook_bin,
        playbook_path,  # Validated against strict whitelist
    ]

    # Add extra_vars (already sanitized above)
    extra_vars_json = json.dumps(extra_vars)
    cmd.extend(["--extra-vars", extra_vars_json])
    log_secure_info("info", "Added extra_vars with job_id for playbook", job_id)

    # Add tags if present (already sanitized above)
    if tags_str is not None:
        cmd.extend(["--tags", tags_str])
        log_secure_info("info", f"Added tags for playbook: {tags_str}", job_id)

    # Add verbosity flag
    cmd.append("-v")

    # Validate the command structure
    try:
        validate_command(cmd, playbook_path)
    except ValueError as e:
        log_secure_info("error", "Command validation failed", str(e))
        raise ValueError(f"Command validation failed: {e}")

    # Working directory = playbook's parent directory (for ansible.cfg / roles)
    playbook_dir = str(Path(playbook_path).resolve().parent)

    log_secure_info("debug", "Executing ansible playbook for job", job_id)
    log_secure_info("info", "Ansible logs will be written to", log_path_str[:20])

    try:
        timeout_seconds = timeout_minutes * 60

        # Write-time redaction (ER-BSM-003 FR-3.1): ANSIBLE_LOG_PATH is NOT set,
        # so Ansible does not write its own (unsanitized) log file. The watcher
        # captures stdout/stderr and writes the redacted output itself.
        env = os.environ.copy()
        env.pop("ANSIBLE_LOG_PATH", None)

        # Expand shell-style variable references in env values.
        # systemd EnvironmentFile does NOT perform shell expansion, so
        # values like CATALOG_FILE_PATH=${OMNIA_DATA_PATH}/catalog/...
        # remain literal.  Resolve ${VAR} and $VAR references here.
        for key in list(env):
            val = env[key]
            if "$" in val:
                env[key] = os.path.expandvars(val)

        log_secure_info(
            "debug", "Executing command",
            f"ansible-playbook [playbook] in {playbook_dir[:30]}"
        )

        # Execute directly — shell=False, cwd=playbook directory. The merged
        # stdout/stderr stream is redacted line-by-line and written to
        # log_file_path; no unsanitized byte reaches disk.
        returncode = _run_playbook_with_redaction(
            cmd, playbook_dir, env, timeout_seconds, log_file_path, timestamps=True
        )

        if not log_file_path.exists():
            log_secure_info(
                "warning",
                "Playbook produced no log output for job",
                job_id
            )

        completed_at = datetime.now(timezone.utc)
        duration_seconds = (completed_at - started_at).total_seconds()
        status = "success" if returncode == 0 else "failed"

        dictionary_hits = (
            extract_dictionary_hits(log_file_path)
            if stage_name == "build-image" else []
        )
        reported_log = publish_stage_log(log_file_path, job_id, [
            f"stage={stage_name} attempt={attempt} status={status} "
            f"exit_code={returncode} "
            f"duration_seconds={int(duration_seconds)}",
        ])
        log_secure_info(
            "info",
            f"Playbook execution completed: stage={stage_name}, "
            f"attempt={attempt}, status={status}, log_file={reported_log}, "
            f"domain_log={log_path_str}",
            job_id
        )

        # Build result dictionary
        result_data = {
            "job_id": job_id,
            "stage_name": stage_name,
            "request_id": request_id_safe,
            "correlation_id": correlation_id,
            "status": status,
            "exit_code": returncode,
            "attempt": attempt,
            "log_file_path": reported_log,
            "started_at": started_at.isoformat(),
            "completed_at": completed_at.isoformat(),
            "duration_seconds": int(duration_seconds),
            "timestamp": completed_at.isoformat(),
        }

        if dictionary_hits:
            result_data["dictionary_hits"] = dictionary_hits

        # Add error details if failed
        if status == "failed":
            result_data["error_code"] = "PLAYBOOK_EXECUTION_FAILED"
            result_data["error_summary"] = (
                f"Playbook exited with code {returncode}. "
                f"Check playbook log at {reported_log} for details."
            )

        # For restart stage, include path to per-node results JSON
        if stage_name == "restart":
            node_results_path = ARTIFACTS_DIR / job_id / "node_results.json"
            if node_results_path.exists():
                result_data["node_results_file_path"] = str(node_results_path)
                log_secure_info(
                    "info",
                    "Node results file found for restart stage",
                    job_id
                )
            else:
                log_secure_info(
                    "warning",
                    f"node_results.json NOT found at {node_results_path} "
                    f"for restart stage.",
                    job_id
                )

        return result_data

    except subprocess.TimeoutExpired:
        error_code = "PLAYBOOK_TIMEOUT"
        error_summary = (
            f"Execution exceeded timeout of {timeout_minutes} minutes."
        )
        log_secure_info(
            "error", "Playbook execution timed out for job", job_id
        )
    except (OSError, subprocess.SubprocessError) as e:
        error_code = "SYSTEM_ERROR"
        error_summary = f"System error during execution: {e}."
        log_secure_info(
            'error',
            f"Unexpected error executing playbook for job {job_id}",
            exc_info=True
        )

    completed_at = datetime.now(timezone.utc)
    duration_seconds = (completed_at - started_at).total_seconds()
    reported_log = publish_stage_log(log_file_path, job_id, [
        f"stage={stage_name} attempt={attempt} status=failed "
        f"error_code={error_code} duration_seconds={int(duration_seconds)}",
        error_summary,
    ])
    return {
        "job_id": job_id,
        "stage_name": stage_name,
        "request_id": request_id_safe,
        "correlation_id": correlation_id,
        "status": "failed",
        "exit_code": -1,
        "attempt": attempt,
        "log_file_path": reported_log,
        "started_at": started_at.isoformat(),
        "completed_at": completed_at.isoformat(),
        "duration_seconds": int(duration_seconds),
        "error_code": error_code,
        "error_summary": (
            f"{error_summary} Check playbook log at {reported_log} for details."
        ),
        "timestamp": completed_at.isoformat(),
    }


def execute_molecule(request_data: Dict[str, Any]) -> Dict[str, Any]:
    """Execute test automation via run_validation.sh and capture results.

    Runs: ./run_validation.sh fvt_orchestrator check verify --marker buildstream

    Args:
        request_data: Parsed request dictionary with test_automation fields

    Returns:
        Result dictionary with execution details
    """
    # ── Phase 1: Extract and SANITIZE every value from request_data ──────
    # After this block, request_data must NOT be referenced again.
    # Each value is re-derived from a constant alphabet so no taint edge
    # survives to the subprocess.run() call below.

    if not validate_job_id(str(request_data["job_id"])):
        raise ValueError("Invalid job_id format")
    job_id = sanitize_identifier(request_data["job_id"])

    if not validate_stage_name(str(request_data["stage_type"])):
        raise ValueError("Invalid stage_type format")
    stage_type = sanitize_stage_name(request_data["stage_type"])

    # Rebuild the API container path below the host-side OMNIA_DATA_PATH.
    config_path = normalize_validate_config_path(
        str(request_data["config_path"])
    )

    # Sanitize attempt: coerce to int in bounded range
    attempt = sanitize_attempt(request_data.get("attempt", 1))

    # Sanitize correlation_id and request_id (only used in result JSON,
    # but sanitize anyway so no future edit can leak them into a command)
    try:
        correlation_id = sanitize_identifier(
            request_data.get("correlation_id", str(request_data["job_id"]))
        )
    except ValueError:
        correlation_id = job_id
    try:
        request_id = sanitize_identifier(
            request_data.get("request_id", str(request_data["job_id"]))
        )
    except ValueError:
        request_id = job_id

    # Validate scenario_names (never used in subprocess — hardcoded below —
    # but sanitize to prevent any future use from reintroducing taint)
    raw_scenarios = request_data.get("scenario_names", [])
    if not isinstance(raw_scenarios, list) or not raw_scenarios:
        raise ValueError("scenario_names must be a non-empty list")
    sanitized_scenarios: List[str] = []
    for sc in raw_scenarios:
        sanitized_scenarios.append(sanitize_stage_name(str(sc)))

    # ── Phase 2: Discard request_data — no further reads allowed ─────────
    del request_data  # Sever the taint chain to subprocess.run()

    # Hardcoded values — not configurable in this release
    scenario_name = "check"           # Hardcoded, not from request
    test_suite = "buildstream"        # Hardcoded marker name, not from request
    timeout_minutes = 150             # Hardcoded default

    log_secure_info("info", "Executing test validation for job", job_id)
    log_secure_info("debug", "Stage type", stage_type)
    log_secure_info(
        "debug", "Using hardcoded scenario/marker",
        f"{scenario_name}/{test_suite}"
    )

    started_at = datetime.now(timezone.utc)

    # Test output is written to the per-attempt log under
    # /var/log/omnia/<domain>/ and copied to the job log directory on every
    # outcome (success, failure, timeout).
    host_log_file_path = build_stage_log_path(
        VALIDATE_LOG_DOMAIN, stage_type, "run_validation.sh", started_at, attempt
    )
    log_file_path = str(host_log_file_path)

    # Create a temp report directory with timestamp for uniqueness
    timestamp = started_at.strftime("%Y%m%d_%H%M%S")
    temp_report_dir = str(ARTIFACTS_DIR / f"molecule_run_{timestamp}")

    # Final NFS artifact directory for the job
    artifact_dir = str(
        ARTIFACTS_DIR / job_id / "validate" / f"attempt_{attempt}"
    )

    # Ensure both directories exist
    try:
        os.makedirs(temp_report_dir, exist_ok=True)
        os.makedirs(artifact_dir, exist_ok=True)
    except OSError as e:
        log_secure_info("error", "Failed to create artifact directory", job_id)
        error_summary = f"Failed to create artifact directory: {e}"
        reported_log = publish_stage_log(host_log_file_path, job_id, [
            f"stage={stage_type} attempt={attempt} status=failed exit_code=2",
            error_summary,
        ])
        return {
            "job_id": job_id,
            "stage_name": stage_type,
            "request_id": request_id,
            "correlation_id": correlation_id,
            "status": "failed",
            "exit_code": 2,
            "attempt": attempt,
            "error_summary": error_summary,
            "log_file_path": reported_log,
            "started_at": started_at.isoformat(),
            "completed_at": started_at.isoformat(),
            "duration_seconds": 0,
            "timestamp": started_at.isoformat(),
        }

    # Build test command - execute run_validation.sh on OIM host
    # run_validation.sh delegates to _run.py which runs pytest with markers
    # Usage: ./run_validation.sh fvt_orchestrator check verify
    #        --marker buildstream
    #
    # Pipeline-safe environment setup (no interactive prompts, no waiting):
    #   1. cd to test/orchestrator directory
    #   2. Run the framework-supported setup entry point in venv mode
    #   3. setup_env.sh verifies the installed omnia_auto package byte-for-byte
    #      against the local wheel, including same-version wheel updates
    #   4. Run the BuildStream post-deployment checks for Slurm/Kubernetes
    # Resolve from the same OMNIA_SRC_PATH used for normal playbooks.
    # OMNIA_SRC_PATH points to <clone_path>/src.
    clone_path = str(Path(_get_omnia_src_path()).resolve().parent)

    # Checkmarx: Validate clone_path to prevent command injection
    if (
        not clone_path.startswith("/")
        or ".." in clone_path
        or any(
            char in clone_path
            for char in [";", "|", "&", "$", "`", "\n", "\r"]
        )
    ):
        raise ValueError("OMNIA_SRC_PATH does not resolve to a safe absolute path")

    clone_root = Path(clone_path).resolve()
    test_dir_path = (clone_root / "test" / "orchestrator").resolve()

    # Accept any configured clone location while preventing a symlinked test
    # directory from escaping the resolved repository root.
    try:
        test_dir_path.relative_to(clone_root)
    except ValueError as exc:
        raise ValueError(
            "test_dir must resolve within the configured Omnia repository"
        ) from exc
    test_dir = str(test_dir_path)
    report_dir_path = _resolve_orchestrator_report_dir(test_dir_path)

    # Properly escape all path variables using shlex.quote()
    quoted_test_dir = shlex.quote(test_dir)
    setup_and_run = (
        f'set -eo pipefail && '
        f'cd {quoted_test_dir} && '
        f'echo "Validating test dependencies..." && '
        f'./setup_env.sh --venv && '
        f'source .venv/bin/activate && '
        # Checkmarx: Hardcoded command arguments to prevent injection from request_data
        # Run the validation through its supported non-interactive entry point.
        f'exec ./run_validation.sh fvt_orchestrator pxeboot verify '
        f'--marker buildstream'
    )

    cmd = ["bash", "-c", setup_and_run]

    # Build environment variables — all values are from untainted sources:
    #   * temp_report_dir -> ARTIFACTS_DIR (module constant) + strftime timestamp
    #   * env_report_id   -> sanitize_identifier(job_id) + int-formatted attempt
    env_report_id = f"{job_id}_attempt_{attempt:d}"
    env = os.environ.copy()
    env["ANSIBLE_HOST_KEY_CHECKING"] = "False"
    env["MOLECULE_REPORT_DIR"] = temp_report_dir
    env["REPORT_ID"] = env_report_id

    # The Orchestrator test suite writes to a fixed, shared report file
    # (orchestrator_test_report.json) that is cumulative across attempts and
    # even across pipelines. The framework only persists a report when the
    # pytest session produced results, so a run that fails during setup or
    # collection leaves the previous attempt's data in place. Snapshot the
    # run_ids present BEFORE this attempt so we can later distinguish the run
    # this attempt actually produced from any stale runs already on disk.
    report_base_name = "orchestrator_test_report"
    report_source_path = str(report_dir_path / f"{report_base_name}.json")
    report_html_source_path = str(report_dir_path / f"{report_base_name}.html")
    pre_run_report_run_ids = _collect_report_run_ids(report_source_path)

    log_secure_info("info", "Executing run_validation.sh for job", job_id)

    try:
        timeout_seconds = timeout_minutes * 60

        # Stream the merged test output (every test case as it runs, then the
        # final summary table) into the per-attempt stage log, redacted line by
        # line. The log is complete even if the run times out.
        returncode = _run_playbook_with_redaction(
            cmd, test_dir, env, timeout_seconds, host_log_file_path
        )

        completed_at = datetime.now(timezone.utc)
        duration_seconds = (completed_at - started_at).total_seconds()

        # Copy molecule reports from temp dir to job-specific NFS artifact dir
        try:
            for item in os.listdir(temp_report_dir):
                src = os.path.join(temp_report_dir, item)
                dst = os.path.join(artifact_dir, item)
                if os.path.isfile(src):
                    shutil.copy2(src, dst)
                elif os.path.isdir(src):
                    shutil.copytree(src, dst, dirs_exist_ok=True)
            log_secure_info(
                "info",
                "Copied test reports to job artifact directory",
                job_id
            )
        except OSError:
            log_secure_info(
                "warning",
                "Failed to copy test reports to artifact dir",
                job_id
            )

        # Write test output log to the artifact directory
        artifact_log_path = os.path.join(
            artifact_dir, "validate_output.log"
        )
        try:
            shutil.copyfile(log_file_path, artifact_log_path)
        except OSError:
            log_secure_info(
                "warning", "Failed to write molecule artifact log", job_id
            )

        # Clean up temp report directory
        try:
            shutil.rmtree(temp_report_dir, ignore_errors=True)
        except OSError:
            log_secure_info(
                "debug", "Failed to clean up temp report dir", job_id
            )

        # Parse metadata from test output log
        test_summary = {
            "total": 0, "passed": 0, "failed": 0,
            "skipped": 0, "errors": 0
        }
        report_id = None

        if os.path.exists(log_file_path):
            try:
                with open(log_file_path, 'r') as f:
                    log_content = f.read()

                    # Extract report_id from log output
                    report_id_match = re.search(
                        r'Report\s*ID\s*:\s*([a-zA-Z0-9\-_]+)',
                        log_content, re.IGNORECASE
                    )
                    if report_id_match:
                        report_id = report_id_match.group(1)
                    elif env_report_id in log_content:
                        report_id = env_report_id

                    # Strip ANSI color codes first
                    try:
                        sanitized = re.sub(
                            r'\x1B\[[0-?]*[ -/]*[@-~]', '', log_content
                        )
                    except re.error:
                        sanitized = log_content

                    # Extract suite/marker info from run_validation output
                    header_suite_match = re.search(
                        r'(?m)^\s*Suite\s*:\s*([\w\-.]+)', sanitized
                    )
                    if header_suite_match:
                        test_summary["suite"] = header_suite_match.group(1)
                    else:
                        marker_match = re.search(
                            r'(?m)^\s*(?:Suite/Marker|Marker)\s*:\s*'
                            r'.*?([\w\-.]+)\s*$',
                            sanitized
                        )
                        if marker_match:
                            test_summary["suite"] = marker_match.group(1)
                        else:
                            test_summary["suite"] = "buildstream"

                    summary_match = re.search(
                        r'(?m)^\s*(\d+) passed,\s*(\d+) failed,\s*'
                        r'(\d+) skipped(?:,\s*(\d+) errors?)?\s*/\s*'
                        r'(\d+) total',
                        sanitized,
                    )
                    if summary_match:
                        test_summary.update({
                            "passed": int(summary_match.group(1)),
                            "failed": int(summary_match.group(2)),
                            "skipped": int(summary_match.group(3)),
                            "errors": int(summary_match.group(4) or 0),
                            "total": int(summary_match.group(5)),
                        })

                    test_rows = re.findall(
                        r'(?m)^\s*([A-Z][A-Z0-9_]+)\s+'
                        r'(test_[A-Za-z0-9_]+)\s+'
                        r'(PASSED|FAILED|SKIPPED|ERROR)\s+',
                        sanitized,
                    )
                    if test_rows:
                        test_summary["tests"] = [
                            {"name": f"{test_id} {test_name}", "status": status}
                            for test_id, test_name, status in test_rows
                        ]

                    failed_block = re.search(
                        r'(?ms)^=+ short test summary info =+\s*$'
                        r'(.*?)^\d+ failed,',
                        sanitized,
                    )
                    if failed_block:
                        failed_tests = re.findall(
                            r'(?m)^\s*(fvt/\S+::test_[A-Za-z0-9_]+)',
                            failed_block.group(1),
                        )
                        if failed_tests:
                            non_failed = [
                                test for test in test_summary.get("tests", [])
                                if test["status"] != "FAILED"
                            ]
                            test_summary["tests"] = non_failed + [
                                {"name": test_name, "status": "FAILED"}
                                for test_name in failed_tests
                            ]
            except (OSError, IOError, ValueError) as e:
                log_secure_info(
                    "warning",
                    f"Failed to parse test output log: {e}",
                    job_id
                )

        # Read the report written by the Orchestrator test suite. The suite
        # writes a fixed, shared report file (orchestrator_test_report.json)
        # that is cumulative across attempts and pipelines, and it only
        # persists a report when the pytest session produced results. To avoid
        # consuming a stale run from an earlier attempt, select the run this
        # attempt actually added (its run_id is absent from the pre-run
        # snapshot). Report artifact paths are advertised only when a fresh
        # report is produced and successfully copied.
        attempt_report_json_path = os.path.join(
            artifact_dir, f"{report_base_name}_attempt_{attempt}.json"
        )
        attempt_report_html_path = os.path.join(
            artifact_dir, f"{report_base_name}_attempt_{attempt}.html"
        )
        report_json_available = False
        report_html_available = False

        # Identify the run produced by this attempt before copying anything.
        current_run = None
        full_report = None
        if os.path.exists(report_source_path):
            try:
                with open(report_source_path, 'r') as f:
                    full_report = json.load(f)
                log_secure_info(
                    'info', "Successfully loaded orchestrator_test_report.json",
                    job_id
                )
            except (OSError, json.JSONDecodeError) as e:
                log_secure_info(
                    'warning',
                    f"Failed to load report JSON: {e}",
                    job_id
                )
        else:
            log_secure_info(
                'warning',
                f"Report JSON not found at {report_source_path}",
                job_id
            )

        if isinstance(full_report, dict) and "servers" in full_report:
            for server_key, server_data in full_report["servers"].items():
                for run in server_data.get("runs", []):
                    if run.get("run_id") not in pre_run_report_run_ids:
                        current_run = run
                if current_run is not None:
                    log_secure_info(
                        'info',
                        f"Selected fresh run '{current_run.get('run_id')}' "
                        f"from server '{server_key}' produced by this attempt",
                        job_id
                    )
                    break
        elif isinstance(full_report, dict):
            log_secure_info(
                'warning',
                "orchestrator_test_report.json missing 'servers' key",
                job_id
            )

        if current_run is None:
            # No run was added by this attempt (e.g. setup/collection/dependency
            # failure before pytest produced results). Do NOT fall back to stale
            # data and do NOT advertise report artifacts for this attempt.
            log_secure_info(
                'warning',
                "No fresh orchestrator run produced by this attempt; "
                "skipping report extraction and artifact publication",
                job_id
            )
        else:
            # Copy the fresh report to attempt-specific artifact paths. Only
            # advertise a path when its copy actually succeeds.
            try:
                shutil.copy2(report_source_path, attempt_report_json_path)
                report_json_available = True
                log_secure_info(
                    'info',
                    f"Copied JSON report to attempt-specific path: "
                    f"{attempt_report_json_path}",
                    job_id
                )
            except OSError as e:
                log_secure_info(
                    'warning', f"Failed to copy JSON report: {e}", job_id
                )

            if os.path.exists(report_html_source_path):
                try:
                    shutil.copy2(
                        report_html_source_path, attempt_report_html_path
                    )
                    report_html_available = True
                    log_secure_info(
                        'info',
                        f"Copied HTML report to attempt-specific path: "
                        f"{attempt_report_html_path}",
                        job_id
                    )
                except OSError as e:
                    log_secure_info(
                        'warning', f"Failed to copy HTML report: {e}", job_id
                    )
            else:
                log_secure_info(
                    'warning',
                    f"Report HTML not found at {report_html_source_path}",
                    job_id
                )

            try:
                modules = current_run.get("modules", [])
                if not modules:
                    log_secure_info('warning', "Run has no modules", job_id)
                else:
                    module_info = modules[0]
                    scenario = module_info.get("module", "unknown")
                    molecule_command = module_info.get(
                        "molecule_command", "verify"
                    )
                    test_duration = module_info.get("duration_seconds", 0)
                    results = module_info.get("results", [])
                    tests = [
                        _build_test_entry(r)
                        for r in results
                        if r.get("test_name")
                    ]

                    test_summary["scenario"] = scenario
                    test_summary["molecule_command"] = molecule_command
                    test_summary["report_id"] = f"attempt_{attempt}"
                    test_summary["duration_seconds"] = test_duration
                    test_summary["tests"] = tests

                    summary_block = current_run.get("summary", {})
                    log_secure_info(
                        'info',
                        f"Summary block from JSON: {summary_block}",
                        job_id
                    )

                    if isinstance(summary_block, dict):
                        test_summary["total"] = summary_block.get("total", 0)
                        test_summary["passed"] = summary_block.get("passed", 0)
                        test_summary["failed"] = summary_block.get("failed", 0)
                        test_summary["skipped"] = summary_block.get(
                            "skipped", 0
                        )
                        test_summary["errors"] = summary_block.get("errors", 0)
                        log_secure_info(
                            'info',
                            f"Populated test_summary from JSON: "
                            f"{test_summary}",
                            job_id
                        )
                    else:
                        log_secure_info(
                            'warning',
                            f"Summary block is not a dict: "
                            f"{type(summary_block)}",
                            job_id
                        )

                    log_secure_info(
                        'info',
                        f"Test scenario: {scenario}, "
                        f"command: {molecule_command}, "
                        f"duration: {test_duration}s, "
                        f"tests: {len(tests)}, "
                        f"attempt: {attempt}",
                        job_id
                    )

                    # Save filtered report (this attempt's run only) to
                    # the attempt artifact directory.
                    filtered_report = {
                        "servers": {
                            "": {
                                "runs": [current_run],
                                "hostname": ""
                            }
                        }
                    }
                    dest_path = os.path.join(artifact_dir, "test_report.json")
                    with open(dest_path, 'w') as f:
                        json.dump(filtered_report, f, indent=2)
                    log_secure_info(
                        'info',
                        f"Extracted report for attempt {attempt} "
                        f"to artifact directory",
                        job_id
                    )

                    # Keep a cumulative report at the validate stage level while
                    # preserving the isolated report in every attempt directory.
                    # Append this attempt's fresh run to any previously recorded
                    # attempts so retries never duplicate or overwrite results.
                    cumulative_runs = []
                    job_report_path = os.path.join(
                        str(ARTIFACTS_DIR / job_id / "validate"),
                        "test_report.json",
                    )
                    existing_job_report = {}
                    if os.path.exists(job_report_path):
                        try:
                            with open(job_report_path, 'r') as f:
                                existing_job_report = json.load(f)
                        except (OSError, json.JSONDecodeError):
                            existing_job_report = {}
                    for source_data in (
                        existing_job_report.get("servers") or {}
                    ).values():
                        for run in source_data.get("runs", []):
                            if run.get("run_id") != current_run.get("run_id"):
                                cumulative_runs.append(run)
                    cumulative_runs.append(current_run)
                    job_report = {
                        "servers": {
                            "": {
                                "runs": cumulative_runs,
                                "hostname": "",
                            }
                        }
                    }
                    with open(job_report_path, 'w') as f:
                        json.dump(job_report, f, indent=2)
                    log_secure_info(
                        'info', "Updated cumulative validate report", job_id
                    )
            except (OSError, json.JSONDecodeError) as e:
                log_secure_info(
                    'warning', f"Failed to extract report: {e}", job_id
                )

        # Determine status
        if (
            test_summary["total"] == 0
            and test_summary["passed"] == 0
            and test_summary["failed"] == 0
        ):
            status = "failed"
            exit_code = 1
            log_secure_info(
                'warning',
                "Test summary parsing failed (all zeros), marking as failed",
                job_id
            )
        elif test_summary["failed"] > 0 or test_summary["errors"] > 0:
            status = "failed"
            exit_code = 1
        elif returncode == 0:
            status = "success"
            exit_code = 0
        elif returncode == 124:
            status = "failed"
            exit_code = 124
        else:
            status = "failed"
            exit_code = returncode

        reported_log = publish_stage_log(host_log_file_path, job_id, [
            f"stage={stage_type} attempt={attempt} status={status} "
            f"exit_code={exit_code} duration_seconds={int(duration_seconds)}",
        ])
        log_secure_info(
            "info",
            f"Test validation completed: stage={stage_type}, "
            f"attempt={attempt}, status={status}, log_file={reported_log}, "
            f"domain_log={log_file_path}",
            job_id
        )

        result_data = {
            "job_id": job_id,
            "stage_name": stage_type,
            "request_id": request_id,
            "correlation_id": correlation_id,
            "status": status,
            "exit_code": exit_code,
            "attempt": attempt,
            "duration_seconds": int(duration_seconds),
            "test_summary": test_summary,
            "artifact_dir": artifact_dir,
            "log_file_path": reported_log,
            "report_path": str(report_dir_path),
            "started_at": started_at.isoformat(),
            "completed_at": completed_at.isoformat(),
            "timestamp": completed_at.isoformat(),
        }

        # Advertise report artifact paths only when the copy actually produced
        # the file, so consumers (API/GitLab output) never point users at
        # missing artifacts.
        if report_json_available:
            result_data["report_json_path"] = attempt_report_json_path
        if report_html_available:
            result_data["report_html_path"] = attempt_report_html_path

        # Add error details if failed
        if status == "failed":
            if exit_code == 124:
                result_data["error_summary"] = (
                    f"Test validation timed out after "
                    f"{timeout_minutes} minutes"
                )
            elif test_summary["failed"] > 0:
                failed_tests = []
                if os.path.exists(log_file_path):
                    try:
                        with open(log_file_path, 'r') as f:
                            log_content = f.read()
                            failed_matches = re.findall(
                                r'^FAILED (.+)$',
                                log_content, re.MULTILINE
                            )
                            failed_tests = failed_matches[:5]
                    except (OSError, IOError):
                        pass
                if failed_tests:
                    result_data["error_summary"] = (
                        f"Test failures: {test_summary['failed']} failed. "
                        f"Failed tests: {', '.join(failed_tests)}"
                    )
                else:
                    result_data["error_summary"] = (
                        f"Test failures: {test_summary['failed']} failed, "
                        f"{test_summary['errors']} errors"
                    )
            else:
                result_data["error_summary"] = (
                    f"Test validation exited with code {exit_code}"
                )

        return result_data

    except subprocess.TimeoutExpired as exc:
        exit_code = 124
        error_summary = (
            f"Test validation timed out after {timeout_minutes} minutes"
        )
        log_secure_info(
            "error", "Test validation timed out for job", job_id
        )
    except (OSError, subprocess.SubprocessError) as e:
        exit_code = -1
        error_summary = f"System error during test validation: {str(e)}"
        log_secure_info(
            "error",
            "Unexpected error executing test validation for job",
            job_id, exc_info=True
        )

    completed_at = datetime.now(timezone.utc)
    duration_seconds = (completed_at - started_at).total_seconds()
    reported_log = publish_stage_log(host_log_file_path, job_id, [
        f"stage={stage_type} attempt={attempt} status=failed "
        f"exit_code={exit_code} duration_seconds={int(duration_seconds)}",
        error_summary,
    ])
    return {
        "job_id": job_id,
        "stage_name": stage_type,
        "request_id": request_id,
        "correlation_id": correlation_id,
        "status": "failed",
        "exit_code": exit_code,
        "attempt": attempt,
        "error_summary": error_summary,
        "artifact_dir": artifact_dir,
        "log_file_path": reported_log,
        "started_at": started_at.isoformat(),
        "completed_at": completed_at.isoformat(),
        "duration_seconds": int(duration_seconds),
        "timestamp": completed_at.isoformat(),
    }


MAX_REASON_CHARS = 500


def _failure_reason(result: Dict[str, Any]) -> str:
    """Return a short, redacted reason for a failed or skipped test result.

    Uses the same data the HTML report shows behind the View button: the
    pytest error for failures, or the ``SKIPPED:`` line for skips.
    """
    status = result.get("status")
    text = ""
    if status == "FAILED":
        text = str(result.get("error") or "")
        if not text:
            text = str(result.get("details") or "")
    elif status == "SKIPPED":
        match = re.search(r"(?m)^SKIPPED:\s*(.+)$", str(result.get("details") or ""))
        text = match.group(1) if match else ""
    if not text:
        return ""
    text = re.sub(r"\x1B\[[0-?]*[ -/]*[@-~]", "", text)
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    error_lines = [ln for ln in lines if ln.startswith(("E ", "E\t")) or "Error" in ln or "assert" in ln]
    picked = error_lines[:3] or lines[-3:]
    reason = " | ".join(picked)
    reason = _REDACTION_SERVICE.redact(reason, RedactionTier.SECRETS_ONLY)
    return reason[:MAX_REASON_CHARS]


def _build_test_entry(result: Dict[str, Any]) -> Dict[str, Any]:
    """Build one ``test_summary['tests']`` entry from a report result."""
    entry = {"name": result.get("test_name"), "status": result.get("status")}
    if result.get("tc_id"):
        entry["tc_id"] = result.get("tc_id")
    reason = _failure_reason(result)
    if reason:
        entry["reason"] = reason
    return entry


def build_rejected_result(
    request_data: Dict[str, Any], error: Exception
) -> Dict[str, Any]:
    """Build a failed result for a request that could not be executed.

    Without a result file the stage would stay IN_PROGRESS indefinitely, so
    a rejected request is always reported back as a failed stage.

    Args:
        request_data: Parsed request dictionary.
        error: Validation or system error raised before execution.

    Returns:
        Failed result dictionary.
    """
    def _safe(value: Any, sanitizer) -> str:
        try:
            return sanitizer(str(value))
        except ValueError:
            return "unknown"

    job_id = _safe(request_data.get("job_id", "unknown"), sanitize_identifier)
    stage_name = _safe(
        request_data.get("stage_name", request_data.get("stage_type", "unknown")),
        sanitize_stage_name,
    )
    now = datetime.now(timezone.utc).isoformat()
    log_secure_info(
        "error",
        f"Request rejected before execution: stage={stage_name}, error={error}",
        job_id,
    )
    return {
        "job_id": job_id,
        "stage_name": stage_name,
        "request_id": _safe(request_data.get("request_id", job_id), sanitize_identifier),
        "correlation_id": _safe(
            request_data.get("correlation_id", job_id), sanitize_identifier
        ),
        "status": "failed",
        "exit_code": -1,
        "error_code": "REQUEST_REJECTED",
        "error_summary": f"Request could not be executed: {error}",
        "started_at": now,
        "completed_at": now,
        "duration_seconds": 0,
        "timestamp": now,
    }


def _write_result_atomically(results_dir: Path, filename: str, result_data: Dict[str, Any]) -> None:
    """Write a result file without ever following attacker-planted links.

    The results directory is shared with the unprivileged API container, so the
    destination name may be a planted symlink. The JSON is written to an
    exclusively-created temporary file inside the directory, ownership and mode
    are applied through the open descriptor, and the file is renamed over the
    destination (rename replaces a symlink itself, never its target).
    """
    dir_fd = os.open(results_dir, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    tmp_name = f".{filename}.{os.getpid()}.{os.urandom(8).hex()}.tmp"
    try:
        try:
            dest_stat = os.stat(filename, dir_fd=dir_fd, follow_symlinks=False)
            if stat.S_ISDIR(dest_stat.st_mode):
                raise OSError("Result destination is a directory")
        except FileNotFoundError:
            pass
        fd = os.open(
            tmp_name,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
            QUEUE_FILE_MODE,
            dir_fd=dir_fd,
        )
        try:
            os.fchmod(fd, QUEUE_FILE_MODE)
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                fd = -1
                json.dump(result_data, f, indent=2)
                f.flush()
                if QUEUE_SHARED_GID is not None:
                    os.fchown(f.fileno(), -1, QUEUE_SHARED_GID)
                    os.fchmod(f.fileno(), QUEUE_SHARED_RESULT_FILE_MODE)
            os.rename(tmp_name, filename, src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
        except BaseException:
            if fd != -1:
                os.close(fd)
            try:
                os.unlink(tmp_name, dir_fd=dir_fd)
            except OSError:
                pass
            raise
    finally:
        os.close(dir_fd)


def write_result_file(
    result_data: Dict[str, Any], original_filename: str
) -> bool:
    """Write result file to results directory.
    Args:
        result_data: Result dictionary to write
        original_filename: Original request filename for correlation
    Returns:
        True if successful, False otherwise
    """
    job_id = result_data["job_id"]
    try:
        result_filename = original_filename
        if not result_filename or result_filename != os.path.basename(result_filename):
            raise OSError("Unsafe result filename")
        _write_result_atomically(RESULTS_DIR, result_filename, result_data)

        log_secure_info(
            "info",
            "Wrote result file for job",
            job_id
        )
        return True
    except (OSError, IOError):
        log_secure_info(
            "error",
            "Failed to write result file for job",
            job_id
        )
        return False


def archive_request_file(request_path: Path) -> None:
    """Archive processed request file.
    Args:
        request_path: Path to the request file to archive
    """
    try:
        archive_path = ARCHIVE_DIR / "requests" / request_path.name
        shutil.move(str(request_path), str(archive_path))
        log_secure_info(
            "debug",
            "Archived request file",
            request_path.name[:8] if request_path.name else None
        )
    except (OSError, IOError):
        log_secure_info(
            "warning",
            "Failed to archive request file",
            request_path.name[:8] if request_path.name else None
        )


def process_request(request_path: Path) -> None:
    """Process a single request file.

    This function handles the complete lifecycle of a request:
    1. Move to processing directory (atomic lock)
    2. Parse request
    3. Execute playbook
    4. Write result
    5. Archive request

    Args:
        request_path: Path to the request file
    """
    request_filename = request_path.name
    processing_path = PROCESSING_DIR / request_filename

    with job_semaphore:
        try:
            # Move to processing directory (atomic lock)
            try:
                shutil.move(str(request_path), str(processing_path))
                log_secure_info(
                    "debug",
                    "Moved request to processing",
                    request_filename[:8] if request_filename else None
                )
            except FileNotFoundError:
                log_secure_info(
                    "debug",
                    "Request already being processed",
                    request_filename[:8] if request_filename else None
                )
                return

            # Parse request
            request_data = parse_request_file(processing_path)
            if not request_data:
                log_secure_info(
                    "error",
                    "Invalid request file",
                    request_filename[:8] if request_filename else None
                )
                error_result = {
                    "job_id": "unknown",
                    "stage_name": "unknown",
                    "status": "failed",
                    "exit_code": -1,
                    "error_code": "INVALID_REQUEST",
                    "error_summary": "Failed to parse request file",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }
                write_result_file(error_result, request_filename)
                archive_request_file(processing_path)
                return

            # Execute based on command type
            command_type = request_data.get(
                "command_type", "ansible-playbook"
            )
            try:
                if command_type == "test_automation":
                    result_data = execute_molecule(request_data)
                else:
                    result_data = execute_playbook(request_data)
            except (ValueError, OSError) as exc:
                result_data = build_rejected_result(request_data, exc)

            # Write result
            write_result_file(result_data, request_filename)

            # Archive request
            archive_request_file(processing_path)
        finally:
            # Ensure processing file is cleaned up even on error
            if processing_path.exists():
                try:
                    processing_path.unlink()
                except (OSError, IOError):
                    log_secure_info(
                        "warning",
                        "Failed to remove processing file",
                        request_filename[:8] if request_filename else None
                    )


def process_request_async(request_path: Path) -> None:
    """Process request in a separate thread.
    Args:
        request_path: Path to the request file
    """
    thread = Thread(
        target=process_request, args=(request_path,), daemon=True
    )
    thread.start()


def scan_and_process_requests() -> int:
    """Scan requests directory and process new requests.
    Returns:
        Number of requests processed
    """
    try:
        request_files = sorted(REQUESTS_DIR.glob("*.json"))
        if not request_files:
            return 0

        log_secure_info(
            "debug",
            "Found request files",
            str(len(request_files))
        )

        processed_count = 0
        for request_path in request_files:
            if SHUTDOWN_REQUESTED:
                log_secure_info(
                    "info",
                    "Shutdown requested"
                )
                break
            try:
                process_request_async(request_path)
                processed_count += 1
            except (OSError, IOError):
                log_secure_info(
                    "error",
                    "Error processing request",
                    request_path.name[:8] if request_path.name else None
                )
        return processed_count
    except (OSError, IOError):
        log_secure_info(
            "error",
            "Error scanning requests directory"
        )
        return 0


def _start_cadence_timer():
    """Start the cadence polling timer thread.

    Reads cadence configuration and starts CadenceTimerThread as a
    daemon thread that periodically triggers repo_manager syncs
    for the cadence catalog. The timer remains alive while cadence is
    disabled so configuration reload can enable it without a service restart.

    Returns:
        CadenceTimerThread instance if the cadence module is available.
    """
    try:
        from cadence_manager import (  # pylint: disable=import-outside-toplevel
            load_cadence_config,
            CadenceTimerThread,
        )
    except ImportError:
        log_secure_info(
            "warning",
            "cadence_manager module not available — cadence polling disabled"
        )
        return None

    config = load_cadence_config()
    cadence_thread = CadenceTimerThread(
        config=config,
        requests_dir=REQUESTS_DIR,
        results_dir=RESULTS_DIR,
        processing_dir=PROCESSING_DIR,
    )
    cadence_thread.start()

    if config.get("enabled", False):
        log_secure_info(
            "info",
            f"Cadence timer started: "
            f"interval={config.get('interval_days', 7)}d"
        )
    else:
        log_secure_info(
            "info",
            "Cadence polling is disabled in configuration — timer thread "
            "is idle and will pick up a change to 'enabled' on its next cycle"
        )
    return cadence_thread


def run_watcher_loop() -> None:
    """Main watcher loop that continuously polls for requests."""
    log_secure_info(
        "info",
        "Starting Playbook Watcher Service"
    )
    log_secure_info(
        "info",
        "Queue base directory"
    )
    log_secure_info(
        "info",
        f"Poll interval: {POLL_INTERVAL_SECONDS}s"
    )
    log_secure_info(
        "info",
        f"Max concurrent jobs: {MAX_CONCURRENT_JOBS}"
    )
    log_secure_info(
        "info",
        f"Default timeout: {DEFAULT_TIMEOUT_MINUTES}m"
    )

    # Ensure directories exist
    try:
        ensure_directories()
    except (OSError, IOError):
        log_secure_info(
            "critical",
            "Failed to initialize directories"
        )
        sys.exit(1)

    # Start cadence polling timer (ER-BSM-002: AC-008)
    global _cadence_thread
    cadence_thread = _start_cadence_timer()
    _cadence_thread = cadence_thread  # expose for SIGUSR1 handler

    # Main loop
    iteration = 0
    while not SHUTDOWN_REQUESTED:
        iteration += 1
        try:
            processed_count = scan_and_process_requests()
            if processed_count > 0:
                log_secure_info(
                    "info",
                    "Processed requests in iteration",
                    str(processed_count)
                )
        except RuntimeError:
            log_secure_info(
                'error',
                f"Unexpected error in watcher loop iteration {iteration}",
                exc_info=True
            )

        # Sleep before next poll
        time.sleep(POLL_INTERVAL_SECONDS)

    # Stop cadence timer on shutdown
    if cadence_thread is not None:
        cadence_thread.stop()
        cadence_thread.join(timeout=5)
        log_secure_info("info", "Cadence timer stopped")

    log_secure_info(
        "info",
        "Playbook Watcher Service stopped"
    )


def main() -> NoReturn:
    """Main entry point for the watcher service."""
    # Register signal handlers
    signal.signal(signal.SIGTERM, signal_handler)
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGUSR1, _sigusr1_handler)

    try:
        run_watcher_loop()
    except KeyboardInterrupt:
        log_secure_info(
            "info",
            "Received keyboard interrupt"
        )
    except (RuntimeError, OSError):
        log_secure_info(
            "critical",
            "Fatal error in watcher service"
        )
        sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()
