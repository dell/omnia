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

"""Contract tests: every message helper called in validators exists in orchestrator_messages."""

import ast
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
PLUGIN_ROOT = REPO_ROOT / "src" / "orchestrator" / "plugins"
if str(PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGIN_ROOT))

from module_utils.orchestrator_validation.messages import orchestrator_messages as msg
VALIDATORS_DIR = (
    REPO_ROOT
    / "src"
    / "orchestrator"
    / "plugins"
    / "module_utils"
    / "orchestrator_validation"
    / "validators"
)

SPECIFIC_HELPERS = [
    "ib_ipv6_subnet_invalid_msg",
    "ib_ipv6_netmask_required_msg",
    "ib_ipv6_subnet_required_msg",
    "ib_ipv6_required_for_mode_msg",
    "pxe_mapping_invalid_ipv6_msg",
    "pxe_mapping_ib_ipv6_without_nic_msg",
    "pxe_mapping_ib_ipv4_without_nic_msg",
    "pxe_mapping_ib_ipv6_outside_prefix_msg",
    "pxe_mapping_ib_address_required_msg",
    "pxe_mapping_not_csv_msg",
    "pxe_mapping_insecure_permissions_msg",
    "pxe_mapping_untrusted_owner_msg",
]


def test_specific_helpers_exist_in_orchestrator_messages():
    """Assert all 12 IPoIB and PXE mapping message helpers exist and are callable."""
    for helper_name in SPECIFIC_HELPERS:
        assert hasattr(msg, helper_name), f"Helper '{helper_name}' is missing from orchestrator_messages"
        assert callable(getattr(msg, helper_name)), f"Helper '{helper_name}' must be callable"


def test_all_validator_msg_references_exist_in_orchestrator_messages():
    """Parse all validator files and verify every msg.<attr> attribute exists in orchestrator_messages."""
    validator_files = list(VALIDATORS_DIR.glob("*.py"))
    assert validator_files, f"No validator files found in {VALIDATORS_DIR}"

    referenced_messages: set[str] = set()
    for py_file in validator_files:
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Attribute)
                and isinstance(node.value, ast.Name)
                and node.value.id == "msg"
            ):
                referenced_messages.add(node.attr)

    assert referenced_messages, "No msg references found in validator files"

    missing = sorted(attr for attr in referenced_messages if not hasattr(msg, attr))
    assert not missing, f"The following msg attributes are called in validators but missing from orchestrator_messages: {missing}"
