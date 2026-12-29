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

"""Unit tests for the Kubernetes API host resolution used by Orchestrator cleanup.

Covers the candidate order and the mode for every cluster layout: all nodes in one
subnet, control planes in one subnet with workers elsewhere, and control planes in
several subnets, with and without the persisted cluster markers.
"""

# pylint: disable=redefined-outer-name,missing-function-docstring

from __future__ import annotations

import sys
from pathlib import Path

import pytest

SOURCE_PLUGIN_ROOT = Path(__file__).resolve().parents[3] / "src" / "orchestrator" / "plugins"
if str(SOURCE_PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(SOURCE_PLUGIN_ROOT))

from module_utils import cleanup_api_host as resolver  # noqa: E402  # pylint: disable=C0413

HEADER = (
    "FUNCTIONAL_GROUP_NAME,GROUP_NAME,SERVICE_TAG,PARENT_SERVICE_TAG,"
    "HOSTNAME,ADMIN_MAC,ADMIN_IP"
)
NETWORK_SPEC = """\
Networks:
  - admin_network:
      subnet: "10.40.1.0"
      netmask_bits: "24"
      additional_subnets:
        - subnet: "10.40.2.0"
          netmask_bits: "24"
        - subnet: "10.40.3.0"
          netmask_bits: "24"
"""
CP = "service_kube_control_plane_rhel_10_2_x86_64"
CP_FIRST = "service_kube_control_plane_first_rhel_10_2_x86_64"
WORKER = "service_kube_node_rhel_10_2_x86_64"


def _project(tmp_path, rows, *, markers=None):
    mapping = tmp_path / "pxe_mapping_file.csv"
    lines = [f"{group},grp,TAG{i},,host{i},,{ip}" for i, (group, ip) in enumerate(rows)]
    mapping.write_text("\n".join([HEADER] + lines) + "\n", encoding="utf-8")
    spec = tmp_path / "network_spec.yml"
    spec.write_text(NETWORK_SPEC, encoding="utf-8")
    state = tmp_path / "cluster_state"
    state.mkdir()
    for node, content in (markers or {}).items():
        (state / f"cluster_initialized_{node}").write_text(content, encoding="utf-8")
    return {"mapping_path": str(mapping), "network_spec_path": str(spec), "state_dir": str(state)}


def _hosts(result):
    return [(c["host"], c["kind"]) for c in result["candidates"]]


def test_all_nodes_in_one_subnet_use_the_floating_address_first(tmp_path):
    paths = _project(tmp_path, [(CP, "10.40.1.11"), (CP, "10.40.1.12"), (WORKER, "10.40.1.21")])
    result = resolver.resolve_candidates(**paths, configured_vip="10.40.1.100")
    assert result["mode"] == "vip" and result["mode_source"] == "inputs"
    assert _hosts(result) == [
        ("10.40.1.100", "vip"),
        ("10.40.1.11", "control_plane"),
        ("10.40.1.12", "control_plane"),
    ]


def test_masters_in_one_subnet_with_workers_elsewhere_keep_the_floating_address(tmp_path):
    rows = [(CP, "10.40.1.11"), (WORKER, "10.40.2.21"), (WORKER, "10.40.3.21")]
    paths = _project(tmp_path, rows)
    result = resolver.resolve_candidates(**paths, configured_vip="10.40.1.100")
    assert result["mode"] == "vip"
    assert _hosts(result)[0] == ("10.40.1.100", "vip")
    assert ("10.40.2.21", "control_plane") not in _hosts(result), "A worker is never a candidate"


def test_control_planes_in_several_subnets_never_use_the_floating_address(tmp_path):
    rows = [(CP_FIRST, "10.40.1.11"), (CP, "10.40.2.11"), (CP, "10.40.3.11")]
    paths = _project(tmp_path, rows)
    result = resolver.resolve_candidates(**paths, configured_vip="10.40.1.100")
    assert result["mode"] == "haproxy"
    assert _hosts(result) == [
        ("10.40.1.11", "control_plane"),
        ("10.40.2.11", "control_plane"),
        ("10.40.3.11", "control_plane"),
    ]


def test_the_primary_control_plane_group_is_tried_first(tmp_path):
    rows = [(CP, "10.40.2.11"), (CP_FIRST, "10.40.1.11"), (CP, "10.40.3.11")]
    paths = _project(tmp_path, rows)
    result = resolver.resolve_candidates(**paths)
    assert [h for h, _ in _hosts(result)] == ["10.40.1.11", "10.40.2.11", "10.40.3.11"]


