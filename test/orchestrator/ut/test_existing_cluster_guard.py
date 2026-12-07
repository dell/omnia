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

"""Existing-cluster mode guard: marker parsing, conflicts, wiring, and marker content."""

import re
import sys
from pathlib import Path

import pytest
import yaml
from jinja2 import Environment, StrictUndefined

REPO_ROOT = Path(__file__).resolve().parents[3]
ORCHESTRATOR_ROOT = REPO_ROOT / "src" / "orchestrator"
SOURCE_PLUGIN_ROOT = ORCHESTRATOR_ROOT / "plugins"
if str(SOURCE_PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(SOURCE_PLUGIN_ROOT))

from module_utils import existing_cluster_guard as guard  # noqa: E402

TEMPLATES = ORCHESTRATOR_ROOT / "roles" / "provision_common" / "templates" / "metadata_svc"
MARKER_TEMPLATES = (
    "ms-group-service_kube_control_plane_first_x86_64.yaml.j2",
    "ms-group-service_kube_control_plane_x86_64.yaml.j2",
    "ms-group-service_kube_node_x86_64.yaml.j2",
)
FLAT_MARKER = "layout: ipv4\nadvertisement_mode: l2\n"
MULTI_MARKER = "layout: ipv4\nadvertisement_mode: bgp\n"


def test_marker_parsing_and_legacy_default():
    """ORCH_UT_411: An empty or unrecognised marker is the legacy flat cluster."""
    assert guard.parse_marker("") == ("ipv4", "l2")
    assert guard.parse_marker(None) == ("ipv4", "l2")
    assert guard.parse_marker("garbage\nlayout: unknown\nadvertisement_mode: x\n") == ("ipv4", "l2")
    assert guard.parse_marker(MULTI_MARKER) == ("ipv4", "bgp")
    assert guard.parse_marker("layout: hostname\nadvertisement_mode: bgp\n") == ("hostname", "bgp")


def test_endpoint_mode_maps_to_advertisement_mode():
    """ORCH_UT_412: vip derives layer-2 and haproxy derives BGP."""
    assert guard.derive_advertisement_mode("vip") == "l2"
    assert guard.derive_advertisement_mode("haproxy") == "bgp"


@pytest.mark.parametrize(
    ("markers", "mode"),
    [
        ({}, "bgp"),
        ({"192.0.2.11": None, "192.0.2.12": None}, "bgp"),
        ({"192.0.2.11": "", "192.0.2.12": FLAT_MARKER}, "l2"),
        ({"192.0.2.11": MULTI_MARKER, "192.0.2.12": None}, "bgp"),
    ],
)
def test_matching_or_new_clusters_are_not_blocked(markers, mode):
    """ORCH_UT_413: New deployments, new nodes and matching clusters pass."""
    assert guard.find_conflicts(markers, "ipv4", mode) == []


def test_flat_cluster_grown_into_a_second_subnet_is_blocked():
    """ORCH_UT_414 (AC-020): A flat cluster, recorded or legacy, conflicts with multi-subnet."""
    markers = {"192.0.2.11": "", "192.0.2.12": FLAT_MARKER, "198.51.100.5": None}
    conflicts = guard.find_conflicts(markers, "ipv4", "bgp")
    assert len(conflicts) == 2
    assert all("'l2'" in message and "'bgp' is derived" in message for message in conflicts)
    assert conflicts[0].startswith("192.0.2.11:") and conflicts[1].startswith("192.0.2.12:")


def test_multi_subnet_cluster_run_as_flat_and_layout_mismatch_are_blocked():
    """ORCH_UT_415 (AC-020): The reverse mode change and a node-name layout change conflict."""
    assert guard.find_conflicts({"192.0.2.11": MULTI_MARKER}, "ipv4", "l2")
    hostname_marker = "layout: hostname\nadvertisement_mode: bgp\n"
    conflicts = guard.find_conflicts({"192.0.2.11": hostname_marker}, "ipv4", "bgp")
    assert conflicts == ["192.0.2.11: node-name layout is 'hostname' but 'ipv4' is derived"]


