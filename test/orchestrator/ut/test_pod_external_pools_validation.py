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

# pylint: disable=line-too-long,wrong-import-position,wrong-import-order
"""Input validation of the external pool list and the pod_external network (ER-ORCH-012).

Story ER-ORCH-012-pool-rendering-and-bgp-session-check: ``pod_external_ip_ranges`` is validated
entry by entry with the same checks as a single range, and every entry must sit inside the ``pod_external``
network of network_spec.yml when it is declared.
"""

import importlib
import ipaddress
import json
import sys
from pathlib import Path

import jsonschema
import pytest
import yaml

from .test_external_ip_range_validation import _make_project
from .test_k8s_ha_config_contract import _write_mapping

REPO_ROOT = Path(__file__).resolve().parents[3]
ORCHESTRATOR_ROOT = REPO_ROOT / "src" / "orchestrator"
sys.path.insert(0, str(ORCHESTRATOR_ROOT / "plugins"))

from module_utils import metallb_bgp as bgp  # noqa: E402  # pylint: disable=C0413,C0411
from module_utils.orchestrator_validation.validators import (
    k8s_ha_validator as ha,
)  # noqa: E402  # pylint: disable=C0413,C0411
from module_utils.orchestrator_validation.validators.omnia_config_validator import (  # noqa: E402  # pylint: disable=C0413,C0411
    ExternalEntry,
    _validate_k8s_networks,
    external_range_entries,
    load_pxe_mapping_rows,
)

SCHEMAS = ORCHESTRATOR_ROOT / "plugins" / "module_utils" / "orchestrator_validation" / "schema"
INPUT = ORCHESTRATOR_ROOT / "input"
NETWORK_ENTRY = '  - {name}:\n      subnet: "{subnet}"\n      netmask_bits: "{bits}"\n'


def _errors(tmp_path, pools, pod_external=None, networks=None):
    """Return the errors of _validate_k8s_networks for a pool list and the declared address spaces.

    ``pod_external`` is the (subnet, bits) of the ``pod_external`` network; ``networks`` maps any
    other network name to its (subnet, bits).
    """
    project = _make_project(tmp_path, external_range="192.168.10.200/29")
    declared = dict(networks or {})
    if pod_external:
        declared["pod_external"] = pod_external
    if declared:
        spec = Path(project) / "network_spec.yml"
        spec.write_text(
            spec.read_text(encoding="utf-8")
            + "".join(
                NETWORK_ENTRY.format(name=name, subnet=subnet, bits=bits)
                for name, (subnet, bits) in declared.items()
            ),
            encoding="utf-8",
        )
    cluster = {
        "cluster_name": "test_cluster",
        "deployment": True,
        "pod_external_ip_ranges": pools,
        "k8s_service_addresses": "10.96.0.0/12",
        "k8s_pod_network_cidr": "10.244.0.0/16",
    }
    errors: list[str] = []
    _validate_k8s_networks([cluster], project, load_pxe_mapping_rows(project), errors, None)
    return errors


def test_external_range_entries_expand_every_address_of_every_pool():
    """ORCH_UT_601: every address of every pool is one entry with its pool and network; a missing list or pool is reported."""
    pools = [
        {"name": "a", "addresses": ["10.0.0.0/28", "10.0.1.0/28"]},
        {"name": "b_net", "addresses": ["10.0.2.0/28"]},
    ]
    assert external_range_entries({"pod_external_ip_ranges": pools}) == [
        ("pod_external_ip_ranges.a[0]", "10.0.0.0/28", "a", "pod_external_ip_ranges.a"),
        ("pod_external_ip_ranges.a[1]", "10.0.1.0/28", "a", "pod_external_ip_ranges.a"),
        ("pod_external_ip_ranges.b_net[0]", "10.0.2.0/28", "b_net", "pod_external_ip_ranges.b_net"),
    ]
    assert external_range_entries({}) == [
        ("pod_external_ip_ranges", None, None, "pod_external_ip_ranges")
    ]
    assert external_range_entries({"pod_external_ip_ranges": ["x", {"name": "c"}, {"addresses": ["10.0.3.0/28"]}]}) == [
        ("pod_external_ip_ranges[1]", None, None, "pod_external_ip_ranges[1]"),
        ("pod_external_ip_ranges.c", None, "c", "pod_external_ip_ranges.c"),
        ("pod_external_ip_ranges.3[0]", "10.0.3.0/28", None, "pod_external_ip_ranges.3"),
    ]


