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

# pylint: disable=duplicate-code
"""Unit tests for the FVT kube_vip resolver and its control-plane fallback.

Clusters without a floating VIP (multi-subnet, node-local HAProxy API
endpoint) carry a blank kube_vip_group address. The FVT helpers must then run
kubectl on a working control plane and move to another one if it goes down.
"""

from types import SimpleNamespace

import pytest
import yaml

from library.functions import telemetry_func as tf
from library.vars.common_vars import KUBE_VIP_PROBE_SSH_MARKER

INVENTORY_PATH = "/opt/omnia/orchestrator/output/project_default/orchestrator_inventory.yml"
PRIMARY = "service_kube_control_plane_first_rhel_10_2_x86_64"
SECONDARY = "service_kube_control_plane_rhel_10_2_x86_64"


def _inventory(kube_vip=None, primary=(), secondary=(), workers=("10.0.9.1",)):
    """Build an orchestrator-style inventory.

    kube_vip=None omits kube_vip_group; any other value is written as-is.
    """
    children = {}
    if kube_vip is not None:
        children["kube_vip_group"] = {
            "hosts": {"kube-vip": {"ansible_host": kube_vip, "ansible_user": "root"}}
        }
    if primary:
        children[PRIMARY] = {"hosts": {f"m{i}": {"ansible_host": ip}
                                       for i, ip in enumerate(primary)}}
    if secondary:
        children[SECONDARY] = {"hosts": {f"s{i}": {"ansible_host": ip}
                                         for i, ip in enumerate(secondary)}}
    children["service_kube_node_rhel_10_2_x86_64"] = {
        "hosts": {f"w{i}": {"ansible_host": ip} for i, ip in enumerate(workers)}
    }
    return {"all": {"children": children}}


class FakeOim:  # pylint: disable=too-few-public-methods
    """Fake OIM: answers config/inventory reads, probes and kube_vip SSH."""

    def __init__(self, inventory, config_value=INVENTORY_PATH):
        self.inventory_text = (yaml.safe_dump(inventory)
                               if isinstance(inventory, dict) else inventory)
        self.config_value = config_value
        self.ssh_down = set()
        self.kubectl_down = set()
        self.probed = []
        self.ran_on = []

    def run(self, _host, cmd):  # pylint: disable=too-many-return-statements
        """Dispatch a command the way the OIM would answer it."""
        if "cluster_inventory" in cmd:
            return SimpleNamespace(rc=0, stdout=f"{self.config_value}\n", stderr="")
        if cmd.startswith("cat "):
            if self.inventory_text is None:
                return SimpleNamespace(rc=1, stdout="", stderr="")
            return SimpleNamespace(rc=0, stdout=self.inventory_text, stderr="")
        address = cmd.split("root@", 1)[1].split()[0]
        if KUBE_VIP_PROBE_SSH_MARKER in cmd:
            self.probed.append(address)
            if address in self.ssh_down:
                return SimpleNamespace(rc=124, stdout="", stderr="")
            ready = "" if address in self.kubectl_down else "ok\n"
            return SimpleNamespace(rc=0, stdout=f"{KUBE_VIP_PROBE_SSH_MARKER}\n{ready}",
                                   stderr="")
        self.ran_on.append(address)
        if address in self.ssh_down:
            return SimpleNamespace(rc=255, stdout="", stderr="")
        return SimpleNamespace(rc=0, stdout="ran\n", stderr="")


@pytest.fixture(name="oim")
def fixture_oim(monkeypatch):
    """Wire telemetry_func to a FakeOim and reset the resolver cache."""
    state = {}

    def _make(inventory, **kwargs):
        fake = FakeOim(inventory, **kwargs)
        monkeypatch.setattr(tf, "run_on_host", fake.run)
        monkeypatch.setattr(tf, "_get_input_path",
                            lambda _h: "/opt/omnia/telemetry/input/project_default")
        monkeypatch.setattr(tf, "read_remote_env", lambda _h, _name: "")
        monkeypatch.setattr(tf, "log", lambda *_a, **_k: None)
        state["fake"] = fake
        return fake

    tf.reset_kube_vip_cache()
    yield _make
    tf.reset_kube_vip_cache()


