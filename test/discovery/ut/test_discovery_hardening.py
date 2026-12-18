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

"""Unit tests for failure handling, link publication and credential hardening.

Covers a failed inventory page failing the whole run (TC-FVT-013, TC-NFT-008),
the order in which the canonical mapping link is published (TC-FVT-013,
TC-UT-008), credential files that are never decrypted in place and are
validated and serialized safely (TC-NFT-005, TC-UT-005) and the selected-address
guard of the connectivity check (TC-FVT-014).
"""

# Pytest injects fixtures by reusing fixture function names as test arguments,
# and descriptive test names make per-test docstrings redundant.
# pylint: disable=missing-function-docstring,redefined-outer-name,protected-access,too-few-public-methods

import importlib.util
import json
import logging
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path
from unittest import mock

import pytest
import requests
import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
SRC_DIR = REPO_ROOT / "src" / "discovery"
ROLES = SRC_DIR / "roles"
MODULES = SRC_DIR / "plugins" / "modules"
RULES_FILE = (
    SRC_DIR
    / "plugins"
    / "module_utils"
    / "discovery_validation"
    / "schema"
    / "credential_rules.json"
)
VENV_BIN = Path("/opt/omnia/venv/bin")


def _load_module(name, path):
    """Load a source file as an importable module without installing it."""
    spec = importlib.util.spec_from_file_location(name, str(path))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


inventory = _load_module("ome_server_inventory_hardening", MODULES / "ome_server_inventory.py")
credentials_module = _load_module(
    "validate_credentials_hardening", MODULES / "validate_credentials.py"
)


def _tool(name):
    found = shutil.which(name) or (str(VENV_BIN / name) if (VENV_BIN / name).exists() else None)
    if not found:
        pytest.skip(f"{name} is not installed")
    return found


# ─── A failed inventory page fails the whole run (TC-FVT-013, TC-NFT-008) ─────


def _page(status, count=3, items=None):
    response = mock.MagicMock()
    response.status_code = status
    response.json.return_value = {"@odata.count": count, "value": items or []}
    return response


def _client(mechanism="omrs", page_size=2):
    client = inventory.OMEClient(
        "10.0.0.5", "admin", "secret", page_size=page_size, discovery_mechanism=mechanism
    )
    client.session = mock.MagicMock()
    return client


@pytest.fixture(autouse=True)
def _no_backoff():
    with mock.patch.object(inventory.time, "sleep"):
        yield


class TestInventoryPageFailure:
    """TC-FVT-013 / TC-NFT-008: a partial inventory is never returned."""

    def test_complete_inventory_is_returned(self):
        client = _client()
        client.session.request.side_effect = [
            _page(200, 3, [{"Id": 1}, {"Id": 2}]),
            _page(200, 3, [{"Id": 3}]),
        ]
        items, stats = client.get_paginated("https://10.0.0.5/api/v1/DeviceService/Devices")
        assert [item["Id"] for item in items] == [1, 2, 3]
        assert stats["pages_fetched"] == 2

    @pytest.mark.parametrize("status", [401, 403, 404, 503])
    def test_later_page_failure_fails_the_collection(self, status):
        client = _client()
        client.session.request.side_effect = [
            _page(200, 3, [{"Id": 1}, {"Id": 2}]),
            _page(status),
            _page(status),
            _page(status),
        ]
        with pytest.raises(requests.exceptions.HTTPError) as error:
            client.get_paginated("https://10.0.0.5/api/v1/DeviceService/Devices")
        assert error.value.response.status_code == status
        assert "OMRS" in str(error.value) and str(status) in str(error.value)

    def test_first_page_failure_fails_the_collection(self):
        client = _client()
        client.session.request.side_effect = [_page(401)]
        with pytest.raises(requests.exceptions.HTTPError):
            client.get_paginated("https://10.0.0.5/api/v1/DeviceService/Devices")

    def test_failure_is_reported_for_group_inventory_too(self):
        client = _client("ome")
        client.session.request.side_effect = [_page(503)] * 3
        with pytest.raises(requests.exceptions.HTTPError) as error:
            client.build_device_group_map()
        assert "OME returned HTTP 503" in str(error.value)

    @pytest.mark.parametrize(("mechanism", "label"), [("ome", "OME"), ("omrs", "OMRS")])
    def test_log_lines_name_the_selected_console(self, mechanism, label, caplog):
        client = _client(mechanism)
        client.session.request.side_effect = [_page(200, 2, [{"Id": 1}, {"Id": 2}])]
        with caplog.at_level(logging.INFO):
            client.get_paginated("https://10.0.0.5/api/DeviceService/Devices")
        assert f"{label} page 1/1 fetched" in caplog.text
        assert f"{label} pagination" in caplog.text

    def test_retry_warning_names_the_selected_console(self, caplog):
        client = _client("omrs")
        client.session.request.side_effect = [_page(503)] * 3
        with caplog.at_level(logging.WARNING):
            client._request_with_retry("GET", "https://10.0.0.5/api/v1/x")
        assert "OMRS returned 503" in caplog.text
        assert "OME returned" not in caplog.text


