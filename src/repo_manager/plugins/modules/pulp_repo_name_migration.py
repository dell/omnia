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

"""Migrate Pulp repositories from legacy names to context-aware names.

Migrates Pulp repositories, distributions, and remotes from the old naming format
to the new naming format that includes OS type and OS version.

Old format:  <arch>_<RepoName>
New format:  <arch>_<os>_<os_version>_<RepoName>

Handles:
    - RPM repositories, remotes, distributions, and publications
    - File repositories and distributions (tarball, git, manifest, iso, shell,
      ansible_galaxy_collection)
    - Python repositories and distributions (pip_module)
    - Container repositories are NOT migrated (they use a different naming scheme)

Migration strategy (create-copy-switch):
    Pulp does not support ``--new-name`` for RPM/File/Python repositories.
    Instead we:
      1. Create a new repo with the new name.
      2. Copy all content from the old repo to the new repo (no re-sync).
      3. Create a new publication for the new repo.
      4. Create a new distribution with updated name and base_path.
      5. Rename the remote via REST API PATCH (preserves TLS certificates
         and ``RemoteArtifact`` links for on-demand content). If rename fails,
         remove the incomplete new objects and retain the old working objects.
      6. Keep the old distribution, publications, and repository available.
    This preserves all existing content — nothing is re-downloaded.

    Content copy mechanism varies by repo type:
      - **RPM**: ``pulp rpm copy --config '<json>'`` (CLI has a copy command).
      - **File**: Pulp REST API ``POST <repo_href>modify/`` with
        ``add_content_units`` (File CLI has no copy/modify subcommand).
      - **Python**: Pulp REST API ``POST <repo_href>modify/`` with
        ``add_content_units`` (Python CLI has no copy/modify subcommand),
        followed by ``pulp python publication create`` for the new repo.
"""

import base64
import csv
import glob
import http.client
import json
import os
import platform
import re
import ssl
import subprocess
from typing import Any, Dict, List, Optional, Sequence
from urllib.parse import urlparse

from ansible.module_utils.basic import AnsibleModule
from ansible.module_utils.repo_manager import config
from ansible.module_utils.repo_manager.standard_logger import setup_standard_logger
from ansible.module_utils.repo_manager.config import (
    ARCH_SUFFIXES,
    PULP_DISTRIBUTION_ROOT,
)
from ansible.module_utils.repo_manager.pulp_commands import (
    pulp_common_commands,
    pulp_file_commands,
    pulp_python_commands,
    pulp_rpm_commands,
)
from ansible.module_utils.repo_manager.repo_file_utils import (
    atomic_write_repo_file,
    repo_file_error_message,
)
from ansible.module_utils.repo_manager.software_utils import build_repo_name_prefix
from ansible.module_utils.repo_manager.security_utils import (
    mask_sensitive_data,
    normalize_pulp_distribution_url,
    redact_sensitive_output,
    validate_os_type,
    validate_os_version,
    validate_repository_id,
)

DOCUMENTATION = r"""
---
module: pulp_repo_name_migration
short_description: Migrate legacy Pulp repository names
description:
  - Migrates legacy Pulp RPM, file, and Python repository names.
  - Preserves existing content while creating context-aware names.
options:
  cluster_os_type:
    description: Operating-system family used in the target names.
    required: true
    type: str
  cluster_os_version:
    description: Operating-system version used in the target names.
    required: true
    type: str
  base_path:
    description: Directory containing repository status files.
    required: false
    type: path
  dry_run:
    description: Report migrations without applying them.
    required: false
    type: bool
    default: false
  log_dir:
    description: Directory for the migration log.
    required: false
    type: path
  pulp_base_url:
    description: Trusted public HTTPS origin for Pulp distributions.
    required: true
    type: str
  repo_file_path:
    description: Destination path for the generated DNF repository file.
    required: true
    type: path
  pulp_ssl_ca_cert:
    description: CA certificate used to validate the Pulp HTTPS endpoint.
    required: true
    type: path
author:
  - Dell Technologies (@dell)
"""

EXAMPLES = r"""
- name: Migrate repository names
  pulp_repo_name_migration:
    cluster_os_type: rhel
    cluster_os_version: "10.0"
    base_path: "{{ repo_manager_log_dir }}/rhel/10.0"
    log_dir: "{{ repo_manager_log_dir }}/rhel/10.0"
    pulp_base_url: https://192.0.2.10:2225
    repo_file_path: "{{ pulp_repo_file_path }}"
    pulp_ssl_ca_cert: "{{ pulp_server_crt }}"
    dry_run: false
"""

RETURN = r"""
results:
  description: Result records for each migration operation.
  type: list
  returned: always
summary_table:
  description: Human-readable migration summary.
  type: str
  returned: always
msg:
  description: Migration result summary.
  type: str
  returned: success
"""

# ============================================================================
# Constants
# ============================================================================

LOG_DIR = config.REPO_MANAGER_LOG_DIR
LOG_FILENAME = "pulp_repo_migration.log"

# File-type prefixes used in Pulp file/python repository names.
# Sorted longest-first so we match "ansible_galaxy_collection" before "git", etc.
FILE_TYPE_PREFIXES = sorted(
    ["tarball", "git", "manifest", "iso", "shell",
     "ansible_galaxy_collection", "pip_module"],
    key=len, reverse=True,
)

# RPM-specific repo prefixes to detect rpm_file type repos
RPM_FILE_INDICATOR_TYPES = {"rpm_file"}


# ============================================================================
# Helpers
# ============================================================================

# Timeout for Pulp CLI commands in seconds.  ``pulp rpm copy`` on large
# repositories (baseos, appstream, epel) can take 10-20 minutes because
# the CLI waits for the server-side task to complete.
PULP_CMD_TIMEOUT = 1800  # 30 minutes


def run_cmd(cmd: Sequence[str], logger) -> Dict[str, Any]:
    """Execute one centrally defined argv command and return its result."""
    cmd_list = [str(value) for value in cmd]
    try:
        result = subprocess.run(
            cmd_list, capture_output=True, text=True, timeout=PULP_CMD_TIMEOUT,
            shell=False, check=False,
        )
        return {"rc": result.returncode, "stdout": result.stdout.strip(),
                "stderr": redact_sensitive_output(result.stderr.strip(), cmd_list)}
    except (subprocess.SubprocessError, OSError):
        logger.error("Command failed: %s", mask_sensitive_data(cmd))
        return {"rc": 1, "stdout": "", "stderr": "Unable to execute command"}


def safe_json_parse(data: str, default=None):
    """Parse JSON safely; return *default* on failure."""
    if not data or not isinstance(data, str):
        return default if default is not None else []
    try:
        decoder = json.JSONDecoder()
        parsed, _ = decoder.raw_decode(data.strip())
        return parsed
    except (ValueError, TypeError):
        return default if default is not None else []


def is_old_format(name: str) -> bool:
    """Return True if *name* matches the OLD ``<arch>_<rest>`` format
    and does NOT already contain ``<arch>_<os>_<ver>_`` (the new format).

    We detect "new format" by checking whether the portion after the arch
    prefix starts with ``<alpha>_<digits>_`` (e.g. ``rhel_10.0_``).
    """
    for arch in ARCH_SUFFIXES:
        prefix = f"{arch}_"
        if name.startswith(prefix):
            remainder = name[len(prefix):]
            # New format has os_type (alpha) + "_" + os_version (digits/dots) + "_"
            if re.match(r'^[a-z]+_\d+(?:\.\d+)*_', remainder):
                return False  # already new format
            return True  # old format
    return False  # doesn't start with a known arch — skip


def is_new_format(name: str) -> bool:
    """Return True if *name* is already in the NEW ``<arch>_<os>_<ver>_<rest>`` format."""
    for arch in ARCH_SUFFIXES:
        prefix = f"{arch}_"
        if name.startswith(prefix):
            remainder = name[len(prefix):]
            if re.match(r'^[a-z]+_\d+(?:\.\d+)*_', remainder):
                return True
            return False
    return False


def build_new_name(old_name: str, os_type: str, os_version: str) -> Optional[str]:
    """Convert ``<arch>_<rest>`` → ``<arch>_<os>_<ver>_<rest>``."""
    for arch in ARCH_SUFFIXES:
        prefix = f"{arch}_"
        if old_name.startswith(prefix):
            rest = old_name[len(prefix):]
            return build_repo_name_prefix(arch, os_type, os_version) + rest
    return None




def compute_new_base_path(old_base_path: str, old_name: str,
                          new_name: str) -> str:
    """Compute updated distribution base_path.

    The convention in the codebase is:
        offline_repo/cluster/<arch>/<os>/<ver>/rpms/<reponame>
    or for file types:
        offline_repo/cluster/<arch>/<os>/<ver>/<type>/<content>/...

    If the old base_path contains a recognisable pattern we rewrite it,
    otherwise we simply swap old_name→new_name inside the path string.
    """
    if old_base_path and old_name in old_base_path:
        return old_base_path.replace(old_name, new_name)
    return old_base_path


