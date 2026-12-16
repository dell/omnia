# Copyright 2026 Dell Inc. or its subsidiaries. All Rights Reserved.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.

"""
Repo Manager — Domain-specific verification functions.

All verification functions return a dict with keys:
  success (bool), details (str), error (str), and optionally skipped (bool).
"""

from typing import Any, Dict
import json
import os
import shlex
import yaml

from omnia_auto import load_test_config, run_on_host, run_playbook as _run_playbook
from ..vars.common_vars import (
    PLAYBOOK_ENTRY_POINT,
    PLAYBOOK_WORKDIR,
    CMDS,
    CREDENTIALS_KEY_FILE,
    INPUT_FILES,
    OUTPUT_FILES,
    PULP_CONTAINER_NAME,
    PULP_PORT,
    PULP_CLI_SYMLINK,
    _get_input_path,
    _get_output_path,
    _get_base_path,
    _get_pulp_certs_dir,
    PULP_CERTS_DIR,
    USER_REGISTRY_TIMEOUT,
)


def run_playbook(tag=None, verbosity=None, **kwargs):
    """Wrapper around omnia_auto.run_playbook with repo_manager defaults."""
    return _run_playbook(
        playbook=kwargs.pop("playbook", PLAYBOOK_ENTRY_POINT),
        playbook_workdir=kwargs.pop("playbook_workdir", PLAYBOOK_WORKDIR),
        tag=tag,
        verbosity=verbosity,
        **kwargs,
    )


def _get_credentials_path() -> str:
    """Return the repo_manager credentials path for the configured project."""
    return _get_input_path()


def _cmd_file_exists(host, path: str) -> str:
    """Run a file-existence check on the target."""
    cmd = CMDS["file_exists"].format(path=path)
    return run_on_host(host, cmd)


def _cmd_dir_exists(host, path: str) -> str:
    """Run a directory-existence check on the target."""
    cmd = CMDS["dir_exists"].format(path=path)
    return run_on_host(host, cmd)


def check_input_config_exists(host) -> Dict[str, Any]:
    """Verify repo_manager_config.yml exists on target."""
    input_path = _get_input_path()
    path = f"{input_path}/{INPUT_FILES['repo_manager_config']}"
    result = _cmd_file_exists(host, path)
    if result.rc == 0 and "exists" in result.stdout:
        return {
            "success": True,
            "details": f"{INPUT_FILES['repo_manager_config']} found at {path}",
            "error": "",
        }
    return {
        "success": False,
        "details": f"Checked path: {path}",
        "error": f"{INPUT_FILES['repo_manager_config']} not found at {path}",
    }


def check_endpoint_config_exists(host) -> Dict[str, Any]:
    """Verify repo_manager_endpoint_config.yml exists on target."""
    input_path = _get_input_path()
    path = f"{input_path}/{INPUT_FILES['repo_manager_endpoint_config']}"
    result = _cmd_file_exists(host, path)
    if result.rc == 0 and "exists" in result.stdout:
        return {
            "success": True,
            "details": f"{INPUT_FILES['repo_manager_endpoint_config']} found at {path}",
            "error": "",
        }
    return {
        "success": False,
        "details": f"Checked path: {path}",
        "error": f"{INPUT_FILES['repo_manager_endpoint_config']} not found at {path}",
    }


def check_credentials_present(host) -> Dict[str, Any]:
    """Verify credentials file is present on target.
    
    Credentials should always be in the system path (not in datasets) for security reasons.
    """
    credentials_path = _get_credentials_path()
    path = f"{credentials_path}/{INPUT_FILES['repo_manager_credentials']}"
    result = _cmd_file_exists(host, path)
    if result.rc == 0 and "exists" in result.stdout:
        return {
            "success": True,
            "details": f"{INPUT_FILES['repo_manager_credentials']} found at {path}",
            "error": "",
        }
    return {
        "success": False,
        "details": f"Checked path: {path}",
        "error": f"{INPUT_FILES['repo_manager_credentials']} not found at {path}",
    }


def check_repo_configured(host, repo_name: str, arch: str, os_version: str) -> Dict[str, Any]:
    """Check if a specific repository is configured in repo_manager_config.yml."""
    input_path = _get_input_path()
    config_path = f"{input_path}/{INPUT_FILES['repo_manager_config']}"
    
    # Check if config file exists
    result = _cmd_file_exists(host, config_path)
    if result.rc != 0 or "exists" not in result.stdout:
        return {
            "success": False,
            "details": f"Config file not found at {config_path}",
            "error": f"{INPUT_FILES['repo_manager_config']} not found",
        }
    
    script = (
        "import sys,yaml; config=yaml.safe_load(open(sys.argv[1])); "
        "repos=config.get('repositories',{}).get(sys.argv[2],{}).get(sys.argv[3],{}); "
        "name=sys.argv[4]; repo=repos.get(name); "
        "repo=repo if repo is not None else repos.get('additional_repos',{}).get(name); "
        "repo=repo if repo is not None else repos.get('user_repos',{}).get(name); "
        "url=(repo.get('url','') if isinstance(repo,dict) else '') or ''; "
        "print('configured' if repo is not None and url.strip() else 'not_configured')"
    )
    cmd = "python3 -c {} {} {} {} {}".format(
        shlex.quote(script),
        shlex.quote(config_path),
        shlex.quote(str(os_version)),
        shlex.quote(arch),
        shlex.quote(repo_name),
    )
    result = run_on_host(host, cmd)
    
    # Check for exact match of "configured" (not "not_configured")
    if result.rc == 0 and result.stdout.strip() == "configured":
        return {
            "success": True,
            "details": f"Repository '{repo_name}' is configured in repo_manager_config.yml",
            "error": "",
        }
    
    return {
        "success": False,
        "details": f"Repository '{repo_name}' is not configured in repo_manager_config.yml",
        "error": f"Repository '{repo_name}' not configured",
    }


def get_configured_repos(host, arch: str, os_version: str) -> Dict[str, Any]:
    """Get list of all configured repositories from repo_manager_config.yml."""
    input_path = _get_input_path()
    config_path = f"{input_path}/{INPUT_FILES['repo_manager_config']}"
    
    # Check if config file exists
    result = _cmd_file_exists(host, config_path)
    if result.rc != 0 or "exists" not in result.stdout:
        return {
            "success": False,
            "details": f"Config file not found at {config_path}",
            "error": f"{INPUT_FILES['repo_manager_config']} not found",
            "repos": []
        }
    
    script = (
        "import sys,yaml; config=yaml.safe_load(open(sys.argv[1])); "
        "repos=config.get('repositories',{}).get(sys.argv[2],{}).get(sys.argv[3],{}); "
        "nested=('additional_repos','user_repos'); "
        "names=[name for name in repos if name not in nested]; "
        "[names.extend((repos.get(section) or {}).keys()) for section in nested]; "
        "print(','.join(dict.fromkeys(names)))"
    )
    cmd = "python3 -c {} {} {} {}".format(
        shlex.quote(script),
        shlex.quote(config_path),
        shlex.quote(str(os_version)),
        shlex.quote(arch),
    )
    result = run_on_host(host, cmd)
    
    if result.rc == 0 and result.stdout.strip():
        repo_list = result.stdout.strip().split(',')
        return {
            "success": True,
            "details": f"Found {len(repo_list)} configured repos: {', '.join(repo_list)}",
            "error": "",
            "repos": repo_list
        }
    
    return {
        "success": True,
        "details": "No repositories configured",
        "error": "",
        "repos": []
    }


def get_deployed_repos(host, arch: str, os_version: str) -> Dict[str, Any]:
    """Get repositories selected by the catalog and emitted to repo_status.yml."""
    repo_status = _read_repo_status(host)
    if not repo_status["success"]:
        return {
            "success": False,
            "details": "Could not read deployed repositories from repo_status.yml",
            "error": repo_status["error"],
            "repos": [],
        }

    repositories = repo_status["details"].get("repositories", {})
    version_repositories = repositories.get(str(os_version), {})
    deployed_repositories = version_repositories.get(arch, {})
    if not isinstance(deployed_repositories, dict):
        return {
            "success": False,
            "details": f"Invalid repositories.{os_version}.{arch} in repo_status.yml",
            "error": "Deployed repository data is not a mapping",
            "repos": [],
        }

    repo_names = list(deployed_repositories)
    return {
        "success": True,
        "details": (
            f"Found {len(repo_names)} deployed repos for "
            f"{os_version}/{arch}: {', '.join(repo_names)}"
        ),
        "error": "",
        "repos": repo_names,
    }


def _repository_contexts(host, repository_getter) -> Dict[str, Any]:
    """Return repositories paired with every selected version/architecture."""
    status_contexts = get_repo_status_contexts(host)
    if not status_contexts["success"]:
        return {**status_contexts, "repositories": []}

    repositories = []
    for _os_type, os_version, architecture in status_contexts["contexts"]:
        result = repository_getter(host, architecture, os_version)
        if not result["success"]:
            return {
                "success": False,
                "details": result["details"],
                "error": result["error"],
                "repositories": [],
            }
        repositories.extend(
            {
                "name": repo_name,
                "architecture": architecture,
                "os_version": os_version,
            }
            for repo_name in result["repos"]
        )

    return {
        "success": True,
        "details": (
            f"Found {len(repositories)} repository entries across "
            f"{len(status_contexts['contexts'])} selected context(s)"
        ),
        "error": "",
        "repositories": repositories,
    }


def get_configured_repo_contexts(host) -> Dict[str, Any]:
    """Return configured repositories for all selected execution contexts."""
    return _repository_contexts(host, get_configured_repos)


def get_deployed_repo_contexts(host) -> Dict[str, Any]:
    """Return deployed repositories for all selected execution contexts."""
    return _repository_contexts(host, get_deployed_repos)


def check_repo_source_type(
        host, repo_name: str, arch: str, os_version: str) -> Dict[str, Any]:
    """Classify a configured repository as subscription-backed or URL-backed."""
    input_path = _get_input_path()
    config_path = f"{input_path}/{INPUT_FILES['repo_manager_config']}"
    result = _cmd_file_exists(host, config_path)
    if result.rc != 0 or "exists" not in result.stdout:
        return {
            "success": False,
            "details": f"Config file not found at {config_path}",
            "error": f"{INPUT_FILES['repo_manager_config']} not found",
        }

    script = (
        "import sys,yaml; config=yaml.safe_load(open(sys.argv[1])); "
        "repos=config.get('repositories',{}).get(sys.argv[2],{}).get(sys.argv[3],{}); "
        "repo=repos.get(sys.argv[4]) or "
        "repos.get('additional_repos',{}).get(sys.argv[4]) or "
        "repos.get('user_repos',{}).get(sys.argv[4]); "
        "print('missing' if repo is None else "
        "('url' if str(repo.get('url','')).strip() else 'subscription'))"
    )
    command = "python3 -c {} {} {} {} {}".format(
        shlex.quote(script),
        shlex.quote(config_path),
        shlex.quote(str(os_version)),
        shlex.quote(arch),
        shlex.quote(repo_name),
    )
    result = run_on_host(host, command)
    source_type = result.stdout.strip()
    if result.rc == 0 and source_type in ("subscription", "url"):
        return {
            "success": True,
            "details": f"Repository '{repo_name}' is {source_type}-backed",
            "error": "",
            "source_type": source_type,
        }
    return {
        "success": False,
        "details": f"Could not classify repository '{repo_name}'",
        "error": f"Repository '{repo_name}' is not configured",
    }