class TestGroupInventoryPrefix:
    """FR-4.1: every console call, including group inventory details, uses one prefix."""

    @pytest.mark.parametrize(("mechanism", "root"), [("ome", "/api"), ("omrs", "/api/v1")])
    def test_group_inventory_details_use_the_console_prefix(self, mechanism, root):
        client = _client(mechanism)
        client.session.request.return_value = _page(404)
        client.get_group_inventory_details(9)
        assert client.session.request.call_args.args[1] == (
            f"https://10.0.0.5{root}/GroupService/Groups(9)/InventoryDetails"
        )


# ─── Publication order of the canonical mapping link (TC-FVT-013, TC-UT-008) ──

OME_DISCOVERY_TASKS = ROLES / "ome_discovery" / "tasks"


class TestPublicationOrder:
    """Mapping and report first, then the link, then the success status."""

    @pytest.fixture(name="pipeline")
    def fixture_pipeline(self):
        tasks = yaml.safe_load((OME_DISCOVERY_TASKS / "main.yml").read_text("utf-8"))
        block = tasks[0]["block"]
        return [task["name"] for task in block]

    def test_link_is_advanced_after_the_report_and_before_success(self, pipeline):
        mapping = pipeline.index("Generate PXE mapping file")
        report = pipeline.index("Generate BMC discovery report")
        link = pipeline.index("Publish the canonical PXE mapping link")
        success = pipeline.index("Write discovery status file (success)")
        assert mapping < report < link < success

    def test_mapping_task_does_not_advance_the_link(self):
        text = (OME_DISCOVERY_TASKS / "generate_pxe_mapping.yml").read_text("utf-8")
        assert "state: link" not in text

    def test_publish_task_replaces_the_link_with_a_rename(self):
        text = (OME_DISCOVERY_TASKS / "publish_pxe_mapping.yml").read_text("utf-8")
        tasks = yaml.safe_load(text)[0]
        names = [task["name"] for task in tasks["block"]]
        assert names.index("Create the temporary link to the mapping of this run") < names.index(
            "Replace the canonical mapping link atomically"
        )
        replace = next(
            task
            for task in tasks["block"]
            if task["name"] == "Replace the canonical mapping link atomically"
        )
        assert replace["ansible.builtin.command"]["argv"][:3] == ["mv", "-T", "-f"]
        assert "always" in tasks
        for task in tasks["block"]:
            link = task.get("ansible.builtin.file", {})
            assert link.get("dest") != "{{ pxe_mapping_latest_file }}"

    def test_a_failure_in_the_pipeline_writes_a_failed_status(self):
        tasks = yaml.safe_load((OME_DISCOVERY_TASKS / "main.yml").read_text("utf-8"))
        rescue = [task["name"] for task in tasks[0]["rescue"]]
        assert "Write discovery status file (failed)" in rescue