def test_valid_pool_list_passes(tmp_path):
    """ORCH_UT_602: disjoint entries in two pools, each inside its own network, outside DHCP and the nodes pass."""
    pools = [
        {"name": "admin_network", "addresses": ["192.168.10.200/29", "192.168.10.208-192.168.10.215"]},
        {"name": "lab_pool", "addresses": ["10.60.4.0/28"]},
    ]
    assert not _errors(tmp_path, pools, networks=LAB)


def test_entries_of_different_pools_must_not_overlap(tmp_path):
    """ORCH_UT_603: overlapping addresses in two pools name both entries."""
    pools = [
        {"name": "admin_network", "addresses": ["192.168.10.200/29"]},
        {"name": "wide_pool", "addresses": ["192.168.10.204-192.168.10.210"]},
    ]
    errors = _errors(tmp_path, pools, networks={"wide_pool": ("192.168.10.192", "26")})
    assert any(
        "pod_external_ip_ranges.admin_network[0]" in e and "pod_external_ip_ranges.wide_pool[0]" in e
        for e in errors
    )


def test_every_pool_is_checked_against_dhcp_and_mapped_nodes(tmp_path):
    """ORCH_UT_604: an entry that overlaps DHCP or holds a node address is rejected."""
    errors = _errors(
        tmp_path,
        [
            {
                "name": "admin_network",
                "addresses": [
                    "192.168.10.200/29",
                    "192.168.10.120-192.168.10.130",
                    "192.168.10.8-192.168.10.12",
                ],
            },
        ],
    )
    assert any("overlaps DHCP" in e for e in errors)
    assert any("192.168.10.10" in e for e in errors)


def test_pool_entries_must_sit_inside_the_network_the_pool_names(tmp_path):
    """ORCH_UT_605: a pool takes its addresses from the network it is named after."""
    inside_admin = {"name": "admin_network", "addresses": ["192.168.10.200/29"]}
    far = {"name": "pod_external", "addresses": ["10.50.10.0/28"]}
    lost = {"name": "pod_external", "addresses": ["172.20.0.0/28"]}
    for name in ("a", "b", "c"):
        (tmp_path / name).mkdir()
    assert not _errors(tmp_path / "a", [inside_admin])
    assert not _errors(tmp_path / "b", [inside_admin, far], ("10.50.0.0", "16"))
    errors = _errors(tmp_path / "c", [inside_admin, lost], ("10.50.0.0", "16"))
    assert len(errors) == 1
    assert "pod_external_ip_ranges.pod_external[0]" in errors[0]
    assert "'pod_external'" in errors[0] and "10.50.0.0/16" in errors[0]


def test_a_pool_is_checked_against_its_own_network_and_no_other(tmp_path):
    """ORCH_UT_605a: an address of admin_network is not accepted in pod_external, and the reverse."""
    declared = ("10.50.0.0", "16")
    errors = _errors(tmp_path, [{"name": "admin_network", "addresses": ["10.50.10.0/28"]}], declared)
    assert len(errors) == 1 and "'admin_network'" in errors[0] and "192.168.10.0/24" in errors[0]
    (tmp_path / "reverse").mkdir()
    errors = _errors(tmp_path / "reverse", [{"name": "pod_external", "addresses": ["192.168.10.200/29"]}], declared)
    assert len(errors) == 1 and "'pod_external'" in errors[0] and "10.50.0.0/16" in errors[0]


def test_unused_address_space_network_is_ignored_and_not_validated(tmp_path):
    """ORCH_UT_606: a declared address space that no pool names is never validated, even when malformed."""
    pools = [{"name": "admin_network", "addresses": ["192.168.10.200/29"]}]
    for index, entry in enumerate((("10.50.0.5", "16"), ("not-an-ip", "99"), ("", ""))):
        (tmp_path / str(index)).mkdir()
        assert not _errors(tmp_path / str(index), pools, entry)
        (tmp_path / f"own{index}").mkdir()
        assert not _errors(tmp_path / f"own{index}", pools, networks={"balaji": entry})


