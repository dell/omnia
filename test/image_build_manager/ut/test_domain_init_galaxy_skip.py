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
# pylint: disable=redefined-outer-name

"""Tests for the Galaxy skip logic in image_build_manager/domain-init.sh.

The collections already installed at the pinned versions must not be fetched
again, so a short Galaxy outage does not fail setup, but --force-deps must
still reinstall them so a damaged collection can be repaired.
"""

import json
import pathlib
import re
import subprocess

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
DOMAIN_INIT = REPO_ROOT / "src" / "image_build_manager" / "domain-init.sh"
FUNCTIONS = (
    "_checksum_file",
    "_deps_cache_dir",
    "_collection_dir",
    "_collection_installed",
    "_collections_installed",
    "install_dependencies",
)
REQUIREMENTS = (
    "collections:\n"
    "  - name: ansible.posix\n"
    "    version: 1.6.1\n"
    "  - name: community.general\n"
    '    version: "10.0.0"\n'
)


def _function_source(text, name):
    """Return the source of one top-level bash function from domain-init.sh."""
    match = re.search(rf"^{name}\(\) \{{\n.*?^\}}\n", text, re.S | re.M)
    assert match, f"{name} not found in domain-init.sh"
    return match.group(0)


def _install_collection(home, name, version, subdir="plugins", base=None):
    """Create a fake installed collection under the given HOME (or under ``base``)."""
    namespace, collection = name.split(".")
    base = base if base is not None else home / ".ansible/collections"
    root = base / "ansible_collections" / namespace / collection
    (root / subdir).mkdir(parents=True)
    (root / "MANIFEST.json").write_text(
        json.dumps({"collection_info": {"version": version}}), encoding="utf-8"
    )


@pytest.fixture
def env(tmp_path):
    """Build a sandbox with fake ansible-galaxy, requirements.yml and HOME."""
    home = tmp_path / "home"
    home.mkdir()
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    galaxy_log = tmp_path / "galaxy.log"
    galaxy = bin_dir / "ansible-galaxy"
    galaxy.write_text(f'#!/bin/bash\necho "$@" >> "{galaxy_log}"\n', encoding="utf-8")
    galaxy.chmod(0o755)
    (tmp_path / "requirements.yml").write_text(REQUIREMENTS, encoding="utf-8")
    return {"home": home, "bin": bin_dir, "log": galaxy_log, "root": tmp_path}


def _run(env, force_deps, extra_env=None, expect_ok=True):
    """Run install_dependencies from domain-init.sh and report whether Galaxy ran."""
    text = DOMAIN_INIT.read_text(encoding="utf-8")
    functions = "\n".join(_function_source(text, name) for name in FUNCTIONS)
    script = (
        "set -euo pipefail\n"
        f'SCRIPT_DIR="{env["root"]}"\nDOMAIN_NAME=image_build_manager\n'
        f'OMNIA_DATA_PATH="{env["root"]}/data"\nFORCE_DEPS={force_deps}\n'
        "GREEN=''; YELLOW=''; RED=''; NC=''\n"
        f"{functions}\ninstall_dependencies\n"
    )
    result = subprocess.run(
        ["bash", "-c", script],
        env={"PATH": f'{env["bin"]}:/usr/bin:/bin', "HOME": str(env["home"]),
             **(extra_env or {})},
        capture_output=True, text=True, check=False,
    )
    if expect_ok:
        assert result.returncode == 0, result.stderr
    env["result"] = result
    return env["log"].exists()


def test_installed_collections_skip_galaxy(env):
    """Installed collections skip galaxy."""
    _install_collection(env["home"], "ansible.posix", "1.6.1")
    _install_collection(env["home"], "community.general", "10.0.0", "roles")
    assert _run(env, "false") is False


def test_force_deps_reinstalls_installed_collections(env):
    """Force deps reinstalls installed collections."""
    _install_collection(env["home"], "ansible.posix", "1.6.1")
    _install_collection(env["home"], "community.general", "10.0.0")
    assert _run(env, "true") is True
    assert "--force" in env["log"].read_text(encoding="utf-8")


def test_version_mismatch_runs_galaxy(env):
    """Version mismatch runs galaxy."""
    _install_collection(env["home"], "ansible.posix", "1.6.1")
    _install_collection(env["home"], "community.general", "9.9.9")
    assert _run(env, "false") is True


def test_last_requirement_entry_is_checked(env):
    """Last requirement entry is checked."""
    _install_collection(env["home"], "ansible.posix", "1.6.1")
    assert _run(env, "false") is True


def test_collection_without_plugins_or_roles_runs_galaxy(env):
    """Collection without plugins or roles runs galaxy."""
    _install_collection(env["home"], "ansible.posix", "1.6.1")
    _install_collection(env["home"], "community.general", "10.0.0", "docs")
    assert _run(env, "false") is True


def test_collections_path_variable_is_honoured(env):
    """Collections path variable is honoured."""
    elsewhere = env["root"] / "elsewhere"
    _install_collection(env["home"], "ansible.posix", "1.6.1", base=elsewhere)
    _install_collection(env["home"], "community.general", "10.0.0", base=elsewhere)
    assert _run(env, "false", {"ANSIBLE_COLLECTIONS_PATH": str(elsewhere)}) is False


def test_collections_in_any_directory_of_the_path_count(env):
    """Collections in any directory of the path count."""
    first, second = env["root"] / "first", env["root"] / "second"
    _install_collection(env["home"], "ansible.posix", "1.6.1", base=first)
    _install_collection(env["home"], "community.general", "10.0.0", base=second)
    assert _run(env, "false", {"ANSIBLE_COLLECTIONS_PATH": f"{first}:{second}"}) is False


def test_home_collections_are_ignored_when_the_path_variable_points_elsewhere(env):
    """Home collections are ignored when the path variable points elsewhere."""
    _install_collection(env["home"], "ansible.posix", "1.6.1")
    _install_collection(env["home"], "community.general", "10.0.0")
    assert _run(env, "false", {"ANSIBLE_COLLECTIONS_PATH": str(env["root"] / "empty")}) is True


def _flaky_galaxy(env, failures):
    """Make ansible-galaxy fail ``failures`` times, then succeed; make sleep instant."""
    counter = env["root"] / "attempts"
    galaxy = env["bin"] / "ansible-galaxy"
    galaxy.write_text(
        '#!/bin/bash\necho "$@" >> "' + str(env["log"]) + '"\n'
        f'n=$(cat "{counter}" 2>/dev/null || echo 0); n=$((n+1)); echo $n > "{counter}"\n'
        f'[ "$n" -gt {failures} ]\n', encoding="utf-8")
    sleeper = env["bin"] / "sleep"
    sleeper.write_text("#!/bin/bash\nexit 0\n", encoding="utf-8")
    sleeper.chmod(0o755)
    return counter


def test_failed_galaxy_install_is_retried_until_it_succeeds(env):
    """Failed galaxy install is retried until it succeeds."""
    counter = _flaky_galaxy(env, failures=2)
    assert _run(env, "false") is True
    assert counter.read_text(encoding="utf-8").strip() == "3"


def test_galaxy_install_gives_up_after_three_attempts(env):
    """Galaxy install gives up after three attempts."""
    counter = _flaky_galaxy(env, failures=99)
    _run(env, "false", expect_ok=False)
    assert env["result"].returncode != 0
    assert counter.read_text(encoding="utf-8").strip() == "3"