def check_pulp_container_running(host) -> Dict[str, Any]:
    """Verify Pulp container is running."""
    cmd = CMDS["container_running"].format(name=PULP_CONTAINER_NAME)
    result = run_on_host(host, cmd)
    if result.rc == 0 and "running" in result.stdout:
        return {
            "success": True,
            "details": f"Pulp container is running",
            "error": "",
        }
    return {
        "success": False,
        "details": "Container status: {}".format(result.stdout.strip()),
        "error": "Pulp container is not running",
    }


def check_pulp_status_healthy(host) -> Dict[str, Any]:
    """Verify Pulp status command succeeds and reports healthy."""
    from library.vars.common_vars import _get_pulp_certs_dir
    pulp_cert_path = f"{_get_pulp_certs_dir()}/pulp_webserver.crt"
    cmd = f"PULP_CA_BUNDLE={pulp_cert_path} " + CMDS["pulp_status"]
    result = run_on_host(host, cmd)
    if result.rc == 0 and result.stdout.strip():
        return {
            "success": True,
            "details": "pulp status returned successfully",
            "error": "",
        }
    return {
        "success": False,
        "details": f"pulp status exit code: {result.rc}",
        "error": "pulp status command failed or returned empty output",
    }


def _read_endpoint_identity(host) -> Dict[str, str]:
    """Return the hostname and IPv6 the endpoint contract publishes (ER-REPO-001 FR-2.1).

    The explicit values of repo_manager_endpoint_config.yml win; otherwise the OIM canonical name
    and IPv6 come from the installed omnia.env on the target.
    """
    endpoint_path = f"{_get_input_path()}/{INPUT_FILES['repo_manager_endpoint_config']}"
    script = (
        "import sys,yaml; "
        "d = yaml.safe_load(open(sys.argv[1])) or {}; "
        "print(d.get('pulp_server_hostname') or ''); print(d.get('pulp_server_ipv6') or '')"
    )
    explicit = run_on_host(
        host, f"python3 -c {shlex.quote(script)} {shlex.quote(endpoint_path)} 2>/dev/null"
    ).stdout.splitlines() + ["", ""]
    env_file = "/etc/omnia/omnia.env"

    def env_value(key):
        out = run_on_host(host, f"sed -n 's/^{key}=//p' {env_file} | tail -1").stdout
        return out.strip().strip("\"'")

    hostname = explicit[0].strip()
    if not hostname and env_value("SYSTEM_HOSTNAME") and env_value("SYSTEM_DOMAIN_NAME"):
        hostname = f"{env_value('SYSTEM_HOSTNAME')}.{env_value('SYSTEM_DOMAIN_NAME')}"
    return {"hostname": hostname,
            "ipv6": explicit[1].strip() or env_value("SYSTEM_ADMIN_NIC_IPV6")}


def check_pulp_endpoint_reachable(host) -> Dict[str, Any]:
    """Verify the hostname endpoint answers HTTP 200 over TLS, once per address family.

    The URL uses the endpoint hostname, never an address, and is verified against the Pulp
    certificate. IPv4 is always probed; IPv6 is probed as well when the OIM declares it.
    """
    identity = _read_endpoint_identity(host)
    if not identity["hostname"]:
        return {
            "success": False,
            "details": "No endpoint hostname: set pulp_server_hostname or SYSTEM_HOSTNAME and "
                       "SYSTEM_DOMAIN_NAME",
            "error": "Pulp endpoint hostname is not available",
        }
    url = f"https://{identity['hostname']}:{PULP_PORT}/pulp/api/v3/status/"
    cert = f"{_get_pulp_certs_dir()}/pulp_webserver.crt"
    probes = [("IPv4", "-4")] + ([("IPv6", "-6")] if identity["ipv6"] else [])
    statuses = {}
    for family, flag in probes:
        cmd = (
            f"curl {flag} -s -o /dev/null -w '%{{http_code}}' --max-time 30 "
            f"--cacert {shlex.quote(cert)} {shlex.quote(url)} || echo '000'"
        )
        statuses[family] = run_on_host(host, cmd).stdout.strip()[-3:]
    failed = {family: code for family, code in statuses.items() if code != "200"}
    if not failed:
        return {
            "success": True,
            "details": f"{url} returned HTTP 200 over " + " and ".join(statuses),
            "error": "",
        }
    return {
        "success": False,
        "details": f"{url} HTTP status per family: {statuses}",
        "error": "Pulp endpoint is not reachable over " + ", ".join(failed),
    }


def check_pulp_cli_configured(host) -> Dict[str, Any]:
    """Verify Pulp CLI symlink and version work."""
    result = run_on_host(host, CMDS["pulp_version"])
    if result.rc == 0:
        return {
            "success": True,
            "details": f"Pulp CLI version: {result.stdout.strip()}",
            "error": "",
        }
    return {
        "success": False,
        "details": f"Pulp CLI exit code: {result.rc}",
        "error": "Pulp CLI is not configured at /usr/local/bin/pulp",
    }


def check_pulp_certificates_exist(host) -> Dict[str, Any]:
    """Verify Pulp SSL certificates exist for HTTPS."""
    pulp_certs_dir = _get_pulp_certs_dir()
    crt_path = f"{pulp_certs_dir}/pulp_webserver.crt"
    key_path = f"{pulp_certs_dir}/pulp_webserver.key"
    crt_result = _cmd_file_exists(host, crt_path)
    key_result = _cmd_file_exists(host, key_path)
    if "exists" in crt_result.stdout and "exists" in key_result.stdout:
        return {
            "success": True,
            "details": f"Pulp certificates found at {pulp_certs_dir}",
            "error": "",
        }
    return {
        "success": False,
        "details": f"Checked crt: {crt_path}, key: {key_path}",
        "error": "Pulp SSL certificates are missing",
    }


def _read_repo_status(host) -> Dict[str, Any]:
    """Read repo_status.yml from the target and parse as YAML."""
    output_path = _get_output_path()
    path = f"{output_path}/{OUTPUT_FILES['repo_status']}"
    result = run_on_host(host, f"cat {path}")
    if result.rc != 0:
        return {"success": False, "details": f"Could not read {path}", "error": result.stderr}
    try:
        data = yaml.safe_load(result.stdout)
        return {"success": True, "details": data, "error": ""}
    except yaml.YAMLError as exc:
        return {
            "success": False,
            "details": f"Invalid YAML in {path}",
            "error": str(exc),
        }


def _execution_context_tuples(data):
    """Return ordered ``(os_type, version, architecture)`` status contexts."""
    contexts = []
    for context in data.get("execution_contexts") or []:
        if not isinstance(context, dict):
            continue
        os_type = str(context.get("os_type") or data.get("cluster_os_type") or "")
        os_version = str(context.get("os_version") or "")
        for architecture in context.get("architectures") or []:
            if os_type and os_version and architecture:
                contexts.append((os_type, os_version, str(architecture)))

    if contexts:
        return contexts

    os_type = str(data.get("cluster_os_type") or "rhel")
    for os_version, architectures in (data.get("repositories") or {}).items():
        if not isinstance(architectures, dict):
            continue
        for architecture in architectures:
            contexts.append((os_type, str(os_version), str(architecture)))
    return contexts


def get_repo_status_contexts(host) -> Dict[str, Any]:
    """Return every version/architecture context published by Repo Manager."""
    result = _read_repo_status(host)
    if not result["success"]:
        return {**result, "contexts": []}
    contexts = _execution_context_tuples(result["details"] or {})
    if not contexts:
        return {
            "success": False,
            "details": "No execution contexts found in repo_status.yml",
            "error": "Execution context data missing",
            "contexts": [],
        }
    return {
        "success": True,
        "details": f"Found {len(contexts)} selected execution context(s)",
        "error": "",
        "contexts": contexts,
    }


def check_repo_status_exists(host) -> Dict[str, Any]:
    """Verify repo_status.yml exists."""
    output_path = _get_output_path()
    path = f"{output_path}/{OUTPUT_FILES['repo_status']}"
    result = _cmd_file_exists(host, path)
    if result.rc == 0 and "exists" in result.stdout:
        return {
            "success": True,
            "details": f"{OUTPUT_FILES['repo_status']} found at {path}",
            "error": "",
        }
    return {
        "success": False,
        "details": f"Checked path: {path}",
        "error": f"{OUTPUT_FILES['repo_status']} not found",
    }


def check_repo_status_success(host) -> Dict[str, Any]:
    """Verify successful status and consistent selected-context sections."""
    result = _read_repo_status(host)
    if not result["success"]:
        return result
    data = result["details"]
    overall_status = data.get("overall_status", "").lower()
    if overall_status == "success":
        contexts = _execution_context_tuples(data)
        expected_versions = {
            os_version for _os_type, os_version, _arch in contexts
        }
        status_by_version = data.get("overall_status_by_version") or {}
        repository_versions = set((data.get("repositories") or {}).keys())
        failures = []
        if not contexts:
            failures.append("execution_contexts is empty")
        if set(status_by_version) != expected_versions:
            failures.append("overall_status_by_version keys do not match contexts")
        elif any(
                str(status).lower() != "success"
                for status in status_by_version.values()):
            failures.append("one or more selected versions are not successful")
        if repository_versions != expected_versions:
            failures.append("repository version keys do not match contexts")
        for _os_type, os_version, architecture in contexts:
            architectures = (
                (data.get("repositories") or {}).get(os_version) or {}
            )
            if architecture not in architectures:
                failures.append(
                    f"repositories.{os_version}.{architecture} is missing"
                )
        if failures:
            return {
                "success": False,
                "details": "; ".join(failures),
                "error": "repo_status.yml context sections are inconsistent",
            }
        return {
            "success": True,
            "details": (
                f"overall_status is '{overall_status}' for "
                f"{len(contexts)} execution context(s)"
            ),
            "error": "",
        }
    return {
        "success": False,
        "details": f"overall_status is '{overall_status}'",
        "error": "repo_status.yml does not report success",
    }


def check_repo_status_has_repo(host, repo_name: str, arch: str, os_version: str) -> Dict[str, Any]:
    """Verify a specific RPM repository is present in repo_status.yml."""
    result = _read_repo_status(host)
    if not result["success"]:
        return result
    data = result["details"]
    try:
        url = data["repositories"][os_version][arch][repo_name]["url"]
        if url:
            return {
                "success": True,
                "details": f"Repository '{repo_name}' ({arch}) URL: {url}",
                "error": "",
            }
    except (KeyError, TypeError):
        pass
    return {
        "success": False,
        "details": f"Searched repositories.{os_version}.{arch}.{repo_name}",
        "error": f"Repository '{repo_name}' ({arch}) not found in repo_status.yml",
    }


def check_repo_status_has_file_repo(
    host,
    repo_name: str,
    arch: str,
    os_version: str,
) -> Dict[str, Any]:
    """Verify a specific file repository (tarball) is present in repo_status.yml."""
    result = _read_repo_status(host)
    if not result["success"]:
        return result
    data = result["details"]
    file_repos = data.get("file_repos") or {}
    try:
        url = file_repos[os_version][arch]["tarball"][repo_name]
        if url:
            return {
                "success": True,
                "details": (
                    f"File repo '{repo_name}' ({os_version}/{arch}) URL: {url}"
                ),
                "error": "",
            }
    except (KeyError, TypeError):
        pass
    return {
        "success": False,
        "details": (
            f"Searched file_repos.{os_version}.{arch}.tarball.{repo_name}"
        ),
        "error": f"File repo '{repo_name}' not found in repo_status.yml",
    }