def test_markers_are_read_from_the_per_node_share_layout(tmp_path):
    """ORCH_UT_416: The guard reads <mount>/<ip>/kubernetes/.cluster_initialized."""
    node = tmp_path / "192.0.2.11" / "kubernetes"
    node.mkdir(parents=True)
    (node / ".cluster_initialized").write_text(FLAT_MARKER, encoding="utf-8")
    (tmp_path / "192.0.2.12" / "kubernetes").mkdir(parents=True)
    markers = guard.read_markers(str(tmp_path), ["192.0.2.11", "192.0.2.12", "192.0.2.13"])
    assert markers == {"192.0.2.11": FLAT_MARKER, "192.0.2.12": None, "192.0.2.13": None}
    assert guard.marker_path("/m", "192.0.2.11") == "/m/192.0.2.11/kubernetes/.cluster_initialized"


def test_guard_runs_before_anything_is_published():
    """ORCH_UT_417: The guard task precedes the HAProxy publication and passes the derived values."""
    tasks = yaml.safe_load(
        (ORCHESTRATOR_ROOT / "roles" / "k8s_config" / "tasks" / "create_k8s_config_nfs.yml")
        .read_text(encoding="utf-8")
    )
    names = [task.get("name") for task in tasks]
    guard_index = names.index("Refuse to change the mode of an existing Kubernetes cluster")
    assert names.index("Resolve Kubernetes API endpoint mode and HAProxy backends") < guard_index
    assert guard_index < names.index("Publish the central API server load balancer configuration")
    arguments = tasks[guard_index]["existing_cluster_mode_guard"]
    assert arguments["api_endpoint_mode"] == "{{ k8s_api_endpoint_mode }}"
    assert arguments["derived_layout"] == "{{ k8s_node_name_layout }}"
    assert arguments["mount_path"] == "{{ k8s_client_mount_path }}"
    role_vars = yaml.safe_load(
        (ORCHESTRATOR_ROOT / "roles" / "k8s_config" / "vars" / "main.yml").read_text(encoding="utf-8")
    )
    assert role_vars["k8s_node_name_layout"] == "ipv4"


@pytest.mark.parametrize("template", MARKER_TEMPLATES)
def test_first_boot_records_the_mode_in_the_marker(template):
    """ORCH_UT_418: Each Kubernetes template writes layout and mode, never an empty marker."""
    text = (TEMPLATES / template).read_text(encoding="utf-8")
    assert 'touch "$MARKER"' not in text
    lines = [line.strip() for line in text.splitlines() if line.strip().endswith('> "$MARKER"')]
    assert len(lines) == 1
    environment = Environment(undefined=StrictUndefined)
    for mode, expected in (("vip", FLAT_MARKER), ("haproxy", MULTI_MARKER)):
        rendered = environment.from_string(lines[0]).render(k8s_api_endpoint_mode=mode)
        written = re.search(r"printf '(.*)' >", rendered).group(1).encode().decode("unicode_escape")
        assert written == expected
        assert guard.parse_marker(written) == ("ipv4", guard.derive_advertisement_mode(mode))


def test_joined_node_without_a_marker_is_inconclusive_but_a_new_node_is_not():
    """ORCH_UT_432 (NFR-6): cluster state with no marker stops the run; a node with neither passes."""
    markers = {"192.0.2.11": None, "192.0.2.12": None, "192.0.2.13": FLAT_MARKER}
    conflicts = guard.find_conflicts(markers, "ipv4", "l2", joined={"192.0.2.11"})
    assert conflicts == ["192.0.2.11: already joined the cluster but has no marker, so its mode cannot be determined"]
    assert guard.find_conflicts(markers, "ipv4", "l2") == []


def test_cluster_state_is_detected_from_the_per_node_share_layout(tmp_path):
    """ORCH_UT_433: a persisted kubelet.conf marks a node as already joined."""
    for ip in ("192.0.2.11", "192.0.2.12"):
        (tmp_path / ip / "kubernetes").mkdir(parents=True)
    (tmp_path / "192.0.2.11" / "kubernetes" / "kubelet.conf").write_text("x", encoding="utf-8")
    nodes = ["192.0.2.11", "192.0.2.12", "192.0.2.13"]
    assert guard.read_joined(str(tmp_path), nodes) == {"192.0.2.11"}
    assert guard.joined_state_path("/m", "192.0.2.11") == "/m/192.0.2.11/kubernetes/kubelet.conf"
