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
"""Unit tests for OME URL bracketing with IPv6 addresses (TC-UT-003).

Verifies that OMEClient constructs correct base_url for IPv4, IPv6,
and hostname inputs.
"""

# pylint: disable=missing-function-docstring

import sys
from pathlib import Path
from unittest.mock import patch

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
MODULE_DIR = REPO_ROOT / "src" / "discovery" / "plugins" / "modules"
MODULE_UTILS_DIR = REPO_ROOT / "src" / "discovery" / "plugins" / "module_utils"

if str(MODULE_DIR) not in sys.path:
    sys.path.insert(0, str(MODULE_DIR))
if str(MODULE_UTILS_DIR) not in sys.path:
    sys.path.insert(0, str(MODULE_UTILS_DIR))


@pytest.fixture(autouse=True)
def _mock_requests():
    """Prevent real HTTP connections from OMEClient.__init__."""
    with patch.dict(sys.modules, {
        "requests": __import__("unittest.mock", fromlist=["MagicMock"]).MagicMock(),
        "urllib3": __import__("unittest.mock", fromlist=["MagicMock"]).MagicMock(),
    }):
        yield


def _get_ome_client_class():
    """Import OMEClient after mocking requests/urllib3."""
    import importlib
    mod = importlib.import_module("ome_server_inventory")
    return mod.OMEClient


def test_ipv4_url_no_brackets():
    OMEClient = _get_ome_client_class()
    client = OMEClient("192.168.1.100", "admin", "pass")
    assert client.base_url == "https://192.168.1.100"
    assert "[" not in client.base_url


def test_ipv6_url_bracketed():
    OMEClient = _get_ome_client_class()
    client = OMEClient("fd00::100", "admin", "pass")
    assert client.base_url == "https://[fd00::100]"


def test_ipv6_full_address_bracketed():
    OMEClient = _get_ome_client_class()
    client = OMEClient("2600:1f18::1", "admin", "pass")
    assert client.base_url == "https://[2600:1f18::1]"


def test_hostname_url_no_brackets():
    OMEClient = _get_ome_client_class()
    client = OMEClient("ome.example.com", "admin", "pass")
    assert client.base_url == "https://ome.example.com"
    assert "[" not in client.base_url


def test_ipv6_api_url_includes_brackets():
    OMEClient = _get_ome_client_class()
    client = OMEClient("fd00::100", "admin", "pass")
    assert client.api_url == "https://[fd00::100]/api"


def test_omrs_ipv6_api_url_includes_brackets():
    OMEClient = _get_ome_client_class()
    client = OMEClient("fd00::100", "admin", "pass", discovery_mechanism="omrs")
    assert client.api_url == "https://[fd00::100]/api/v1"