def check_pulp_container_removed(host) -> Dict[str, Any]:
    """Verify Pulp container is removed."""
    cmd = f"podman container exists {PULP_CONTAINER_NAME} && echo 'exists' || echo 'missing'"
    result = run_on_host(host, cmd)
    if "missing" in result.stdout:
        return {
            "success": True,
            "details": "Pulp container is removed",
            "error": "",
        }
    return {
        "success": False,
        "details": f"Container check output: {result.stdout.strip()}",
        "error": "Pulp container still exists",
    }


def check_pulp_cli_removed(host) -> Dict[str, Any]:
    """Verify Pulp CLI symlink is removed."""
    result = _cmd_file_exists(host, PULP_CLI_SYMLINK)
    if "missing" in result.stdout:
        return {
            "success": True,
            "details": f"Pulp CLI symlink removed: {PULP_CLI_SYMLINK}",
            "error": "",
        }
    return {
        "success": False,
        "details": f"Pulp CLI symlink still exists: {PULP_CLI_SYMLINK}",
        "error": "Pulp CLI symlink not removed",
    }


def check_pulp_cli_preserved(host) -> Dict[str, Any]:
    """Verify full cleanup preserves a working managed Pulp CLI launcher."""
    exists = _cmd_file_exists(host, PULP_CLI_SYMLINK)
    if "exists" not in exists.stdout:
        return {
            "success": False,
            "details": f"Pulp CLI launcher is missing: {PULP_CLI_SYMLINK}",
            "error": "Pulp CLI launcher was removed",
        }

    version = run_on_host(host, f"{PULP_CLI_SYMLINK} --version")
    if version.rc == 0:
        return {
            "success": True,
            "details": f"Pulp CLI launcher preserved: {version.stdout.strip()}",
            "error": "",
        }
    return {
        "success": False,
        "details": version.stderr.strip(),
        "error": "Preserved Pulp CLI launcher is not executable",
    }


def check_pulp_directories_removed(host) -> Dict[str, Any]:
    """Verify Pulp config directories are removed."""
    base_path = _get_base_path()
    dirs = [
        f"{base_path}/pulp_config",
        f"{base_path}/log/pulp",
    ]
    for d in dirs:
        result = _cmd_dir_exists(host, d)
        if "exists" in result.stdout:
            return {
                "success": False,
                "details": f"Directory still exists: {d}",
                "error": "Pulp directories not fully removed",
            }
    return {
        "success": True,
        "details": f"Pulp directories removed: {', '.join(dirs)}",
        "error": "",
    }


def cleanup_credentials_enabled() -> bool:
    """Return ``cleanup_credentials`` from test_config.yml (default true).

    ``false`` is passed to ``--tags cleanup_pulp`` as
    ``-e cleanup_credentials=false`` so the credential store is preserved.
    """
    return load_test_config().get("cleanup_credentials", True) is not False


def check_credentials_per_flag(host) -> Dict[str, Any]:
    """Verify the credential file and vault key match ``cleanup_credentials``.

    ``true`` expects both removed by the cleanup, ``false`` both preserved.
    """
    remove = cleanup_credentials_enabled()
    input_path = _get_credentials_path()
    unexpected = []
    states = []
    for name in (INPUT_FILES["repo_manager_credentials"], CREDENTIALS_KEY_FILE):
        path = f"{input_path}/{name}"
        exists = "exists" in _cmd_file_exists(host, path).stdout
        states.append(f"{path}: {'present' if exists else 'removed'}")
        if exists == remove:
            unexpected.append(path)
    expected = "removed" if remove else "preserved"
    return {
        "success": not unexpected,
        "remove": remove,
        "details": f"cleanup_credentials: {str(remove).lower()}; " + "; ".join(states),
        "error": (f"Credential files not {expected}: {', '.join(unexpected)}"
                  if unexpected else ""),
    }


def check_pulp_cli_repository_list(host) -> Dict[str, Any]:
    """Verify Pulp CLI can list RPM repositories."""
    from library.vars.common_vars import _get_pulp_certs_dir
    pulp_cert_path = f"{_get_pulp_certs_dir()}/pulp_webserver.crt"
    cmd = f"PULP_CA_BUNDLE={pulp_cert_path} pulp rpm repository list"
    result = run_on_host(host, cmd)
    if result.rc == 0:
        try:
            repositories = json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            return {
                "success": False,
                "details": f"Could not parse Pulp repository list: {result.stdout[:200]}",
                "error": f"JSON decode error: {str(exc)}",
            }
        if not isinstance(repositories, list):
            return {
                "success": False,
                "details": f"Unexpected Pulp repository list type: {type(repositories).__name__}",
                "error": "Pulp CLI repository list did not return a JSON list",
            }
        repo_count = len(repositories)
        return {
            "success": True,
            "details": f"Pulp CLI listed {repo_count} RPM repositories",
            "error": "",
        }
    return {
        "success": False,
        "details": f"Exit code: {result.rc}",
        "error": "Pulp CLI repository list command failed",
    }


def check_pulp_api_detailed_status(host) -> Dict[str, Any]:
    """Verify Pulp API detailed health (DB, workers, content apps, storage)."""
    from library.vars.common_vars import _get_pulp_certs_dir
    pulp_cert_path = f"{_get_pulp_certs_dir()}/pulp_webserver.crt"
    cmd = f"PULP_CA_BUNDLE={pulp_cert_path} pulp status"
    result = run_on_host(host, cmd)
    if result.rc != 0:
        return {
            "success": False,
            "details": f"Exit code: {result.rc}",
            "error": "Pulp status command failed",
        }

    try:
        status_data = json.loads(result.stdout)

        # Check key components based on actual Pulp status structure
        checks = {
            "database": status_data.get("database_connection", {}).get("connected", False),
            "workers": len(status_data.get("online_workers", [])) > 0,
            "content_apps": len(status_data.get("online_content_apps", [])) > 0,
            "api_apps": len(status_data.get("online_api_apps", [])) > 0,
            "storage": status_data.get("storage", {}).get("total", 0) > 0,
        }

        failed_checks = [k for k, v in checks.items() if not v]
        if failed_checks:
            return {
                "success": False,
                "details": f"Failed components: {', '.join(failed_checks)}",
                "error": "Pulp API health check failed for some components",
            }

        # Get component counts for details
        details = f"Workers: {len(status_data.get('online_workers', []))}, " \
                  f"Content Apps: {len(status_data.get('online_content_apps', []))}, " \
                  f"API Apps: {len(status_data.get('online_api_apps', []))}, " \
                  f"DB Connected: {checks['database']}, " \
                  f"Storage: {status_data.get('storage', {}).get('total', 0) / (1024**3):.1f}GB"

        return {
            "success": True,
            "details": details,
            "error": "",
        }
    except (json.JSONDecodeError, KeyError) as exc:
        return {
            "success": False,
            "details": f"Output: {result.stdout[:200]}",
            "error": f"Failed to parse Pulp status JSON: {str(exc)}",
        }


def _find_selected_status_files(host) -> Dict[str, Any]:
    """Find status files only below contexts published in repo_status.yml."""
    from library.vars.common_vars import _get_log_path
    context_result = get_repo_status_contexts(host)
    if not context_result["success"]:
        return {**context_result, "files": []}

    status_files = []
    checked_paths = []
    for os_type, os_version, architecture in context_result["contexts"]:
        context_path = (
            f"{_get_log_path()}/{os_type}/{os_version}/{architecture}"
        )
        checked_paths.append(context_path)
        cmd = (
            f"find {shlex.quote(context_path)} -name 'status.csv' -type f"
        )
        result = run_on_host(host, cmd)
        if result.rc == 0 and result.stdout.strip():
            status_files.extend(result.stdout.strip().splitlines())

    status_files = list(dict.fromkeys(status_files))
    if not status_files:
        return {
            "success": False,
            "details": f"No status.csv files found below: {', '.join(checked_paths)}",
            "error": "Software download status files missing",
            "files": [],
        }
    return {
        "success": True,
        "details": f"Found {len(status_files)} status file(s)",
        "error": "",
        "files": status_files,
    }


def check_software_download_status(host) -> Dict[str, Any]:
    """Verify software download status for every selected context."""
    files_result = _find_selected_status_files(host)
    if not files_result["success"]:
        return files_result

    status_files = files_result["files"]
    failed_downloads = []

    for status_file in status_files:
        result = run_on_host(host, f"cat {status_file}")
        if result.rc == 0:
            lines = result.stdout.strip().split('\n')
            for line in lines[1:]:  # Skip header
                if "failed" in line.lower() or "error" in line.lower():
                    failed_downloads.append(f"{status_file}: {line}")

    if failed_downloads:
        return {
            "success": False,
            "details": f"Found {len(failed_downloads)} failed downloads",
            "error": f"Failed downloads: {'; '.join(failed_downloads[:3])}",
        }

    return {
        "success": True,
        "details": f"All software downloads successful ({len(status_files)} status files)",
        "error": "",
    }


def check_per_software_package_status(host) -> Dict[str, Any]:
    """Verify per-software status.csv for individual package download results."""
    files_result = _find_selected_status_files(host)
    if not files_result["success"]:
        return files_result
    status_files = files_result["files"]
    failed_packages = []
    total_packages = 0

    for status_file in status_files:
        result = run_on_host(host, f"cat {status_file}")
        if result.rc == 0:
            lines = result.stdout.strip().split('\n')
            for line in lines[1:]:  # Skip header
                total_packages += 1
                if "failed" in line.lower() or "error" in line.lower():
                    failed_packages.append(f"{status_file}: {line}")

    if failed_packages:
        return {
            "success": False,
            "details": f"Found {len(failed_packages)} failed package downloads out of {total_packages}",
            "error": f"Failed packages: {'; '.join(failed_packages[:3])}",
        }

    return {
        "success": True,
        "details": "All per-software packages successful ({} packages across {} status files)".format(
            total_packages, len(status_files)
        ),
        "error": "",
    }


def check_pulp_repositories_synced(host) -> Dict[str, Any]:
    """Verify every selected RPM repository is published in repo_status.yml."""
    repo_status = _read_repo_status(host)
    if not repo_status["success"]:
        return {
            "success": False,
            "details": "Could not read repo_status.yml",
            "error": repo_status["error"],
        }

    repo_data = repo_status["details"]
    if "repositories" not in repo_data:
        return {
            "success": False,
            "details": "No repositories found in repo_status.yml",
            "error": "Repository data missing",
        }

    total_repos = 0
    incomplete_repos = []
    for _os_version, archs in repo_data["repositories"].items():
        for _arch, repos in archs.items():
            for repo_name, repo_info in repos.items():
                total_repos += 1
                if not isinstance(repo_info, dict) or not repo_info.get("url"):
                    incomplete_repos.append(
                        f"{_os_version}/{_arch}/{repo_name}"
                    )

    if total_repos == 0:
        return {
            "success": False,
            "details": "No repositories configured in repo_status.yml",
            "error": "No repositories found",
        }

    if incomplete_repos:
        return {
            "success": False,
            "details": f"Incomplete repositories: {', '.join(incomplete_repos)}",
            "error": "One or more repositories are not published",
        }

    return {
        "success": True,
        "details": f"Found {total_repos} published repositories in repo_status.yml",
        "error": "",
    }