def test_floating_vip_used_without_probing(oim):
    """TEL_UT_211: A set kube_vip_group address is used as-is, no probes."""
    fake = oim(_inventory("10.0.0.10", primary=["10.0.1.1"]))
    assert tf.resolve_kube_vip_ip(None) == "10.0.0.10"
    assert not fake.probed


@pytest.mark.parametrize("kube_vip", ["", None, "None"],
                         ids=["blank", "group-absent", "none-string"])
def test_missing_vip_uses_primary_control_plane(oim, kube_vip):
    """TEL_UT_212: Blank, absent or "None" VIP selects the primary control plane."""
    fake = oim(_inventory(kube_vip, primary=["10.0.1.1"], secondary=["10.0.2.1"]))
    assert tf.resolve_kube_vip_ip(None) == "10.0.1.1"
    assert fake.probed == ["10.0.1.1"]


def test_yaml_null_vip_uses_control_plane(oim):
    """TEL_UT_213: A YAML null kube_vip_group address falls back to the chain."""
    text = yaml.safe_dump(_inventory("", primary=["10.0.1.1"])).replace("ansible_host: ''",
                                                                        "ansible_host:", 1)
    oim(text)
    assert tf.resolve_kube_vip_ip(None) == "10.0.1.1"


def test_chain_skips_unreachable_primary(oim):
    """TEL_UT_214: A down primary falls through to the next control plane."""
    fake = oim(_inventory("", primary=["10.0.1.1"], secondary=["10.0.2.1", "10.0.3.1"]))
    fake.ssh_down = {"10.0.1.1"}
    assert tf.resolve_kube_vip_ip(None) == "10.0.2.1"
    assert fake.probed == ["10.0.1.1", "10.0.2.1"]


def test_prefers_control_plane_with_working_kubectl(oim):
    """TEL_UT_215: An SSH-only node is skipped when a later one has working kubectl."""
    fake = oim(_inventory("", primary=["10.0.1.1"], secondary=["10.0.2.1"]))
    fake.kubectl_down = {"10.0.1.1"}
    assert tf.resolve_kube_vip_ip(None) == "10.0.2.1"


def test_ssh_only_control_plane_used_when_no_kubectl_works(oim):
    """TEL_UT_216: Without any working kubectl, the first SSH-reachable node is used."""
    fake = oim(_inventory("", primary=["10.0.1.1"], secondary=["10.0.2.1", "10.0.3.1"]))
    fake.ssh_down = {"10.0.1.1"}
    fake.kubectl_down = {"10.0.2.1", "10.0.3.1"}
    assert tf.resolve_kube_vip_ip(None) == "10.0.2.1"


def test_all_down_reports_first_candidate(oim):
    """TEL_UT_217: With every control plane down, the first is returned for reporting."""
    fake = oim(_inventory("", primary=["10.0.1.1"], secondary=["10.0.2.1"]))
    fake.ssh_down = {"10.0.1.1", "10.0.2.1"}
    assert tf.resolve_kube_vip_ip(None) == "10.0.1.1"


def test_candidate_order_and_safety():
    """TEL_UT_218: Primary first, inventory order, duplicates and unsafe values dropped."""
    inventory = {"all": {"children": {
        SECONDARY: {"hosts": {
            "s0": {"ansible_host": "10.0.2.1"},
            "s1": {"ansible_host": "10.0.1.1"},
            "s2": {"ansible_host": "$(reboot)"},
            "s3": {"ansible_host": ""},
            "k8s-r3-master-0": None,
        }},
        PRIMARY: {"hosts": {"m0": {"ansible_host": "10.0.1.1"}}},
        "service_kube_node_rhel_10_2_x86_64": {"hosts": {"w0": {"ansible_host": "10.0.9.1"}}},
    }}}
    assert tf.control_plane_candidates(inventory) == ["10.0.1.1", "10.0.2.1",
                                                      "k8s-r3-master-0"]