def test_used_address_space_network_with_host_bits_is_rejected_with_the_canonical_form(tmp_path):
    """ORCH_UT_606a: a network a pool names must be canonical; the message names it and shows the form."""
    pool = [{"name": "pod_external", "addresses": ["10.50.10.0/28"]}]
    errors = _errors(tmp_path, pool, ("10.50.0.5", "16"))
    assert any("pod_external 10.50.0.5/16" in e and "expected 10.50.0.0/16" in e for e in errors)


LAB = {"lab_pool": ("10.60.0.0", "16")}


def test_a_network_of_the_users_own_name_holds_the_addresses_of_the_pool_named_after_it(tmp_path):
    """ORCH_UT_666: any network declared in network_spec.yml can name a pool, not only pod_external."""
    pools = [
        {"name": "admin_network", "addresses": ["192.168.10.200/29"]},
        {"name": "lab_pool", "addresses": ["10.60.4.0/28"]},
    ]
    assert not _errors(tmp_path, pools, networks=LAB)


def test_a_pool_cannot_take_addresses_from_another_declared_network(tmp_path):
    """ORCH_UT_667: the address is in another declared network, so the pool is rejected, naming both."""
    own = {**LAB, "pod_external": ("10.50.0.0", "16")}
    errors = _errors(tmp_path, [{"name": "lab_pool", "addresses": ["10.50.10.0/28"]}], networks=own)
    assert len(errors) == 1
    assert "'lab_pool'" in errors[0] and "10.60.0.0/16" in errors[0]
    assert "pod_external_ip_ranges.lab_pool[0]" in errors[0]


def test_a_pool_named_after_no_declared_network_fails_once(tmp_path):
    """ORCH_UT_668: an unknown name is one error per pool, listing the networks that are declared."""
    pools = [{"name": "nowhere", "addresses": ["10.60.4.0/28", "10.60.5.0/28"]}]
    errors = _errors(tmp_path, pools, networks=LAB)
    assert len(errors) == 1
    assert "'nowhere'" in errors[0] and "not a network declared in network_spec.yml" in errors[0]
    assert "admin_network" in errors[0] and "lab_pool" in errors[0]


def test_the_infiniband_network_cannot_hold_service_addresses(tmp_path):
    """ORCH_UT_669: ib_network is declared but is not a place for MetalLB addresses."""
    errors = _errors(tmp_path, [{"name": "ib_network", "addresses": ["192.168.2.40/29"]}])
    assert len(errors) == 1 and "InfiniBand" in errors[0] and "admin_network" in errors[0]


def test_each_pool_is_checked_against_its_own_network_in_one_list(tmp_path):
    """ORCH_UT_670: pools of different networks are checked independently."""
    swapped = [
        {"name": "admin_network", "addresses": ["10.60.4.0/28"]},
        {"name": "lab_pool", "addresses": ["192.168.10.200/29"]},
    ]
    errors = _errors(tmp_path, swapped, networks=LAB)
    assert len(errors) == 2
    assert any("pod_external_ip_ranges.admin_network[0]" in e and "'admin_network'" in e for e in errors)
    assert any("pod_external_ip_ranges.lab_pool[0]" in e and "'lab_pool'" in e for e in errors)


def test_overlaps_are_still_found_inside_a_named_network(tmp_path):
    """ORCH_UT_671: the overlap checks apply to the entries of a pool whatever network it is named after."""
    pools = [{"name": "lab_pool", "addresses": ["10.60.4.0/28", "10.60.4.8-10.60.4.20"]}]
    errors = _errors(tmp_path, pools, networks=LAB)
    assert any("pod_external_ip_ranges.lab_pool[0]" in e and "pod_external_ip_ranges.lab_pool[1]" in e for e in errors)