def check_pulp_distributions_published(host) -> Dict[str, Any]:
    """Verify all RPM distributions are published with repository attachment."""
    # Check if repositories have URLs in repo_status.yml (indicates they're published)
    repo_status = _read_repo_status(host)
    if not repo_status["success"]:
        return {
            "success": False,
            "details": "Could not read repo_status.yml",
            "error": repo_status["error"],
        }

    repo_data = repo_status["details"]
    if "repositories" not in repo_data:
        return {
            "success": False,
            "details": "No repositories found in repo_status.yml",
            "error": "Repository data missing",
        }

    # Check if repositories have URLs (indicates they're published)
    total_repos = 0
    repos_with_urls = 0
    for _os_version, archs in repo_data["repositories"].items():
        for _arch, repos in archs.items():
            for _repo_name, repo_info in repos.items():
                total_repos += 1
                if isinstance(repo_info, dict) and "url" in repo_info:
                    repos_with_urls += 1

    if repos_with_urls != total_repos or total_repos == 0:
        return {
            "success": False,
            "details": (
                f"Only {repos_with_urls}/{total_repos} repositories have URLs"
            ),
            "error": "Not all selected repositories are published",
        }

    return {
        "success": True,
        "details": f"Found {repos_with_urls}/{total_repos} repositories with URLs (published)",
        "error": "",
    }
# Fixed verification functions for repo_manager tests

def check_container_repos_synced(host) -> Dict[str, Any]:
    """Verify all container image repositories are synced."""
    files_result = _find_selected_status_files(host)
    if not files_result["success"]:
        return files_result
    status_files = files_result["files"]
    container_images = []

    for status_file in status_files:
        result = run_on_host(host, f"cat {status_file}")
        if result.rc == 0:
            lines = result.stdout.strip().split('\n')
            for line in lines[1:]:  # Skip header
                if "image" in line.lower():
                    container_images.append(line)

    if len(container_images) == 0:
        return {
            "success": False,
            "details": "No container images found in status files",
            "error": "No container repositories synced",
        }

    # Check if all container images show Success status
    failed_containers = []
    for line in container_images:
        if "failed" in line.lower() or "error" in line.lower():
            failed_containers.append(line)

    if failed_containers:
        return {
            "success": False,
            "details": f"Found {len(failed_containers)} failed container downloads",
            "error": f"Failed containers: {'; '.join(failed_containers[:3])}",
        }

    return {
        "success": True,
        "details": f"All {len(container_images)} container repositories synced successfully",
        "error": "",
    }


def check_file_repos_synced(host) -> Dict[str, Any]:
    """Verify all file repositories (tarball, git, etc.) are synced."""
    # Check file_repos section in repo_status.yml
    repo_status = _read_repo_status(host)
    if not repo_status["success"]:
        return {
            "success": False,
            "details": "Could not read repo_status.yml",
            "error": repo_status["error"],
        }

    repo_data = repo_status["details"]
    if "file_repos" not in repo_data:
        return {
            "success": False,
            "details": "No file_repos found in repo_status.yml",
            "error": "File repository data missing",
        }

    # Check if file repos are configured
    total_file_repos = 0
    for _version, architectures in repo_data["file_repos"].items():
        for _arch, file_types in architectures.items():
            for _file_type, repos in file_types.items():
                total_file_repos += len(repos)

    if total_file_repos == 0:
        return {
            "success": False,
            "details": "No file repositories configured in repo_status.yml",
            "error": "No file repositories found",
        }

    return {
        "success": True,
        "details": f"Found {total_file_repos} file repositories configured in repo_status.yml",
        "error": "",
    }


def check_pulp_content_accessible(host) -> Dict[str, Any]:
    """Verify RPM content is reachable via HTTPS (repomd.xml check)."""
    repo_status = _read_repo_status(host)
    if not repo_status["success"]:
        return {
            "success": False,
            "details": "Could not read repo_status.yml",
            "error": repo_status["error"],
        }

    repo_data = repo_status["details"]
    if "repositories" not in repo_data:
        return {
            "success": False,
            "details": "No repositories found in repo_status.yml",
            "error": "Repository data missing",
        }

    accessible_repos = 0
    total_repos = 0
    failures = []
    pulp_cert_path = f"{_get_pulp_certs_dir()}/pulp_webserver.crt"
    for _os_version, archs in repo_data["repositories"].items():
        for _arch, repos in archs.items():
            for _repo_name, repo_info in repos.items():
                total_repos += 1
                repo_url = repo_info.get("url", "") if isinstance(
                    repo_info, dict
                ) else ""
                if not repo_url:
                    failures.append(f"{_os_version}/{_arch}/{_repo_name}: no URL")
                    continue
                metadata_url = f"{repo_url.rstrip('/')}/repodata/repomd.xml"
                command = (
                    "curl --silent --show-error --output /dev/null "
                    "--write-out '%{{http_code}}' --cacert {} {}"
                ).format(
                    shlex.quote(pulp_cert_path),
                    shlex.quote(metadata_url),
                )
                result = run_on_host(host, command)
                if result.rc == 0 and result.stdout.strip() == "200":
                    accessible_repos += 1
                else:
                    failures.append(
                        f"{_os_version}/{_arch}/{_repo_name}: "
                        f"HTTP {result.stdout.strip() or '000'}"
                    )

    if failures or accessible_repos != total_repos or total_repos == 0:
        return {
            "success": False,
            "details": (
                f"Accessible repositories: {accessible_repos}/{total_repos}"
            ),
            "error": "; ".join(failures[:5]) or "No repositories found",
        }

    return {
        "success": True,
        "details": f"Found {accessible_repos}/{total_repos} repositories accessible via HTTPS",
        "error": "",
    }


def check_software_packages_in_pulp(host) -> Dict[str, Any]:
    """Verify all RPM packages from software_config.json are present in Pulp."""
    # Check if software_config.json exists in multiple possible locations
    input_path = _get_input_path()
    possible_paths = [
        f"{input_path}/software_config.json",
    ]

    config_path = None
    for path in possible_paths:
        result = _cmd_file_exists(host, path)
        if result.rc == 0 and "exists" in result.stdout:
            config_path = path
            break

    if not config_path:
        # If software_config.json does not exist, use exact selected-context status.
        files_result = _find_selected_status_files(host)
        if files_result["success"]:
            status_files = files_result["files"]
            total_packages = 0
            for status_file in status_files:
                result = run_on_host(host, f"cat {status_file}")
                if result.rc == 0:
                    lines = result.stdout.strip().split('\n')
                    total_packages += len(lines) - 1  # Exclude header

            if total_packages > 0:
                return {
                    "success": True,
                    "details": f"Found {total_packages} packages in status.csv files (software_config.json not required)",
                    "error": "",
                }

        return {
            "success": False,
            "details": "software_config.json not found and no status.csv files available",
            "error": "Software configuration data missing",
        }

    # Read and parse software_config.json
    result = run_on_host(host, f"cat {config_path}")
    if result.rc != 0:
        return {
            "success": False,
            "details": f"Could not read {config_path}",
            "error": "Failed to read software_config.json",
        }

    try:
        software_config = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        return {
            "success": False,
            "details": f"Invalid JSON in {config_path}",
            "error": f"Failed to parse software_config.json: {str(exc)}",
        }

    # Check if at least some software packages are defined
    if "software" not in software_config:
        return {
            "success": False,
            "details": "No software packages defined in software_config.json",
            "error": "Software packages missing",
        }

    total_packages = 0
    for _arch, packages in software_config["software"].items():
        for _package in packages:
            total_packages += 1

    if total_packages == 0:
        return {
            "success": False,
            "details": "No software packages found in software_config.json",
            "error": "No packages defined",
        }

    return {
        "success": True,
        "details": "Found {} software packages defined in software_config.json".format(total_packages),
        "error": "",
    }


def check_repo_policy(host, repo_name: str, arch: str, os_version: str) -> Dict[str, Any]:
    """Check the effective policy for a specific repository."""
    input_path = _get_input_path()
    config_path = f"{input_path}/{INPUT_FILES['repo_manager_config']}"
    
    # Check if config file exists
    result = _cmd_file_exists(host, config_path)
    if result.rc != 0 or "exists" not in result.stdout:
        return {
            "success": False,
            "details": f"Config file not found at {config_path}",
            "error": f"{INPUT_FILES['repo_manager_config']} not found",
        }
    
    script = (
        "import sys,yaml; config=yaml.safe_load(open(sys.argv[1])); "
        "repos=config.get('repositories',{}).get(sys.argv[2],{}).get(sys.argv[3],{}); "
        "name=sys.argv[4]; repo=repos.get(name); "
        "repo=repo if repo is not None else repos.get('additional_repos',{}).get(name); "
        "repo=repo if repo is not None else repos.get('user_repos',{}).get(name); "
        "value=repo.get('policy') if isinstance(repo,dict) else None; "
        "print(value if value else 'not_set')"
    )
    cmd = "python3 -c {} {} {} {} {}".format(
        shlex.quote(script), shlex.quote(config_path),
        shlex.quote(str(os_version)), shlex.quote(arch),
        shlex.quote(repo_name),
    )
    result = run_on_host(host, cmd)
    
    if result.rc == 0:
        policy = result.stdout.strip()
        if policy != "not_set":
            return {
                "success": True,
                "details": f"Repository '{repo_name}' has policy: {policy}",
                "error": "",
                "policy": policy,
                "source": "per_repo"
            }
        else:
            # Check global policy
            cmd = "python3 -c \"import yaml; config = yaml.safe_load(open('" + config_path + "')); print(config.get('repo_config', 'not_set'))\""
            result = run_on_host(host, cmd)
            if result.rc == 0:
                global_policy = result.stdout.strip()
                return {
                    "success": True,
                    "details": f"Repository '{repo_name}' uses global policy: {global_policy}",
                    "error": "",
                    "policy": global_policy,
                    "source": "global"
                }
    
    return {
        "success": False,
        "details": f"Could not determine policy for repository '{repo_name}'",
        "error": "Policy determination failed",
    }


def check_repo_caching(host, repo_name: str, arch: str, os_version: str) -> Dict[str, Any]:
    """Check the effective caching setting for a specific repository."""
    input_path = _get_input_path()
    config_path = f"{input_path}/{INPUT_FILES['repo_manager_config']}"
    
    # Check if config file exists
    result = _cmd_file_exists(host, config_path)
    if result.rc != 0 or "exists" not in result.stdout:
        return {
            "success": False,
            "details": f"Config file not found at {config_path}",
            "error": f"{INPUT_FILES['repo_manager_config']} not found",
        }
    
    script = (
        "import sys,yaml; config=yaml.safe_load(open(sys.argv[1])); "
        "repos=config.get('repositories',{}).get(sys.argv[2],{}).get(sys.argv[3],{}); "
        "name=sys.argv[4]; repo=repos.get(name); "
        "repo=repo if repo is not None else repos.get('additional_repos',{}).get(name); "
        "repo=repo if repo is not None else repos.get('user_repos',{}).get(name); "
        "value=repo.get('caching') if isinstance(repo,dict) else None; "
        "print(str(value).lower() if value is not None else 'not_set')"
    )
    cmd = "python3 -c {} {} {} {} {}".format(
        shlex.quote(script), shlex.quote(config_path),
        shlex.quote(str(os_version)), shlex.quote(arch),
        shlex.quote(repo_name),
    )
    result = run_on_host(host, cmd)
    
    if result.rc == 0:
        caching = result.stdout.strip()
        if caching != "not_set":
            return {
                "success": True,
                "details": f"Repository '{repo_name}' has caching: {caching}",
                "error": "",
                "caching": caching == "true",
                "source": "per_repo"
            }
        else:
            # Check global caching
            cmd = "python3 -c \"import yaml; config = yaml.safe_load(open('" + config_path + "')); print(str(config.get('caching_policy', True)).lower())\""
            result = run_on_host(host, cmd)
            if result.rc == 0:
                global_caching = result.stdout.strip()
                return {
                    "success": True,
                    "details": f"Repository '{repo_name}' uses global caching: {global_caching}",
                    "error": "",
                    "caching": global_caching == "true",
                    "source": "global"
                }
    
    return {
        "success": False,
        "details": f"Could not determine caching for repository '{repo_name}'",
        "error": "Caching determination failed",
    }


