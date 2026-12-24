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

"""Subnet placement, mode derivation, and control-plane quorum advisory (ER-ORCH-012 S1)."""

import ipaddress
import sys
from pathlib import Path

import pytest

# pylint: disable=wrong-import-position,protected-access

REPO_ROOT = Path(__file__).resolve().parents[3]
SOURCE_PLUGIN_ROOT = REPO_ROOT / "src" / "orchestrator" / "plugins"
if str(SOURCE_PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(SOURCE_PLUGIN_ROOT))

from module_utils.orchestrator_validation.validators import k8s_ha_validator as ha  # noqa: E402

CONTROL_PLANE = "service_kube_control_plane_rhel_10_2_x86_64"
WORKER = "service_kube_node_rhel_10_2_x86_64"
RACK_A = ipaddress.ip_network("192.0.2.0/24")
RACK_B = ipaddress.ip_network("198.51.100.0/24")
RACK_C = ipaddress.ip_network("203.0.113.0/24")
NETWORKS = [RACK_A, RACK_B, RACK_C]


class _Log:
    """Collect validation log records."""

    def __init__(self):
        self.info_lines, self.warning_lines, self.error_lines = [], [], []

    def info(self, message):
        """Collect the message."""
        self.info_lines.append(message)

    def warning(self, message):
        """Collect the message."""
        self.warning_lines.append(message)

    def error(self, message):
        """Collect the message."""
        self.error_lines.append(message)


def _project(tmp_path, rows):
    """Write a PXE mapping and a network_spec declaring three admin subnets."""
    header = (
        "FUNCTIONAL_GROUP_NAME,GROUP_NAME,SERVICE_TAG,PARENT_SERVICE_TAG,"
        "HOSTNAME,ADMIN_MAC,ADMIN_IP,BMC_MAC,BMC_IP,IB_NIC_NAME,IB_IPV4,IB_IPV6\n"
    )
    body = "".join(
        f"{group},grp0,tag-{i},,node-{i},00:11:22:33:44:{i:02d},{ip},"
        f"00:11:22:33:55:{i:02d},192.0.2.{200 + i},,,\n"
        for i, (group, ip) in enumerate(rows, start=1)
    )
    (tmp_path / "pxe_mapping_file.csv").write_text(header + body, encoding="utf-8")
    (tmp_path / "orchestrator_config.yml").write_text(
        "pxe_mapping_file_path: ''\n", encoding="utf-8"
    )
    # Limit speakers to at most 2 per subnet (HLD 5.3 ToR session limit).
    _subnet_speaker_count: dict[str, int] = {}
    _speaker_ips: list[str] = []
    for _, ip in rows:
        octets = ip.rsplit(".", 1)[0]
        _subnet_speaker_count.setdefault(octets, 0)
        if _subnet_speaker_count[octets] < 2:
            _speaker_ips.append(ip)
            _subnet_speaker_count[octets] += 1
    speakers = "".join(f'    - {{node: "{ip}", bgp_id: "{ip}"}}\n' for ip in _speaker_ips)
    (tmp_path / "network_spec.yml").write_text(
        "Networks:\n  - admin_network:\n      subnet: 192.0.2.0\n      netmask_bits: '24'\n"
        "      router: 192.0.2.254\n"
        "      primary_oim_admin_ip: 192.0.2.1\n      primary_oim_bmc_ip: ''\n"
        "      dynamic_range: 192.0.2.100-192.0.2.150\n      additional_subnets:\n"
        "        - subnet: 198.51.100.0\n"
        "          netmask_bits: '24'\n          router: 198.51.100.1\n"
        "          dynamic_range: 198.51.100.100-198.51.100.150\n"
        "        - subnet: 203.0.113.0\n"
        "          netmask_bits: '24'\n          router: 203.0.113.1\n"
        "          dynamic_range: 203.0.113.100-203.0.113.150\n"
        "k8s_bgp:\n  my_asn: 64513\n  peer_asn: 65000\n  speakers:\n" + speakers,
        encoding="utf-8",
    )
    return str(tmp_path)


def _validate(tmp_path, rows, **cluster):
    log, warnings = _Log(), []
    errors = ha.validate_deployed_cluster_ha(
        {"deployment": True, "enable_k8s_ha": True, **cluster},
        _project(tmp_path, rows),
        log,
        warnings,
    )
    # One-node racks have one BGP speaker; that advisory is covered in test_metallb_bgp.py.
    placement = [w for w in warnings if not w.startswith("network_spec.yml k8s_bgp:")]
    log.warning_lines = [w for w in log.warning_lines if w in placement]
    return errors, placement, log


