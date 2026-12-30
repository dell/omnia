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

# pylint: disable=line-too-long,missing-function-docstring
"""The ``render_metallb_bgp`` module entry point (ER-ORCH-012, AC-025 to AC-027).

The module publishes the patched FRR-K8s manifest, ``bgp-resources.yaml``, ``node-labels.txt`` and
``bgp-sessions.txt`` for a multi-subnet cluster. These tests run its real ``main()`` with a stand-in
for ``AnsibleModule``: the arguments, the files it writes, the result it returns, check mode, rewriting
only on a change, and the failures that must stop before any file is written.
"""

import importlib.util
import sys
from pathlib import Path

import pytest
import yaml

from .test_metallb_bgp import ADMIN, BGP, ROWS, SPEAKERS, UPSTREAM, bgp
from .test_metallb_pools import POOLS

PLUGINS = Path(__file__).resolve().parents[3] / "src" / "orchestrator" / "plugins"
OUTPUTS = ("bgp-resources.yaml", "node-labels.txt", "bgp-sessions.txt")


class _FakeModule:
    """Stands in for AnsibleModule: records the result and the warnings instead of exiting."""

    params = {}
    check_mode = False
    result = {}
    warnings = []

    def __init__(self, **_):
        pass

    def exit_json(self, **kwargs):
        _FakeModule.result = kwargs
        raise SystemExit(0)

    def fail_json(self, **kwargs):
        _FakeModule.result = {"failed": True, **kwargs}
        raise SystemExit(1)

    def warn(self, message):
        _FakeModule.warnings.append(message)