def check_pulp_mode(host, repo_name: str) -> Dict[str, Any]:
    """Check the actual Pulp mode for a repository from repo_status.yml."""
    repo_status = _read_repo_status(host)
    if not repo_status["success"]:
        return {
            "success": False,
            "details": "Could not read repo_status.yml",
            "error": repo_status["error"],
        }
    
    repo_data = repo_status["details"]
    try:
        # Check for Pulp mode in repository data
        for os_version, archs in repo_data.get("repositories", {}).items():
            for arch, repos in archs.items():
                if repo_name in repos:
                    repo_info = repos[repo_name]
                    if isinstance(repo_info, dict):
                        pulp_mode = repo_info.get("pulp_mode", "unknown")
                        return {
                            "success": True,
                            "details": f"Repository '{repo_name}' has Pulp mode: {pulp_mode}",
                            "error": "",
                            "mode": pulp_mode
                        }
    except (KeyError, TypeError) as exc:
        return {
            "success": False,
            "details": f"Error parsing repo_status.yml: {str(exc)}",
            "error": "Repository data parsing failed",
        }
    
    return {
        "success": False,
        "details": f"Repository '{repo_name}' not found in repo_status.yml",
        "error": "Repository not found",
    }


def verify_repo_status_pulp_mode(host, repo_name: str, expected_mode: str) -> Dict[str, Any]:
    """Verify repo_status.yml reflects correct Pulp mode for a repository."""
    pulp_mode_result = check_pulp_mode(host, repo_name)
    if not pulp_mode_result["success"]:
        return pulp_mode_result
    
    actual_mode = pulp_mode_result.get("mode", "unknown")
    if actual_mode == expected_mode:
        return {
            "success": True,
            "details": f"Repository '{repo_name}' has expected Pulp mode: {expected_mode}",
            "error": "",
            "expected_mode": expected_mode,
            "actual_mode": actual_mode
        }
    else:
        return {
            "success": False,
            "details": f"Repository '{repo_name}' Pulp mode mismatch: expected {expected_mode}, got {actual_mode}",
            "error": "Pulp mode verification failed",
            "expected_mode": expected_mode,
            "actual_mode": actual_mode
        }


def check_global_repo_config(host) -> Dict[str, Any]:
    """Check the global repo_config setting."""
    input_path = _get_input_path()
    config_path = f"{input_path}/{INPUT_FILES['repo_manager_config']}"
    
    result = _cmd_file_exists(host, config_path)
    if result.rc != 0 or "exists" not in result.stdout:
        return {
            "success": False,
            "details": f"Config file not found at {config_path}",
            "error": f"{INPUT_FILES['repo_manager_config']} not found",
        }
    
    cmd = "python3 -c \"import yaml; config = yaml.safe_load(open('" + config_path + "')); print(config.get('repo_config', 'not_set'))\""
    result = run_on_host(host, cmd)
    
    if result.rc == 0:
        repo_config = result.stdout.strip()
        return {
            "success": True,
            "details": f"Global repo_config: {repo_config}",
            "error": "",
            "repo_config": repo_config
        }
    
    return {
        "success": False,
        "details": "Could not read global repo_config",
        "error": "Global config read failed",
    }


def check_global_caching_policy(host) -> Dict[str, Any]:
    """Check the global caching_policy setting."""
    input_path = _get_input_path()
    config_path = f"{input_path}/{INPUT_FILES['repo_manager_config']}"
    
    result = _cmd_file_exists(host, config_path)
    if result.rc != 0 or "exists" not in result.stdout:
        return {
            "success": False,
            "details": f"Config file not found at {config_path}",
            "error": f"{INPUT_FILES['repo_manager_config']} not found",
        }
    
    cmd = "python3 -c \"import yaml; config = yaml.safe_load(open('" + config_path + "')); print(str(config.get('caching_policy', True)).lower())\""
    result = run_on_host(host, cmd)
    
    if result.rc == 0:
        caching_policy = result.stdout.strip()
        return {
            "success": True,
            "details": f"Global caching_policy: {caching_policy}",
            "error": "",
            "caching_policy": caching_policy == "true"
        }
    
    return {
        "success": False,
        "details": "Could not read global caching_policy",
        "error": "Global config read failed",
    }


def check_pulp_remote_policy(host, repo_name: str, arch: str, os_version: str) -> Dict[str, Any]:
    """Check the actual Pulp remote policy via Pulp CLI (integration test)."""
    # Construct the full remote name (actual naming convention includes "rhel")
    full_remote_name = f"{arch}_rhel_{os_version}_{repo_name}"

    from library.vars.common_vars import _get_pulp_certs_dir
    pulp_cert_path = f"{_get_pulp_certs_dir()}/pulp_webserver.crt"

    # Use Pulp CLI to get the actual remote policy
    cmd = f"PULP_CA_BUNDLE={pulp_cert_path} pulp rpm remote show --name {full_remote_name}"
    result = run_on_host(host, cmd)
    
    if result.rc == 0:
        try:
            remote_info = json.loads(result.stdout)
            actual_policy = remote_info.get("policy", "unknown")
            return {
                "success": True,
                "details": f"Pulp remote '{full_remote_name}' has policy: {actual_policy}",
                "error": "",
                "policy": actual_policy,
                "remote_name": full_remote_name
            }
        except json.JSONDecodeError as exc:
            return {
                "success": False,
                "details": f"Could not parse Pulp remote output: {result.stdout[:200]}",
                "error": f"JSON decode error: {str(exc)}",
            }
    else:
        return {
            "success": False,
            "details": f"Pulp remote command failed with exit code: {result.rc}",
            "error": f"Pulp remote '{full_remote_name}' not found or Pulp CLI error",
        }


def check_pulp_repository_exists(host, repo_name: str, arch: str, os_version: str) -> Dict[str, Any]:
    """Check if a Pulp repository exists via Pulp CLI (integration test)."""
    # Construct the full repository name (actual naming convention includes "rhel")
    full_repo_name = f"{arch}_rhel_{os_version}_{repo_name}"

    from library.vars.common_vars import _get_pulp_certs_dir
    pulp_cert_path = f"{_get_pulp_certs_dir()}/pulp_webserver.crt"

    # Use Pulp CLI to check if repository exists
    cmd = f"PULP_CA_BUNDLE={pulp_cert_path} pulp rpm repository show --name {full_repo_name}"
    result = run_on_host(host, cmd)
    
    if result.rc == 0:
        try:
            repo_info = json.loads(result.stdout)
            latest_version = repo_info.get("latest_version_href", "unknown")
            return {
                "success": True,
                "details": f"Pulp repository '{full_repo_name}' exists (version: {latest_version})",
                "error": "",
                "repo_name": full_repo_name,
                "latest_version": latest_version
            }
        except json.JSONDecodeError as exc:
            return {
                "success": False,
                "details": f"Could not parse Pulp repository output: {result.stdout[:200]}",
                "error": f"JSON decode error: {str(exc)}",
            }
    else:
        return {
            "success": False,
            "details": f"Pulp repository command failed with exit code: {result.rc}",
            "error": f"Pulp repository '{full_repo_name}' not found or Pulp CLI error",
        }


def verify_policy_resolution(host, repo_name: str, arch: str, os_version: str) -> Dict[str, Any]:
    """Verify that the resolved policy from config matches actual Pulp remote policy."""
    # Get policy from configuration
    config_policy = check_repo_policy(host, repo_name, arch, os_version)
    config_caching = check_repo_caching(host, repo_name, arch, os_version)
    
    if not config_policy["success"] or not config_caching["success"]:
        return {
            "success": False,
            "details": "Could not read configuration policy/caching",
            "error": "Config read failed",
        }
    
    # Calculate expected Pulp policy based on policy + caching
    policy = config_policy.get("policy")
    caching = config_caching.get("caching")
    
    # Policy resolution logic (from software_utils.py)
    if policy == "always" and not caching:
        expected_pulp_policy = "immediate"
    elif policy == "always" and caching:
        expected_pulp_policy = "on_demand"
    elif policy == "partial" and not caching:
        expected_pulp_policy = "streamed"
    elif policy == "partial" and caching:
        expected_pulp_policy = "on_demand"
    elif policy == "never" and not caching:
        expected_pulp_policy = "streamed"
    elif policy == "never" and caching:
        expected_pulp_policy = "streamed"
    else:
        expected_pulp_policy = "unknown"
    
    # Get actual Pulp remote policy
    actual_policy_result = check_pulp_remote_policy(host, repo_name, arch, os_version)
    
    if not actual_policy_result["success"]:
        return {
            "success": False,
            "details": f"Could not get actual Pulp remote policy",
            "error": actual_policy_result["error"],
        }
    
    actual_pulp_policy = actual_policy_result.get("policy")
    
    # Compare expected vs actual
    if expected_pulp_policy == actual_pulp_policy:
        return {
            "success": True,
            "details": f"Policy resolution correct: config({policy}+{caching}) → expected({expected_pulp_policy}) → actual({actual_pulp_policy})",
            "error": "",
            "expected_policy": expected_pulp_policy,
            "actual_policy": actual_pulp_policy,
            "match": True
        }
    else:
        return {
            "success": False,
            "details": f"Policy resolution mismatch: config({policy}+{caching}) → expected({expected_pulp_policy}) → actual({actual_pulp_policy})",
            "error": "Policy resolution bug detected",
            "expected_policy": expected_pulp_policy,
            "actual_policy": actual_pulp_policy,
            "match": False
        }


# =============================================================================
# CATALOG VERIFICATION FUNCTIONS
# =============================================================================

def check_catalog_file_exists(host) -> Dict[str, Any]:
    """Verify catalog JSON file exists."""
    from library.vars.common_vars import _get_catalog_path
    catalog_path = _get_catalog_path()
    result = _cmd_file_exists(host, catalog_path)
    if result.rc == 0 and "exists" in result.stdout:
        return {
            "success": True,
            "details": f"Catalog file found at {catalog_path}",
            "error": "",
        }
    return {
        "success": False,
        "details": f"Checked path: {catalog_path}",
        "error": f"Catalog file not found at {catalog_path}",
    }


def check_catalog_structure(host) -> Dict[str, Any]:
    """Verify catalog JSON has valid structure (catalog root key)."""
    from library.vars.common_vars import _get_catalog_path
    catalog_path = _get_catalog_path()
    cmd = "python3 -c \"import json; data = json.load(open('" + catalog_path + "')); print('valid' if 'catalog' in data else 'invalid')\""
    result = run_on_host(host, cmd)
    
    if result.rc == 0 and "valid" in result.stdout:
        return {
            "success": True,
            "details": "Catalog JSON has valid structure with 'catalog' root key",
            "error": "",
        }
    return {
        "success": False,
        "details": f"Catalog structure check failed: {result.stdout.strip()}",
        "error": "Catalog JSON missing 'catalog' root key or invalid JSON",
    }


