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

"""Hosted GitLab runner isolation: executor network, config reconcile, per-arch helper pins."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

_ROLES = Path(__file__).resolve().parents[5] / "src" / "build_stream" / "roles"
_DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")
_ARCHES = ("x86_64", "arm64")


def _load(path: Path):
    """Return the parsed YAML document at ``path``."""
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _tasks():
    """Return the hosted_gitlab deploy_runner tasks."""
    return _load(_ROLES / "hosted_gitlab" / "tasks" / "deploy_runner.yml")


def _task(name: str):
    """Return the deploy_runner task called ``name``."""
    return next(task for task in _tasks() if task.get("name") == name)


def test_helper_digests_are_keyed_per_architecture_in_both_roles():
    """Hosted and cleanup roles pin one verified digest per helper architecture."""
    hosted = _load(_ROLES / "hosted_gitlab" / "vars" / "main.yml")
    cleanup = _load(_ROLES / "cleanup_gitlab" / "vars" / "main.yml")
    version = hosted["gitlab_runner_helper_image_version"]
    expected = {f"{arch}-{version}" for arch in _ARCHES}
    assert set(hosted["gitlab_runner_helper_image_digests"]) == expected
    assert hosted["gitlab_runner_helper_image_digests"] == cleanup["gitlab_runner_helper_image_digests"]
    assert all(_DIGEST.match(digest) for digest in hosted["gitlab_runner_helper_image_digests"].values())
    assert len(set(hosted["gitlab_runner_helper_image_digests"].values())) == len(expected)


def test_helper_image_is_resolved_from_architecture_and_digest_map():
    """The helper reference is built from the architecture tag and its own digest."""
    task = _task("Resolve helper image tag and digest")
    resolved = task["ansible.builtin.set_fact"]["gitlab_runner_helper_image_resolved"]
    assert "gitlab_runner_helper_arch" in resolved
    assert "gitlab_runner_helper_image_digests[" in resolved


def test_registration_sets_executor_network_mode():
    """Registration passes --docker-network-mode so job and helper containers join the network."""
    registration_block = _task("Register GitLab Runner using a transient tmpfs token file")
    registration = next(
        task for task in registration_block["block"]
        if task.get("name") == "Register GitLab Runner with authentication token"
    )
    command = registration["containers.podman.podman_container"]["command"]
    assert "--docker-network-mode {{ gitlab_runner_network_name | quote }}" in command[1]


def test_existing_config_is_reconciled_for_every_managed_field():
    """An existing config.toml is brought in line for image, helper, pull policy and network."""
    task = _task("Reconcile managed executor settings in the runner configuration")
    patterns = {item["regexp"]: item["line"] for item in task["loop"]}
    for key in ("image", "helper_image", "pull_policy", "network_mode"):
        assert any(re.search(pattern, f"    {key} = x") for pattern in patterns), key
    assert "gitlab_runner_network_name" in patterns[r"^\s*network_mode\s*="]
    assert "gitlab_runner_helper_image_resolved" in patterns[r"^\s*helper_image\s*="]


def test_runner_restarts_when_quadlet_or_config_changes():
    """A reconciled config or a changed Quadlet restarts the runner service."""
    condition = _task("Set runner restart condition")["ansible.builtin.set_fact"]["_runner_should_restart"]
    assert "gitlab_runner_config_reconciled.changed" in condition
    assert "runner_quadlet_deployed.changed" in condition
    state = _task("Enable and start GitLab runner service via quadlet")["ansible.builtin.systemd_service"]["state"]
    assert "_runner_should_restart" in state


def test_cleanup_removes_helper_image_for_every_architecture():
    """Cleanup removes each per-architecture pinned helper image."""
    tasks = _load(_ROLES / "cleanup_gitlab" / "tasks" / "cleanup_runner.yml")
    task = next(t for t in tasks if t.get("name") == "Remove pinned GitLab runner helper images for every architecture")
    assert "gitlab_runner_helper_image_digests | dict2items" in task["loop"]