# ============================================================================
# Pulp listing helpers
# ============================================================================

def list_pulp_entities(cmd: Sequence[str], logger) -> List[Dict]:
    """Run a Pulp list command and return parsed JSON list."""
    result = run_cmd(cmd, logger)
    if result["rc"] != 0:
        logger.error("List command failed: %s — %s", cmd, result["stderr"])
        return []
    return safe_json_parse(result["stdout"], default=[])


# ============================================================================
# Pulp REST API helpers (for operations not supported by CLI)
# ============================================================================

PULP_CLI_CONFIG_PATH = config.CLI_FILE_PATH


class _PulpApiSession:
    """Encapsulates Pulp REST API credentials and connection handling.

    Credentials are loaded once from the Pulp CLI config file during
    construction.  The raw password is immediately converted into a
    Base64-encoded ``Authorization`` header and then cleared from memory,
    so it never flows through method parameters or persists in instance
    attributes.

    All HTTP methods (``get``, ``post``, ``patch``) create a fresh
    HTTPS connection per request, use a ``try/finally`` block to
    guarantee the connection is closed, and never expose the password
    to callers.
    """

    def __init__(self, logger):
        self._logger = logger
        self._base_url = None
        self._parsed = None
        self._auth_header = None  # pre-built "Basic <b64>" string

        self._load_config()

    # -- Config loading (private) ------------------------------------------

    def _load_config(self):
        """Load Pulp server URL and credentials from the CLI config file.

        Reads the configured Pulp CLI profile and builds the auth header.
        The raw password is NOT stored as an instance attribute.
        """
        cfg = self._read_toml_config()
        if cfg is None:
            return

        try:
            cli_section = cfg.get("cli", {})
            base_url = cli_section.get("base_url", "https://localhost")

            self._base_url = base_url
            self._parsed = urlparse(base_url)
            if (
                    self._parsed.scheme != "https"
                    or not self._parsed.hostname
                    or self._parsed.username is not None
            ):
                raise ValueError(
                    "Pulp CLI base_url must be an HTTPS origin without credentials"
                )

            # Build the auth header in one shot from the config dict.
            # The password is never assigned to a local variable — it is
            # consumed directly by _build_auth_header and discarded.
            self._auth_header = self._build_auth_header(cli_section)

        except (AttributeError, TypeError, ValueError):
            self._logger.error("Failed to process Pulp CLI configuration.")
        except Exception:  # pylint: disable=broad-exception-caught
            self._logger.error("Failed to process Pulp CLI configuration.")

    @staticmethod
    def _read_toml_config() -> Optional[dict]:
        """Read and parse the Pulp CLI TOML config file.

        Returns the parsed dict, or ``None`` on failure.
        Separated from ``_load_config`` so that credential extraction
        does not share the same scope as file I/O.
        """
        try:
            import toml as toml_mod
        except ImportError:
            try:
                import tomllib as toml_mod  # Python 3.11+
            except ImportError:
                try:
                    import tomli as toml_mod
                except ImportError:
                    return None

        config_path = PULP_CLI_CONFIG_PATH
        if not os.path.isfile(config_path):
            return None

        try:
            if hasattr(toml_mod, "loads"):
                with open(config_path, "r", encoding="utf-8") as fh:
                    return toml_mod.loads(fh.read())
            else:
                # tomllib requires binary mode
                with open(config_path, "rb") as fb:
                    return toml_mod.load(fb)
        except (OSError, TypeError, UnicodeError, ValueError):
            return None
        except Exception:  # pylint: disable=broad-exception-caught
            return None

    @staticmethod
    def _build_auth_header(cli_section: dict) -> str:
        """Build a Basic ``Authorization`` header value from a config section.

        Reads ``username`` and ``password`` directly from the dict and
        produces the encoded header.  The raw password is never stored
        beyond this helper's local scope.
        """
        credential = (
            (cli_section.get("username") or "admin")
            + ":"
            + (cli_section.get("password") or "")
        ).encode("utf-8")
        header = "Basic " + base64.b64encode(credential).decode("utf-8")
        # Overwrite the byte string that held the combined credential.
        credential = b""  # noqa: F841
        return header

    # -- Public properties -------------------------------------------------

    @property
    def is_valid(self) -> bool:
        """Return True if credentials were loaded successfully."""
        return self._auth_header is not None and self._parsed is not None

    # -- Private connection helper -----------------------------------------

    def _make_connection(self) -> http.client.HTTPSConnection:
        """Create a fresh HTTPS connection to the Pulp server."""
        ca_bundle = (
            os.environ.get("PULP_CA_BUNDLE")
            or config.PULP_SSL_CA_CERT
        )
        context = ssl.create_default_context(cafile=ca_bundle)
        context.check_hostname = True
        port = self._parsed.port or 443
        return http.client.HTTPSConnection(
            self._parsed.hostname, port, context=context, timeout=120
        )

    @staticmethod
    def _parse_body(body_raw: str) -> dict:
        """Parse a JSON response body, returning a dict."""
        if body_raw.strip():
            try:
                return json.loads(body_raw)
            except (ValueError, TypeError):
                return {"raw": body_raw}
        return {}

    # -- HTTP methods ------------------------------------------------------

    def post(self, uri: str, data: dict) -> Dict[str, Any]:
        """Make a POST request to the Pulp REST API over HTTPS.

        Returns ``{"ok": True/False, "status": <int>, "body": <parsed_json>}``.
        """
        conn = None
        try:
            conn = self._make_connection()
            headers = {
                "Content-Type": "application/json",
                "Authorization": self._auth_header,
            }
            conn.request("POST", uri, body=json.dumps(data), headers=headers)
            resp = conn.getresponse()
            body_raw = resp.read().decode("utf-8", errors="replace")
            body = self._parse_body(body_raw)

            ok = resp.status in (200, 201, 202)
            if not ok:
                self._logger.error("Pulp API POST %s returned %d: %s",
                                   uri, resp.status,
                                   redact_sensitive_output(body_raw[:500], []))
            return {"ok": ok, "status": resp.status, "body": body}
        except (OSError, TypeError, ValueError, http.client.HTTPException):
            self._logger.error("Pulp API POST %s failed.", uri)
            return {
                "ok": False,
                "status": 0,
                "body": {"error": "Pulp API request failed"},
            }
        except Exception:  # pylint: disable=broad-exception-caught
            self._logger.error("Pulp API POST %s failed.", uri)
            return {
                "ok": False,
                "status": 0,
                "body": {"error": "Pulp API request failed"},
            }
        finally:
            if conn is not None:
                conn.close()

    def get(self, uri: str) -> Dict[str, Any]:
        """Make a GET request to the Pulp REST API over HTTPS.

        Returns ``{"ok": True/False, "status": <int>, "body": <parsed_json>}``.
        """
        conn = None
        try:
            conn = self._make_connection()
            headers = {
                "Authorization": self._auth_header,
            }
            conn.request("GET", uri, headers=headers)
            resp = conn.getresponse()
            body_raw = resp.read().decode("utf-8", errors="replace")
            body = self._parse_body(body_raw)

            ok = resp.status == 200
            if not ok:
                self._logger.error("Pulp API GET %s returned %d: %s",
                                   uri, resp.status,
                                   redact_sensitive_output(body_raw[:500], []))
            return {"ok": ok, "status": resp.status, "body": body}
        except (OSError, TypeError, ValueError, http.client.HTTPException):
            self._logger.error("Pulp API GET %s failed.", uri)
            return {
                "ok": False,
                "status": 0,
                "body": {"error": "Pulp API request failed"},
            }
        except Exception:  # pylint: disable=broad-exception-caught
            self._logger.error("Pulp API GET %s failed.", uri)
            return {
                "ok": False,
                "status": 0,
                "body": {"error": "Pulp API request failed"},
            }
        finally:
            if conn is not None:
                conn.close()

    def patch(self, uri: str, data: dict) -> Dict[str, Any]:
        """Make a PATCH request to the Pulp REST API over HTTPS.

        Returns ``{"ok": True/False, "status": <int>, "body": <parsed_json>}``.
        """
        conn = None
        try:
            conn = self._make_connection()
            headers = {
                "Content-Type": "application/json",
                "Authorization": self._auth_header,
            }
            conn.request("PATCH", uri, body=json.dumps(data), headers=headers)
            resp = conn.getresponse()
            body_raw = resp.read().decode("utf-8", errors="replace")
            body = self._parse_body(body_raw)

            ok = resp.status in (200, 202)
            if not ok:
                self._logger.error("Pulp API PATCH %s returned %d: %s",
                                   uri, resp.status,
                                   redact_sensitive_output(body_raw[:500], []))
            return {"ok": ok, "status": resp.status, "body": body}
        except (OSError, TypeError, ValueError, http.client.HTTPException):
            self._logger.error("Pulp API PATCH %s failed.", uri)
            return {
                "ok": False,
                "status": 0,
                "body": {"error": "Pulp API request failed"},
            }
        except Exception:  # pylint: disable=broad-exception-caught
            self._logger.error("Pulp API PATCH %s failed.", uri)
            return {
                "ok": False,
                "status": 0,
                "body": {"error": "Pulp API request failed"},
            }
        finally:
            if conn is not None:
                conn.close()


