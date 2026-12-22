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

"""ER-BSM-006 FR-8.1: aarch64_inventory_host with aarch64_inventory_host_ip as a deprecated alias."""

import pytest

from core.build_image.exceptions import InventoryHostConflictError
from core.build_image.value_objects import InventoryHost
from infra.repositories import nfs_input_repository as repo_module
from infra.repositories.nfs_input_repository import (
    NfsInputRepository,
    resolve_aarch64_inventory_host,
)

pytestmark = pytest.mark.unit

JOB = "0b5bd6a4-5a5e-4f0e-9d3c-3f8b6c1e2a10"


def _repo(tmp_path, text):
    config = tmp_path / "image_build_config.yml"
    config.write_text(text, encoding="utf-8")
    return NfsInputRepository(config_file_path=str(config), playbook_input_dir=str(tmp_path))


class TestResolve:
    """The renamed field is read first; the old name is an alias with a warning."""

    def test_new_name_only(self):
        assert resolve_aarch64_inventory_host({"aarch64_inventory_host": "fd00::80"}) == ("fd00::80", "")

    def test_old_name_only_warns_naming_the_new_field(self):
        value, warning = resolve_aarch64_inventory_host({"aarch64_inventory_host_ip": "172.16.107.80"})
        assert value == "172.16.107.80"
        assert "aarch64_inventory_host replaces it" in warning

    def test_same_value_in_both_names(self):
        config = {"aarch64_inventory_host": "arm.omnia.test", "aarch64_inventory_host_ip": "arm.omnia.test"}
        assert resolve_aarch64_inventory_host(config) == ("arm.omnia.test", "")

    def test_different_values_fail_naming_both_fields(self):
        config = {"aarch64_inventory_host": "fd00::80", "aarch64_inventory_host_ip": "172.16.107.80"}
        with pytest.raises(InventoryHostConflictError) as info:
            resolve_aarch64_inventory_host(config)
        assert "aarch64_inventory_host 'fd00::80'" in info.value.message
        assert "aarch64_inventory_host_ip '172.16.107.80'" in info.value.message

    def test_unset(self):
        assert resolve_aarch64_inventory_host({"aarch64_inventory_host": ""}) == ("", "")


class TestRepository:
    """The NFS input repository reads image_build_config.yml and passes IPv6 on unchanged."""

    def test_default_path_is_image_build_config(self, monkeypatch):
        monkeypatch.setenv("OMNIA_DATA_PATH", "/data")
        monkeypatch.setenv("OMNIA_PROJECT_NAME", "p1")
        repo = NfsInputRepository(playbook_input_dir="/data/in")
        expected = "/data/image_build_manager/input/p1/image_build_config.yml"
        assert str(repo._config_file_path) == expected  # pylint: disable=protected-access

    def test_ipv6_value_without_ipv4_only_check(self, tmp_path):
        host = _repo(tmp_path, "aarch64_inventory_host: fd00::80\n").get_aarch64_inv_host(JOB)
        assert str(host) == "fd00::80"

    def test_alias_is_used_with_a_warning(self, tmp_path, monkeypatch):
        logged = []
        monkeypatch.setattr(repo_module, "log_secure_info", lambda level, msg, *a, **k: logged.append((level, msg)))
        host = _repo(tmp_path, "aarch64_inventory_host_ip: 172.16.107.80\n").get_aarch64_inv_host(JOB)
        assert str(host) == "172.16.107.80"
        assert any(level == "warning" and "aarch64_inventory_host replaces it" in msg for level, msg in logged)

    def test_conflict_is_raised_not_swallowed(self, tmp_path):
        repo = _repo(tmp_path, "aarch64_inventory_host: fd00::80\naarch64_inventory_host_ip: 10.0.0.8\n")
        with pytest.raises(InventoryHostConflictError):
            repo.get_aarch64_inv_host(JOB)

    def test_missing_file_and_unset_value(self, tmp_path):
        repo = NfsInputRepository(config_file_path=str(tmp_path / "absent.yml"), playbook_input_dir=str(tmp_path))
        assert repo.get_aarch64_inv_host(JOB) is None
        assert _repo(tmp_path, "aarch64_ssh_user: root\n").get_aarch64_inv_host(JOB) is None


class TestInventoryHost:
    """Hostname, IPv4 and unbracketed IPv6 are accepted; malformed values are not."""

    @pytest.mark.parametrize("value", ["fd00::80", "2001:db8::80", "172.16.107.80", "arm-01.omnia.test"])
    def test_accepted(self, value):
        assert str(InventoryHost(value)) == value

    @pytest.mark.parametrize("value", ["[fd00::80]", "fd00::80%eth0", "fd00::80/64", "arm_01"])
    def test_rejected(self, value):
        with pytest.raises(ValueError, match="Invalid inventory host format"):
            InventoryHost(value)