def test_schemas_accept_a_network_of_any_name_and_a_pool_named_after_it():
    """ORCH_UT_672: network_spec.json takes an address-space entry of any valid name; a name that ends with _ would not be a Kubernetes name and is refused."""
    omnia = json.loads((SCHEMAS / "omnia_config.json").read_text(encoding="utf-8"))
    network = json.loads((SCHEMAS / "network_spec.json").read_text(encoding="utf-8"))
    spec = yaml.safe_load((INPUT / "network_spec.yml").read_text(encoding="utf-8"))
    config = yaml.safe_load((INPUT / "omnia_config.yml").read_text(encoding="utf-8"))
    spec["Networks"].append({"lab_pool": {"subnet": "10.60.0.0", "netmask_bits": "16"}})
    assert not list(jsonschema.Draft7Validator(network).iter_errors(spec))
    for bad in ({"Lab_pool": {"subnet": "10.60.0.0"}}, {"1lab": {"subnet": "10.60.0.0"}},
                {"lab_": {"subnet": "10.60.0.0"}},
                {"lab_pool": {"subnet": "10.60.0.0", "router": "10.60.0.1"}},
                {"lab_pool": {}, "other": {}}):
        broken = json.loads(json.dumps(spec))
        broken["Networks"].append(bad)
        assert list(jsonschema.Draft7Validator(network).iter_errors(broken)), bad
    pool = config["service_k8s_cluster"][0]["pod_external_ip_ranges"][0]
    for good in ("lab_pool", "admin_network", "pod_external", "a", "lab__x"):
        pool["name"] = good
        assert not list(jsonschema.Draft7Validator(omnia).iter_errors(config)), good
    for bad_name in ("Lab_pool", "1lab", "lab pool", "lab-pool", "lab_", ""):
        pool["name"] = bad_name
        assert list(jsonschema.Draft7Validator(omnia).iter_errors(config)), bad_name


def test_a_used_address_space_network_without_subnet_or_netmask_is_named_in_the_error(tmp_path):
    """ORCH_UT_681: a network declared with no subnet or netmask_bits says so, not that it is not a valid network."""
    spec = Path(_make_project(tmp_path, external_range="192.168.10.200/29")) / "network_spec.yml"
    spec.write_text(spec.read_text(encoding="utf-8") + "  - lab_pool: {}\n", encoding="utf-8")
    cluster = {
        "cluster_name": "test_cluster",
        "deployment": True,
        "pod_external_ip_ranges": [{"name": "lab_pool", "addresses": ["10.60.4.0/28"]}],
        "k8s_service_addresses": "10.96.0.0/12",
        "k8s_pod_network_cidr": "10.244.0.0/16",
    }
    errors: list[str] = []
    _validate_k8s_networks([cluster], str(tmp_path), load_pxe_mapping_rows(str(tmp_path)), errors, None)
    assert len(errors) == 1 and "'lab_pool'" in errors[0] and "subnet and netmask_bits" in errors[0]


def test_an_unknown_pool_name_is_reported_even_when_an_address_is_malformed(tmp_path):
    """ORCH_UT_682: the pool name is checked once per pool, whatever its addresses look like."""
    pools = [{"name": "nosuch", "addresses": ["not-an-ip", "10.60.4.0/28"]}]
    errors = _errors(tmp_path, pools)
    assert any("'nosuch'" in e and "not a network declared in network_spec.yml" in e for e in errors)
    assert any("pod_external_ip_ranges.nosuch[0]" in e and "invalid" in e for e in errors)
    assert sum("'nosuch'" in e and "not a network declared" in e for e in errors) == 1


def test_the_kubernetes_pool_name_writes_each_underscore_as_a_dash():
    """ORCH_UT_673: the pool of admin_network is the IPAddressPool admin-network, in the resource and in the advertisement."""
    pools = bgp.normalize_pools(
        [
            {"name": "admin_network", "addresses": ["10.40.2.231-10.40.2.250"]},
            {"name": "pod_external", "addresses": ["10.50.10.0/28"], "auto_assign": False},
            {"name": "lab", "addresses": ["10.60.4.0/28"], "auto_assign": False},
        ]
    )
    assert [pool["name"] for pool in pools] == ["admin-network", "pod-external", "lab"]
    assert [pool["network"] for pool in pools] == ["admin_network", "pod_external", "lab"]
    assert [bgp.pool_document(pool)["metadata"]["name"] for pool in pools] == ["admin-network", "pod-external", "lab"]
    advertisement = bgp.render_bgp_resources(pools, [], {}, {}, None)
    listed = next(doc for doc in yaml.safe_load_all(advertisement) if doc and doc["kind"] == "BGPAdvertisement")
    assert listed["spec"]["ipAddressPools"] == ["admin-network", "pod-external", "lab"]
    with pytest.raises(ValueError, match="more than once"):
        bgp.normalize_pools([{"name": "a_b", "addresses": ["10.0.0.0/30"]}, {"name": "a_b", "addresses": ["10.0.0.4/30"]}])