def test_node_ip_resolves_to_exactly_one_declared_subnet():
    """ORCH_UT_419 (TC-UT-001): resolved, unresolved, and ambiguous node addresses."""
    resolved = ha.resolve_node_subnet(ipaddress.ip_address("198.51.100.21"), NETWORKS)
    assert resolved == (ha.SUBNET_RESOLVED, [RACK_B])
    assert ha.resolve_node_subnet(ipaddress.ip_address("192.0.9.21"), NETWORKS) == (
        ha.SUBNET_UNRESOLVED,
        [],
    )
    wide = ipaddress.ip_network("192.0.0.0/16")
    status, matches = ha.resolve_node_subnet(ipaddress.ip_address("192.0.2.5"), [RACK_A, wide])
    assert status == ha.SUBNET_AMBIGUOUS and matches == [RACK_A, wide]


def test_unresolved_and_ambiguous_nodes_are_reported_by_address():
    """ORCH_UT_420 (TC-UT-001): both failure kinds name the offending address."""
    rows = [
        {"FUNCTIONAL_GROUP_NAME": CONTROL_PLANE, "ADMIN_IP": "10.9.9.9"},
        {"FUNCTIONAL_GROUP_NAME": WORKER, "ADMIN_IP": "192.0.2.5"},
        {"FUNCTIONAL_GROUP_NAME": WORKER, "ADMIN_IP": "192.0.2.6"},
    ]
    errors: list[str] = []
    ha._kubernetes_node_subnets(rows, [RACK_A, ipaddress.ip_network("192.0.0.0/16")], errors, None)
    assert len(errors) == 2
    assert "10.9.9.9" in errors[0] and "must belong to exactly one" in errors[0]
    assert "ambiguous" in errors[1] and "192.0.2.5 (192.0.2.0/24, 192.0.0.0/16)" in errors[1]


@pytest.mark.parametrize(
    ("subnets", "mode"),
    [([RACK_A], "l2"), ([RACK_A, RACK_B], "bgp"), (NETWORKS, "bgp")],
)
def test_mode_selector_follows_the_subnet_count(subnets, mode):
    """ORCH_UT_421 (TC-UT-002): one subnet is l2, two or more is bgp."""
    assert ha.select_advertisement_mode(set(subnets)) == mode


def test_mode_selector_rejects_an_empty_subnet_set():
    """ORCH_UT_422 (TC-UT-002): no subnet means an error and no mode."""
    with pytest.raises(ValueError, match="cannot be derived"):
        ha.select_advertisement_mode(set())


@pytest.mark.parametrize(
    ("counts", "risky"),
    [
        ({RACK_A: 2, RACK_B: 1}, [RACK_A]),
        ({RACK_A: 1, RACK_B: 1, RACK_C: 1}, []),
        ({RACK_A: 1}, []),
        ({RACK_A: 1, RACK_B: 1}, []),
        ({RACK_A: 2, RACK_B: 2, RACK_C: 1}, []),
        ({RACK_A: 3, RACK_B: 1, RACK_C: 1}, [RACK_A]),
        ({RACK_A: 2, RACK_B: 2}, [RACK_A, RACK_B]),
        ({RACK_A: 2, RACK_B: 1, RACK_C: 1}, [RACK_A]),
        ({RACK_A: 3}, [RACK_A]),
    ],
)
def test_quorum_risk_is_a_rack_holding_half_or_more(counts, risky):
    """ORCH_UT_423 (TC-UT-014): ceil(N/2) or more in one rack loses the etcd quorum."""
    assert [network for network, _, _ in ha.control_plane_quorum_risk(counts)] == risky


def test_quorum_risk_reports_the_counts():
    """ORCH_UT_424 (TC-UT-014): each result carries the rack count and the total."""
    assert ha.control_plane_quorum_risk({RACK_A: 2, RACK_B: 1}) == [(RACK_A, 2, 3)]


def test_two_control_planes_in_one_rack_pass_with_an_advisory(tmp_path):
    """ORCH_UT_425 (AC-001 advisory): validation passes and warns naming the rack."""
    errors, warnings, log = _validate(
        tmp_path,
        [
            (CONTROL_PLANE, "192.0.2.10"),
            (CONTROL_PLANE, "192.0.2.11"),
            (CONTROL_PLANE, "198.51.100.10"),
        ],
    )
    assert errors == []
    assert len(warnings) == 1 and log.warning_lines == warnings
    assert (
        "2 of 3" in warnings[0] and "192.0.2.0/24" in warnings[0] and "etcd quorum" in warnings[0]
    )


def test_one_control_plane_per_rack_has_no_advisory(tmp_path):
    """ORCH_UT_426 (AC-001, TC-UT-014): control planes in three subnets pass quietly."""
    errors, warnings, _ = _validate(
        tmp_path,
        [
            (CONTROL_PLANE, "192.0.2.10"),
            (CONTROL_PLANE, "198.51.100.10"),
            (CONTROL_PLANE, "203.0.113.10"),
        ],
    )
    assert not errors and not warnings


