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

"""Unit tests for pod_external_ip_ranges validation (ER-ORCH-012).

Story: ER-ORCH-012-external-ip-range-validation
Parent issue: #6125
ER test-plan cases:
  TC-UT-008  pod_external_ip_range: disjoint, list-value, overlap-DHCP, overlap-mapped-node
  TC-UT-012  Overlap checks: pod/service CIDR
  TC-UT-013  Boundary cases: adjacent, /32, host-bits, equal-to-subnet, supernet

NOT YET COVERED (validator does not implement these checks):
  TC-UT-012  overlap with declared BGP network (V823) — the validator only compares
             the external range against OIM, mapped-node and DHCP addresses, not
             against declared admin subnets themselves.
  TC-UT-013  gateway address conflict — no gateway-overlap check exists in the validator.

NOTE: The single-string pod_external_ip_range is no longer supported. These tests give one pool
with one address entry, the same checks as before, plus the rejection of the removed key.
"""

import sys
import textwrap
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
ORCHESTRATOR_ROOT = REPO_ROOT / "src" / "orchestrator"
sys.path.insert(0, str(ORCHESTRATOR_ROOT / "plugins"))

from module_utils.orchestrator_validation.validators.omnia_config_validator import (  # noqa: E402  # pylint: disable=wrong-import-position
    _validate_k8s_networks,
    load_pxe_mapping_rows,
    parse_ipv4_range_or_cidr,
)

# ---------------------------------------------------------------------------
# Shared project-directory builder
# ---------------------------------------------------------------------------

_NETWORK_SPEC_TEMPLATE = textwrap.dedent("""\
    ---
    Networks:
      - admin_network:
          subnet: "{subnet}"
          netmask_bits: "{bits}"
          primary_oim_admin_ip: "{oim_ip}"
          dynamic_range: "{dhcp_start}-{dhcp_end}"
          additional_subnets: {additional}
""")

_OMNIA_CONFIG_TEMPLATE = textwrap.dedent("""\
    ---
    service_k8s_cluster:
      - cluster_name: "test_cluster"
        deployment: true
        pod_external_ip_ranges:
          - name: "pool"
            addresses: ["{external_range}"]
        k8s_service_addresses: "{service_cidr}"
        k8s_pod_network_cidr: "{pod_cidr}"
        nfs_storage_name: "nfs"
""")

_PXE_MAPPING_TEMPLATE = textwrap.dedent("""\
    FUNCTIONAL_GROUP_NAME,GROUP_NAME,SERVICE_TAG,PARENT_SERVICE_TAG,HOSTNAME,ADMIN_MAC,ADMIN_IP,BMC_MAC,BMC_IP,IB_NIC_NAME,IB_IPV4,IB_IPV6
    service_kube_control_plane_first_rhel_10_2_x86_64,,TAG001,,r1-cp,,{admin_ip},,,,, 
    service_kube_node_rhel_10_2_x86_64,,TAG002,,r1-w1,,{worker_ip},,,,,
""")

_ORCHESTRATOR_CONFIG_TEMPLATE = """\
---
pxe_mapping_file_path: "{project_dir}/pxe_mapping.csv"
"""


def _make_project(
    tmp_path,
    *,
    subnet: str = "192.168.10.0",
    bits: str = "24",
    oim_ip: str = "192.168.10.1",
    dhcp_start: str = "192.168.10.100",
    dhcp_end: str = "192.168.10.150",
    additional: str = "[]",
    external_range: str = "192.168.10.200/29",
    service_cidr: str = "10.96.0.0/12",
    pod_cidr: str = "10.244.0.0/16",
    admin_ip: str = "192.168.10.10",
    worker_ip: str = "192.168.10.11",
    pod_external: tuple[str, str] | None = None,
) -> str:
    """Write a minimal scratch project into pytest's tmp_path; return the dir path string."""
    network_spec = _NETWORK_SPEC_TEMPLATE.format(
        subnet=subnet, bits=bits, oim_ip=oim_ip,
        dhcp_start=dhcp_start, dhcp_end=dhcp_end,
        additional=additional,
    )
    if pod_external:
        network_spec += (
            f'  - pod_external:\n      subnet: "{pod_external[0]}"\n'
            f'      netmask_bits: "{pod_external[1]}"\n'
        )
    omnia_config = _OMNIA_CONFIG_TEMPLATE.format(
        external_range=external_range,
        service_cidr=service_cidr,
        pod_cidr=pod_cidr,
    )
    pxe_mapping = _PXE_MAPPING_TEMPLATE.format(
        admin_ip=admin_ip, worker_ip=worker_ip,
    )
    orch_config = _ORCHESTRATOR_CONFIG_TEMPLATE.format(project_dir=Path(tmp_path).as_posix())
    for name, content in (
        ("network_spec.yml", network_spec),
        ("omnia_config.yml", omnia_config),
        ("pxe_mapping.csv", pxe_mapping),
        ("orchestrator_config.yml", orch_config),
    ):
        (tmp_path / name).write_text(content, encoding="utf-8")
    return str(tmp_path)