def test_flat_mode_pools_must_be_in_the_control_plane_subnet_and_vip_conflicts_are_found():
    """ORCH_UT_607: the HA checks loop over every pool entry."""
    network = ipaddress.IPv4Network("192.168.10.0/24")
    vip = ipaddress.IPv4Address("192.168.10.50")
    errors: list[str] = []
    entries = [
        ExternalEntry("pod_external_ip_ranges.main[0]", "192.168.10.200/29", "main", "pod_external_ip_ranges.main"),
        ExternalEntry("pod_external_ip_ranges.far[0]", "192.168.20.0/29", "far", "pod_external_ip_ranges.far"),
        ExternalEntry("pod_external_ip_ranges.far[1]", "192.168.30.0/29", "far", "pod_external_ip_ranges.far"),
    ]
    ha._validate_subnet_compatibility(  # pylint: disable=protected-access
        vip, entries, network, errors, None
    )
    assert len(errors) == 2
    assert "pod_external_ip_ranges.far[0]" in errors[0] and "192.168.20.0/29" in errors[0]
    assert "pod_external_ip_ranges.far[1]" in errors[1] and "192.168.30.0/29" in errors[1]
    errors = []
    ha._validate_vip_conflicts(  # pylint: disable=protected-access
        vip,
        [
            ExternalEntry("pod_external_ip_ranges.main[0]", "192.168.10.200/29", "main", "pod_external_ip_ranges.main"),
            ExternalEntry("pod_external_ip_ranges.vip[0]", "192.168.10.48/29", "vip", "pod_external_ip_ranges.vip"),
        ],
        [],
        [],
        {},
        errors,
        None,
    )
    assert len(errors) == 1
    assert "pod_external_ip_ranges.vip[0]" in errors[0] and "192.168.10.48/29" in errors[0]


def test_no_user_facing_message_names_the_removed_single_range_key(tmp_path):
    """ORCH_UT_610: pool errors and warnings name the pool entry, never the removed key."""
    from module_utils.orchestrator_validation.messages import (  # pylint: disable=C0415
        orchestrator_messages as msg,
    )

    entry = "pod_external_ip_ranges.main[0]"
    messages = [
        msg.ha_vip_external_pool_conflict_msg("192.168.10.50", "192.168.10.48/29", entry),
        msg.ha_external_pool_control_plane_subnet_msg("192.168.20.0/29", "192.168.10.0/24", entry),
        msg.bgp_pool_node_subnet_msg("192.168.10.0/29", ["192.168.10.0/24"], entry),
        msg.omnia_external_pool_address_conflict_msg("c", "mapped nodes", ["192.168.10.10"], entry),
        msg.omnia_external_pool_dhcp_overlap_msg("c", ["192.168.10.100-192.168.10.150"], entry),
    ]
    for text in messages:
        assert (
            entry in text
            and "pod_external_ip_range " not in text
            and "pod_external_ip_range'" not in text
        )
    for text in (
        msg.ha_vip_external_pool_conflict_msg("192.168.10.50", "192.168.10.48/29"),
        msg.ha_external_pool_control_plane_subnet_msg("192.168.20.0/29", "192.168.10.0/24"),
        msg.bgp_pool_node_subnet_msg("192.168.10.0/29", ["192.168.10.0/24"]),
    ):
        assert "pod_external_ip_ranges" in text and "pod_external_ip_range " not in text