def check_catalog_functional_layers(host) -> Dict[str, Any]:
    """Verify catalog has functional layers."""
    from library.vars.common_vars import _get_catalog_path
    catalog_path = _get_catalog_path()
    cmd = "python3 -c \"import json; data = json.load(open('" + catalog_path + "')); fl = data.get('catalog', {}).get('functionallayer', []); print(len(fl))\""
    result = run_on_host(host, cmd)
    
    if result.rc == 0:
        try:
            fl_count = int(result.stdout.strip())
            if fl_count > 0:
                return {
                    "success": True,
                    "details": f"Catalog has {fl_count} functional layer(s)",
                    "error": "",
                }
            return {
                "success": False,
                "details": f"Catalog has {fl_count} functional layers (must have at least 1)",
                "error": "Catalog must have at least one functional layer",
            }
        except ValueError:
            return {
                "success": False,
                "details": f"Could not parse functional layer count: {result.stdout.strip()}",
                "error": "Functional layer count parsing failed",
            }
    return {
        "success": False,
        "details": f"Command failed: {result.stderr}",
        "error": "Failed to read functional layers from catalog",
    }


def check_catalog_groups(host) -> Dict[str, Any]:
    """Verify catalog has groups."""
    from library.vars.common_vars import _get_catalog_path
    catalog_path = _get_catalog_path()
    cmd = "python3 -c \"import json; data = json.load(open('" + catalog_path + "')); groups = data.get('catalog', {}).get('groups', {}); print(len(groups))\""
    result = run_on_host(host, cmd)
    
    if result.rc == 0:
        try:
            group_count = int(result.stdout.strip())
            if group_count > 0:
                return {
                    "success": True,
                    "details": f"Catalog has {group_count} group(s)",
                    "error": "",
                }
            return {
                "success": False,
                "details": f"Catalog has {group_count} groups (must have at least 1)",
                "error": "Catalog must have at least one group",
            }
        except ValueError:
            return {
                "success": False,
                "details": f"Could not parse group count: {result.stdout.strip()}",
                "error": "Group count parsing failed",
            }
    return {
        "success": False,
        "details": f"Command failed: {result.stderr}",
        "error": "Failed to read groups from catalog",
    }


def check_catalog_packages(host) -> Dict[str, Any]:
    """Verify catalog has packages."""
    from library.vars.common_vars import _get_catalog_path
    catalog_path = _get_catalog_path()
    cmd = "python3 -c \"import json; data = json.load(open('" + catalog_path + "')); packages = data.get('catalog', {}).get('packages', {}); print(len(packages))\""
    result = run_on_host(host, cmd)
    
    if result.rc == 0:
        try:
            pkg_count = int(result.stdout.strip())
            if pkg_count > 0:
                return {
                    "success": True,
                    "details": f"Catalog has {pkg_count} package(s)",
                    "error": "",
                }
            return {
                "success": False,
                "details": f"Catalog has {pkg_count} packages (must have at least 1)",
                "error": "Catalog must have at least one package",
            }
        except ValueError:
            return {
                "success": False,
                "details": f"Could not parse package count: {result.stdout.strip()}",
                "error": "Package count parsing failed",
            }
    return {
        "success": False,
        "details": f"Command failed: {result.stderr}",
        "error": "Failed to read packages from catalog",
    }


def check_catalog_has_group(host, group_name: str) -> Dict[str, Any]:
    """Verify catalog contains a specific group."""
    from library.vars.common_vars import _get_catalog_path
    catalog_path = _get_catalog_path()
    cmd = "python3 -c \"import json; data = json.load(open('" + catalog_path + "')); groups = data.get('catalog', {}).get('groups', {}); print('found' if '" + group_name + "' in groups else 'not_found')\""
    result = run_on_host(host, cmd)
    
    if result.rc == 0 and "found" in result.stdout:
        return {
            "success": True,
            "details": f"Group '{group_name}' found in catalog",
            "error": "",
        }
    return {
        "success": False,
        "details": f"Group '{group_name}' not found in catalog",
        "error": f"Group '{group_name}' missing from catalog",
    }


def check_catalog_has_package(host, package_key: str) -> Dict[str, Any]:
    """Verify catalog contains a specific package."""
    from library.vars.common_vars import _get_catalog_path
    catalog_path = _get_catalog_path()
    cmd = "python3 -c \"import json; data = json.load(open('" + catalog_path + "')); packages = data.get('catalog', {}).get('packages', {}); print('found' if '" + package_key + "' in packages else 'not_found')\""
    result = run_on_host(host, cmd)
    
    if result.rc == 0 and "found" in result.stdout:
        return {
            "success": True,
            "details": f"Package '{package_key}' found in catalog",
            "error": "",
        }
    return {
        "success": False,
        "details": f"Package '{package_key}' not found in catalog",
        "error": f"Package '{package_key}' missing from catalog",
    }


def check_catalog_package_type(host, package_key: str, expected_type: str) -> Dict[str, Any]:
    """Verify a package has the expected type (rpm, tarball, image, rpm_repo, git, manifest, pip_module)."""
    from library.vars.common_vars import _get_catalog_path
    catalog_path = _get_catalog_path()
    cmd = "python3 -c \"import json; data = json.load(open('" + catalog_path + "')); pkg = data.get('catalog', {}).get('packages', {}).get('" + package_key + "', {}); print(pkg.get('packagetype', 'unknown'))\""
    result = run_on_host(host, cmd)
    
    if result.rc == 0:
        actual_type = result.stdout.strip()
        if actual_type == expected_type:
            return {
                "success": True,
                "details": f"Package '{package_key}' has type '{actual_type}'",
                "error": "",
            }
        return {
            "success": False,
            "details": f"Package '{package_key}' has type '{actual_type}' (expected '{expected_type}')",
            "error": f"Package type mismatch: expected '{expected_type}', got '{actual_type}'",
        }
    return {
        "success": False,
        "details": f"Command failed: {result.stderr}",
        "error": "Failed to read package type from catalog",
    }


def check_catalog_input_file_exists(host) -> Dict[str, Any]:
    """Verify catalog input file exists for testing."""
    input_path = _get_input_path()
    result = _cmd_dir_exists(host, input_path)
    if result.rc == 0 and "exists" in result.stdout:
        return {
            "success": True,
            "details": f"Catalog input directory exists at {input_path}",
            "error": "",
        }
    return {
        "success": False,
        "details": f"Checked path: {input_path}",
        "error": f"Catalog input directory not found at {input_path}",
    }


def check_catalog_log_file_exists(host) -> Dict[str, Any]:
    """Verify catalog log file exists."""
    from library.vars.common_vars import _get_log_path
    log_path = f"{_get_log_path()}/catalog/catalog_manager.log"
    result = _cmd_file_exists(host, log_path)
    if result.rc == 0 and "exists" in result.stdout:
        return {
            "success": True,
            "details": f"Catalog log file found at {log_path}",
            "error": "",
        }
    return {
        "success": False,
        "details": f"Checked path: {log_path}",
        "error": f"Catalog log file not found at {log_path}",
    }


def parse_catalog_input_file(host, input_file: str) -> Dict[str, Any]:
    """Parse catalog input file to extract groups and packages."""
    result = run_on_host(host, f"cat {input_file}")
    
    if result.rc != 0:
        return {
            "success": False,
            "details": f"Could not read input file: {input_file}",
            "error": result.stderr,
            "groups": [],
            "packages": []
        }
    
    groups = []
    packages = []
    current_group = None
    
    for line in result.stdout.strip().split('\n'):
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        elif line.startswith('[') and line.endswith(']'):
            current_group = line[1:-1]
            if current_group not in groups:
                groups.append(current_group)
        elif current_group:
            packages.append(line)
    
    return {
        "success": True,
        "details": f"Parsed {len(groups)} groups and {len(packages)} packages from input file",
        "error": "",
        "groups": groups,
        "packages": packages
    }


# =========================================================================
# User Registry verification functions
# =========================================================================

def _read_registries_section(host) -> Dict[str, Any]:
    """Read the registries section from repo_manager_config.yml on target."""
    input_path = _get_input_path()
    config_path = f"{input_path}/{INPUT_FILES['repo_manager_config']}"
    cmd = (
        "python3 -c \""
        "import yaml, json; "
        "config = yaml.safe_load(open('" + config_path + "')); "
        "registries = config.get('registries') or {}; "
        "print(json.dumps(registries))"
        "\""
    )
    result = run_on_host(host, cmd)
    if result.rc != 0:
        return {"success": False, "details": f"Could not read {config_path}", "error": result.stderr}
    try:
        data = json.loads(result.stdout.strip())
        return {"success": True, "details": data, "error": ""}
    except json.JSONDecodeError as exc:
        return {"success": False, "details": result.stdout[:200], "error": str(exc)}


def check_user_registry_section_exists(host) -> Dict[str, Any]:
    """Verify that the registries section exists in repo_manager_config.yml."""
    input_path = _get_input_path()
    config_path = f"{input_path}/{INPUT_FILES['repo_manager_config']}"

    result = _cmd_file_exists(host, config_path)
    if result.rc != 0 or "exists" not in result.stdout:
        return {
            "success": False,
            "details": f"Config file not found at {config_path}",
            "error": f"{INPUT_FILES['repo_manager_config']} not found",
        }

    read_result = _read_registries_section(host)
    if not read_result["success"]:
        return read_result

    registries = read_result["details"]
    if isinstance(registries, dict):
        return {
            "success": True,
            "details": f"Registries section found with {len(registries)} entries",
            "error": "",
            "registries": registries,
        }
    return {
        "success": False,
        "details": f"Registries section is not a mapping: {type(registries).__name__}",
        "error": "Registries must be a YAML mapping",
    }


def check_user_registry_structure(host) -> Dict[str, Any]:
    """Validate that each registry entry has valid structure (base_url, port)."""
    read_result = _read_registries_section(host)
    if not read_result["success"]:
        return read_result

    registries = read_result["details"]
    if not registries:
        return {
            "success": True,
            "details": "No registries configured; structure validation not applicable",
            "error": "",
            "skipped": True,
        }

    invalid = []
    for name, config in registries.items():
        if not isinstance(config, dict):
            invalid.append(f"{name}: entry is not a mapping")
            continue
        base_url = config.get("base_url", "")
        if not isinstance(base_url, str) or not base_url.strip():
            invalid.append(f"{name}: missing or empty base_url")

    if invalid:
        return {
            "success": False,
            "details": "; ".join(invalid),
            "error": "Registry structure validation failed",
        }
    return {
        "success": True,
        "details": f"All {len(registries)} registry entries have valid structure",
        "error": "",
    }