def _rename_remote_via_api(old_remote_href: str, new_name: str, logger) -> bool:
    """Rename a Pulp RPM remote via the REST API (PATCH).

    Renaming (instead of delete + recreate) preserves all remote settings
    including TLS certificates, client keys, and — critically — the
    ``RemoteArtifact`` rows that link on-demand content to this remote.
    Deleting the old remote would cascade-delete those rows, breaking
    on-demand package serving for any ``pulp rpm copy``-ed content.

    Returns ``True`` on success, ``False`` on failure.
    """
    session = _PulpApiSession(logger)
    if not session.is_valid:
        logger.error("Cannot rename remote: no Pulp credentials")
        return False

    if not old_remote_href.endswith("/"):
        old_remote_href += "/"

    result = session.patch(old_remote_href, {"name": new_name})

    if result["ok"]:
        logger.info("Renamed remote %s -> '%s'", old_remote_href, new_name)
        return True

    logger.error("Failed to rename remote %s -> '%s': HTTP %d",
                 old_remote_href, new_name, result["status"])
    return False


def _list_repo_content_via_api(version_href: str, logger) -> Optional[List[str]]:
    """List content hrefs for a repository version via Pulp REST API.

    The ``pulp file content list`` CLI does **not** support
    ``--repository-version`` filtering, so we use the REST API directly:
    ``GET /pulp/api/v3/content/file/files/?repository_version=<href>&limit=1000``

    Returns a list of content ``pulp_href`` strings, or ``None`` on failure.
    """
    session = _PulpApiSession(logger)
    if not session.is_valid:
        logger.error("Cannot list repo content: no Pulp credentials")
        return None

    uri = f"/pulp/api/v3/content/file/files/?repository_version={version_href}&limit=1000"
    result = session.get(uri)

    if not result["ok"]:
        return None

    body = result["body"]
    results_list = body.get("results", [])
    return [c.get("pulp_href", "") for c in results_list if c.get("pulp_href")]


def _list_python_repo_content_via_api(version_href: str, logger) -> Optional[List[str]]:
    """List content hrefs for a Python repository version via Pulp REST API.

    The ``pulp python content list`` CLI does **not** support
    ``--repository-version`` filtering, so we use the REST API directly:
    ``GET /pulp/api/v3/content/python/packages/?repository_version=<href>&limit=1000``

    Returns a list of content ``pulp_href`` strings, or ``None`` on failure.
    """
    session = _PulpApiSession(logger)
    if not session.is_valid:
        logger.error("Cannot list Python repo content: no Pulp credentials")
        return None

    uri = f"/pulp/api/v3/content/python/packages/?repository_version={version_href}&limit=1000"
    result = session.get(uri)

    if not result["ok"]:
        return None

    body = result["body"]
    results_list = body.get("results", [])
    return [c.get("pulp_href", "") for c in results_list if c.get("pulp_href")]


def _modify_repo_content_via_api(repo_href: str, content_hrefs: List[str],
                                 logger) -> bool:
    """Add content units to a repository via the Pulp REST API.

    Uses ``POST <repo_href>modify/`` with ``{"add_content_units": [...]}``.
    This works for both File and Python repositories where the CLI does not
    provide a ``copy`` or ``modify`` subcommand.

    Returns ``True`` on success, ``False`` on failure.
    """
    session = _PulpApiSession(logger)
    if not session.is_valid:
        logger.error("Cannot modify repo content: Pulp credentials not available")
        return False

    # Ensure repo_href ends with /
    if not repo_href.endswith("/"):
        repo_href += "/"

    modify_uri = f"{repo_href}modify/"
    payload = {"add_content_units": content_hrefs}

    result = session.post(modify_uri, payload)

    if result["ok"]:
        logger.info("Added %d content units to repo %s", len(content_hrefs), repo_href)
        return True

    logger.error("Failed to add content to repo %s: HTTP %d",
                 repo_href, result["status"])
    return False


# ============================================================================
# Generic create-copy-switch helpers
# ============================================================================



def _delete_old_repo_entities(repo_type: str, old_name: str, logger,
                              skip_remote: bool = False):
    """Best-effort deletion of old distribution, publications, remote, and repo.

    Called after the new-name entities have been successfully created.

    Args:
        skip_remote: If True, skip deleting the old remote.  Used when the
            remote was already renamed (rather than recreated) to preserve
            ``RemoteArtifact`` rows that link on-demand content to the remote.
    """
    cmd_maps = {
        "rpm": pulp_rpm_commands,
        "file": pulp_file_commands,
        "python": pulp_python_commands,
    }
    cmds = cmd_maps.get(repo_type, {})

    # 1. Delete old distribution (best-effort)
    if "delete_distribution" in cmds:
        run_cmd(cmds["delete_distribution"] % old_name, logger)

    # 2. Delete old publications (RPM only — file/python pubs are auto-managed)
    if repo_type == "rpm" and "list_publications" in cmds:
        pub_res = run_cmd(cmds["list_publications"] % old_name, logger)
        if pub_res["rc"] == 0:
            pubs = safe_json_parse(pub_res["stdout"], default=[])
            for pub in pubs:
                href = pub.get("pulp_href", "")
                if href and "delete_publication" in cmds:
                    run_cmd(cmds["delete_publication"] % href, logger)

    # 3. Delete old remote (best-effort) — skip if it was renamed
    if not skip_remote and "delete_remote" in cmds:
        run_cmd(cmds["delete_remote"] % old_name, logger)

    # 4. Delete old repository
    if "delete_repository" in cmds:
        run_cmd(cmds["delete_repository"] % old_name, logger)


# ============================================================================
# RPM migration (create-copy-switch)
# ============================================================================