def _run_validation(
    tmp_path,
    *,
    external_range: str = "192.168.10.200/29",
    subnet: str = "192.168.10.0",
    bits: str = "24",
    oim_ip: str = "192.168.10.1",
    dhcp_start: str = "192.168.10.100",
    dhcp_end: str = "192.168.10.150",
    additional: str = "[]",
    admin_ip: str = "192.168.10.10",
    worker_ip: str = "192.168.10.11",
    service_cidr: str = "10.96.0.0/12",
    pod_cidr: str = "10.244.0.0/16",
    pod_external: tuple[str, str] | None = None,
) -> list[str]:
    """Build a scratch project and return errors from _validate_k8s_networks."""
    errors: list[str] = []
    project_dir = _make_project(
        tmp_path,
        external_range=external_range,
        subnet=subnet,
        bits=bits,
        oim_ip=oim_ip,
        dhcp_start=dhcp_start,
        dhcp_end=dhcp_end,
        additional=additional,
        admin_ip=admin_ip,
        worker_ip=worker_ip,
        service_cidr=service_cidr,
        pod_cidr=pod_cidr,
        pod_external=pod_external,
    )
    clusters = [
        {
            "cluster_name": "test_cluster",
            "deployment": True,
            "pod_external_ip_ranges": [{"name": "pool", "addresses": [external_range]}],
            "k8s_service_addresses": service_cidr,
            "k8s_pod_network_cidr": pod_cidr,
        }
    ]
    # Load mapping rows so ADMIN_IP and BMC_IP conflicts are checked
    mapping_rows = load_pxe_mapping_rows(project_dir)
    assert mapping_rows, (
        f"Mapping rows failed to load from {project_dir} — "
        "address-conflict tests require at least one row"
    )
    _validate_k8s_networks(clusters, project_dir, mapping_rows, errors, None)
    return errors


# ===========================================================================
# TC-UT-008: Format and basic conflict checks
# ===========================================================================