def test_control_planes_in_one_rack_with_workers_elsewhere_keep_the_flat_flow(tmp_path):
    """ORCH_UT_427 (AC-024): the mode follows the control-plane subnets, so no BGP and no rack advisory."""
    errors, warnings, log = _validate(
        tmp_path,
        [
            (CONTROL_PLANE, "192.0.2.10"),
            (CONTROL_PLANE, "192.0.2.11"),
            (CONTROL_PLANE, "192.0.2.12"),
            (WORKER, "198.51.100.20"),
        ],
        virtual_ip_address="192.0.2.50",
    )
    assert errors == [] and not warnings and not log.warning_lines
    assert "mode 'vip' (advertisement mode 'l2')" in log.info_lines[0]


def test_flat_cluster_is_never_advised_about_racks(tmp_path):
    """ORCH_UT_428: a single-subnet cluster keeps the VIP path and gets no rack advisory."""
    _, warnings, log = _validate(
        tmp_path,
        [
            (CONTROL_PLANE, "192.0.2.10"),
            (CONTROL_PLANE, "192.0.2.11"),
            (CONTROL_PLANE, "192.0.2.12"),
        ],
    )
    assert not warnings and not log.warning_lines


def test_validation_output_names_the_mode_and_its_subnets(tmp_path):
    """ORCH_UT_429 (FR-4): the log states the derived mode and the control-plane subnets that caused it."""
    _, _, split = _validate(
        tmp_path, [(CONTROL_PLANE, "192.0.2.10"), (CONTROL_PLANE, "198.51.100.20")]
    )
    assert split.info_lines == [
        "Kubernetes API endpoint mode 'haproxy' (advertisement mode 'bgp') derived from 2 "
        "control-plane subnets: 192.0.2.0/24, 198.51.100.0/24."
    ]
    _, _, flat = _validate(
        tmp_path,
        [(CONTROL_PLANE, "192.0.2.10"), (WORKER, "198.51.100.20")],
        virtual_ip_address="192.0.2.50",
    )
    assert flat.info_lines == [
        "Kubernetes API endpoint mode 'vip' (advertisement mode 'l2') derived from 1 "
        "control-plane subnet: 192.0.2.0/24."
    ]


def test_control_plane_outside_every_subnet_fails_naming_it(tmp_path):
    """ORCH_UT_430 (AC-002): a control-plane address in no declared subnet is rejected."""
    errors, _, _ = _validate(
        tmp_path,
        [
            (CONTROL_PLANE, "10.9.9.9"),
            (CONTROL_PLANE, "192.0.2.10"),
            (CONTROL_PLANE, "198.51.100.10"),
        ],
    )
    assert len(errors) == 1 and "10.9.9.9" in errors[0]
    flat_errors, _, _ = _validate(
        tmp_path,
        [(CONTROL_PLANE, "10.9.9.9"), (CONTROL_PLANE, "192.0.2.10"), (WORKER, "198.51.100.20")],
        virtual_ip_address="192.0.2.50",
    )
    assert any("10.9.9.9" in message for message in flat_errors)


def test_worker_placement_is_independent_of_the_control_plane(tmp_path):
    """ORCH_UT_431 (AC-003, FR-2, AC-024): workers in racks that hold no control plane pass."""
    errors, warnings, _ = _validate(
        tmp_path,
        [
            (CONTROL_PLANE, "192.0.2.10"),
            (WORKER, "198.51.100.20"),
            (WORKER, "203.0.113.20"),
            (WORKER, "198.51.100.21"),
        ],
        virtual_ip_address="192.0.2.50",
    )
    assert not errors and not warnings


def test_worker_subnets_never_change_the_derived_mode(tmp_path):
    """ORCH_UT_530 (AC-024): control planes in one subnet stay on the VIP flow, whatever the workers."""
    networks = [ha.ipaddress.ip_network(net) for net in ("192.0.2.0/24", "198.51.100.0/24")]
    one_rack = [
        {"FUNCTIONAL_GROUP_NAME": CONTROL_PLANE, "ADMIN_IP": "192.0.2.10"},
        {"FUNCTIONAL_GROUP_NAME": WORKER, "ADMIN_IP": "198.51.100.20"},
    ]
    two_racks = one_rack + [{"FUNCTIONAL_GROUP_NAME": CONTROL_PLANE, "ADMIN_IP": "198.51.100.10"}]
    assert ha.resolve_api_endpoint_mode(one_rack, networks) == "vip"
    assert ha.resolve_api_endpoint_mode(two_racks, networks) == "haproxy"
    project = _project(tmp_path, [(CONTROL_PLANE, "192.0.2.10"), (WORKER, "198.51.100.20")])
    assert ha.is_multi_subnet(project) is False
    project = _project(tmp_path, [(CONTROL_PLANE, "192.0.2.10"), (CONTROL_PLANE, "198.51.100.10")])
    assert ha.is_multi_subnet(project) is True