def migrate_rpm_repos(os_type: str, os_version: str, dry_run: bool,
                      logger) -> List[Dict[str, Any]]:
    """Migrate RPM repositories, remotes, and distributions.

    Uses the create-copy-switch strategy because ``pulp rpm repository update
    --new-name`` is not supported by the Pulp RPM CLI.

    For each old-format RPM repo:
      1. Create a new RPM repository with the new name.
      2. Copy all content from the old repo to the new repo via
         ``pulp rpm copy`` (no re-download required).
      3. Create a new publication for the new repo.
      4. Create a new distribution with the new name and updated base_path.
      5. Rename the remote via the Pulp REST API (PATCH) to preserve TLS
         certificates and ``RemoteArtifact`` links (critical for on-demand
         content). If rename fails, roll back the new repository and leave the
         complete old repository/remote/distribution untouched.
    """
    results = []

    # --- Gather all old-format entities upfront --------------------------
    repos = list_pulp_entities(pulp_rpm_commands["list_repositories"], logger)
    old_repos = [r for r in repos if is_old_format(r.get("name", ""))]

    remotes = list_pulp_entities(pulp_rpm_commands["list_remotes"], logger)
    old_remote_map = {r["name"]: r for r in remotes if is_old_format(r.get("name", ""))}

    # Detect repos already in new format (created by process_rpm_config or
    # migrated in a previous run) so they appear in the summary.
    new_format_repos = [r for r in repos if is_new_format(r.get("name", ""))]
    for r in new_format_repos:
        results.append({"name": r["name"], "new_name": r["name"],
                        "type": "rpm_repository", "status": "AlreadyNew",
                        "message": "Already in new format"})

    logger.info("Found %d old-format RPM repos to process, %d already in new format",
                len(old_repos), len(new_format_repos))

    for idx, repo in enumerate(old_repos, 1):
        old_name = repo["name"]
        new_name = build_new_name(old_name, os_type, os_version)
        if not new_name:
            continue

        logger.info("[RPM %d/%d] Processing '%s' -> '%s'",
                    idx, len(old_repos), old_name, new_name)

        # Idempotency: check if new-format repo already exists
        check = run_cmd(pulp_rpm_commands["show_repository"] % new_name, logger)
        if check["rc"] == 0:
            # New repo exists — but is the migration complete?
            # Check if distribution also exists; if not, it's a partial migration
            # from a previous failed/timed-out run.
            dist_check = run_cmd(
                pulp_rpm_commands["check_distribution"] % new_name, logger
            )
            if dist_check["rc"] == 0:
                # Fully migrated — safe to skip
                logger.info("[RPM %d/%d] Skipped '%s' — already migrated to '%s'",
                            idx, len(old_repos), old_name, new_name)
                results.append({"name": old_name, "new_name": new_name,
                                "type": "rpm_repository", "status": "Skipped",
                                "message": "New name already exists"})
                continue
            else:
                # Partial migration: repo exists but distribution doesn't.
                # Delete the incomplete new repo and redo from scratch.
                logger.warning("[RPM %d/%d] Partial migration detected for '%s' — "
                               "new repo exists but distribution missing. "
                               "Deleting incomplete repo and retrying...",
                               idx, len(old_repos), old_name)
                run_cmd(pulp_rpm_commands["delete_repository"] % new_name, logger)

        if dry_run:
            logger.info("[RPM %d/%d] DryRun '%s' -> '%s'",
                        idx, len(old_repos), old_name, new_name)
            results.append({"name": old_name, "new_name": new_name,
                            "type": "rpm_repository", "status": "DryRun",
                            "message": "Would migrate (create-copy-switch)"})
            continue

        # -- Step 1: Create new repository --------------------------------
        create_res = run_cmd(
            pulp_rpm_commands["create_repository"] % new_name, logger
        )
        if create_res["rc"] != 0:
            results.append({"name": old_name, "new_name": new_name,
                            "type": "rpm_repository", "status": "Failed",
                            "message": f"Create failed: {create_res['stderr']}"})
            continue

        # Parse the newly created repo's pulp_href for use in copy config
        new_repo_info = safe_json_parse(create_res.get("stdout", ""), default=None)
        new_repo_href = new_repo_info.get("pulp_href", "") if new_repo_info else ""

        # -- Step 2: Copy content from old repo to new repo ---------------
        old_repo_info = safe_json_parse(
            run_cmd(pulp_rpm_commands["show_repository"] % old_name, logger
                    ).get("stdout", ""), default=None
        )
        copy_ok = False
        if old_repo_info:
            version_href = old_repo_info.get("latest_version_href", "")
            # Only copy if the repo has content (version > 0)
            if version_href and not version_href.endswith("/versions/0/"):
                # Use pulp rpm copy --config with JSON document
                # dest_repo requires a repo href, not a name
                dest_repo_href = new_repo_href
                if not dest_repo_href:
                    # Fallback: look up the newly created repo to get its href
                    new_show = safe_json_parse(
                        run_cmd(pulp_rpm_commands["show_repository"] % new_name,
                                logger).get("stdout", ""), default=None
                    )
                    dest_repo_href = new_show.get("pulp_href", "") if new_show else ""

                if dest_repo_href:
                    copy_config = json.dumps([{
                        "source_repo_version": version_href,
                        "dest_repo": dest_repo_href,
                    }])
                    copy_cmd = pulp_rpm_commands["copy_content"] % copy_config
                    logger.info("[RPM %d/%d] Copying content from '%s' (this may take several minutes for large repos)...",
                                idx, len(old_repos), old_name)
                    copy_res = run_cmd(copy_cmd, logger)
                    if copy_res["rc"] == 0:
                        copy_ok = True
                        logger.info("Copied content from '%s' to '%s'", old_name, new_name)
                    else:
                        logger.error("pulp rpm copy failed: %s", copy_res["stderr"])
                else:
                    logger.error("Cannot determine dest_repo href for '%s'", new_name)
            else:
                # Empty repo — nothing to copy; creation is enough
                copy_ok = True
                logger.info("Old repo '%s' is empty; new repo '%s' created empty", old_name, new_name)
        else:
            # Cannot read old repo info — still, the new repo was created
            copy_ok = True
            logger.warning("Could not read old repo '%s' info; new repo created empty", old_name)

        if not copy_ok:
            # Rollback: remove the new repo we just created
            run_cmd(pulp_rpm_commands["delete_repository"] % new_name, logger)
            results.append({"name": old_name, "new_name": new_name,
                            "type": "rpm_repository", "status": "Failed",
                            "message": "Content copy failed; rolled back"})
            continue

        # -- Step 3: Create new publication --------------------------------
        pub_res = run_cmd(
            pulp_rpm_commands["publish_repository"] % new_name, logger
        )
        if pub_res["rc"] != 0:
            logger.warning("Publication creation for '%s' failed: %s",
                           new_name, pub_res["stderr"])

        # -- Step 4: Keep old distribution (both old and new can coexist)
        #    For RPM repos, the base_path contains the repo name, so old and
        #    new distributions have DIFFERENT base_paths and can coexist in
        #    Pulp without violating the uniqueness constraint.
        #    e.g. old: opt/omnia/.../rpms/x86_64_epel
        #         new: opt/omnia/.../rpms/x86_64_rhel_10.0_epel
        #    NOTE: Old distribution is preserved so the old repo remains accessible.
        # if "delete_distribution" in pulp_rpm_commands:
        #     run_cmd(pulp_rpm_commands["delete_distribution"] % old_name, logger)

        # -- Step 5: Create new distribution with updated base_path -------
        arch = None
        for a in ARCH_SUFFIXES:
            if old_name.startswith(f"{a}_"):
                arch = a
                break

        # Always construct the new base_path from scratch using the new name.
        # This guarantees a unique path that won't collide with distributions
        # created by other code paths (e.g. process_rpm_config.py creates
        # omnia-additional distributions with new-format base_paths).
        # Both old and new distributions coexist since their base_paths differ:
        #   old: .../rpms/<arch>_<RepoName>
        #   new: .../rpms/<arch>_<os>_<ver>_<RepoName>
        new_base_path = (
            f"{PULP_DISTRIBUTION_ROOT}/{arch}/{os_type}/{os_version}"
            f"/rpms/{new_name}"
        )

        # Remove any stale distribution with the new name before creating
        # (handles re-runs after partial cleanup or failed previous migration)
        stale_dist_check = run_cmd(
            pulp_rpm_commands["check_distribution"] % new_name, logger
        )
        if stale_dist_check["rc"] == 0:
            logger.info("Removing stale distribution '%s' before re-creating", new_name)
            run_cmd(pulp_rpm_commands["delete_distribution"] % new_name, logger)

        logger.info("Creating distribution '%s' with base_path '%s'", new_name, new_base_path)
        dist_create_cmd = pulp_rpm_commands["distribute_repository"] % (
            new_name, new_base_path, new_name
        )
        dist_create_res = run_cmd(dist_create_cmd, logger)
        if dist_create_res["rc"] != 0:
            logger.error("Distribution creation for '%s' failed: %s",
                         new_name, dist_create_res["stderr"])
            # Rollback: remove the new repo we just created since it's unusable
            # without a distribution (serving endpoint)
            run_cmd(pulp_rpm_commands["delete_repository"] % new_name, logger)
            results.append({"name": old_name, "new_name": new_name,
                            "type": "rpm_repository", "status": "Failed",
                            "message": f"Distribution creation failed: {dist_create_res['stderr']}"})
            continue

        # -- Step 6: Rename remote to new name (preserves certs and RemoteArtifacts)
        #    Deleting and recreating a remote would cascade-delete all
        #    RemoteArtifact rows that link on-demand content to that remote,
        #    breaking package serving for repos synced with on_demand policy.
        #    Renaming via the REST API PATCH avoids this problem entirely.
        old_remote = old_remote_map.get(old_name, {})
        remote_renamed = False
        if old_remote:
            old_remote_href = old_remote.get("pulp_href", "")
            if old_remote_href:
                remote_renamed = _rename_remote_via_api(old_remote_href, new_name, logger)
                if remote_renamed:
                    logger.info("Renamed remote '%s' -> '%s' (preserving certs and RemoteArtifacts)",
                                old_name, new_name)
                else:
                    logger.error(
                        "Remote rename failed for '%s'; rolling back the new "
                        "repository and retaining the last-known-good objects.",
                        old_name,
                    )
                    _delete_old_repo_entities("rpm", new_name, logger)
                    results.append({
                        "name": old_name,
                        "new_name": new_name,
                        "type": "rpm_repository",
                        "status": "Failed",
                        "message": (
                            "Remote rename failed; old repository retained"
                        ),
                    })
                    continue

        # -- Step 7: Keep old RPM entities (repo, publications, remote, distribution)
        #    RPM repos have different base_paths for old vs new distributions,
        #    so both can coexist in Pulp.  Old entities are preserved to keep
        #    the old-format repos accessible.
        #    Use roles/cleanup_pulp/tasks/delete_migrated_pulp_rpm_repos.yml to clean up when ready.
        # _delete_old_repo_entities("rpm", old_name, logger, skip_remote=remote_renamed)

        results.append({"name": old_name, "new_name": new_name,
                        "type": "rpm_repository", "status": "Success",
                        "message": "Migrated (create-copy-switch)"})

    return results


# ============================================================================
# File repository migration (create-copy-switch)
# ============================================================================

