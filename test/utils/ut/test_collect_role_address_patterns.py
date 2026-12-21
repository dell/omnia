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
ER-UTIL-002 FR-2.1 (TC-UT-003): the Ansible role and the Python validator
share one definition of a valid collect_pxe.yml node address.

The validate_collect_config role checks addresses with regex patterns and
collect_pxe_config_validator.py checks them with ``ipaddress``. These tests run
both on the same inputs so the two cannot drift apart.
"""

# pylint: disable=missing-function-docstring,redefined-outer-name

import importlib.util
import random
import re
from pathlib import Path

import pytest
import yaml

GROUP = "slurm_node_x86_64"


@pytest.fixture(scope="module")
def role_dir():
    return Path(__file__).resolve().parents[3] / "src" / "utils" / "roles" / "validate_collect_config"


@pytest.fixture(scope="module")
def patterns(role_dir):
    with open(role_dir / "vars" / "main.yml", encoding="utf-8") as handle:
        return yaml.safe_load(handle)


@pytest.fixture(scope="module")
def validator():
    path = (
        Path(__file__).resolve().parents[3] / "src" / "utils" / "plugins" / "module_utils"
        / "input_validation" / "validators" / "collect_pxe_config_validator.py"
    )
    spec = importlib.util.spec_from_file_location("collect_pxe_config_validator_parity", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def role_accepts(patterns, value):
    """Apply the role's 'Check each node address format' rule (Ansible regex = re.search)."""
    if re.search(patterns["_ipv4_reserved_pattern"], value):
        return False
    return any(
        re.search(patterns[name], value)
        for name in ("_ipv4_pattern", "_ipv6_pattern", "_hostname_pattern")
    )


def python_accepts(validator, value):
    return validator.validate({GROUP: [value]}) == []


VALID = [
    "10.0.0.5", "192.168.1.255", "1.2.3.4", "255.255.255.254", "node01",
    "node-01.site.net", "a", "fd00::43", "fd00:10:43:1::12", "2001:db8::1",
    "2600:1f18::1", "FD00::43", "2001:db8:0:0:0:0:0:1", "3fff::1", "fc00::",
    "2001:db8::",
]

INVALID = [
    # malformed IPv4 (AC-004 lists 999.1.1.1 as rejected)
    "999.1.1.1", "300.300.300.300", "256.1.1.1", "1.2.3", "1.2.3.4.5", "10.0.0",
    # reserved IPv4
    "0.0.0.0", "127.0.0.1", "127.1.2.3", "255.255.255.255",
    # not an IPv6 address at all
    "2001:::", "2001:db8", "2001:db8::1::2", "2001:db8:1:2:3:4:5:6:7",
    "12345::1", "g001::1",
    # IPv6 classes that are not accepted
    "fe80::1", "::1", "::", "ff02::1", "fec0::1", "::ffff:10.0.0.1",
    # zone index
    "fd00::43%eth0", "2001:db8::1%eth0",
    # bad hostnames
    "-bad-host", "bad-host-", "host_name", "not an ip!!",
]


@pytest.mark.parametrize("value", VALID)
def test_valid_addresses_are_accepted_by_both(patterns, validator, value):
    assert role_accepts(patterns, value) is True
    assert python_accepts(validator, value) is True


@pytest.mark.parametrize("value", INVALID)
def test_invalid_addresses_are_rejected_by_both(patterns, validator, value):
    assert role_accepts(patterns, value) is False
    assert python_accepts(validator, value) is False


def test_the_role_and_the_validator_agree_on_random_ipv6_strings(patterns, validator):
    """Seeded random IPv6-looking strings: the two rules must never disagree."""
    rng = random.Random(20261218)
    groups = ["0", "1", "db8", "fd00", "fc00", "2001", "3fff", "ffff", "abcd",
              "10", "0001", "12345", "fe80", "2600"]
    checked = 0
    for _ in range(500):
        count = rng.randint(1, 9)
        parts = [rng.choice(groups) for _ in range(count)]
        text = ":".join(parts)
        if rng.random() < 0.6:
            pos = rng.randint(0, count)
            text = ":".join(parts[:pos]) + "::" + ":".join(parts[pos:])
        if rng.random() < 0.05:
            text += ":"
        assert role_accepts(patterns, text) == python_accepts(validator, text), text
        checked += 1
    assert checked == 500


def test_the_role_task_uses_the_shared_patterns(role_dir):
    with open(role_dir / "tasks" / "main.yml", encoding="utf-8") as handle:
        tasks = yaml.safe_load(handle)
    task = next(t for t in tasks if t.get("name") == "Check each node address format")
    conditions = " ".join(str(c) for c in task["when"])
    for name in ("_ipv4_reserved_pattern", "_ipv4_pattern", "_ipv6_pattern", "_hostname_pattern"):
        assert name in conditions
