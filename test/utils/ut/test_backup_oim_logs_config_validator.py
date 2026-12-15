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

"""Unit tests for backup_oim_logs_config_validator (Coverity CID 705693)."""

import importlib.util
import sys
import types
from pathlib import Path
from unittest import mock

import pytest

INPUT_VALIDATION_DIR = (
    Path(__file__).resolve().parents[3]
    / "src" / "utils" / "plugins" / "module_utils" / "input_validation"
)


def _load_file(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module", name="validator")
def fixture_validator():
    """Load the validator with the real messages module and stubbed ansible packages."""
    messages = _load_file(
        "utils_messages", INPUT_VALIDATION_DIR / "messages" / "utils_messages.py"
    )
    msg_pkg = types.ModuleType("ansible.module_utils.input_validation.messages")
    msg_pkg.utils_messages = messages
    stubs = {
        "ansible": types.ModuleType("ansible"),
        "ansible.module_utils": types.ModuleType("ansible.module_utils"),
        "ansible.module_utils.input_validation":
            types.ModuleType("ansible.module_utils.input_validation"),
        "ansible.module_utils.input_validation.messages": msg_pkg,
    }
    with mock.patch.dict(sys.modules, stubs):
        module = _load_file(
            "backup_oim_logs_config_validator",
            INPUT_VALIDATION_DIR / "validators" / "backup_oim_logs_config_validator.py",
        )
    return module, messages


@pytest.mark.parametrize("domains", [None, []])
def test_missing_or_empty_domains_report_empty_list(validator, domains):
    module, messages = validator
    assert module.validate({"domains": domains}) == [messages.DOMAINS_LIST_EMPTY_MSG]


def test_valid_domains_pass(validator):
    module, _ = validator
    assert not module.validate({"domains": ["discovery", "utils"]})


def test_unknown_domain_is_reported(validator):
    module, messages = validator
    assert module.validate({"domains": ["bogus"]}) == [
        messages.INVALID_DOMAIN_NAME_MSG.format(domain="bogus")
    ]


@pytest.mark.parametrize("domains", ["discovery", 5, {"discovery": True}])
def test_non_list_domains_are_rejected(validator, domains):
    module, messages = validator
    assert module.validate({"domains": domains}) == [messages.DOMAINS_NOT_A_LIST_MSG]