class TestPodExternalIpRangeFormat:
    """ORCH_UT_533: pod_external_ip_ranges must be a list of pools with addresses."""

    def test_valid_cidr_produces_no_errors(self, tmp_path):
        """TC-UT-008 (a): a well-formed disjoint CIDR passes validation."""
        errors = _run_validation(tmp_path, external_range="192.168.10.200/29")
        # No overlap-with-service or pod CIDR, range outside DHCP pool — expect no errors
        assert not errors, f"Expected no errors, got: {errors}"

    def test_removed_single_string_key_rejected(self, tmp_path):
        """TC-UT-008 (b): the single-string pod_external_ip_range is rejected naming the key."""
        errors: list[str] = []
        clusters = [
            {
                "cluster_name": "test_cluster",
                "deployment": True,
                "pod_external_ip_range": "192.168.10.200/29",
                "k8s_service_addresses": "10.96.0.0/12",
                "k8s_pod_network_cidr": "10.244.0.0/16",
            }
        ]
        project_dir = _make_project(tmp_path)
        _validate_k8s_networks(clusters, project_dir, [], errors, None)
        combined = " ".join(errors)
        assert "no longer supported" in combined and "pod_external_ip_range" in combined, errors
        assert "pod_external_ip_ranges" in combined, "The list form must be named as the replacement"

    @pytest.mark.parametrize(
        "value", [None, [], ["192.168.10.200/29"], 12345, [{"name": "p"}], [{"name": "p", "addresses": []}]]
    )
    def test_missing_or_malformed_pool_list_rejected(self, tmp_path, value):
        """TC-UT-008 (c): a missing, empty, non-pool or address-less pool list is rejected."""
        errors: list[str] = []
        cluster = {
            "cluster_name": "test_cluster",
            "deployment": True,
            "k8s_service_addresses": "10.96.0.0/12",
            "k8s_pod_network_cidr": "10.244.0.0/16",
        }
        if value is not None:
            cluster["pod_external_ip_ranges"] = value
        project_dir = _make_project(tmp_path)
        _validate_k8s_networks([cluster], project_dir, [], errors, None)
        assert errors, f"Expected a validation error for {value!r}"
        assert "pod_external_ip_ranges" in " ".join(errors)

    def test_range_overlapping_dhcp_pool_rejected(self, tmp_path):
        """TC-UT-008 (d): range overlapping the DHCP range is rejected naming both values.

        External range: 192.168.10.128/28 (192.168.10.128-192.168.10.143)
        DHCP pool:      192.168.10.100-192.168.10.150  — overlaps
        Error must name both the external field AND the DHCP range.
        """
        # DHCP pool: 192.168.10.100-192.168.10.150
        # External range: 192.168.10.128/28 (overlaps DHCP)
        errors = _run_validation(
            tmp_path,
            external_range="192.168.10.128/28",
            dhcp_start="192.168.10.100",
            dhcp_end="192.168.10.150",
        )
        assert errors, "Expected a validation error for DHCP overlap"
        combined = " ".join(errors)
        assert "192.168.10.100-192.168.10.150" in combined, (
            f"Error must name the DHCP range '192.168.10.100-192.168.10.150': {errors}"
        )
        assert "pod_external_ip_range" in combined, (
            f"Error must name the field 'pod_external_ip_range': {errors}"
        )

    def test_range_containing_mapped_node_ip_rejected(self, tmp_path):
        """TC-UT-008 (e): range containing a mapped node admin IP is rejected naming both."""
        # Admin IP 192.168.10.10 is inside 192.168.10.8/29 (192.168.10.8-192.168.10.15)
        errors = _run_validation(
            tmp_path,
            external_range="192.168.10.8/29",
            admin_ip="192.168.10.10",
            dhcp_start="192.168.10.100",
            dhcp_end="192.168.10.150",
        )
        assert errors, "Expected a validation error for mapped-node IP conflict"
        combined = " ".join(errors)
        assert "192.168.10.10" in combined, (
            f"Error must name the conflicting node address '192.168.10.10': {errors}"
        )
        assert "pod_external_ip_range" in combined, (
            f"Error must name the field 'pod_external_ip_range': {errors}"
        )

    def test_range_containing_oim_ip_rejected(self, tmp_path):
        """TC-UT-008 (f): range containing the primary OIM admin IP is rejected naming both."""
        # OIM IP 192.168.10.1 is inside 192.168.10.0/29 (192.168.10.0-192.168.10.7)
        errors = _run_validation(
            tmp_path,
            external_range="192.168.10.0/29",
            oim_ip="192.168.10.1",
            dhcp_start="192.168.10.100",
            dhcp_end="192.168.10.150",
            admin_ip="192.168.10.10",
            worker_ip="192.168.10.11",
        )
        assert errors, "Expected a validation error for OIM IP conflict"
        combined = " ".join(errors)
        assert "192.168.10.1" in combined, (
            f"Error must name the conflicting OIM address '192.168.10.1': {errors}"
        )
        assert "pod_external_ip_range" in combined, (
            f"Error must name the field 'pod_external_ip_range': {errors}"
        )


# ===========================================================================
# TC-UT-012: Overlap checks with pod/service CIDR and declared networks
# ===========================================================================


