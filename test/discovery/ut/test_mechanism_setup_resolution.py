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

"""Unit tests for the setup resolution of the discovery mechanism (TC-UT-004).

The real mechanism-resolution tasks of the ``discovery_setup`` role run on
localhost: the default is ome, an override selects the console it names, and an
unsupported value fails listing the supported values and the input file
(TC-FVT-003).
"""

# Pytest injects fixtures by reusing fixture function names as test arguments,
# and descriptive test names make per-test docstrings redundant.
# pylint: disable=missing-function-docstring,too-few-public-methods

import json

import pytest
import yaml

from library.functions.nft_func import ROLES, SRC_DIR, output_of, run_tasks

SETUP_TASKS = ROLES / "discovery_setup" / "tasks" / "main.yml"
STEPS = (
    "Resolve the discovery mechanism",
    "Require a supported discovery mechanism",
    "Resolve the console of the discovery mechanism",
)
INPUT_FILE = "/input/demo/discovery_config.yml"


def _resolve(tmp_path, play_vars):
    """Run the real resolution tasks and return the process and the resolved facts."""
    tasks = [
        task for task in yaml.safe_load(SETUP_TASKS.read_text("utf-8")) if task.get("name") in STEPS
    ]
    assert [task["name"] for task in tasks] == list(STEPS)
    facts = tmp_path / "facts.json"
    prelude = [
        {"ansible.builtin.include_vars": str(SRC_DIR / "vars" / "common_vars.yml")},
        {"ansible.builtin.include_vars": str(ROLES / "discovery_setup" / "vars" / "main.yml")},
    ]
    names = "discovery_mechanism discovery_console_label discovery_console_ip_var"
    names += " discovery_console_ip discovery_console_username_var discovery_console_password_var"
    record = {
        "ansible.builtin.copy": {
            "dest": str(facts),
            "content": "{{ {" + ", ".join(f"'{n}': {n}" for n in names.split()) + "} | to_json }}",
        }
    }
    play_vars = {
        "discovery_cleanup_requested": False,
        "discovery_input_dir": "/input/demo",
        "discovery_config_file": "discovery_config.yml",
        **play_vars,
    }
    result = run_tasks(tmp_path, play_vars, prelude + tasks + [record])
    return result, (json.loads(facts.read_text("utf-8")) if facts.exists() else None)


class TestSetupResolution:
    """TC-UT-004 / TC-FVT-003: mechanism resolution and console definitions."""

    @pytest.mark.parametrize(
        ("play_vars", "mechanism", "label", "ip_var", "console_ip"),
        [
            ({"ome_ip": "10.0.0.8"}, "ome", "OME", "ome_ip", "10.0.0.8"),
            (
                {"discovery_mechanism": "ome", "ome_ip": "10.0.0.8", "omrs_ip": "10.0.0.9"},
                "ome",
                "OME",
                "ome_ip",
                "10.0.0.8",
            ),
            (
                {"discovery_mechanism": "omrs", "ome_ip": "10.0.0.8", "omrs_ip": "10.0.0.9"},
                "omrs",
                "OMRS",
                "omrs_ip",
                "10.0.0.9",
            ),
        ],
        ids=["default-is-ome", "explicit-ome", "override-to-omrs"],
    )
    def test_default_and_override_resolve_the_console(
        self, tmp_path, play_vars, mechanism, label, ip_var, console_ip
    ):
        result, facts = _resolve(tmp_path, play_vars)
        assert result.returncode == 0, output_of(result)
        assert facts["discovery_mechanism"] == mechanism
        assert facts["discovery_console_label"] == label
        assert facts["discovery_console_ip_var"] == ip_var
        assert facts["discovery_console_ip"] == console_ip
        assert facts["discovery_console_username_var"] == f"{mechanism}_username"
        assert facts["discovery_console_password_var"] == f"{mechanism}_password"

    def test_unsupported_value_fails_listing_supported_values(self, tmp_path):
        result, facts = _resolve(tmp_path, {"discovery_mechanism": "other", "ome_ip": "10.0.0.8"})
        text = output_of(result)
        assert result.returncode != 0
        assert facts is None
        assert "Unsupported discovery_mechanism 'other'" in text
        assert "Supported values: ome, omrs" in text
        assert INPUT_FILE in text
