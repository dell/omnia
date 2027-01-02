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

"""Unit tests of the OIM Runner egress rule (ER-BSM-005 RTI-10).

The rule restricts new traffic of the Runner account to OIM-local addresses. It must not
reject replies of connections that were already accepted: sockets without an owner (the kernel
NFS server, listener replies) have no UID, so ``meta skuid`` cannot match them and the
catch-all reject would drop them (NFS and BSM API connections made from the OIM itself time out).
"""

import shutil
import subprocess
from pathlib import Path

import jinja2
import pytest

pytestmark = pytest.mark.unit

ROLE = Path(__file__).parents[5] / "src" / "build_stream" / "roles" / "oim_gitlab_runner"
VARIABLES = {"ansible_managed": "Ansible managed", "_ogr_uid": 6002,
             "oim_runner_firewall_table": "omnia_oim_runner", "oim_runner_bsm_port": 8010}


def _render() -> str:
    template = (ROLE / "templates" / "egress.nft.j2").read_text(encoding="utf-8")
    return jinja2.Template(template).render(**VARIABLES)


def _rules(text: str):
    return [line.strip() for line in text.splitlines()
            if line.strip() and not line.strip().startswith("#")]


def test_established_traffic_is_accepted_before_the_uid_rule():
    """GIVEN the rendered chain THEN replies of accepted connections pass before any UID check."""
    rules = _rules(_render())
    accept_replies = rules.index("ct state established,related accept")
    assert accept_replies < rules.index("meta skuid != 6002 accept")


def test_new_traffic_of_the_runner_uid_is_still_confined():
    """GIVEN the rendered chain THEN only the BSM port and DNS are allowed to OIM-local addresses."""
    rules = _rules(_render())
    uid_rule = rules.index("meta skuid != 6002 accept")
    assert rules[uid_rule + 1:] == [
        "fib daddr type != local accept",
        "tcp dport 8010 accept",
        "meta l4proto { tcp, udp } th dport 53 accept",
        "counter reject with icmpx admin-prohibited",
        "}", "}"]


@pytest.mark.skipif(shutil.which("nft") is None, reason="nft is not installed")
def test_rendered_rule_is_valid_nft_syntax(tmp_path):
    """GIVEN the rendered file THEN nft accepts its syntax (check mode, nothing is loaded)."""
    rule = tmp_path / "egress.nft"
    rule.write_text(_render(), encoding="utf-8")
    result = subprocess.run(["nft", "--check", "-f", str(rule)], capture_output=True,
                            text=True, check=False)
    if "Operation not permitted" in result.stderr:
        pytest.skip("nft needs root to check a ruleset")
    assert result.returncode == 0, result.stderr