class TestPodExternalIpRangeOverlapChecks:
    """ORCH_UT_534: external pool must not overlap pod CIDR, service CIDR, or declared nets."""

    def test_overlapping_pod_cidr_rejected(self, tmp_path):
        """TC-UT-012 (a): external pool overlapping pod CIDR is rejected naming both fields."""
        # Pod CIDR: 10.244.0.0/16, External pool in that space
        errors = _run_validation(
            tmp_path,
            external_range="10.244.1.0/24",
            pod_cidr="10.244.0.0/16",
            service_cidr="10.96.0.0/12",
        )
        assert errors, "Expected a validation error for pod CIDR overlap"
        combined = " ".join(errors)
        assert "k8s_pod_network_cidr" in combined, (
            f"Error must name the conflicting field 'k8s_pod_network_cidr': {errors}"
        )
        assert "pod_external_ip_range" in combined, (
            f"Error must name the field 'pod_external_ip_range': {errors}"
        )

    def test_overlapping_service_cidr_rejected(self, tmp_path):
        """TC-UT-012 (b): external pool overlapping service CIDR is rejected naming both fields."""
        # Service CIDR: 10.96.0.0/12, External pool overlaps it
        errors = _run_validation(
            tmp_path,
            external_range="10.96.1.0/24",
            pod_cidr="10.244.0.0/16",
            service_cidr="10.96.0.0/12",
        )
        assert errors, "Expected a validation error for service CIDR overlap"
        combined = " ".join(errors)
        assert "k8s_service_addresses" in combined, (
            f"Error must name the conflicting field 'k8s_service_addresses': {errors}"
        )
        assert "pod_external_ip_range" in combined, (
            f"Error must name the field 'pod_external_ip_range': {errors}"
        )

    def test_disjoint_from_pod_and_service_cidr_passes(self, tmp_path):
        """TC-UT-012 (c): disjoint from pod and service CIDRs passes."""
        errors = _run_validation(
            tmp_path,
            external_range="192.168.10.200/29",
            pod_cidr="10.244.0.0/16",
            service_cidr="10.96.0.0/12",
            dhcp_start="192.168.10.100",
            dhcp_end="192.168.10.150",
        )
        assert not errors, f"Expected no errors for disjoint ranges, got: {errors}"

    @pytest.mark.xfail(
        strict=True,
        raises=AssertionError,
        reason=(
            "FR-3 host-bits rejection not yet implemented in the validator. "
            "The validator currently normalises 192.168.10.5/24 to 192.168.10.0/24 silently "
            "instead of emitting a canonical-form error. This test documents the gap; "
            "it must be promoted to a passing test when the product fix lands."
        ),
    )
    def test_cidr_with_host_bits_rejected(self, tmp_path):
        """TC-UT-012 (d): CIDR with host bits set is rejected; canonical form shown.

        192.168.10.5/24 has host bits set; the canonical network is 192.168.10.0/24.
        FR-3 requires the validator to reject this input and name the canonical
        network in the error ('expected 192.168.10.0/24').

        KNOWN GAP: The current validator normalises the host-bits CIDR silently
        instead of rejecting it.  This xfail documents the missing product behaviour;
        see issue #6125.
        """
        from module_utils.orchestrator_validation.validators.omnia_config_validator import (  # pylint: disable=import-outside-toplevel
            _strict_ipv4_network,
        )
        # _strict_ipv4_network must reject host-bits CIDR (returns None)
        result = _strict_ipv4_network("192.168.10.5/24")
        assert result is None, (
            "CIDR with host bits set must be rejected by _strict_ipv4_network, got a result"
        )

        errors = _run_validation(
            tmp_path,
            external_range="192.168.10.5/24",
            pod_cidr="10.244.0.0/16",
            service_cidr="10.96.0.0/12",
        )
        assert errors, "Expected a validation error for CIDR with host bits"
        combined = " ".join(errors)
        assert "192.168.10.0/24" in combined, (
            f"Error must show the canonical network '192.168.10.0/24': {errors}"
        )
        assert "pod_external_ip_range" in combined, (
            f"Error must name the field 'pod_external_ip_range': {errors}"
        )

    def test_pod_and_service_cidr_overlap_both_reported(self, tmp_path):
        """TC-UT-012 (e): when both pod CIDR and service CIDR overlap, both errors reported."""
        # Both pod and service CIDR overlap the external range
        errors = _run_validation(
            tmp_path,
            external_range="10.244.0.0/16",
            pod_cidr="10.244.0.0/16",
            service_cidr="10.244.0.0/16",
        )
        assert len(errors) >= 2, (
            f"Expected at least 2 errors (one per overlapping CIDR), got {len(errors)}: {errors}"
        )
        combined = " ".join(errors)
        assert "k8s_pod_network_cidr" in combined, "Error must reference pod CIDR field"
        assert "k8s_service_addresses" in combined, "Error must reference service CIDR field"