# ─── Credentials are never decrypted in place (TC-NFT-005, TC-UT-005) ─────────


class TestCredentialFileHandling:
    """The canonical credential file stays encrypted and values are stored safely."""

    @pytest.mark.parametrize(
        "task_file",
        [
            ROLES / "ome_discovery" / "tasks" / "get_ome_credentials.yml",
            ROLES / "discovery_credentials" / "tasks" / "update_credentials.yml",
            ROLES / "discovery_credentials" / "tasks" / "store_credentials.yml",
        ],
    )
    def test_no_in_place_decrypt_in_credential_tasks(self, task_file):
        text = task_file.read_text("utf-8")
        assert "ansible-vault decrypt" not in text.replace("decrypt --output", "")
        assert "- decrypt" not in text
        assert "lineinfile" not in text

    def test_load_uses_the_shared_tmpfs_decrypt_task(self):
        text = (ROLES / "ome_discovery" / "tasks" / "get_ome_credentials.yml").read_text("utf-8")
        assert "decrypt_include_encrypt.yml" in text
        shared = (ROLES / "discovery_common" / "tasks" / "decrypt_include_encrypt.yml").read_text(
            "utf-8"
        )
        assert '--output "{{ _cred_tmp.path }}"' in shared
        assert "always:" in shared

    def test_update_validates_the_password_with_the_console_rule(self):
        tasks = yaml.safe_load(
            (ROLES / "discovery_credentials" / "tasks" / "update_credentials.yml").read_text(
                "utf-8"
            )
        )
        block = next(task["block"] for task in tasks if "block" in task)
        checks = [task for task in block if "validate_credentials" in task]
        fields = {task["validate_credentials"]["credential_field"] for task in checks}
        assert fields == {
            "{{ discovery_console_username_var }}",
            "{{ discovery_console_password_var }}",
        }
        password_check = next(
            task
            for task in checks
            if task["validate_credentials"]["credential_field"]
            == "{{ discovery_console_password_var }}"
        )
        assert password_check["no_log"] is True

    def test_update_stores_values_only_after_every_validation(self):
        tasks = yaml.safe_load(
            (ROLES / "discovery_credentials" / "tasks" / "update_credentials.yml").read_text(
                "utf-8"
            )
        )
        block = [task["name"] for task in next(t["block"] for t in tasks if "block" in t)]
        store = block.index("Store the new console credentials")
        for name in (
            "Validate console username format",
            "Validate console password against the credential rule of the selected console",
            "Ensure passwords match",
        ):
            assert block.index(name) < store

    @pytest.mark.parametrize("field", ["ome_password", "omrs_password"])
    @pytest.mark.parametrize(
        ("length", "valid"), [(0, False), (1, True), (128, True), (129, False)]
    )
    def test_password_length_rule_per_console(self, field, length, valid):
        rules = json.loads(RULES_FILE.read_text("utf-8"))
        ok, message = credentials_module.validate_input(field, "x" * length, rules)
        assert ok is valid
        assert valid or field in message


# Ansible-driven checks of the atomic link publication use a real filesystem.

PUBLISH_FILE = OME_DISCOVERY_TASKS / "publish_pxe_mapping.yml"


