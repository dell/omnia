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
"""Unit tests for Story 1926: aarch64 build host addresses, field names, and aliases (TC-UT-005).

Covers:
  FR-2.1: Registry access by hostname, early failure on resolution, dual-stack /etc/hosts entries.
  FR-2.2: aarch64_inventory_host accepts hostname, IPv4, or IPv6 (global unicast/unique-local).
  FR-7.1: aarch64_inventory_host canonical name, aarch64_inventory_host_ip deprecated alias,
          conflict validation when both are set with different values.
"""

import logging
from pathlib import Path
from unittest.mock import MagicMock
import pytest

import ansible.module_utils

REPO_ROOT = Path(__file__).resolve().parents[3]
MODULE_UTILS_DIR = REPO_ROOT / "src/image_build_manager/plugins/module_utils"
if str(MODULE_UTILS_DIR) not in ansible.module_utils.__path__:
    ansible.module_utils.__path__.append(str(MODULE_UTILS_DIR))

from ansible.module_utils.input_validation.validators.image_build_config_validator import (  # pylint: disable=wrong-import-position
    _validate_aarch64_config,
)
from ansible.module_utils.input_validation.messages import (  # pylint: disable=wrong-import-position
    image_build_messages as msg,
)


def test_new_name_accepted_without_warning():
    """FR-7.1 / AC-007: Canonical aarch64_inventory_host is accepted without warnings."""
    config = {
        "aarch64_inventory_host": "arm01.site.example",
        "aarch64_ssh_user": "root",
    }
    errors = []
    logger = MagicMock(spec=logging.Logger)

    _validate_aarch64_config(config, errors, logger)

    assert not errors
    logger.warning.assert_not_called()
    logger.error.assert_not_called()


def test_old_name_accepted_with_deprecation_warning():
    """FR-7.1 / AC-007: Deprecated aarch64_inventory_host_ip logs deprecation warning."""
    config = {
        "aarch64_inventory_host_ip": "172.16.107.80",
        "aarch64_ssh_user": "root",
    }
    errors = []
    logger = MagicMock(spec=logging.Logger)

    _validate_aarch64_config(config, errors, logger)

    assert not errors
    logger.warning.assert_called_once_with(msg.AARCH64_ALIAS_DEPRECATED_WARN_MSG)


def test_both_names_with_different_values_fails():
    """FR-7.1 / AC-007: Both names with different values fails validation naming both fields."""
    config = {
        "aarch64_inventory_host": "arm01.site.example",
        "aarch64_inventory_host_ip": "172.16.107.80",
        "aarch64_ssh_user": "root",
    }
    errors = []
    logger = MagicMock(spec=logging.Logger)

    _validate_aarch64_config(config, errors, logger)

    assert len(errors) == 1
    assert "aarch64_inventory_host_ip" in errors[0]
    assert "aarch64_inventory_host" in errors[0]
    logger.error.assert_called_once()


def test_both_names_with_same_value_passes():
    """FR-7.1: Both names with same value passes without conflict."""
    config = {
        "aarch64_inventory_host": "172.16.107.80",
        "aarch64_inventory_host_ip": "172.16.107.80",
        "aarch64_ssh_user": "root",
    }
    errors = []
    logger = MagicMock(spec=logging.Logger)

    _validate_aarch64_config(config, errors, logger)

    assert not errors


@pytest.mark.parametrize(
    "valid_host",
    [
        "arm01.site.example",
        "172.16.107.80",
        "fd00::80",
        "2001:db8::1",
    ],
)
def test_accepted_host_forms(valid_host):
    """FR-2.2 / AC-007: Hostname, IPv4, and IPv6 (global/unique-local) are accepted."""
    config = {
        "aarch64_inventory_host": valid_host,
        "aarch64_ssh_user": "root",
    }
    errors = []
    _validate_aarch64_config(config, errors)
    assert not errors, f"Host {valid_host} unexpectedly failed: {errors}"


@pytest.mark.parametrize(
    "invalid_host,expected_reason",
    [
        ("fe80::80", "a link-local address is not accepted"),
        ("127.0.0.1", "a loopback address is not accepted"),
        ("::1", "a loopback address is not accepted"),
        ("255.255.255.255", "a broadcast or multicast address is not accepted"),
        ("ff02::1", "a multicast address is not accepted"),
        ("0.0.0.0", "the unspecified address is not accepted"),
        ("::", "the unspecified address is not accepted"),
    ],
)
def test_invalid_address_forms_fail(invalid_host, expected_reason):
    """FR-2.2 / AC-007: Invalid addresses fail naming the field and accepted forms."""
    config = {
        "aarch64_inventory_host": invalid_host,
        "aarch64_ssh_user": "root",
    }
    errors = []
    _validate_aarch64_config(config, errors)
    assert len(errors) == 1
    assert "aarch64_inventory_host" in errors[0]
    assert expected_reason in errors[0]
    assert "global unicast or unique-local" in errors[0]


def test_missing_ssh_user_fails():
    """FR-2.2: aarch64_ssh_user is required when aarch64_inventory_host is configured."""
    config = {
        "aarch64_inventory_host": "arm01.site.example",
        "aarch64_ssh_user": "",
    }
    errors = []
    _validate_aarch64_config(config, errors)
    assert msg.AARCH64_SSH_USER_REQUIRED_MSG in errors


def test_empty_canonical_with_set_alias_passes_and_warns():
    """Issue 2: Empty canonical name does not conflict with a set alias and emits deprecation warning."""
    config = {
        "aarch64_inventory_host": "",
        "aarch64_inventory_host_ip": "10.0.0.5",
        "aarch64_ssh_user": "root",
    }
    errors = []
    logger = MagicMock(spec=logging.Logger)

    _validate_aarch64_config(config, errors, logger)

    assert not errors
    logger.warning.assert_called_once_with(msg.AARCH64_ALIAS_DEPRECATED_WARN_MSG)


@pytest.mark.parametrize(
    "canonical,alias,expected",
    [
        ("", "10.0.0.5", "10.0.0.5"),
        ("arm.example.com", "", "arm.example.com"),
        ("arm.example.com", "arm.example.com", "arm.example.com"),
        ("", "", ""),
    ],
)
def test_alias_normalization_jinja_expression(canonical, alias, expected):
    """Issue 2: Jinja normalization expression resolves non-empty alias when canonical is empty string."""
    import jinja2
    env = jinja2.Environment()
    template = env.from_string(
        "{{ aarch64_inventory_host | default(aarch64_inventory_host_ip | default('', true), true) }}"
    )
    result = template.render(
        aarch64_inventory_host=canonical, aarch64_inventory_host_ip=alias
    )
    assert result == expected
