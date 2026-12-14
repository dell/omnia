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

"""Fixtures for the fault-injection NFT tests that run the real task files on localhost."""

import subprocess

import pytest

from library.functions.nft_func import SECRET, new_sentinel, tool


@pytest.fixture(name="outputs")
def fixture_outputs(tmp_path):
    """An output directory with a previous successful run and a new mapping."""
    out = tmp_path / "out"
    out.mkdir()
    previous = out / "bmc_pxe_mapping_file_old.csv"
    current = out / "bmc_pxe_mapping_file_new.csv"
    previous.write_text("old\n", encoding="utf-8")
    current.write_text("new\n", encoding="utf-8")
    link = out / "bmc_pxe_mapping_file.csv"
    link.symlink_to(previous)
    return {"dir": tmp_path, "out": out, "previous": previous, "current": current, "link": link}


@pytest.fixture(name="vault")
def fixture_vault(tmp_path):
    """A Vault-encrypted credential file for both consoles and a private temporary directory."""
    vault_tool = tool("ansible-vault")
    key = tmp_path / "key"
    key.write_text(new_sentinel("vault-key"), encoding="utf-8")
    key.chmod(0o400)
    plain = tmp_path / "plain.yml"
    plain.write_text(
        f'---\nome_username: "u1"\nome_password: "{SECRET}"\n'
        f'omrs_username: "u2"\nomrs_password: "{SECRET}-omrs"\n',
        encoding="utf-8",
    )
    creds = tmp_path / "creds" / "discovery_credentials.yml"
    creds.parent.mkdir()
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