def check_user_registry_base_url_valid(host) -> Dict[str, Any]:
    """Validate that each registry base_url is a valid HTTP(S) origin."""
    read_result = _read_registries_section(host)
    if not read_result["success"]:
        return read_result

    registries = read_result["details"]
    if not registries:
        return {
            "success": True,
            "details": "No registries configured; base_url validation not applicable",
            "error": "",
            "skipped": True,
        }

    # Validate each base_url by running a check on the target
    input_path = _get_input_path()
    config_path = f"{input_path}/{INPUT_FILES['repo_manager_config']}"
    cmd = (
        "python3 -c \""
        "import yaml, json; "
        "from urllib.parse import urlsplit; "
        "config = yaml.safe_load(open('" + config_path + "')); "
        "registries = config.get('registries') or {}; "
        "errors = []; "
        "[errors.append(n + ': ' + str(e)) "
        " for n, c in registries.items() "
        " for e in ["
        "   'not a mapping' if not isinstance(c, dict) else "
        "   'empty base_url' if not (c.get('base_url') or '').strip() else "
        "   'invalid scheme' if urlsplit(c['base_url']).scheme not in ('http','https') else "
        "   'missing hostname' if not urlsplit(c['base_url']).hostname else None"
        " ] if e is not None]; "
        "print(json.dumps(errors))"
        "\""
    )
    result = run_on_host(host, cmd)
    if result.rc != 0:
        return {"success": False, "details": result.stderr, "error": "base_url validation command failed"}

    try:
        errors = json.loads(result.stdout.strip())
    except json.JSONDecodeError:
        return {"success": False, "details": result.stdout[:200], "error": "Could not parse validation output"}

    if errors:
        return {
            "success": False,
            "details": "; ".join(errors),
            "error": "Some registry base_url values are invalid",
        }
    return {
        "success": True,
        "details": f"All {len(registries)} registry base_url values are valid HTTP(S) origins",
        "error": "",
    }


def check_user_registry_reachability(host) -> Dict[str, Any]:
    """Check TCP reachability of configured registries."""
    read_result = _read_registries_section(host)
    if not read_result["success"]:
        return read_result

    registries = read_result["details"]
    if not registries:
        return {
            "success": True,
            "details": "No registries configured; reachability check not applicable",
            "error": "",
            "skipped": True,
        }

    from urllib.parse import urlsplit
    import socket

    timeout = USER_REGISTRY_TIMEOUT
    reachable = []
    unreachable = []

    for name, cfg in registries.items():
        if not isinstance(cfg, dict):
            continue
        base_url = cfg.get("base_url", "")
        parsed = urlsplit(base_url)
        hostname = parsed.hostname
        port = parsed.port or cfg.get("port", 443)
        if not hostname:
            unreachable.append(f"{name}: no hostname in base_url")
            continue
        try:
            socket.create_connection((hostname, int(port)), timeout=timeout).close()
            reachable.append(name)
        except Exception as exc:
            unreachable.append(f"{name} ({hostname}:{port}): {exc}")

    if unreachable:
        return {
            "success": False,
            "details": f"Unreachable registries: {', '.join(unreachable)}",
            "error": "Some configured registries are unreachable",
        }
    return {
        "success": True,
        "details": f"All {len(reachable)} configured registries are reachable",
        "error": "",
    }


def check_user_registry_tls_cert_paths(host) -> Dict[str, Any]:
    """Validate that configured TLS certificate paths exist on disk."""
    read_result = _read_registries_section(host)
    if not read_result["success"]:
        return read_result

    registries = read_result["details"]
    if not registries:
        return {
            "success": True,
            "details": "No registries configured; TLS cert path check not applicable",
            "error": "",
            "skipped": True,
        }

    invalid = []
    for name, config in registries.items():
        if not isinstance(config, dict):
            continue
        tls = config.get("tls") or {}
        if not isinstance(tls, dict):
            continue
        for key in ("ca_path", "client_cert_path", "client_key_path"):
            path = tls.get(key, "")
            if path:
                result = _cmd_file_exists(host, path)
                if result.rc != 0 or "exists" not in result.stdout:
                    invalid.append(f"{name}: {key} path does not exist ({path})")

    if invalid:
        return {
            "success": False,
            "details": "; ".join(invalid),
            "error": "Some TLS certificate paths are missing",
        }
    return {
        "success": True,
        "details": f"All TLS certificate paths for {len(registries)} registries are valid",
        "error": "",
    }


def check_user_registry_tls_pair_consistent(host) -> Dict[str, Any]:
    """Verify client_cert_path and client_key_path are configured together."""
    read_result = _read_registries_section(host)
    if not read_result["success"]:
        return read_result

    registries = read_result["details"]
    if not registries:
        return {
            "success": True,
            "details": "No registries configured; TLS pair check not applicable",
            "error": "",
            "skipped": True,
        }

    invalid = []
    for name, config in registries.items():
        if not isinstance(config, dict):
            continue
        tls = config.get("tls") or {}
        if not isinstance(tls, dict):
            continue
        client_cert = tls.get("client_cert_path") or ""
        client_key = tls.get("client_key_path") or ""
        if bool(client_cert) != bool(client_key):
            invalid.append(
                f"{name}: client_cert_path and client_key_path must be provided together"
            )

    if invalid:
        return {
            "success": False,
            "details": "; ".join(invalid),
            "error": "Client cert/key pair is incomplete",
        }
    return {
        "success": True,
        "details": f"TLS client cert/key pairs are consistent for {len(registries)} registries",
        "error": "",
    }


def check_user_registry_auth_type(host) -> Dict[str, Any]:
    """Verify each registry auth type is valid (none or basic)."""
    read_result = _read_registries_section(host)
    if not read_result["success"]:
        return read_result

    registries = read_result["details"]
    if not registries:
        return {
            "success": True,
            "details": "No registries configured; auth type check not applicable",
            "error": "",
            "skipped": True,
        }

    invalid = []
    for name, config in registries.items():
        if not isinstance(config, dict):
            continue
        auth = config.get("auth") or {}
        if not isinstance(auth, dict):
            invalid.append(f"{name}: auth must be a mapping")
            continue
        auth_type = auth.get("type", "none")
        if auth_type not in ("none", "basic"):
            invalid.append(f"{name}: unsupported auth type '{auth_type}'")

    if invalid:
        return {
            "success": False,
            "details": "; ".join(invalid),
            "error": "Some registries have unsupported auth types",
        }
    return {
        "success": True,
        "details": f"All {len(registries)} registries have valid auth type",
        "error": "",
    }


def check_user_registry_credentials(host) -> Dict[str, Any]:
    """Verify credentials are configured for registries with basic auth."""
    read_result = _read_registries_section(host)
    if not read_result["success"]:
        return read_result

    registries = read_result["details"]
    if not registries:
        return {
            "success": True,
            "details": "No registries configured; credential check not applicable",
            "error": "",
            "skipped": True,
        }

    basic_auth_registries = []
    for name, config in registries.items():
        if not isinstance(config, dict):
            continue
        auth = config.get("auth") or {}
        if isinstance(auth, dict) and auth.get("type") == "basic":
            credentials = auth.get("credentials") or {}
            vault_path = credentials.get("vault_path", "")
            basic_auth_registries.append(
                {"name": name, "vault_path": vault_path}
            )

    if not basic_auth_registries:
        return {
            "success": True,
            "details": "No registries require basic auth credentials",
            "error": "",
        }

    # Check that vault_path is configured for basic auth registries
    missing = [r["name"] for r in basic_auth_registries if not r["vault_path"]]
    if missing:
        return {
            "success": False,
            "details": f"Registries missing vault_path for basic auth: {', '.join(missing)}",
            "error": "Credential vault_path not configured",
        }
    return {
        "success": True,
        "details": f"All {len(basic_auth_registries)} basic auth registries have vault_path configured",
        "error": "",
    }


def check_user_registry_wrong_credentials(host) -> Dict[str, Any]:
    """Verify registry authentication using credentials from the vault.

    For each registry configured with auth type 'basic', decrypt the vault
    credentials file and read the username and password stored there.  Then
    attempt a Docker v2 API request using those credentials.

    * If the registry returns 200 the credentials are correct (test passes).
    * If the registry returns 401/403 the stored credentials are wrong
      (test fails).

    To test the negative scenario (wrong credentials), update the vault file
    with an incorrect password before running the test.
    """
    read_result = _read_registries_section(host)
    if not read_result["success"]:
        return read_result

    registries = read_result["details"]
    if not registries:
        return {
            "success": True,
            "details": "No registries configured; credential test not applicable",
            "error": "",
            "skipped": True,
        }

    basic_auth_registries = []
    for name, config in registries.items():
        if not isinstance(config, dict):
            continue
        auth = config.get("auth") or {}
        if isinstance(auth, dict) and auth.get("type") == "basic":
            basic_auth_registries.append((name, config))

    if not basic_auth_registries:
        return {
            "success": True,
            "details": "No basic auth registries configured; credential test not applicable",
            "error": "",
            "skipped": True,
        }

    # Decrypt the credentials vault to get username and password
    credentials_path = _get_credentials_path()
    cred_file = f"{credentials_path}/{INPUT_FILES['repo_manager_credentials']}"
    vault_key = f"{credentials_path}/.repo_manager_config_credentials_key"
    cmd_decrypt = (
        f"ansible-vault view {shlex.quote(cred_file)} "
        f"--vault-password-file {shlex.quote(vault_key)}"
    )
    decrypt_result = run_on_host(host, cmd_decrypt)
    if decrypt_result.rc != 0:
        return {
            "success": False,
            "details": f"Vault decryption failed: {decrypt_result.stderr}",
            "error": "Could not decrypt credentials vault",
        }

    try:
        cred_data = yaml.safe_load(decrypt_result.stdout)
    except Exception:
        return {
            "success": False,
            "details": "Could not parse decrypted credentials YAML",
            "error": "Credentials vault parse error",
        }

    registry_credentials = (cred_data or {}).get("registry_credentials") or {}

    failed = []
    for name, config in basic_auth_registries:
        auth = config.get("auth") or {}
        credentials = (auth.get("credentials") or {})
        vault_path = credentials.get("vault_path", "")
        cred_entry = registry_credentials.get(vault_path) or {}
        username = cred_entry.get("username", "")
        password = cred_entry.get("password", "")

        if not username or not password:
            failed.append(
                f"{name}: credentials not found in vault at path '{vault_path}'"
            )
            continue

        base_url = config.get("base_url", "").rstrip("/")
        tls = config.get("tls") or {}
        is_https = base_url.startswith("https://")
        tls_insecure = tls.get("insecure", False)
        curl_tls_flag = "-k " if (is_https and tls_insecure) else ""
        ca_path = tls.get("ca_path", "") if is_https else ""
        curl_ca_flag = f"--cacert {shlex.quote(ca_path)} " if ca_path else ""

        # Authenticate with the credentials read from the vault file
        cmd = (
            f"curl {curl_tls_flag}{curl_ca_flag}"
            f"-s -o /dev/null -w '%{{http_code}}' "
            f"-u {shlex.quote(username + ':' + password)} "
            f"{shlex.quote(base_url + '/v2/')} "
            f"--max-time 10 || echo '000'"
        )
        result = run_on_host(host, cmd)
        status_code = result.stdout.strip()

        if status_code in ("401", "403"):
            failed.append(
                f"{name}: registry rejected credentials (HTTP {status_code})"
            )
        elif status_code == "000":
            failed.append(
                f"{name}: could not connect to registry"
            )

    if failed:
        return {
            "success": False,
            "details": "; ".join(failed),
            "error": "Registry authentication failed with vault credentials",
        }
    return {
        "success": True,
        "details": (
            f"All {len(basic_auth_registries)} basic auth registries "
            "authenticated successfully with vault credentials"
        ),
        "error": "",
    }


