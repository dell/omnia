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

"""Dataset generator: the hostname rule matches the orchestrator's; removed keys get a hint."""

import pytest

from dataset_generator.dataset_inputs import hostname_problems
from dataset_generator.dataset_merge import EditError, merge_yaml


def _inputs(hostname, dns_enabled=True):
    row = f"slurm_node_rhel_10_2_x86_64,grp1,ABCD34,,{hostname},aa:bb:cc:dd:ee:ff,10.45.2.43,"
    return {"orchestrator": {"orchestrator_config": {"dns_enabled": dns_enabled},
                             "pxe_mapping_file": {"row1": row + ",,,"}}}


@pytest.mark.parametrize("hostname", [
    "nid001", "nid999", "control-plane-01", "worker-01", "login-node", "gpu-worker-01",
    "login-server", "a", "a1", "x" * 63,
])
def test_accepted(hostname):
    """A hostname matching the orchestrator rule raises no problem."""
    assert not hostname_problems(_inputs(hostname))


@pytest.mark.parametrize("hostname", [
    "Worker-01",          # uppercase
    "UPPER",              # uppercase
    "1node",              # leading digit
    "gpu.worker",         # period
    "login-server.local", # period
    "-worker",            # leading hyphen
    "worker-",            # trailing hyphen
    "worker_01",          # underscore
    "x" * 64,             # too long
])
def test_rejected(hostname):
    """A hostname outside the orchestrator rule raises exactly one problem naming it."""
    problems = hostname_problems(_inputs(hostname))
    assert len(problems) == 1 and repr(hostname) in problems[0]


@pytest.mark.parametrize("dns_enabled", [True, False])
def test_rule_applies_whatever_dns_enabled(dns_enabled):
    """The orchestrator checks the pattern regardless of dns_enabled."""
    assert len(hostname_problems(_inputs("Worker-01", dns_enabled))) == 1
    assert not hostname_problems(_inputs("worker-01", dns_enabled))


def test_removed_key_gets_a_hint():
    """A key Omnia removed (etcd_on_local_disk) is explained, not reported as a misspelling."""
    with pytest.raises(EditError) as err:
        merge_yaml({"cluster_name": "c"}, {"etcd_on_local_disk": False}, [], "omnia_config.yml")
    assert "etcd_on_local_disk" in str(err.value)
    assert "local_storage" in str(err.value) and "spelling" not in str(err.value)


def test_unknown_key_still_reports_spelling():
    """A key that never existed keeps the spelling message."""
    with pytest.raises(EditError, match="check the spelling"):
        merge_yaml({"cluster_name": "c"}, {"cluster_nmae": "x"}, [], "omnia_config.yml")