def test_multi_subnet_without_markers_is_derived_from_the_inputs(tmp_path):
    """The shared storage is gone: the mode still comes from the PXE mapping and network_spec."""
    paths = _project(tmp_path, [(CP, "10.40.1.11"), (CP, "10.40.2.11")])
    paths["state_dir"] = ""
    result = resolver.resolve_candidates(**paths, configured_vip="10.40.1.100")
    summary = (result["mode"], result["mode_source"], result["markers_found"])
    assert summary == ("haproxy", "inputs", False)
    assert "10.40.1.100" not in [h for h, _ in _hosts(result)]


def test_markers_decide_when_they_are_conclusive(tmp_path):
    markers = {
        "10.40.1.11": "advertisement_mode: bgp\n",
        "10.40.2.21": "advertisement_mode: bgp\n",
    }
    paths = _project(
        tmp_path, [(CP, "10.40.1.11"), (CP, "10.40.1.12")], markers=markers
    )
    result = resolver.resolve_candidates(**paths, configured_vip="10.40.1.100")
    summary = (result["mode"], result["mode_source"], result["markers_found"])
    assert summary == ("haproxy", "markers", True)
    assert len(result["warnings"]) == 1
    assert "haproxy" in result["warnings"][0] and "vip" in result["warnings"][0]
    assert _hosts(result)[0] == ("10.40.1.11", "control_plane")


def test_a_legacy_marker_without_a_recorded_mode_is_a_flat_cluster(tmp_path):
    paths = _project(tmp_path, [(CP, "10.40.1.11")], markers={"10.40.1.11": ""})
    result = resolver.resolve_candidates(**paths, configured_vip="10.40.1.100")
    assert (result["mode"], result["mode_source"]) == ("vip", "markers")
    assert result["warnings"] == []


def test_conflicting_markers_fall_back_to_the_inputs(tmp_path):
    markers = {
        "10.40.1.11": "advertisement_mode: bgp\n",
        "10.40.1.12": "advertisement_mode: l2\n",
    }
    paths = _project(tmp_path, [(CP, "10.40.1.11"), (CP, "10.40.2.11")], markers=markers)
    result = resolver.resolve_candidates(**paths)
    summary = (result["mode"], result["mode_source"], result["markers_found"])
    assert summary == ("haproxy", "inputs", True)


def test_an_unresolvable_control_plane_address_puts_the_floating_address_last(tmp_path):
    paths = _project(tmp_path, [(CP, "192.168.50.11"), (CP, "10.40.1.12")])
    paths["state_dir"] = ""
    result = resolver.resolve_candidates(**paths, configured_vip="10.40.1.100")
    assert (result["mode"], result["mode_source"]) == ("unknown", "none")
    assert _hosts(result) == [
        ("192.168.50.11", "control_plane"),
        ("10.40.1.12", "control_plane"),
        ("10.40.1.100", "vip"),
    ]


def test_a_missing_mapping_leaves_only_the_floating_address(tmp_path):
    result = resolver.resolve_candidates(
        mapping_path=str(tmp_path / "absent.csv"),
        network_spec_path=str(tmp_path / "absent.yml"),
        configured_vip="10.40.1.100",
    )
    assert result["mode"] == "unknown"
    assert _hosts(result) == [("10.40.1.100", "vip")]


def test_nothing_resolvable_gives_no_candidate(tmp_path):
    result = resolver.resolve_candidates(
        mapping_path=str(tmp_path / "absent.csv"),
        network_spec_path=str(tmp_path / "absent.yml"),
    )
    assert result["candidates"] == []


@pytest.mark.parametrize("vip", ["", "None", "not-an-ip", "10.40.1.999", "::1"])
def test_an_invalid_floating_address_is_not_a_candidate(tmp_path, vip):
    paths = _project(tmp_path, [(CP, "10.40.1.11")])
    result = resolver.resolve_candidates(**paths, configured_vip=vip)
    assert _hosts(result) == [("10.40.1.11", "control_plane")]


def test_comments_blank_lines_and_repeated_addresses_are_ignored(tmp_path):
    paths = _project(tmp_path, [(CP, "10.40.1.11")])
    mapping = Path(paths["mapping_path"])
    mapping.write_text(
        mapping.read_text(encoding="utf-8")
        + "\n# a comment\n"
        + f"{CP},grp,TAGX,,hostx,,10.40.1.11\n",
        encoding="utf-8",
    )
    assert _hosts(resolver.resolve_candidates(**paths)) == [("10.40.1.11", "control_plane")]


def test_other_control_plane_prefixes_are_honoured(tmp_path):
    paths = _project(tmp_path, [("custom_cp_x86_64", "10.40.1.11"), (CP, "10.40.1.12")])
    result = resolver.resolve_candidates(**paths, prefixes=("custom_cp",))
    assert _hosts(result) == [("10.40.1.11", "control_plane")]