@pytest.fixture(name="outputs")
def fixture_outputs(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    previous = out / "bmc_pxe_mapping_file_old.csv"
    current = out / "bmc_pxe_mapping_file_new.csv"
    previous.write_text("old\n", encoding="utf-8")
    current.write_text("new\n", encoding="utf-8")
    link = out / "bmc_pxe_mapping_file.csv"
    link.symlink_to(previous)
    return {"dir": tmp_path, "out": out, "previous": previous, "current": current, "link": link}


def _publish_vars(outputs):
    return {
        "pxe_mapping_output_file": str(outputs["current"]),
        "pxe_mapping_latest_file": str(outputs["link"]),
    }


def _failing_mv_shim(directory):
    shim_dir = directory / "shim"
    shim_dir.mkdir()
    shim = shim_dir / "mv"
    shim.write_text("#!/bin/sh\necho simulated rename failure >&2\nexit 1\n", encoding="utf-8")
    shim.chmod(0o755)
    return str(shim_dir)


PUBLISH_TASK = [{"ansible.builtin.include_tasks": str(PUBLISH_FILE)}]


class TestAtomicLinkPublication:
    """TC-FVT-013 / TC-NFT-008: the canonical link is replaced atomically or not at all."""

    def test_success_advances_the_link_and_leaves_no_temporary_link(self, outputs):
        result = _run(outputs["dir"], _publish_vars(outputs), PUBLISH_TASK)
        assert result.returncode == 0, result.stdout + result.stderr
        assert os.readlink(outputs["link"]) == str(outputs["current"])
        assert sorted(path.name for path in outputs["out"].iterdir()) == sorted(
            [
                "bmc_pxe_mapping_file.csv",
                "bmc_pxe_mapping_file_old.csv",
                "bmc_pxe_mapping_file_new.csv",
            ]
        )

    def test_failed_replacement_keeps_the_previous_link(self, outputs):
        shim_dir = _failing_mv_shim(outputs["dir"])
        result = _run(outputs["dir"], _publish_vars(outputs), PUBLISH_TASK, path_prefix=shim_dir)
        assert result.returncode != 0
        assert os.readlink(outputs["link"]) == str(outputs["previous"])
        assert not (outputs["out"] / ".bmc_pxe_mapping_file.csv.new").exists()
        assert outputs["link"].read_text("utf-8") == "old\n"

    def test_failed_temporary_link_creation_keeps_the_previous_link(self, outputs):
        blocker = outputs["out"] / ".bmc_pxe_mapping_file.csv.new"
        blocker.write_text("not a link", encoding="utf-8")
        result = _run(outputs["dir"], _publish_vars(outputs), PUBLISH_TASK)
        assert result.returncode != 0
        assert os.readlink(outputs["link"]) == str(outputs["previous"])
        assert blocker.read_text("utf-8") == "not a link"

    def test_missing_mapping_keeps_the_previous_link(self, outputs):
        outputs["current"].unlink()
        result = _run(outputs["dir"], _publish_vars(outputs), PUBLISH_TASK)
        assert result.returncode != 0
        assert "does not exist" in result.stdout + result.stderr
        assert os.readlink(outputs["link"]) == str(outputs["previous"])


def _pipeline_tail(outputs, extra_vars=None):
    """Run the real publish step, success status and rescue of the discovery role."""
    block = yaml.safe_load((OME_DISCOVERY_TASKS / "main.yml").read_text("utf-8"))[0]
    names = [task["name"] for task in block["block"]]
    tail = block["block"][names.index("Publish the canonical PXE mapping link") :]
    for task in tail:
        if "ansible.builtin.include_tasks" in task:
            task["ansible.builtin.include_tasks"] = str(
                OME_DISCOVERY_TASKS / task["ansible.builtin.include_tasks"]
            )
    play_vars = _publish_vars(outputs)
    play_vars.update(
        {
            "output_project_dir": str(outputs["out"]),
            "discovery_mechanism": "omrs",
            "discovery_console_label": "OMRS",
            "discovered_servers": [{"name": "node1"}],
        }
    )
    play_vars.update(extra_vars or {})
    return play_vars, [{"block": tail, "rescue": block["rescue"]}]


class TestPipelinePublicationStatus:
    """The success status is written only after the canonical link has advanced."""

    def test_success_status_is_written_after_the_link_advances(self, outputs):
        play_vars, tasks = _pipeline_tail(outputs)
        result = _run(outputs["dir"], play_vars, tasks)
        assert result.returncode == 0, result.stdout + result.stderr
        status = yaml.safe_load((outputs["out"] / "discovery_status.yml").read_text("utf-8"))
        assert status["overall_status"] == "success"
        assert status["discovery_mechanism"] == "omrs"
        assert os.readlink(outputs["link"]) == str(outputs["current"])

    def test_report_failure_keeps_the_previous_link_and_writes_a_failed_status(self, outputs):
        block = yaml.safe_load((OME_DISCOVERY_TASKS / "main.yml").read_text("utf-8"))[0]
        names = [task["name"] for task in block["block"]]
        tail = block["block"][names.index("Generate BMC discovery report") :]
        tail[0] = {"name": tail[0]["name"], "ansible.builtin.fail": {"msg": "report write failed"}}
        for task in tail[1:]:
            if "ansible.builtin.include_tasks" in task:
                task["ansible.builtin.include_tasks"] = str(
                    OME_DISCOVERY_TASKS / task["ansible.builtin.include_tasks"]
                )
        play_vars, _ = _pipeline_tail(outputs)
        result = _run(outputs["dir"], play_vars, [{"block": tail, "rescue": block["rescue"]}])
        assert result.returncode != 0
        status = yaml.safe_load((outputs["out"] / "discovery_status.yml").read_text("utf-8"))
        assert status["overall_status"] == "failed"
        assert status["failed_task"] == "Generate BMC discovery report"
        assert os.readlink(outputs["link"]) == str(outputs["previous"])
        assert not (outputs["out"] / ".bmc_pxe_mapping_file.csv.new").exists()

    def test_failed_replacement_writes_a_failed_status_and_never_success(self, outputs):
        play_vars, tasks = _pipeline_tail(outputs)
        shim_dir = _failing_mv_shim(outputs["dir"])
        result = _run(outputs["dir"], play_vars, tasks, path_prefix=shim_dir)
        assert result.returncode != 0
        status = yaml.safe_load((outputs["out"] / "discovery_status.yml").read_text("utf-8"))
        assert status["overall_status"] == "failed"
        assert status["failed_task"] == "Replace the canonical mapping link atomically"
        assert os.readlink(outputs["link"]) == str(outputs["previous"])


# Ansible-driven checks run the real task files against a private vault.


@pytest.fixture(name="vault")
def fixture_vault(tmp_path):
    vault_tool = _tool("ansible-vault")
    key = tmp_path / "key"
    key.write_text("unit-test-vault-key", encoding="utf-8")
    key.chmod(0o400)
    plain = tmp_path / "plain.yml"
    plain.write_text(
        '---\nome_username: "u1"\nome_password: "p1"\nomrs_username: ""\nomrs_password: ""\n',
        encoding="utf-8",
    )
    creds = tmp_path / "creds.yml"
    subprocess.run(
        [
            vault_tool,
            "encrypt",
            str(plain),
            "--output",
            str(creds),
            "--vault-password-file",
            str(key),
        ],
        check=True,
        capture_output=True,
    )
    creds.chmod(0o600)
    plain.unlink()
    tmpfs = tmp_path / "tmpfs"
    tmpfs.mkdir()
    return {"dir": tmp_path, "key": key, "creds": creds, "tmpfs": tmpfs, "tool": vault_tool}


def _run(tmp_path, play_vars, tasks, path_prefix=None):
    playbook = tmp_path / "play.yml"
    playbook.write_text(
        yaml.safe_dump(
            [{"hosts": "localhost", "gather_facts": False, "vars": play_vars, "tasks": tasks}]
        ),
        encoding="utf-8",
    )
    env = dict(os.environ)
    env.update(
        ANSIBLE_ROLES_PATH=str(ROLES),
        ANSIBLE_LIBRARY=str(MODULES),
        ANSIBLE_LOCALHOST_WARNING="False",
        ANSIBLE_NOCOLOR="1",
        ANSIBLE_HOME=str(tmp_path / ".ansible"),
    )
    if path_prefix:
        env["PATH"] = f"{path_prefix}{os.pathsep}{env['PATH']}"
    return subprocess.run(
        [_tool("ansible-playbook"), str(playbook)],
        capture_output=True,
        text=True,
        env=env,
        cwd=str(tmp_path),
        check=False,
    )


def _vault_view(vault):
    result = subprocess.run(
        [vault["tool"], "view", str(vault["creds"]), "--vault-password-file", str(vault["key"])],
        capture_output=True,
        text=True,
        check=True,
    )
    return yaml.safe_load(result.stdout)


def _store_vars(vault, updates):
    return {
        "credential_file": {
            "file_path": str(vault["creds"]),
            "vault_path": str(vault["key"]),
            "file_mode": "0600",
        },
        "credential_store_tmp_dir": str(vault["tmpfs"]),
        "credential_store_fail_msg": "store failed",
        "credential_updates": updates,
    }


STORE_TASK = [
    {
        "ansible.builtin.include_tasks": str(
            ROLES / "discovery_credentials" / "tasks" / "store_credentials.yml"
        )
    }
]


class TestCredentialStoreExecution:
    """TC-NFT-005: the stored file stays encrypted, 0600 and never exposes plaintext."""

    def test_special_characters_round_trip_and_other_keys_are_kept(self, vault):
        special_value = "ab\"c\\d: e # x' y"
        result = _run(
            vault["dir"],
            _store_vars(vault, {"omrs_username": "adm", "omrs_password": special_value}),
            STORE_TASK,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        stored = _vault_view(vault)
        assert stored["omrs_password"] == special_value
        assert stored["omrs_username"] == "adm"
        assert stored["ome_username"] == "u1" and stored["ome_password"] == "p1"

    def test_file_stays_encrypted_with_mode_0600_and_no_plaintext_remains(self, vault):
        result = _run(
            vault["dir"], _store_vars(vault, {"omrs_password": "secret-value-9"}), STORE_TASK
        )
        assert result.returncode == 0, result.stdout + result.stderr
        assert vault["creds"].read_text("utf-8").startswith("$ANSIBLE_VAULT;")
        assert stat.S_IMODE(vault["creds"].stat().st_mode) == 0o600
        assert not list(vault["tmpfs"].iterdir())
        assert not Path(f"{vault['creds']}.new").exists()
        assert "secret-value-9" not in result.stdout + result.stderr

    def test_failed_encryption_leaves_the_previous_file_unchanged(self, vault):
        shim_dir = vault["dir"] / "shim"
        shim_dir.mkdir()
        shim = shim_dir / "ansible-vault"
        shim.write_text(
            "#!/bin/sh\n"
            'if [ "$1" = "encrypt" ]; then echo "simulated failure" >&2; exit 1; fi\n'
            f'exec {vault["tool"]} "$@"\n',
            encoding="utf-8",
        )
        shim.chmod(0o755)
        before = vault["creds"].read_bytes()
        result = _run(
            vault["dir"],
            _store_vars(vault, {"omrs_password": "never-written-1"}),
            STORE_TASK,
            path_prefix=str(shim_dir),
        )
        assert result.returncode != 0
        assert "store failed" in result.stdout + result.stderr
        assert vault["creds"].read_bytes() == before
        assert stat.S_IMODE(vault["creds"].stat().st_mode) == 0o600
        assert not list(vault["tmpfs"].iterdir())
        assert not Path(f"{vault['creds']}.new").exists()
        assert "never-written-1" not in result.stdout + result.stderr

    def test_wrong_vault_key_leaves_the_file_unchanged(self, vault):
        wrong = vault["dir"] / "wrong"
        wrong.write_text("another-key", encoding="utf-8")
        wrong.chmod(0o400)
        play_vars = _store_vars(vault, {"omrs_password": "never-written-2"})
        play_vars["credential_file"]["vault_path"] = str(wrong)
        before = vault["creds"].read_bytes()
        result = _run(vault["dir"], play_vars, STORE_TASK)
        assert result.returncode != 0
        assert vault["creds"].read_bytes() == before
        assert not list(vault["tmpfs"].iterdir())


LOAD_TASK = [
    {
        "ansible.builtin.include_role": {
            "name": "discovery_common",
            "tasks_from": "decrypt_include_encrypt.yml",
        },
        "vars": {
            "credential_file_path": "{{ cred_path }}",
            "vault_password_file": "{{ key_path }}",
        },
    },
    {"ansible.builtin.assert": {"that": ["ome_username == 'u1'"]}, "no_log": True},
]


class TestCredentialLoadExecution:
    """TC-NFT-005: loading never decrypts the canonical file and never leaves plaintext."""

    def _load_vars(self, vault):
        return {
            "cred_path": str(vault["creds"]),
            "key_path": str(vault["key"]),
            "credential_tmp_dir": str(vault["tmpfs"]),
        }

    def test_load_keeps_the_file_encrypted_and_removes_the_temporary_file(self, vault):
        before = vault["creds"].read_bytes()
        result = _run(vault["dir"], self._load_vars(vault), LOAD_TASK)
        assert result.returncode == 0, result.stdout + result.stderr
        assert vault["creds"].read_bytes() == before
        assert stat.S_IMODE(vault["creds"].stat().st_mode) == 0o600
        assert not list(vault["tmpfs"].iterdir())

    def test_failed_load_leaves_the_file_encrypted_and_no_plaintext(self, vault):
        play_vars = self._load_vars(vault)
        wrong = vault["dir"] / "wrong"
        wrong.write_text("another-key", encoding="utf-8")
        wrong.chmod(0o400)
        play_vars["key_path"] = str(wrong)
        before = vault["creds"].read_bytes()
        result = _run(vault["dir"], play_vars, LOAD_TASK)
        assert result.returncode != 0
        assert vault["creds"].read_bytes() == before
        assert vault["creds"].read_text("utf-8").startswith("$ANSIBLE_VAULT;")
        assert not list(vault["tmpfs"].iterdir())


# ─── Selected-address guard of the connectivity check (TC-FVT-014) ────────────

GUARD_TASK = [
    {
        "ansible.builtin.include_role": {
            "name": "discovery_common",
            "tasks_from": "check_ome_connectivity.yml",
        },
    }
]


class TestConnectivityGuardExecution:
    """The shared connectivity check rejects an unusable address before it probes."""

    @pytest.mark.parametrize(
        "address", ["127.0.0.1", "127.1.2.3", "::1"]
    )
    def test_loopback_address_fails_before_the_probe(self, tmp_path, address):
        """Loopback addresses (IPv4 127.* and IPv6 ::1) are rejected before the probe."""
        play_vars = {
            "discovery_console_ip": address,
            "discovery_console_label": "OMRS",
            "discovery_console_ip_var": "omrs_host",
        }
        result = _run(tmp_path, play_vars, GUARD_TASK)
        output = result.stdout + result.stderr
        assert result.returncode != 0
        assert "Probe discovery console HTTPS port" not in output

    def test_empty_address_fails_before_the_probe(self, tmp_path):
        play_vars = {
            "discovery_console_ip": "",
            "discovery_console_label": "OMRS",
            "discovery_console_ip_var": "omrs_ip",
        }
        result = _run(tmp_path, play_vars, GUARD_TASK)
        assert result.returncode != 0
        assert "Probe discovery console HTTPS port" not in result.stdout + result.stderr


# ─── Inventory type whitelist (P1-67) ─────────────────────────────────────────


class TestInventoryTypeWhitelist:
    """get_device_inventory rejects unknown inventory_type values."""

    def test_allowed_type_does_not_raise(self):
        client = _client()
        client.session.get.return_value = _page(200, count=0)
        # Should not raise for a known type
        client.get_device_inventory(12345, "deviceLocation")

    @pytest.mark.parametrize("bad_type", [
        "unknown", "../etc/passwd", "deviceLocation; DROP TABLE",
        "", "DEVICELOCATION",
    ])
    def test_unknown_type_raises_value_error(self, bad_type):
        client = _client()
        with pytest.raises(ValueError, match="Unsupported inventory type"):
            client.get_device_inventory(12345, bad_type)


# ─── Vault command arguments (P1-131) ─────────────────────────────────────────

# validate_discovery_config.py imports ansible.module_utils.discovery_validation
# which is not on sys.path in the UT environment.  Mock the missing dependency
# so the module loads without error.
sys.modules.setdefault(
    "ansible.module_utils.discovery_validation",
    mock.MagicMock(),
)
sys.modules.setdefault(
    "ansible.module_utils.discovery_validation.discovery_validation_flow",
    mock.MagicMock(),
)
sys.modules.setdefault(
    "ansible.module_utils.discovery_validation.validators",
    mock.MagicMock(),
)
sys.modules.setdefault(
    "ansible.module_utils.discovery_validation.validators.network_spec_validator",
    mock.MagicMock(),
)
validate_config = _load_module(
    "validate_discovery_config_hardening", MODULES / "validate_discovery_config.py"
)


class TestVaultPathContainment:
    """load_vault_yaml rejects symlinks that escape the containing directory."""

    def test_normal_path_is_accepted(self, tmp_path):
        vault_file = tmp_path / "creds.yml"
        vault_file.write_text("$ANSIBLE_VAULT;1.1;AES256\ndata")
        key_file = tmp_path / ".creds_key"
        key_file.write_text("secret")
        # Will fail to decrypt (not real vault data) but should NOT be
        # rejected by the containment check — the error should come from
        # ansible-vault, not from "symlink traversal blocked".
        _data, error, key_avail = validate_config.load_vault_yaml(str(vault_file))
        assert key_avail is True
        if error:
            assert "symlink traversal blocked" not in error

    def test_symlinked_key_outside_dir_is_rejected(self, tmp_path):
        # Create a vault file in one directory
        project_dir = tmp_path / "project"
        project_dir.mkdir()
        vault_file = project_dir / "creds.yml"
        vault_file.write_text("$ANSIBLE_VAULT;1.1;AES256\ndata")
        # Create a real key file outside the project directory
        outside_key = tmp_path / "outside_key"
        outside_key.write_text("secret")
        # Symlink the expected key path to the outside file
        symlinked_key = project_dir / ".creds_key"
        symlinked_key.symlink_to(outside_key)
        _data, error, key_avail = validate_config.load_vault_yaml(str(vault_file))
        assert key_avail is True
        assert error is not None
        assert "symlink traversal blocked" in error

    def test_vault_command_uses_equals_form(self):
        """Verify the subprocess command uses --vault-password-file= form."""
        import inspect
        source = inspect.getsource(validate_config.load_vault_yaml)
        assert "--vault-password-file=" in source
        assert '"--"' in source or "'--'" in source


# ─── Magellan warning scoping (P1-57) ─────────────────────────────────────────

magellan = _load_module(
    "magellan_inventory_hardening", MODULES / "magellan_inventory.py"
)


class TestMagellanWarningScoping:
    """TLS warning suppression is scoped, not global."""

    def test_warnings_use_catch_warnings(self):
        """Verify collect_server_inventory uses warnings.catch_warnings."""
        import inspect
        source = inspect.getsource(magellan.collect_server_inventory)
        assert "warnings.catch_warnings" in source
        assert "urllib3.disable_warnings" not in source

    def test_no_global_disable_warnings_at_module_level(self):
        """Verify urllib3.disable_warnings is not called at module level."""
        import inspect
        source = inspect.getsource(magellan)
        # The only references should be inside functions, not at module level
        lines = source.split("\n")
        for line in lines:
            stripped = line.strip()
            if "disable_warnings" in stripped and not stripped.startswith("#"):
                # Must be inside a function (indented)
                assert line.startswith("    ") or line.startswith("\t"), (
                    f"disable_warnings at module level: {line}"
                )