# ===========================================================================
# TC-UT-013: CIDR boundary cases
# ===========================================================================


class TestPodExternalIpRangeBoundaryCases:
    """ORCH_UT_535: boundary inputs for pod_external_ip_range."""

    def test_pool_equal_to_declared_node_subnet_rejected(self, tmp_path):
        """TC-UT-013 (a): pool matching a declared node subnet overlaps mapped IPs."""
        # Node subnet: 192.168.10.0/24; external pool = exactly that subnet.
        # Node addresses 192.168.10.10 and 192.168.10.11 are inside it.
        errors = _run_validation(
            tmp_path,
            external_range="192.168.10.0/24",
            subnet="192.168.10.0",
            bits="24",
            admin_ip="192.168.10.10",
            worker_ip="192.168.10.11",
            dhcp_start="192.168.10.100",
            dhcp_end="192.168.10.150",
        )
        assert errors, (
            "Expected a validation error for external pool matching the node subnet "
            "(OIM, DHCP or mapped-node conflicts)"
        )
        combined = " ".join(errors)
        # The pool covers the entire subnet so it must catch OIM, DHCP or mapped-node conflicts
        assert any(
            fragment in combined
            for fragment in ("192.168.10.10", "192.168.10.1", "192.168.10.100")
        ), f"Error must name a conflicting address (OIM, DHCP or mapped node): {errors}"

    def test_adjacent_non_overlapping_ranges_pass(self, tmp_path):
        """TC-UT-013 (b): adjacent non-overlapping ranges produce no errors.

        Node subnet:   192.168.10.0/24  (.100-.150 DHCP)
        External pool: 192.168.11.0/28  — adjacent but different /24, no overlap,
        inside the declared pod_external network 192.168.11.0/24
        """
        # Node subnet: 192.168.10.0/24, DHCP: .100-.150
        # External pool: 192.168.11.0/28 — adjacent block in a neighbouring /24
        errors = _run_validation(
            tmp_path,
            external_range="192.168.11.0/28",
            subnet="192.168.10.0",
            bits="24",
            admin_ip="192.168.10.10",
            worker_ip="192.168.10.11",
            oim_ip="192.168.10.1",
            dhcp_start="192.168.10.100",
            dhcp_end="192.168.10.150",
            pod_cidr="10.244.0.0/16",
            service_cidr="10.96.0.0/12",
            pod_external=("192.168.11.0", "24"),
        )
        assert not errors, f"Expected no errors for adjacent non-overlapping ranges: {errors}"

    def test_slash_32_pool_containing_no_conflict_passes(self, tmp_path):
        """TC-UT-013 (c): a /32 pool that conflicts with no known address passes."""
        # 192.168.10.200/32 — single address not in DHCP or mapped nodes
        errors = _run_validation(
            tmp_path,
            external_range="192.168.10.200/32",
            admin_ip="192.168.10.10",
            worker_ip="192.168.10.11",
            oim_ip="192.168.10.1",
            dhcp_start="192.168.10.100",
            dhcp_end="192.168.10.150",
            pod_cidr="10.244.0.0/16",
            service_cidr="10.96.0.0/12",
        )
        assert not errors, f"Expected no errors for /32 outside all conflicts: {errors}"

    def test_slash_32_pool_matching_mapped_node_rejected(self, tmp_path):
        """TC-UT-013 (d): /32 matching a mapped node address is rejected naming both values."""
        errors = _run_validation(
            tmp_path,
            external_range="192.168.10.10/32",   # exactly the admin IP
            admin_ip="192.168.10.10",
            worker_ip="192.168.10.11",
            oim_ip="192.168.10.1",
            dhcp_start="192.168.10.100",
            dhcp_end="192.168.10.150",
            pod_cidr="10.244.0.0/16",
            service_cidr="10.96.0.0/12",
        )
        assert errors, "Expected a validation error for /32 matching a mapped node"
        combined = " ".join(errors)
        assert "192.168.10.10" in combined, (
            f"Error must name the conflicting node address '192.168.10.10': {errors}"
        )
        assert "pod_external_ip_range" in combined, (
            f"Error must name the field 'pod_external_ip_range': {errors}"
        )

    def test_pool_supernet_of_declared_subnet_produces_errors(self, tmp_path):
        """TC-UT-013 (e): pool that is a supernet of the node subnet catches conflicts."""
        # Supernet 192.168.0.0/16 contains 192.168.10.1 (OIM), .10, .11, DHCP range
        errors = _run_validation(
            tmp_path,
            external_range="192.168.0.0/16",
            subnet="192.168.10.0",
            bits="24",
            admin_ip="192.168.10.10",
            worker_ip="192.168.10.11",
            oim_ip="192.168.10.1",
            dhcp_start="192.168.10.100",
            dhcp_end="192.168.10.150",
            pod_cidr="10.244.0.0/16",
            service_cidr="10.96.0.0/12",
        )
        assert errors, "Expected errors for supernet pool conflicting with node addresses"
        combined = " ".join(errors)
        # The supernet covers everything — must catch at least OIM or mapped-node conflict
        assert any(
            fragment in combined
            for fragment in ("192.168.10.10", "192.168.10.1", "192.168.10.100")
        ), f"Error must name a conflicting address: {errors}"

    def test_pool_equal_to_service_cidr_rejected(self, tmp_path):
        """TC-UT-013 (f): pool equal to service CIDR is rejected naming both fields."""
        errors = _run_validation(
            tmp_path,
            external_range="10.96.0.0/12",
            pod_cidr="10.244.0.0/16",
            service_cidr="10.96.0.0/12",
        )
        assert errors, "Expected a validation error for external pool == service CIDR"
        combined = " ".join(errors)
        assert "k8s_service_addresses" in combined, (
            f"Error must name the conflicting field 'k8s_service_addresses': {errors}"
        )
        assert "pod_external_ip_range" in combined, (
            f"Error must name the field 'pod_external_ip_range': {errors}"
        )

    def test_parse_ipv4_range_or_cidr_valid_cidr(self):
        """TC-UT-013 (g): parse_ipv4_range_or_cidr accepts a valid /29 CIDR."""
        result = parse_ipv4_range_or_cidr("192.168.10.200/29")
        assert result is not None
        start, end = result
        assert str(start) == "192.168.10.200"
        assert str(end) == "192.168.10.207"

    def test_parse_ipv4_range_or_cidr_valid_range(self):
        """TC-UT-013 (h): parse_ipv4_range_or_cidr accepts a start-end range."""
        result = parse_ipv4_range_or_cidr("192.168.10.200-192.168.10.210")
        assert result is not None
        start, end = result
        assert str(start) == "192.168.10.200"
        assert str(end) == "192.168.10.210"

    def test_parse_ipv4_range_or_cidr_inverted_range_rejected(self):
        """TC-UT-013 (i): start > end range returns None."""
        result = parse_ipv4_range_or_cidr("192.168.10.210-192.168.10.200")
        assert result is None, "Inverted range must return None"

    def test_parse_ipv4_range_or_cidr_non_string_rejected(self):
        """TC-UT-013 (j): non-string input returns None."""
        assert parse_ipv4_range_or_cidr(None) is None
        assert parse_ipv4_range_or_cidr(42) is None
        assert parse_ipv4_range_or_cidr(["192.168.10.0/24"]) is None

    def test_parse_ipv4_range_or_cidr_host_bits_normalized(self):
        """TC-UT-013 (k): host-bits CIDR is normalized by parse (strict=False)."""
        # parse_ipv4_range_or_cidr uses strict=False — 192.168.10.5/24 -> .0 to .255
        result = parse_ipv4_range_or_cidr("192.168.10.5/24")
        assert result is not None
        start, end = result
        assert str(start) == "192.168.10.0"
        assert str(end) == "192.168.10.255"

    def test_multiple_errors_all_reported(self, tmp_path):
        """TC-UT-013 (l): when both pod CIDR and service CIDR overlap, both are reported."""
        errors = _run_validation(
            tmp_path,
            external_range="10.96.0.0/12",   # overlaps service CIDR
            pod_cidr="10.96.1.0/24",         # pod CIDR also inside the service range
            service_cidr="10.96.0.0/12",
        )
        assert len(errors) >= 2, (
            f"Expected at least 2 overlap errors (pod CIDR and service CIDR), "
            f"got {len(errors)}: {errors}"
        )
        combined = " ".join(errors)
        assert "k8s_service_addresses" in combined, "Error must reference service CIDR field"
        assert "pod_external_ip_range" in combined, "Error must name the external pool field"