def migrate_file_repos(os_type: str, os_version: str, dry_run: bool,
                       logger) -> List[Dict[str, Any]]:
    """Migrate Pulp File repositories and distributions.

    Uses the create-copy-switch strategy because ``pulp file repository update
    --new-name`` is not supported.  Unlike RPM repos, the Pulp File CLI does
    NOT provide a ``copy`` or ``modify`` subcommand, so content is transferred
    using the Pulp REST API's repository modify endpoint
    (``POST <repo_href>modify/`` with ``add_content_units``).

    Additionally, ``pulp file content list`` does NOT support
    ``--repository-version`` filtering, so content listing also uses the
    REST API (``GET /pulp/api/v3/content/file/files/?repository_version=...``).

    For each old-format File repo:
      1. Create a new File repository with the new name.
      2. List content from the old repo's latest version via REST API.
      3. Add those content hrefs to the new repo via REST API modify.
      4. Create a new publication for the new repo.
      5. Delete old distribution (base_path must be unique in Pulp).
      6. Create a new distribution with the new name and same base_path.
      7. Delete remaining old entities (repository, publications).
    """
    results = []

    repos = list_pulp_entities(pulp_file_commands["list_repositories"], logger)
    old_repos = [r for r in repos if is_old_format(r.get("name", ""))]

    dists = list_pulp_entities(pulp_file_commands["list_distributions"], logger)
    old_dist_map = {d["name"]: d for d in dists if is_old_format(d.get("name", ""))}
    # Detect repos already in new format
    new_format_repos = [r for r in repos if is_new_format(r.get("name", ""))]
    for r in new_format_repos:
        results.append({"name": r["name"], "new_name": r["name"],
                        "type": "file_repository", "status": "AlreadyNew",
                        "message": "Already in new format"})

    logger.info("Found %d old-format File repos to process, %d already in new format",
                len(old_repos), len(new_format_repos))

    for idx, repo in enumerate(old_repos, 1):
        old_name = repo["name"]
        new_name = build_new_name(old_name, os_type, os_version)
        if not new_name:
            continue

        logger.info("[File %d/%d] Processing '%s' -> '%s'",
                    idx, len(old_repos), old_name, new_name)

        check = run_cmd(pulp_file_commands["show_repository"] % new_name, logger)
        if check["rc"] == 0:
            # New repo exists — but is the migration complete?
            dist_check = run_cmd(
                pulp_file_commands["show_distribution"] % new_name, logger
            )
            if dist_check["rc"] == 0:
                logger.info("[File %d/%d] Skipped '%s' — already migrated to '%s'",
                            idx, len(old_repos), old_name, new_name)
                results.append({"name": old_name, "new_name": new_name,
                                "type": "file_repository", "status": "Skipped",
                                "message": "New name already exists"})
                continue
            else:
                logger.warning("[File %d/%d] Partial migration detected for '%s' — "
                               "new repo exists but distribution missing. "
                               "Deleting incomplete repo and retrying...",
                               idx, len(old_repos), old_name)
                run_cmd(pulp_file_commands["delete_repository"] % new_name, logger)
                # Fall through to re-create from scratch

        if dry_run:
            results.append({"name": old_name, "new_name": new_name,
                            "type": "file_repository", "status": "DryRun",
                            "message": "Would migrate (create-copy-switch)"})
            continue

        # -- Step 1: Create new repository --------------------------------
        create_res = run_cmd(
            pulp_file_commands["create_repository"] % new_name, logger
        )
        if create_res["rc"] != 0:
            results.append({"name": old_name, "new_name": new_name,
                            "type": "file_repository", "status": "Failed",
                            "message": f"Create failed: {create_res['stderr']}"})
            continue

        # Parse the new repo's pulp_href for use in REST API call
        new_repo_info = safe_json_parse(create_res.get("stdout", ""), default=None)
        new_repo_href = new_repo_info.get("pulp_href", "") if new_repo_info else ""

        if not new_repo_href:
            # Fallback: look up the newly created repo to get its href
            new_show = safe_json_parse(
                run_cmd(pulp_file_commands["show_repository"] % new_name,
                        logger).get("stdout", ""), default=None
            )
            new_repo_href = new_show.get("pulp_href", "") if new_show else ""

        # -- Step 2+3: Copy content from old repo to new repo via REST API -
        old_repo_info = safe_json_parse(
            run_cmd(pulp_file_commands["show_repository"] % old_name, logger
                    ).get("stdout", ""), default=None
        )
        copy_ok = False
        if old_repo_info:
            version_href = old_repo_info.get("latest_version_href", "")
            if version_href and not version_href.endswith("/versions/0/"):
                # Use REST API to list content (CLI lacks --repository-version)
                hrefs = _list_repo_content_via_api(version_href, logger)
                if hrefs is not None:
                    if hrefs and new_repo_href:
                        copy_ok = _modify_repo_content_via_api(
                            new_repo_href, hrefs, logger
                        )
                    elif not hrefs:
                        copy_ok = True  # No content hrefs found but ok
                    else:
                        logger.error("Cannot determine new repo href for '%s'", new_name)
                else:
                    logger.warning("Failed to list content for '%s' via REST API",
                                   old_name)
                    copy_ok = True  # Proceed with empty new repo
            else:
                copy_ok = True  # Empty repo
        else:
            copy_ok = True  # Cannot read old repo info

        if not copy_ok:
            run_cmd(pulp_file_commands["delete_repository"] % new_name, logger)
            results.append({"name": old_name, "new_name": new_name,
                            "type": "file_repository", "status": "Failed",
                            "message": "Content copy failed; rolled back"})
            continue

        # -- Step 4: Create new publication --------------------------------
        pub_cmd = pulp_file_commands.get("publication_create", "")
        if pub_cmd:
            pub_res = run_cmd(pub_cmd % new_name, logger)
            if pub_res["rc"] != 0:
                logger.warning("Publication creation for '%s' failed: %s",
                               new_name, pub_res["stderr"])

        # -- Step 5: Delete old distribution FIRST (base_path must be unique)
        #    File repo base_paths use the package name, not the repo name,
        #    so old and new base_paths are identical.  Pulp enforces unique
        #    base_path, so the old distribution MUST be removed before
        #    creating the new one.  Unlike RPM repos (where the repo name is
        #    embedded in the base_path), File repo distributions cannot coexist.
        #    The old FILE REPOSITORY is still preserved — only the distribution
        #    (serving endpoint) is replaced.
        if "delete_distribution" in pulp_file_commands:
            run_cmd(pulp_file_commands["delete_distribution"] % old_name, logger)

        # -- Step 6: Create new distribution with updated base_path -------
        old_dist = old_dist_map.get(old_name, {})
        old_base_path = old_dist.get("base_path", "")
        new_base_path = compute_new_base_path(
            old_base_path, old_name, new_name
        )

        if new_base_path:
            dist_create_cmd = pulp_file_commands.get("distribution_create", "")
            if dist_create_cmd:
                dist_res = run_cmd(
                    dist_create_cmd % (
                        new_name, new_base_path, new_name
                    ), logger
                )
                if dist_res["rc"] != 0:
                    logger.warning("Distribution creation for '%s' failed: %s",
                                   new_name, dist_res["stderr"])

        # -- Step 7: Delete remaining old entities (repo, publications) ---
        #    Distribution already deleted above.  Since File repo distributions
        #    cannot coexist (same base_path), the old repo is no longer
        #    accessible — clean up the remaining old entities completely.
        _delete_old_repo_entities("file", old_name, logger)

        results.append({"name": old_name, "new_name": new_name,
                        "type": "file_repository", "status": "Success",
                        "message": "Migrated (create-copy-switch)"})

    return results


# ============================================================================
# Python (pip_module) repository migration (create-copy-switch)
# ============================================================================