def test_schemas_accept_the_sample_inputs_and_reject_bad_pools():
    """ORCH_UT_608: the sample inputs pass; a bad pool name, no address, or no list fail."""
    omnia = json.loads((SCHEMAS / "omnia_config.json").read_text(encoding="utf-8"))
    network = json.loads((SCHEMAS / "network_spec.json").read_text(encoding="utf-8"))
    config = yaml.safe_load((INPUT / "omnia_config.yml").read_text(encoding="utf-8"))
    spec = yaml.safe_load((INPUT / "network_spec.yml").read_text(encoding="utf-8"))
    assert not list(jsonschema.Draft7Validator(omnia).iter_errors(config))
    assert not list(jsonschema.Draft7Validator(network).iter_errors(spec))
    cluster = config["service_k8s_cluster"][0]
    for change in (
        lambda c: c["pod_external_ip_ranges"][0].update(name="Bad_Name"),
        lambda c: c["pod_external_ip_ranges"][0].update(addresses=[]),
        lambda c: c["pod_external_ip_ranges"][0].update(extra=1),
        lambda c: c.pop("pod_external_ip_ranges"),
    ):
        broken = json.loads(json.dumps(config))
        change(broken["service_k8s_cluster"][0])
        assert list(jsonschema.Draft7Validator(omnia).iter_errors(broken))
    assert cluster["pod_external_ip_ranges"][0]["name"] == "admin_network"
    pod_external = next(n for n in spec["Networks"] if "pod_external" in n)
    for bad in (
        {"subnet": "10.0.0.0", "unknown": "x"},
        {"subnet": 5},
    ):
        broken = json.loads(json.dumps(spec))
        broken["Networks"][broken["Networks"].index(pod_external)] = {"pod_external": bad}
        assert list(jsonschema.Draft7Validator(network).iter_errors(broken))


def test_flat_cluster_pools_outside_the_subnet_or_on_the_vip_are_rejected(tmp_path):
    """ORCH_UT_609: with all nodes in one subnet, a pool entry outside it or on the VIP fails."""
    mapping = tmp_path / "pxe_mapping_file.csv"
    _write_mapping(mapping, "service_kube_control_plane_rhel_10_0_x86_64")
    (tmp_path / "orchestrator_config.yml").write_text(
        "pxe_mapping_file_path: ''\n", encoding="utf-8"
    )
    (tmp_path / "network_spec.yml").write_text(
        "Networks:\n  - admin_network:\n      subnet: 192.0.2.0\n      netmask_bits: '24'\n"
        "      primary_oim_admin_ip: 192.0.2.1\n      primary_oim_bmc_ip: ''\n"
        "      dynamic_range: 192.0.2.100-192.0.2.150\n      additional_subnets: []\n",
        encoding="utf-8",
    )
    cluster = {
        "deployment": True,
        "enable_k8s_ha": True,
        "virtual_ip_address": "192.0.2.20",
        "pod_external_ip_ranges": [{"name": "main", "addresses": ["192.0.2.30-192.0.2.40"]}],
    }
    assert not ha.validate_deployed_cluster_ha(cluster, str(tmp_path))
    pools = cluster["pod_external_ip_ranges"]
    outside = ha.validate_deployed_cluster_ha(
        {
            **cluster,
            "pod_external_ip_ranges": pools + [{"name": "far", "addresses": ["198.51.100.0/28"]}],
        },
        str(tmp_path),
    )
    assert any("198.51.100.0/28" in error for error in outside)
    on_vip = ha.validate_deployed_cluster_ha(
        {
            **cluster,
            "pod_external_ip_ranges": pools + [{"name": "vip", "addresses": ["192.0.2.16/28"]}],
        },
        str(tmp_path),
    )
    assert any("192.0.2.16/28" in error and "192.0.2.20" in error for error in on_vip)


def test_more_than_one_pool_with_auto_assign_true_is_rejected(tmp_path):
    """ORCH_UT_625 (AC-030): at most one pool is assigned automatically; an omitted value is true for the first."""
    first = {"name": "admin_network", "addresses": ["192.168.10.200/29"]}
    second = {"name": "wide_pool", "addresses": ["192.168.10.208/29"]}
    wide = {"wide_pool": ("192.168.10.192", "26")}
    for index, pools in enumerate(
        (
            [{**first, "auto_assign": True}, {**second, "auto_assign": True}],
            [first, {**second, "auto_assign": True}],
        )
    ):
        (tmp_path / str(index)).mkdir()
        errors = _errors(tmp_path / str(index), pools, networks=wide)
        assert any("only one pool may use auto_assign true" in error and "wide_pool" in error for error in errors)
    (tmp_path / "ok").mkdir()
    assert not _errors(tmp_path / "ok", [first, {**second, "auto_assign": False}], networks=wide)
    (tmp_path / "ok2").mkdir()
    assert not _errors(tmp_path / "ok2", [{**first, "auto_assign": False}, {**second, "auto_assign": True}], networks=wide)