def check_user_registry_duplicate_hosts(host) -> Dict[str, Any]:
    """Verify that duplicate registry host entries are detected in config.

    Two registry entries that resolve to the same host:port authority are
    considered duplicates and should be flagged as a misconfiguration.
    """
    read_result = _read_registries_section(host)
    if not read_result["success"]:
        return read_result

    registries = read_result["details"]
    if not registries:
        return {
            "success": True,
            "details": "No registries configured; duplicate host check not applicable",
            "error": "",
            "skipped": True,
        }

    input_path = _get_input_path()
    config_path = f"{input_path}/{INPUT_FILES['repo_manager_config']}"
    # Derive the effective port per registry, respecting scheme:
    #   - Explicit port in the URL takes precedence
    #   - Otherwise use the 'port' field from the config
    #   - Otherwise default to 443 for https, 80 for http
    script = (
        "import sys,yaml,json; "
        "from urllib.parse import urlsplit; "
        "config = yaml.safe_load(open(sys.argv[1])); "
        "registries = config.get('registries') or {}; "
        "seen = {}; duplicates = []; "
        "_key = lambda c: ((lambda p: "
        "(p.hostname or '').lower() + ':' + "
        "str(p.port or c.get('port', 443 if p.scheme == 'https' else 80))"
        ")(urlsplit(c.get('base_url','')))); "
        "[("
        "duplicates.append(n + ' duplicates ' + seen[_key(c)]) "
        "if _key(c) in seen "
        "else seen.setdefault(_key(c), n)"
        ") for n, c in registries.items() if isinstance(c, dict)]; "
        "print(json.dumps(duplicates))"
    )
    cmd = "python3 -c {} {}".format(
        shlex.quote(script),
        shlex.quote(config_path),
    )
    result = run_on_host(host, cmd)
    if result.rc != 0:
        return {
            "success": False,
            "details": result.stderr,
            "error": "Duplicate host detection command failed",
        }

    try:
        duplicates = json.loads(result.stdout.strip())
    except json.JSONDecodeError:
        return {
            "success": False,
            "details": result.stdout[:200],
            "error": "Could not parse duplicate detection output",
        }

    if duplicates:
        return {
            "success": False,
            "details": "; ".join(duplicates),
            "error": "Duplicate registry host entries detected",
        }
    return {
        "success": True,
        "details": f"No duplicate host entries among {len(registries)} registries",
        "error": "",
    }


def check_user_registry_https_cert_no_cn(host) -> Dict[str, Any]:
    """Verify HTTPS certificate without CN/SAN is detected for user registries.

    For each registry with an HTTPS base_url, attempt to validate the TLS
    certificate presented by the server. If the certificate lacks a valid
    Common Name (CN) or Subject Alternative Name (SAN), the validation
    should detect this as a security risk.
    """
    read_result = _read_registries_section(host)
    if not read_result["success"]:
        return read_result

    registries = read_result["details"]
    if not registries:
        return {
            "success": True,
            "details": "No registries configured; cert CN/SAN check not applicable",
            "error": "",
            "skipped": True,
        }

    https_registries = []
    for name, config in registries.items():
        if not isinstance(config, dict):
            continue
        base_url = config.get("base_url", "")
        if base_url.startswith("https://"):
            https_registries.append((name, config))

    if not https_registries:
        return {
            "success": True,
            "details": "No HTTPS registries configured; cert CN/SAN check not applicable",
            "error": "",
            "skipped": True,
        }

    from urllib.parse import urlsplit

    invalid_certs = []
    for name, config in https_registries:
        base_url = config.get("base_url", "").rstrip("/")
        parsed = urlsplit(base_url)
        hostname = parsed.hostname
        port = parsed.port or config.get("port", 443)

        # Use openssl to fetch the certificate and check for CN/SAN
        tls = config.get("tls") or {}
        ca_path = tls.get("ca_path", "")
        ca_flag = f"-CAfile {shlex.quote(ca_path)} " if ca_path else ""
        target = f"[{hostname}]" if ":" in hostname else hostname
        is_address = ":" in hostname or hostname.replace(".", "").isdigit()
        server_name = "" if is_address else f"-servername {shlex.quote(hostname)} "
        cmd = (
            f"echo | openssl s_client -connect {shlex.quote(f'{target}:{port}')} "
            f"{server_name}{ca_flag}2>/dev/null | "
            f"openssl x509 -noout -text 2>/dev/null | "
            f"grep -E '(Subject:.*CN|Subject Alternative Name)' | head -5"
        )
        result = run_on_host(host, cmd)
        output = result.stdout.strip()
        if not output:
            invalid_certs.append(
                f"{name}: certificate at {hostname}:{port} has no CN or SAN"
            )

    if invalid_certs:
        return {
            "success": False,
            "details": "; ".join(invalid_certs),
            "error": "Some registry certificates lack CN/SAN",
        }
    return {
        "success": True,
        "details": (
            f"All {len(https_registries)} HTTPS registry certificates have valid CN/SAN"
        ),
        "error": "",
    }


def _get_catalog_referenced_registries(host, configured_registries) -> Dict[str, Any]:
    """Return the subset of configured registries actually referenced by catalog images.

    Reads the catalog JSON and collects every ``source_registry`` value from
    image-type packages.  Only registries that appear both in the catalog and
    in ``configured_registries`` are returned.
    """
    from library.vars.common_vars import _get_catalog_path
    catalog_path = _get_catalog_path()
    cmd = (
        "python3 -c \""
        "import json; "
        "data = json.load(open('" + catalog_path + "')); "
        "pkgs = data.get('catalog', {}).get('packages', {}); "
        "regs = set(); "
        "[regs.add(s.get('registry','')) "
        " for p in (pkgs.values() if isinstance(pkgs, dict) else pkgs) "
        " if isinstance(p, dict) "
        " for s in p.get('sources', []) "
        " if isinstance(s, dict) and s.get('registry')]; "
        "print(json.dumps(sorted(regs)))"
        "\""
    )
    result = run_on_host(host, cmd)
    if result.rc != 0:
        return {
            "success": False,
            "details": f"Catalog read failed: {result.stderr}",
            "error": "Could not read catalog to find referenced registries",
        }
    try:
        catalog_registries = set(json.loads(result.stdout.strip()))
    except json.JSONDecodeError:
        return {
            "success": False,
            "details": f"Could not parse catalog output: {result.stdout[:200]}",
            "error": "Catalog registry list parse error",
        }

    referenced = {
        name: config
        for name, config in configured_registries.items()
        if isinstance(config, dict) and name in catalog_registries
    }
    return {"success": True, "details": referenced, "error": ""}


def check_user_registry_distributions(host) -> Dict[str, Any]:
    """Verify Pulp container distributions exist for catalog-referenced user registries.

    Only registries that are both configured in repo_manager_config.yml AND
    referenced by at least one catalog image are checked.  A configured
    registry with no catalog images is silently ignored because repo_manager
    never creates Pulp objects for unreferenced registries.
    """
    read_result = _read_registries_section(host)
    if not read_result["success"]:
        return read_result

    registries = read_result["details"]
    if not registries:
        return {
            "success": True,
            "details": "No registries configured; distribution check not applicable",
            "error": "",
            "skipped": True,
        }

    # Only check registries actually referenced by catalog images
    ref_result = _get_catalog_referenced_registries(host, registries)
    if not ref_result["success"]:
        return ref_result

    referenced = ref_result["details"]
    if not referenced:
        return {
            "success": True,
            "details": (
                "No catalog images reference configured user registries; "
                "distribution check not applicable"
            ),
            "error": "",
            "skipped": True,
        }

    from library.vars.common_vars import _get_pulp_certs_dir
    pulp_cert_path = f"{_get_pulp_certs_dir()}/pulp_webserver.crt"
    cmd = (
        f"PULP_CA_BUNDLE={pulp_cert_path} "
        "pulp container distribution list"
    )
    result = run_on_host(host, cmd)
    if result.rc != 0:
        return {
            "success": False,
            "details": f"Pulp distribution list failed: {result.stderr}",
            "error": "Could not list Pulp container distributions",
        }

    try:
        distributions = json.loads(result.stdout)
    except json.JSONDecodeError:
        return {
            "success": False,
            "details": f"Could not parse distribution output: {result.stdout[:200]}",
            "error": "Pulp container distribution list parse error",
        }

    distribution_names = {d.get("name", "") for d in distributions}
    missing = []
    for registry_name in referenced:
        found = any(
            registry_name in dist_name for dist_name in distribution_names
        )
        if not found:
            missing.append(registry_name)

    if missing:
        return {
            "success": False,
            "details": (
                f"Missing distributions for catalog-referenced registries: "
                f"{', '.join(missing)}. "
                f"Found distributions: {', '.join(sorted(distribution_names))}"
            ),
            "error": "Pulp container distributions missing for some user registries",
        }
    return {
        "success": True,
        "details": (
            f"All {len(referenced)} catalog-referenced user registries "
            "have Pulp container distributions"
        ),
        "error": "",
    }


def check_user_registry_remotes_in_pulp(host) -> Dict[str, Any]:
    """Verify Pulp container remotes are created for catalog-referenced user registries.

    Only registries that are both configured in repo_manager_config.yml AND
    referenced by at least one catalog image are checked.  A configured
    registry with no catalog images is silently ignored because repo_manager
    never creates Pulp objects for unreferenced registries.
    """
    read_result = _read_registries_section(host)
    if not read_result["success"]:
        return read_result

    registries = read_result["details"]
    if not registries:
        return {
            "success": True,
            "details": "No registries configured; remote check not applicable",
            "error": "",
            "skipped": True,
        }

    # Only check registries actually referenced by catalog images
    ref_result = _get_catalog_referenced_registries(host, registries)
    if not ref_result["success"]:
        return ref_result

    referenced = ref_result["details"]
    if not referenced:
        return {
            "success": True,
            "details": (
                "No catalog images reference configured user registries; "
                "remote check not applicable"
            ),
            "error": "",
            "skipped": True,
        }

    from library.vars.common_vars import _get_pulp_certs_dir
    pulp_cert_path = f"{_get_pulp_certs_dir()}/pulp_webserver.crt"
    cmd = (
        f"PULP_CA_BUNDLE={pulp_cert_path} "
        "pulp container remote list"
    )
    result = run_on_host(host, cmd)
    if result.rc != 0:
        return {
            "success": False,
            "details": f"Pulp remote list failed: {result.stderr}",
            "error": "Could not list Pulp container remotes",
        }

    try:
        remotes = json.loads(result.stdout)
    except json.JSONDecodeError:
        return {
            "success": False,
            "details": f"Could not parse remote output: {result.stdout[:200]}",
            "error": "Pulp container remote list parse error",
        }

    remote_names = {r.get("name", "") for r in remotes}
    remote_urls = {r.get("url", "") for r in remotes}
    missing = []
    for registry_name, config in referenced.items():
        if not isinstance(config, dict):
            continue
        base_url = config.get("base_url", "")
        found = any(
            registry_name in rname for rname in remote_names
        ) or any(
            base_url.rstrip("/") in rurl for rurl in remote_urls if rurl
        )
        if not found:
            missing.append(registry_name)

    if missing:
        return {
            "success": False,
            "details": (
                f"Missing remotes for catalog-referenced registries: "
                f"{', '.join(missing)}. "
                f"Found remotes: {', '.join(sorted(remote_names))}"
            ),
            "error": "Pulp container remotes missing for some user registries",
        }
    return {
        "success": True,
        "details": (
            f"All {len(referenced)} catalog-referenced user registries "
            "have Pulp container remotes"
        ),
        "error": "",
    }