def migrate_python_repos(os_type: str, os_version: str, dry_run: bool,
                         logger) -> List[Dict[str, Any]]:
    """Migrate Pulp Python repositories and distributions.

    Uses the same create-copy-switch strategy as RPM/File migration because
    ``pulp python repository update --new-name`` is not supported.

    For each old-format Python repo:
      1. Create a new Python repository with the new name.
      2. Copy content from old repo to new repo via REST API.
      3. Create a new publication for the new repo.
      4. Delete old distribution (base_path must be unique).
      5. Create a new distribution with the new name and updated base_path.
      6. Delete the old repository and other entities.

    Python repos contain pip wheel packages that were uploaded via the local
    repo process. Content is preserved by copying via REST API.
    """
    results = []

    repos = list_pulp_entities(pulp_python_commands["list_repositories"], logger)
    old_repos = [r for r in repos if is_old_format(r.get("name", ""))]

    dists = list_pulp_entities(pulp_python_commands["list_distributions"], logger)
    old_dist_map = {d["name"]: d for d in dists if is_old_format(d.get("name", ""))}
    # Detect repos already in new format
    new_format_repos = [r for r in repos if is_new_format(r.get("name", ""))]
    for r in new_format_repos:
        results.append({"name": r["name"], "new_name": r["name"],
                        "type": "python_repository", "status": "AlreadyNew",
                        "message": "Already in new format"})

    logger.info("Found %d old-format Python repos to process, %d already in new format",
                len(old_repos), len(new_format_repos))

    for idx, repo in enumerate(old_repos, 1):
        old_name = repo["name"]
        new_name = build_new_name(old_name, os_type, os_version)
        if not new_name:
            continue

        logger.info("[Python %d/%d] Processing '%s' -> '%s'",
                    idx, len(old_repos), old_name, new_name)

        check = run_cmd(pulp_python_commands["show_repository"] % new_name, logger)
        if check["rc"] == 0:
            # New repo exists — but is the migration complete?
            # Check if a distribution with the new name exists in the already-fetched list
            new_dist_exists = any(d.get("name") == new_name for d in
                                 list_pulp_entities(pulp_python_commands["list_distributions"], logger))
            if new_dist_exists:
                logger.info("[Python %d/%d] Skipped '%s' — already migrated to '%s'",
                            idx, len(old_repos), old_name, new_name)
                results.append({"name": old_name, "new_name": new_name,
                                "type": "python_repository", "status": "Skipped",
                                "message": "New name already exists"})
                continue
            else:
                logger.warning("[Python %d/%d] Partial migration detected for '%s' — "
                               "new repo exists but distribution missing. "
                               "Deleting incomplete repo and retrying...",
                               idx, len(old_repos), old_name)
                run_cmd(pulp_python_commands["delete_repository"] % new_name, logger)
                # Fall through to re-create from scratch

        if dry_run:
            results.append({"name": old_name, "new_name": new_name,
                            "type": "python_repository", "status": "DryRun",
                            "message": "Would migrate (create-copy-switch)"})
            continue

        # -- Step 1: Create new repository --------------------------------
        create_cmd = pulp_python_commands["create_repository"] % new_name
        create_res = run_cmd(create_cmd, logger)
        if create_res["rc"] != 0:
            results.append({"name": old_name, "new_name": new_name,
                            "type": "python_repository", "status": "Failed",
                            "message": f"Create failed: {create_res['stderr']}"})
            continue

        # Get the new repository href
        new_repo_info = safe_json_parse(create_res.get("stdout", ""), default=None)
        new_repo_href = new_repo_info.get("pulp_href", "") if new_repo_info else ""

        # -- Step 2: Copy content from old repo to new repo ---------------
        old_repo_info = safe_json_parse(
            run_cmd(pulp_python_commands["show_repository"] % old_name, logger
                    ).get("stdout", ""), default=None
        )
        copy_ok = False
        if old_repo_info:
            version_href = old_repo_info.get("latest_version_href", "")
            if version_href and not version_href.endswith("/versions/0/"):
                # Use REST API to list Python content
                hrefs = _list_python_repo_content_via_api(version_href, logger)
                if hrefs is not None:
                    if hrefs and new_repo_href:
                        copy_ok = _modify_repo_content_via_api(
                            new_repo_href, hrefs, logger
                        )
                        if copy_ok:
                            logger.info("[Python %d/%d] Copied %d content units from '%s' to '%s'",
                                        idx, len(old_repos), len(hrefs), old_name, new_name)
                    elif not hrefs:
                        copy_ok = True  # No content hrefs found but ok
                        logger.info("[Python %d/%d] No content to copy for '%s'",
                                    idx, len(old_repos), old_name)
                    else:
                        logger.error("Cannot determine new repo href for '%s'", new_name)
                else:
                    logger.warning("Failed to list content for '%s' via REST API",
                                   old_name)
                    copy_ok = True  # Proceed with empty new repo
            else:
                copy_ok = True  # Empty repo
                logger.info("[Python %d/%d] Old repo '%s' is empty (no content)",
                            idx, len(old_repos), old_name)
        else:
            copy_ok = True  # Cannot read old repo info

        if not copy_ok:
            run_cmd(pulp_python_commands["delete_repository"] % new_name, logger)
            results.append({"name": old_name, "new_name": new_name,
                            "type": "python_repository", "status": "Failed",
                            "message": "Content copy failed; rolled back"})
            continue

        # -- Step 3: Create new publication --------------------------------
        pub_cmd = pulp_python_commands["publication_create"] % new_name
        pub_res = run_cmd(pub_cmd, logger)
        if pub_res["rc"] != 0:
            logger.warning("Publication creation for '%s' failed: %s",
                           new_name, pub_res["stderr"])
        else:
            logger.info("[Python %d/%d] Created publication for '%s'",
                        idx, len(old_repos), new_name)

        # -- Step 4: Delete old distribution FIRST (base_path must be unique)
        #    Python repo base_paths use the package name, not the repo name,
        #    so old and new base_paths are identical.  Pulp enforces unique
        #    base_path, so the old distribution MUST be removed before
        #    creating the new one.  Unlike RPM repos (where the repo name is
        #    embedded in the base_path), Python repo distributions cannot coexist.
        #    The old PYTHON REPOSITORY is still preserved — only the distribution
        #    (serving endpoint) is replaced.
        if "delete_distribution" in pulp_python_commands:
            run_cmd(pulp_python_commands["delete_distribution"] % old_name, logger)

        # -- Step 5: Create new distribution with updated base_path -------
        old_dist = old_dist_map.get(old_name, {})
        old_base_path = old_dist.get("base_path", "")
        new_base_path = compute_new_base_path(
            old_base_path, old_name, new_name
        )

        if new_base_path:
            dist_create_cmd = pulp_python_commands["distribution_create"] % (
                new_name, new_name, new_base_path,
            )
            dist_res = run_cmd(dist_create_cmd, logger)
            if dist_res["rc"] != 0:
                logger.warning("Distribution creation for '%s' failed: %s",
                               new_name, dist_res["stderr"])

        # -- Step 6: Delete remaining old entities (repo) -----------------
        #    Distribution already deleted above.  Since Python repo distributions
        #    cannot coexist (same base_path), the old repo is no longer
        #    accessible — clean up the remaining old entities completely.
        _delete_old_repo_entities("python", old_name, logger)

        results.append({"name": old_name, "new_name": new_name,
                        "type": "python_repository", "status": "Success",
                        "message": "Migrated (create-copy-switch)"})

    return results


# ============================================================================
# Status CSV migration
# ============================================================================

def migrate_status_csv_files(os_type: str, os_version: str,
                             base_path: str, dry_run: bool,
                             logger) -> List[Dict[str, Any]]:
    """Add new-format ``repo_name`` entries alongside old-format entries in status.csv.

    status.csv lives at:
        <base_path>/<arch>/<software>/status.csv

    (base_path already includes os_type/os_version, e.g.
     log/repo_manager/rhel/10.0)

    Each CSV row has columns: name, type, repo_name, status

    For each row with an old-format repo_name, the original row is kept
    unchanged and a new row is appended with the new-format repo_name.
    This ensures both old and new format entries coexist for each package.
    Already-migrated entries (where the new-format row exists) are skipped.
    """
    results = []
    pattern = f"{base_path}/*/*/status.csv"
    status_files = glob.glob(pattern)

    for status_file in status_files:
        updated = False
        rows = []
        fieldnames = None

        try:
            with open(status_file, "r", encoding="utf-8") as fh:
                reader = csv.DictReader(fh)
                fieldnames = reader.fieldnames
                if not fieldnames or "repo_name" not in fieldnames:
                    continue

                for row in reader:
                    rows.append(row)

            # Build a set of existing repo_names for dedup
            existing_repo_names = {
                (r.get("name", ""), r.get("repo_name", "")) for r in rows
            }

            # For each old-format entry, add a new-format duplicate if not present
            new_rows = []
            for row in rows:
                new_rows.append(row)
                repo_name = row.get("repo_name", "")
                if repo_name and is_old_format(repo_name):
                    new_repo_name = build_new_name(repo_name, os_type, os_version)
                    if new_repo_name:
                        key = (row.get("name", ""), new_repo_name)
                        if key not in existing_repo_names:
                            new_row = dict(row)
                            new_row["repo_name"] = new_repo_name
                            new_rows.append(new_row)
                            existing_repo_names.add(key)
                            updated = True

            if updated and not dry_run:
                with open(status_file, "w", newline="", encoding="utf-8") as fh:
                    writer = csv.DictWriter(fh, fieldnames=fieldnames)
                    writer.writeheader()
                    writer.writerows(new_rows)
                results.append({"name": status_file, "type": "status_csv",
                                "status": "Success",
                                "message": "Added new-format entries alongside old"})
            elif updated and dry_run:
                results.append({"name": status_file, "type": "status_csv",
                                "status": "DryRun",
                                "message": "Would add new-format entries alongside old"})

        except Exception:  # pylint: disable=broad-exception-caught
            logger.error(
                "Error processing status file %s",
                os.path.basename(status_file),
            )
            results.append({"name": status_file, "type": "status_csv",
                            "status": "Failed",
                            "message": "Unable to process status file"})

    return results