def _call(monkeypatch, check_mode=False, **overrides):
    """Run ``render_metallb_bgp.main()`` and return its exit_json or fail_json payload."""
    import ansible.module_utils as utils  # pylint: disable=import-outside-toplevel

    params = {
        "admin_network": ADMIN,
        "pxe_rows": ROWS,
        "k8s_bgp": {**BGP, "speakers": SPEAKERS},
        "pools": POOLS,
        "mode": "0644",
        **overrides,
    }
    monkeypatch.setitem(sys.modules, "ansible.module_utils.metallb_bgp", bgp)
    monkeypatch.setattr(utils, "metallb_bgp", bgp, raising=False)
    spec = importlib.util.spec_from_file_location("render_metallb_bgp", PLUGINS / "modules" / "render_metallb_bgp.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    fake = type("Module", (_FakeModule,), {"params": params, "check_mode": check_mode})
    _FakeModule.warnings = []
    monkeypatch.setattr(module, "AnsibleModule", fake)
    with pytest.raises(SystemExit):
        module.main()
    return _FakeModule.result


@pytest.fixture(name="paths")
def paths_fixture(tmp_path):
    source = tmp_path / "metallb-frr-k8s.upstream.yml"
    source.write_text(UPSTREAM, encoding="utf-8")
    dest_dir = tmp_path / "out"
    dest_dir.mkdir()
    return {
        "manifest_src": str(source),
        "manifest_dest": str(dest_dir / "metallb-frr-k8s.yml"),
        "dest_dir": str(dest_dir),
    }


def test_module_publishes_the_manifest_resources_and_plans(monkeypatch, paths):
    """ORCH_UT_659: one run writes the four files and returns the peers, speakers and router IDs."""
    result = _call(monkeypatch, **paths)
    assert not result.get("failed") and result["changed"] is True
    dest = Path(paths["dest_dir"])
    assert all((dest / name).is_file() for name in OUTPUTS) and Path(paths["manifest_dest"]).is_file()
    kinds = [doc["kind"] for doc in yaml.safe_load_all((dest / "bgp-resources.yaml").read_text(encoding="utf-8")) if doc]
    assert kinds.count("BGPPeer") == len(SPEAKERS) and "IPAddressPool" in kinds and "BGPAdvertisement" in kinds
    sessions = (dest / "bgp-sessions.txt").read_text(encoding="utf-8").splitlines()
    assert len(sessions) == len(SPEAKERS) and "10.40.2.114 10.40.2.0/24 10.40.2.1" in sessions
    assert "frr-k8s-daemon" in Path(paths["manifest_dest"]).read_text(encoding="utf-8")


def test_module_returns_peers_speakers_and_the_router_ids(monkeypatch, paths):
    """ORCH_UT_660: peers are resolved per rack subnet, speakers and router IDs per speaker."""
    result = _call(monkeypatch, **paths)
    assert [peer["subnet"] for peer in result["peers"]] == ["10.40.1.0/24", "10.40.2.0/24", "10.40.3.0/24"]
    assert {peer["address"] for peer in result["peers"]} == {"10.40.1.1", "10.40.2.1", "10.40.3.1"}
    assert {peer["my_asn"] for peer in result["peers"]} == {BGP["my_asn"]}
    assert {peer["peer_asn"] for peer in result["peers"]} == {BGP["peer_asn"]}
    assert set(result["bgp_id_map"]) == {"10.40.1.112", "10.40.2.114", "10.40.2.115", "10.40.3.122", "10.40.3.124"}
    assert result["bgp_id_map"]["10.40.2.114"] == "10.255.2.114"
    assert sorted(ip for ips in result["speakers"].values() for ip in ips) == sorted(result["bgp_id_map"])


def test_module_rewrites_only_what_changed(monkeypatch, paths):
    """ORCH_UT_661: a second run with the same input changes nothing, a changed input rewrites the files."""
    assert _call(monkeypatch, **paths)["changed"] is True
    assert _call(monkeypatch, **paths)["changed"] is False
    other_pools = [{**POOLS[0], "addresses": ["10.50.10.1-10.50.10.20"]}, *POOLS[1:]]
    assert _call(monkeypatch, **{**paths, "pools": other_pools})["changed"] is True


def test_module_check_mode_reports_a_change_and_writes_nothing(monkeypatch, paths):
    """ORCH_UT_662: check mode says what would change and leaves the directory empty."""
    result = _call(monkeypatch, check_mode=True, **paths)
    assert result["changed"] is True
    assert not any(Path(paths["dest_dir"]).iterdir())
    _call(monkeypatch, **paths)
    assert _call(monkeypatch, check_mode=True, **paths)["changed"] is False


def test_module_applies_the_file_mode(monkeypatch, paths):
    """ORCH_UT_663: the published files get the requested octal mode."""
    _call(monkeypatch, **{**paths, "mode": "0600"})
    assert (Path(paths["dest_dir"]) / "bgp-resources.yaml").stat().st_mode & 0o777 == 0o600


def test_module_warns_when_a_rack_has_one_speaker(monkeypatch, paths):
    """ORCH_UT_664: a degraded rack is a warning, not a failure, and the files are still published."""
    one_each = [s for s in SPEAKERS if s["node"] in {"10.40.1.112", "10.40.2.114", "10.40.3.122"}]
    result = _call(monkeypatch, **{**paths, "k8s_bgp": {**BGP, "speakers": one_each}})
    assert not result.get("failed") and result["changed"] is True
    assert _FakeModule.warnings and any("10.40.2.0/24" in w for w in _FakeModule.warnings)


@pytest.mark.parametrize(
    "overrides, message",
    [
        ({"pxe_rows": [*ROWS, {"FUNCTIONAL_GROUP_NAME": "service_kube_node_rhel_10_2_x86_64", "ADMIN_IP": "192.168.9.9", "HOSTNAME": "stray"}]},
         "no declared subnet"),
        ({"k8s_bgp": {**BGP, "speakers": [{"node": "10.40.2.114", "bgp_id": ""}, {"node": "10.40.2.115", "bgp_id": "10.255.2.115"}]}},
         "bgp_id"),
        ({"manifest_src": "/nonexistent/metallb-frr-k8s.upstream.yml"}, "No such file"),
    ],
    ids=["node-outside-every-subnet", "mixed-bgp-id", "missing-manifest"],
)
def test_module_fails_before_writing_anything(monkeypatch, paths, overrides, message):
    """ORCH_UT_665 (AC-027): invalid input fails with a clear message and no file is written."""
    result = _call(monkeypatch, **{**paths, **overrides})
    assert result["failed"] and "MetalLB BGP configuration cannot be built" in result["msg"]
    assert message in result["msg"]
    assert not any(Path(paths["dest_dir"]).iterdir())
