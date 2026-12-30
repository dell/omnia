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

# pylint: disable=line-too-long,too-few-public-methods,missing-function-docstring
"""Unit tests of the existing-cluster mode guard FVT check (ER-ORCH-012, TC-FVT-016).

Story: ER-ORCH-012-flat-network-regression-verification
"""

import importlib

from .test_kube_vip_group_inventory import FLAT_ROWS, FLAT_SPEC, MULTI_ROWS, MULTI_SPEC

MOUNT = "/opt/omnia/k8s_nfs"
FLAT_MARKER = "layout: ipv4\nadvertisement_mode: l2\n"
BGP_MARKER = "layout: ipv4\nadvertisement_mode: bgp\n"


class _File:
    def __init__(self, content):
        self.exists = content is not None
        self.content_string = content or ""


class _Host:
    def __init__(self, markers):
        self._files = {
            f"{MOUNT}/cluster_state/cluster_initialized_{ip}": text for ip, text in markers.items()
        }

    def file(self, path):
        return _File(self._files.get(path))


def _check(monkeypatch, spec, rows, markers):
    module = importlib.import_module("library.functions.existing_cluster_guard_pxeboot_func")
    context = {
        "network_spec": spec,
        "storage_config": {"mounts": [{"name": "nfs_k8s", "mount_point": MOUNT}]},
    }
    monkeypatch.setattr(module, "_context", lambda host: (context, rows, rows[0], {}))
    return module.check_existing_cluster_mode_guard(_Host(markers))


def test_guard_accepts_the_recorded_flat_mode_and_flags_the_other(monkeypatch):
    """ORCH_UT_633 (TC-FVT-016): a flat cluster rerun proceeds; the multi-subnet mode would stop the run."""
    markers = {row["ADMIN_IP"]: FLAT_MARKER for row in FLAT_ROWS}
    assert _check(monkeypatch, FLAT_SPEC, FLAT_ROWS, markers)["success"] is True


def test_guard_accepts_the_recorded_multi_subnet_mode(monkeypatch):
    """ORCH_UT_634 (TC-FVT-016): a multi-subnet cluster with bgp markers has no conflict."""
    markers = {row["ADMIN_IP"]: BGP_MARKER for row in MULTI_ROWS}
    assert _check(monkeypatch, MULTI_SPEC, MULTI_ROWS, markers)["success"] is True


def test_guard_reports_a_marker_that_differs_from_the_derived_mode(monkeypatch):
    """ORCH_UT_635 (TC-FVT-016): markers of the other mode are a conflict that names the node."""
    markers = {row["ADMIN_IP"]: BGP_MARKER for row in FLAT_ROWS}
    result = _check(monkeypatch, FLAT_SPEC, FLAT_ROWS, markers)
    assert result["success"] is False and "10.40.2.113" in result["error"]


def test_guard_reads_a_marker_without_a_mode_as_a_legacy_flat_cluster(monkeypatch):
    """ORCH_UT_636 (TC-FVT-016): an empty marker proceeds in flat mode."""
    markers = {row["ADMIN_IP"]: "" for row in FLAT_ROWS}
    assert _check(monkeypatch, FLAT_SPEC, FLAT_ROWS, markers)["success"] is True


def test_guard_check_is_skipped_for_a_new_deployment(monkeypatch):
    """ORCH_UT_637: no marker on any node means a new deployment, which the guard never blocks."""
    result = _check(monkeypatch, FLAT_SPEC, FLAT_ROWS, {})
    assert result["success"] is True and result.get("skipped") is True