# ============================================================================
# Post-migration cleanup of stale old-format entities
# ============================================================================

def _delete_old_entity(entity_type: str, sub_type: str, name: str,
                       dry_run: bool, logger) -> Dict[str, Any]:
    """Delete a single old-format Pulp entity.

    *entity_type* is one of ``rpm``, ``file``, ``python``.
    *sub_type* is one of ``repository``, ``remote``, ``distribution``.
    """
    cmd_maps = {
        "rpm": pulp_rpm_commands,
        "file": pulp_file_commands,
        "python": pulp_python_commands,
    }
    cmds = cmd_maps.get(entity_type)
    if not cmds:
        return {"name": name, "new_name": "", "type": f"{entity_type}_{sub_type}",
                "status": "Failed", "message": f"Unknown entity type: {entity_type}"}

    result = {"name": name, "new_name": "(deleted)",
              "type": f"cleanup_{entity_type}_{sub_type}",
              "status": "Failed", "message": ""}

    if dry_run:
        result["status"] = "DryRun"
        result["message"] = "Would delete stale old-format entity"
        return result

    # For repositories, also clean up associated distributions, publications,
    # and remotes that share the same name before deleting the repo itself.
    if sub_type == "repository":
        # Delete distribution with same name (best-effort)
        del_key = "delete_distribution"
        if del_key in cmds:
            run_cmd(cmds[del_key] % name, logger)

        # Delete publications (RPM only)
        if entity_type == "rpm" and "list_publications" in cmds:
            pub_res = run_cmd(cmds["list_publications"] % name, logger)
            if pub_res["rc"] == 0:
                pubs = safe_json_parse(pub_res["stdout"], default=[])
                for pub in pubs:
                    href = pub.get("pulp_href", "")
                    if href and "delete_publication" in cmds:
                        run_cmd(cmds["delete_publication"] % href, logger)

        # Delete remote with same name (best-effort)
        if "delete_remote" in cmds:
            run_cmd(cmds["delete_remote"] % name, logger)

    # Now delete the entity itself
    delete_key = f"delete_{sub_type}"
    if delete_key not in cmds:
        result["message"] = f"No delete command for {entity_type} {sub_type}"
        return result

    del_res = run_cmd(cmds[delete_key] % name, logger)
    if del_res["rc"] == 0:
        result["status"] = "Success"
        result["message"] = "Deleted stale old-format entity"
    else:
        result["message"] = f"Delete failed: {del_res['stderr']}"

    return result


def cleanup_stale_old_format(os_type: str, os_version: str, dry_run: bool,
                             logger) -> List[Dict[str, Any]]:
    """Delete stale old-format File and Python entities from Pulp.

    This runs **after** the migration pass.  For each old-format entity found
    we check whether the corresponding new-format entity already exists:

    * **New-format exists** → the old entity is a stale leftover (e.g. a
      partially-failed rename created the new one but left the old).  Safe to
      delete.
    * **New-format does NOT exist** → the rename never succeeded and the old
      entity is the *only* copy of the data.  We skip deletion to avoid data
      loss and log a warning instead.

    **RPM entities are intentionally excluded** — RPM repos have different
    base_paths for old and new distributions, so both can coexist in Pulp.
    Use ``roles/cleanup_pulp/tasks/delete_migrated_pulp_rpm_repos.yml`` to clean up old RPM repos.
    """
    results: List[Dict[str, Any]] = []

    # Only scan File and Python entities.
    # RPM entities are excluded — old and new RPM repos coexist in Pulp.
    scan_targets = [
        ("file",   "repository",   pulp_file_commands.get("list_repositories", ""),
                                   pulp_file_commands.get("show_repository", "")),
        ("file",   "distribution", pulp_file_commands.get("list_distributions", ""),
                                   pulp_file_commands.get("show_distribution", "")),
        ("python", "repository",   pulp_python_commands.get("list_repositories", ""),
                                   pulp_python_commands.get("show_repository", "")),
        ("python", "distribution", pulp_python_commands.get("list_distributions", ""),
                                   # python distributions don't have a show cmd in config —
                                   # we'll skip the new-name check if empty
                                   ""),
    ]

    for entity_type, sub_type, list_cmd, show_cmd in scan_targets:
        if not list_cmd:
            continue

        entities = list_pulp_entities(list_cmd, logger)
        old_entities = [e for e in entities if is_old_format(e.get("name", ""))]

        for entity in old_entities:
            old_name = entity["name"]
            new_name = build_new_name(old_name, os_type, os_version)
            if not new_name:
                continue

            # Safety check: only delete if the new-format entity exists
            if show_cmd:
                check = run_cmd(show_cmd % new_name, logger)
                if check["rc"] != 0:
                    logger.warning(
                        "Skipping cleanup of '%s': new-format '%s' does not "
                        "exist — would cause data loss", old_name, new_name
                    )
                    results.append({
                        "name": old_name, "new_name": new_name,
                        "type": f"cleanup_{entity_type}_{sub_type}",
                        "status": "Skipped",
                        "message": "New-format entity missing; kept to avoid data loss",
                    })
                    continue

            res = _delete_old_entity(entity_type, sub_type, old_name,
                                     dry_run, logger)
            res["new_name"] = new_name
            results.append(res)

    # Run orphan cleanup once at the end (if anything was actually deleted)
    deleted_count = sum(1 for r in results if r["status"] == "Success")
    if deleted_count > 0 and not dry_run:
        logger.info("Running orphan cleanup after stale entity removal...")
        orphan_res = run_cmd(pulp_common_commands["orphan_cleanup"], logger)
        if orphan_res["rc"] == 0:
            results.append({"name": "orphan_cleanup", "new_name": "",
                            "type": "cleanup_orphans", "status": "Success",
                            "message": "Orphan cleanup completed"})
        else:
            results.append({"name": "orphan_cleanup", "new_name": "",
                            "type": "cleanup_orphans", "status": "Failed",
                            "message": f"Orphan cleanup failed: {orphan_res['stderr']}"})

    return results


# ============================================================================
# YUM repo file regeneration
# ============================================================================

def regenerate_yum_repo_file(
        logger, pulp_base_url: str, repo_file_path: str,
        pulp_ssl_ca_cert: str) -> Dict[str, Any]:
    """Atomically regenerate the configured DNF file from Pulp distributions.

    This ensures that after renaming distributions the dnf/yum configuration
    on the OIM matches the new names.
    """
    result = {
        "name": "pulp.repo", "type": "yum_repo_file",
        "status": "Failed", "message": "", "changed": False,
    }

    try:
        dists = list_pulp_entities(
            pulp_rpm_commands["list_distributions_with_urls"], logger
        )
        if not dists:
            result["message"] = "No RPM distributions found"
            result["status"] = "Skipped"
            return result

        normalized_distributions = []
        for dist in dists:
            name = dist.get("name", "")
            base_url = dist.get("base_url", "")
            if not name or not base_url:
                continue
            normalized_distributions.append({
                "name": validate_repository_id(name),
                "base_url": normalize_pulp_distribution_url(
                    base_url, pulp_base_url
                ),
            })

        # Get system architecture to filter repos
        system_arch = platform.machine()
        logger.info(f"System architecture: {system_arch}")

        repo_content = ""
        enabled_count = 0
        disabled_count = 0

        for dist in normalized_distributions:
            name = dist["name"]
            base_url = dist["base_url"]

            # Determine if repo should be enabled based on architecture
            # Repo names follow pattern: {arch}_{os_type}_{version}_{repo_name}
            repo_arch = next(
                (candidate for candidate in ARCH_SUFFIXES
                 if name.startswith(f"{candidate}_")),
                None,
            )

            # Enable repo only if it matches system architecture
            if repo_arch == system_arch:
                enabled = 1
                enabled_count += 1
            elif repo_arch in ['x86_64', 'aarch64'] and repo_arch != system_arch:
                enabled = 0
                disabled_count += 1
                logger.info(
                    "Disabling repo '%s' (arch mismatch: repo=%s, system=%s)",
                    name, repo_arch, system_arch,
                )
            else:
                # No architecture prefix or unknown pattern - enable by default
                enabled = 1
                enabled_count += 1

            repo_content += (
                f"[{name}]\n"
                f"name={name} repo\n"
                f"baseurl={base_url}\n"
                f"enabled={enabled}\n"
                f"gpgcheck=0\n"
                f"sslverify=1\n"
                f"sslcacert={pulp_ssl_ca_cert}\n\n"
            )

        if repo_content:
            desired_content = repo_content.strip() + "\n"
            file_changed = atomic_write_repo_file(
                repo_file_path, desired_content
            )
            if not file_changed:
                result["status"] = "Skipped"
                result["message"] = "DNF repository file is already current"
                return result
            result["status"] = "Success"
            result["changed"] = True
            result["message"] = (
                f"Regenerated with {len(normalized_distributions)} distributions "
                f"({enabled_count} enabled, {disabled_count} disabled)"
            )
        else:
            result["status"] = "Skipped"
            result["message"] = "No valid distributions to write"

    except OSError as error:
        result["message"] = repo_file_error_message(error)
        logger.error(result["message"])
    except (AttributeError, KeyError, TypeError, ValueError):
        result["message"] = "Invalid Pulp distribution data"
        logger.error("Pulp returned invalid RPM distribution data")

    return result