def test_address_cidr_with_host_bits_is_rejected_with_the_canonical_form(tmp_path):
    """ORCH_UT_626 (AC-030): a pool entry CIDR must be a network address; the message shows the form."""
    errors = _errors(tmp_path, [{"name": "admin_network", "addresses": ["192.168.10.205/29"]}])
    assert any(
        "pod_external_ip_ranges.admin_network[0]" in error and "expected 192.168.10.200/29" in error
        for error in errors
    )
    (tmp_path / "ok").mkdir()
    assert not _errors(tmp_path / "ok", [{"name": "admin_network", "addresses": ["192.168.10.200/29"]}])


def test_flat_cluster_pool_must_not_contain_the_gateway(tmp_path):
    """ORCH_UT_627 (AC-004b): a pool entry that contains the control-plane subnet gateway is rejected."""
    _write_mapping(tmp_path / "pxe_mapping_file.csv", "service_kube_control_plane_rhel_10_0_x86_64")
    (tmp_path / "orchestrator_config.yml").write_text("pxe_mapping_file_path: ''\n", encoding="utf-8")
    (tmp_path / "network_spec.yml").write_text(
        "Networks:\n  - admin_network:\n      subnet: 192.0.2.0\n      netmask_bits: '24'\n"
        "      router: 192.0.2.254\n      primary_oim_admin_ip: 192.0.2.1\n      primary_oim_bmc_ip: ''\n"
        "      dynamic_range: 192.0.2.100-192.0.2.150\n      additional_subnets: []\n",
        encoding="utf-8",
    )
    cluster = {
        "deployment": True,
        "enable_k8s_ha": True,
        "virtual_ip_address": "192.0.2.20",
        "pod_external_ip_ranges": [{"name": "main", "addresses": ["192.0.2.200-192.0.2.253"]}],
    }
    assert not ha.validate_deployed_cluster_ha(cluster, str(tmp_path))
    for address in ("192.0.2.250-192.0.2.254", "192.0.2.248/29"):
        errors = ha.validate_deployed_cluster_ha(
            {**cluster, "pod_external_ip_ranges": [{"name": "main", "addresses": [address]}]},
            str(tmp_path),
        )
        assert any("192.0.2.254" in error and "gateway" in error for error in errors), address


def test_fvt_flat_pool_candidate_is_aligned_and_avoids_reserved_addresses():
    """ORCH_UT_643 (TC-FVT-025): the lab check picks an aligned /29 inside the subnet clear of reserved addresses."""
    precheck = importlib.import_module("library.functions.external_ip_range_precheck_func")
    subnet = ipaddress.IPv4Network("192.168.10.0/24")
    avoid = {int(ipaddress.IPv4Address(address)) for address in ("192.168.10.1", "192.168.10.9", "192.168.10.254")}
    avoid.update(range(int(ipaddress.IPv4Address("192.168.10.100")), int(ipaddress.IPv4Address("192.168.10.150")) + 1))
    candidate = precheck._free_flat_pool(subnet, avoid)  # pylint: disable=protected-access
    assert candidate == "192.168.10.16/29"
    assert ipaddress.IPv4Network(candidate).subnet_of(subnet)
    assert precheck._free_flat_pool(ipaddress.IPv4Network("192.168.10.0/29"), set()) is None  # pylint: disable=protected-access


def test_duplicate_pool_names_are_rejected_at_input_time(tmp_path):
    """ORCH_UT_644 (AC-030): two pools with the same name fail validation before any change."""
    pools = [
        {"name": "admin_network", "addresses": ["192.168.10.200/29"]},
        {"name": "admin_network", "addresses": ["192.168.10.208/29"], "auto_assign": False},
    ]
    errors = _errors(tmp_path, pools)
    assert any("admin_network" in error and "more than once" in error for error in errors)
    (tmp_path / "ok").mkdir()
    assert not _errors(tmp_path / "ok", [pools[0], {**pools[1], "name": "wide_pool"}], networks={"wide_pool": ("192.168.10.192", "26")})