@pytest.mark.parametrize("inventory", [None, "not: [valid", "- just\n- a list\n"],
                         ids=["unreadable", "bad-yaml", "not-a-mapping"])
def test_unusable_inventory_resolves_empty(oim, inventory):
    """TEL_UT_219: Missing, invalid or non-mapping inventories resolve to ""."""
    oim(inventory)
    assert tf.resolve_kube_vip_ip(None) == ""


def test_no_control_planes_resolves_empty(oim):
    """TEL_UT_220: No VIP and no control-plane groups resolves to "" without probes."""
    fake = oim(_inventory(""))
    assert tf.resolve_kube_vip_ip(None) == ""
    assert not fake.probed


@pytest.mark.parametrize("config_value", ["", "None"], ids=["empty", "none-string"])
def test_empty_cluster_inventory_uses_default_path(oim, config_value):
    """TEL_UT_221: Empty or null cluster_inventory falls back to the default path."""
    oim(_inventory("10.0.0.10"), config_value=config_value)
    assert tf._cluster_inventory_path(None) == INVENTORY_PATH  # pylint: disable=protected-access


def test_resolution_is_cached(oim):
    """TEL_UT_222: The chosen control plane is probed once and then cached."""
    fake = oim(_inventory("", primary=["10.0.1.1"]))
    tf.resolve_kube_vip_ip(None)
    tf.resolve_kube_vip_ip(None)
    assert fake.probed == ["10.0.1.1"]


def test_run_fails_over_when_chosen_control_plane_dies(oim):
    """TEL_UT_223: A stand-in control plane that drops mid-run is replaced once."""
    fake = oim(_inventory("", primary=["10.0.1.1"], secondary=["10.0.2.1"]))
    assert tf.run_on_kube_vip(None, "kubectl get pods").rc == 0
    fake.ssh_down = {"10.0.1.1"}
    result = tf.run_on_kube_vip(None, "kubectl get pods")
    assert result.rc == 0
    assert fake.ran_on == ["10.0.1.1", "10.0.1.1", "10.0.2.1"]
    assert tf.resolve_kube_vip_ip(None) == "10.0.2.1"


def test_floating_vip_outage_is_not_masked(oim):
    """TEL_UT_224: An unreachable floating VIP is reported, never swapped."""
    fake = oim(_inventory("10.0.0.10", primary=["10.0.1.1"]))
    fake.ssh_down = {"10.0.0.10"}
    assert tf.run_on_kube_vip(None, "kubectl get pods").rc == 255
    assert fake.ran_on == ["10.0.0.10"]
    assert not fake.probed


def test_failover_returns_failure_when_no_other_node(oim):
    """TEL_UT_225: With no other control plane alive, the original failure is returned."""
    fake = oim(_inventory("", primary=["10.0.1.1"], secondary=["10.0.2.1"]))
    tf.resolve_kube_vip_ip(None)
    fake.ssh_down = {"10.0.1.1", "10.0.2.1"}
    assert tf.run_on_kube_vip(None, "kubectl get pods").rc == 255


def test_non_connection_failures_do_not_fail_over(oim):
    """TEL_UT_226: A failing command (rc != 255) is returned without re-resolving."""
    fake = oim(_inventory("", primary=["10.0.1.1"], secondary=["10.0.2.1"]))
    original = fake.run

    def _run(host, cmd):
        if "root@10.0.1.1" in cmd and KUBE_VIP_PROBE_SSH_MARKER not in cmd:
            return SimpleNamespace(rc=1, stdout="", stderr="NotFound")
        return original(host, cmd)

    tf.run_on_host = _run  # restored by monkeypatch in the fixture teardown
    assert tf.run_on_kube_vip(None, "kubectl get pods").rc == 1
    assert fake.probed == ["10.0.1.1"]