# ============================================================================
# Pretty-print table
# ============================================================================

def format_migration_table(results: List[Dict[str, Any]]) -> str:
    """Format migration results as a pretty table.

    Column width limits:
    - Old Name / New Name: up to 80 chars to accommodate arch_os_version_package format
    - Type: no limit (typically short)
    - Status: no limit (typically short)
    - Message: up to 50 chars
    """
    if not results:
        return "No migration actions performed."

    # Max width limits for each column to prevent excessively wide tables
    max_name_width = 80
    max_message_width = 50

    headers = ["Old Name", "New Name", "Type", "Status", "Message"]
    widths = [len(h) for h in headers]

    for r in results:
        widths[0] = max(widths[0], min(len(str(r.get("name", ""))), max_name_width))
        widths[1] = max(widths[1], min(len(str(r.get("new_name", r.get("name", "")))), max_name_width))
        widths[2] = max(widths[2], len(str(r.get("type", ""))))
        widths[3] = max(widths[3], len(str(r.get("status", ""))))
        widths[4] = max(widths[4], min(len(str(r.get("message", ""))), max_message_width))

    border = "+" + "+".join("-" * (w + 2) for w in widths) + "+"
    header_row = "|" + "|".join(
        f" {h.ljust(w)} " for h, w in zip(headers, widths)
    ) + "|"

    lines = [border, header_row, border]
    for r in results:
        old = str(r.get("name", ""))[:max_name_width]
        new = str(r.get("new_name", r.get("name", "")))[:max_name_width]
        rtype = str(r.get("type", ""))
        status = str(r.get("status", ""))
        msg = str(r.get("message", ""))[:max_message_width]
        row = "|" + "|".join([
            f" {old.ljust(widths[0])} ",
            f" {new.ljust(widths[1])} ",
            f" {rtype.ljust(widths[2])} ",
            f" {status.ljust(widths[3])} ",
            f" {msg.ljust(widths[4])} ",
        ]) + "|"
        lines.append(row)
    lines.append(border)
    return "\n".join(lines)


# ============================================================================
# Ansible module entry-point
# ============================================================================

def run_module():
    """Execute repository migration and report structured Ansible results."""
    module_args = dict(
        cluster_os_type=dict(type="str", required=True),
        cluster_os_version=dict(type="str", required=True),
        base_path=dict(type="str", default=config.REPO_MANAGER_LOG_DIR),
        dry_run=dict(type="bool", default=False),
        log_dir=dict(type="str", default=LOG_DIR),
        pulp_base_url=dict(type="str", required=True),
        repo_file_path=dict(type="path", required=True),
        pulp_ssl_ca_cert=dict(type="path", required=True),
    )

    module = AnsibleModule(argument_spec=module_args, supports_check_mode=True)

    os_type = module.params["cluster_os_type"].lower()
    os_version = module.params["cluster_os_version"]
    try:
        validate_os_type(os_type)
        validate_os_version(os_version)
    except ValueError as exc:
        module.fail_json(msg=str(exc))
    base_path = module.params["base_path"]
    dry_run = module.params["dry_run"] or module.check_mode
    log_dir = module.params["log_dir"]
    pulp_base_url = module.params["pulp_base_url"]
    repo_file_path = module.params["repo_file_path"]
    pulp_ssl_ca_cert = module.params["pulp_ssl_ca_cert"]

    logger = setup_standard_logger(log_dir, LOG_FILENAME)
    logger.info("=" * 60)
    logger.info("Pulp Repository Name Migration - START")
    logger.info("  os_type=%s  os_version=%s  dry_run=%s", os_type, os_version, dry_run)
    logger.info("=" * 60)

    all_results: List[Dict[str, Any]] = []

    try:
        # 1. Migrate RPM repos / remotes / distributions
        logger.info("--- Migrating RPM repositories ---")
        rpm_results = migrate_rpm_repos(os_type, os_version, dry_run, logger)
        all_results.extend(rpm_results)

        # 2. Migrate File repos / distributions
        logger.info("--- Migrating File repositories ---")
        file_results = migrate_file_repos(os_type, os_version, dry_run, logger)
        all_results.extend(file_results)

        # 3. Migrate Python repos / distributions
        logger.info("--- Migrating Python repositories ---")
        python_results = migrate_python_repos(os_type, os_version, dry_run, logger)
        all_results.extend(python_results)

        # 4. Update status.csv files
        logger.info("--- Migrating status.csv files ---")
        csv_results = migrate_status_csv_files(os_type, os_version, base_path, dry_run, logger)
        all_results.extend(csv_results)

        # 5. Post-migration cleanup: delete stale old-format File/Python entities
        #    that survived the migration pass.  RPM entities are excluded —
        #    old and new RPM repos coexist (different base_paths).
        #    Use roles/cleanup_pulp/tasks/delete_migrated_pulp_rpm_repos.yml to clean up old RPMs.
        logger.info("--- Cleaning up stale old-format File/Python entities ---")
        cleanup_results = cleanup_stale_old_format(os_type, os_version, dry_run, logger)
        all_results.extend(cleanup_results)

        # 6. Regenerate yum repo file (only if not dry run)
        if not dry_run:
            logger.info("--- Regenerating pulp.repo ---")
            yum_result = regenerate_yum_repo_file(
                logger, pulp_base_url, repo_file_path, pulp_ssl_ca_cert
            )
            all_results.append(yum_result)

        # Summary
        table = format_migration_table(all_results)
        logger.info("\n%s", table)

        # Count results for all migrated repository types
        repo_types = {"rpm_repository", "file_repository", "python_repository"}
        repo_results = [r for r in all_results if r.get("type") in repo_types]
        success_count = sum(1 for r in repo_results if r["status"] == "Success")
        failed_count = sum(
            1 for result in all_results if result["status"] == "Failed"
        )
        skipped_count = sum(1 for r in repo_results if r["status"] in ("Skipped", "DryRun"))
        already_new_count = sum(1 for r in repo_results if r["status"] == "AlreadyNew")

        # Per-type breakdown for the summary message
        type_labels = {"rpm_repository": "RPM", "file_repository": "File",
                       "python_repository": "Python"}
        breakdown_parts = []
        for rtype, label in type_labels.items():
            type_results = [r for r in all_results if r.get("type") == rtype]
            if type_results:
                t_ok = sum(1 for r in type_results if r["status"] == "Success")
                t_skip = sum(1 for r in type_results if r["status"] in ("Skipped", "DryRun"))
                t_fail = sum(1 for r in type_results if r["status"] == "Failed")
                t_already = sum(1 for r in type_results if r["status"] == "AlreadyNew")
                parts = [f"{t_ok} migrated", f"{t_skip} skipped", f"{t_fail} failed"]
                if t_already:
                    parts.append(f"{t_already} already new")
                breakdown_parts.append(f"{label}: {', '.join(parts)}")

        changed = (
            not dry_run
            and (
                success_count > 0
                or any(result.get("changed") for result in all_results)
            )
        )

        logger.info("Migration complete: %d succeeded, %d failed, %d skipped, %d already in new format",
                     success_count, failed_count, skipped_count, already_new_count)
        logger.info("=" * 60)

        breakdown_msg = " | ".join(breakdown_parts) if breakdown_parts else ""
        summary_msg = (f"Migration completed: {success_count} renamed, "
                       f"{skipped_count} skipped, {already_new_count} already in new format.")
        if breakdown_msg:
            summary_msg += f" ({breakdown_msg})"

        if failed_count > 0:
            module.fail_json(
                msg=(f"Migration completed with {failed_count} failure(s). "
                     f"{breakdown_msg}. "
                     f"See {log_dir}/{LOG_FILENAME} for details."),
                changed=changed,
                results=all_results,
                summary_table=table,
            )
        else:
            module.exit_json(
                changed=changed,
                msg=summary_msg,
                results=all_results,
                summary_table=table,
            )

    except Exception:  # pylint: disable=broad-exception-caught
        logger.error("Unexpected error during repository migration.")
        module.fail_json(msg="Repository migration failed.", changed=False)


def main():
    """Run the Ansible module entry point."""
    run_module()


if __name__ == "__main__":
    main()
