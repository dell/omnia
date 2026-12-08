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

"""
Discovery — Non-Functional Security Tests (fault injection).

TC-NFT-004  No credential appears in messages, logs, status or outputs, on the
            success path and on the failure paths.
TC-NFT-005  After every credential failure the canonical file is still
            Vault-encrypted with mode 0600, unchanged, and no plaintext remains.

The real credential task files run on localhost against a private Vault, so no
console is required.
"""

# pylint: disable=redefined-outer-name,too-many-locals

import stat

import pytest

from library.functions import TestLogger
from library.functions.nft_func import (
    SECRET,
    ROLES,
    files_containing,
    main_block,
    new_sentinel,
    output_of,
    run_tasks,
    snapshot,
    verify,
)
from library.vars import TEST_CASES as TC

NEW_SECRET = new_sentinel("update")
STORE_TASK = [
    {
        "ansible.builtin.include_tasks": str(
            ROLES / "discovery_credentials" / "tasks" / "store_credentials.yml"
        )
    }
]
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


def _store_vars(vault, key_path=None):
    return {
        "credential_file": {
            "file_path": str(vault["creds"]),
            "vault_path": str(key_path or vault["key"]),
            "file_mode": "0600",
        },
        "credential_store_tmp_dir": str(vault["tmpfs"]),
        "credential_store_fail_msg": "store failed",
        "credential_updates": {"omrs_username": "adm", "omrs_password": NEW_SECRET},
    }


def _load_vars(vault, key_path=None):
    return {
        "cred_path": str(vault["creds"]),
        "key_path": str(key_path or vault["key"]),
        "credential_tmp_dir": str(vault["tmpfs"]),
    }


def _wrong_key(vault):
    wrong = vault["dir"] / "wrong"
    wrong.write_text(new_sentinel("wrong-key"), encoding="utf-8")
    wrong.chmod(0o400)
    return wrong


def _failing_encrypt_shim(vault):
    shim_dir = vault["dir"] / "shim"
    shim_dir.mkdir(exist_ok=True)
    shim = shim_dir / "ansible-vault"
    shim.write_text(
        "#!/bin/sh\n"
        'if [ "$1" = "encrypt" ]; then echo "simulated failure" >&2; exit 1; fi\n'
        f'exec {vault["tool"]} "$@"\n',
        encoding="utf-8",
    )
    shim.chmod(0o755)
    return str(shim_dir)


def _scenarios(vault):
    """Every credential path: success and failure, store and load."""
    wrong = _wrong_key(vault)
    shim = _failing_encrypt_shim(vault)
    return {
        "store succeeds": (_store_vars(vault), STORE_TASK, None, True),
        "load succeeds": (_load_vars(vault), LOAD_TASK, None, True),
        "store with failing encryption": (_store_vars(vault), STORE_TASK, shim, False),
        "store with wrong vault key": (_store_vars(vault, wrong), STORE_TASK, None, False),
        "load with wrong vault key": (_load_vars(vault, wrong), LOAD_TASK, None, False),
    }


# ─── TC-NFT-004: no credentials in messages, logs, status or outputs ──────────


@pytest.mark.nft
@pytest.mark.security
@pytest.mark.order(70107)
@pytest.mark.parametrize("verbosity", [0, 3])
def test_no_credential_in_any_message_log_or_output(vault, outputs, verbosity):
    """Require that no credential reaches task output, status or output files."""
    tc = TC["no_credentials_exposed"]
    tl = TestLogger(tc["title"], tc["id"])
    captured = []
    for name, (play_vars, tasks, shim, _) in _scenarios(vault).items():
        result = run_tasks(vault["dir"], play_vars, tasks, path_prefix=shim, verbosity=verbosity)
        captured.append(f"== {name}\n{output_of(result)}")

    rescue = main_block()["rescue"]
    play_vars = {
        "output_project_dir": str(outputs["out"]),
        "discovery_mechanism": "omrs",
        "discovery_console_label": "OMRS",
        "pxe_mapping_output_file": "",
        "omrs_password": NEW_SECRET,
        "ome_password": SECRET,
    }
    failing = [{"block": [{"ansible.builtin.fail": {"msg": "inventory failed"}}], "rescue": rescue}]
    captured.append(output_of(run_tasks(outputs["dir"], play_vars, failing, verbosity=verbosity)))

    text = "\n".join(captured)
    roots = [vault["creds"].parent, vault["tmpfs"], outputs["out"]]
    leaks = {
        value: files_containing(value, roots, extra_text=text)
        for value in (SECRET, f"{SECRET}-omrs", NEW_SECRET)
    }
    leaks = {value: found for value, found in leaks.items() if found}
    verify(
        tl,
        not leaks,
        f"No credential found in task output, status, outputs or files (verbosity {verbosity}).",
        f"Credential values exposed (verbosity {verbosity}) in: {list(leaks.values())}",
    )


# ─── TC-NFT-005: credential file protection ───────────────────────────────────


def _protected(vault, before):
    """The canonical file is encrypted, 0600, unchanged and no plaintext is left behind."""
    creds = vault["creds"]
    return (
        creds.read_text("utf-8").startswith("$ANSIBLE_VAULT;")
        and stat.S_IMODE(creds.stat().st_mode) == 0o600
        and snapshot(creds.parent) == before
        and not list(vault["tmpfs"].iterdir())
        and not files_containing(SECRET, [creds.parent, vault["tmpfs"]])
        and not files_containing(NEW_SECRET, [creds.parent, vault["tmpfs"]])
    )


@pytest.mark.nft
@pytest.mark.security
@pytest.mark.order(70108)
@pytest.mark.parametrize(
    "scenario",
    ["store with failing encryption", "store with wrong vault key", "load with wrong vault key"],
)
def test_failed_credential_flow_leaves_the_file_protected(vault, scenario):
    """Require the credential file to stay encrypted, 0600 and unchanged after a failure."""
    tc = TC["failed_credential_flow_protects_file"]
    tl = TestLogger(tc["title"], tc["id"])
    play_vars, tasks, shim, expect_success = _scenarios(vault)[scenario]
    before = snapshot(vault["creds"].parent)
    result = run_tasks(vault["dir"], play_vars, tasks, path_prefix=shim)
    verify(
        tl,
        not expect_success and result.returncode != 0 and _protected(vault, before),
        f"{scenario}: run failed; file encrypted, mode 0600, unchanged, no plaintext left.",
        f"{scenario}: rc={result.returncode}, protected={_protected(vault, before)}",
    )


@pytest.mark.nft
@pytest.mark.security
@pytest.mark.order(70109)
def test_successful_credential_flows_keep_the_file_encrypted_and_private(vault):
    """Require a successful credential update to leave an encrypted 0600 file and no plaintext."""
    tc = TC["successful_credential_flow_protects_file"]
    tl = TestLogger(tc["title"], tc["id"])
    for name in ("load succeeds", "store succeeds"):
        play_vars, tasks, shim, _ = _scenarios(vault)[name]
        result = run_tasks(vault["dir"], play_vars, tasks, path_prefix=shim)
        creds = vault["creds"]
        verify(
            tl,
            result.returncode == 0
            and creds.read_text("utf-8").startswith("$ANSIBLE_VAULT;")
            and stat.S_IMODE(creds.stat().st_mode) == 0o600
            and not list(vault["tmpfs"].iterdir())
            and not files_containing(NEW_SECRET, [creds.parent, vault["tmpfs"]]),
            f"{name}: file encrypted, mode 0600, no plaintext left.",
            f"{name}: rc={result.returncode}\n{output_of(result)[-400:]}",
        )
