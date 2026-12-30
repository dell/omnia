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

# pylint: disable=line-too-long,missing-function-docstring,unused-argument
"""Every multi-subnet FVT and NFT check is skipped on a flat cluster (ER-ORCH-012).

A flat cluster keeps its control planes in one subnet (kube-vip and MetalLB L2), wherever the
workers are. The checks of the node-local HAProxy endpoint, MetalLB BGP, the cross-rack pod
network, the whole-rack failure and the like only make sense in multi-subnet mode, so each of them
must return a skip before it asks the cluster anything. The tests give every check a flat layout,
make any remote command fail the test and authorize the destructive markers, so that only the mode
decides.
"""

import importlib

import pytest

CP = "service_kube_control_plane_rhel_10_2_x86_64"
WK = "service_kube_node_rhel_10_2_x86_64"
ONE_SUBNET = {"Networks": [{"admin_network": {"subnet": "10.40.2.0", "netmask_bits": "24"}}]}
TWO_SUBNETS = {
    "Networks": [
        {
            "admin_network": {
                "subnet": "10.40.1.0",
                "netmask_bits": "24",
                "additional_subnets": [{"subnet": "10.40.2.0", "netmask_bits": "24"}],
            }
        }
    ]
}


def _rows(control_ips, worker_ips):
    rows = [
        {"EXPECTED_FUNCTIONAL_GROUP": CP, "ADMIN_IP": ip, "HOSTNAME": f"cp{index}"}
        for index, ip in enumerate(control_ips, 1)
    ]
    rows += [
        {"EXPECTED_FUNCTIONAL_GROUP": WK, "ADMIN_IP": ip, "HOSTNAME": f"w{index}"}
        for index, ip in enumerate(worker_ips, 1)
    ]
    return rows


FLAT_LAYOUTS = {
    "all nodes in one subnet": (ONE_SUBNET, _rows(["10.40.2.113", "10.40.2.114", "10.40.2.115"], ["10.40.2.116"])),
    "workers in another subnet": (TWO_SUBNETS, _rows(["10.40.1.113", "10.40.1.114", "10.40.1.115"], ["10.40.2.116"])),
}

# Checks that apply to multi-subnet (node-local HAProxy, BGP) clusters only.
MULTI_SUBNET_ONLY = {
    "kubernetes_endpoint_pxeboot_func": [
        "check_kubernetes_api_endpoint",
        "check_kubernetes_endpoint_clients",
        "check_kubernetes_haproxy_central_config",
        "check_kubernetes_haproxy_config_sync",
    ],
    "kubernetes_crosssubnet_pxeboot_func": ["check_kubernetes_cross_rack_pod_networking"],
    "metallb_bgp_pxeboot_func": [
        "check_metallb_bgp_external_ip_reachable",
        "check_metallb_bgp_failover",
        "check_metallb_bgp_pool_reachable_cross_rack",
        "check_metallb_bgp_lb_reachable_from_oim_cp_speakers",
        "check_metallb_bgp_speaker_placement",
        "check_metallb_bgp_peer_asn_mismatch",
        "check_metallb_bgp_daemonset_scoping",
        "check_metallb_bgp_speaker_removal",
    ],
    "kubernetes_haproxy_recovery_pxeboot_func": [
        "check_kubernetes_haproxy_api_server_failover",
        "check_kubernetes_haproxy_config_reload",
        "check_kubernetes_haproxy_reboot_recovery",
        "check_kubernetes_haproxy_after_ordered_reboot",
        "check_kubernetes_haproxy_reboot_invalid_config",
    ],
    "metallb_nft_func": [
        "check_metallb_rendered_no_credentials",
        "check_metallb_bgp_peer_session_count",
        "check_metallb_bgp_rerun_idempotency",
        "check_metallb_bgp_no_internet_access",
        "check_metallb_bgp_node_identity_labels",
        "check_metallb_bgp_one_peer_per_speaker",
        "check_metallb_bgp_bfd_profile_conditional",
        "check_metallb_bgp_speaker_ip_label",
    ],
    "multi_subnet_nft_func": ["check_etcd_stability_during_cp_restart"],
    "cluster_bootstrap_pxeboot_func": [
        "check_whole_rack_failure_resilience",
        "check_whole_rack_failure_post_evidence",
    ],
    "metallb_pools_pxeboot_func": ["check_metallb_bgp_session_plan"],
}
MULTI_LAYOUT = (TWO_SUBNETS, _rows(["10.40.1.113", "10.40.2.113", "10.40.2.114"], ["10.40.2.116", "10.40.1.116"]))
CASES = [(module, name) for module, names in MULTI_SUBNET_ONLY.items() for name in names]


def _remote_call(*_args, **_kwargs):
    raise AssertionError("a multi-subnet check asked the cluster something on a flat layout")


@pytest.mark.parametrize("layout", FLAT_LAYOUTS, ids=list(FLAT_LAYOUTS))
@pytest.mark.parametrize(("module_name", "check"), CASES, ids=[f"{m}.{c}" for m, c in CASES])
def test_a_multi_subnet_check_is_skipped_on_a_flat_cluster(monkeypatch, module_name, check, layout):
    """ORCH_UT_674: with the control planes in one subnet the check skips before any remote command."""
    spec, rows = FLAT_LAYOUTS[layout]
    module = importlib.import_module(f"library.functions.{module_name}")
    helpers = importlib.import_module("library.functions._pxeboot_helpers")
    def context(_host):
        return {"network_spec": spec}, rows, rows[0], {}

    for loader in ("_context", "kubernetes_context"):
        if hasattr(module, loader):
            monkeypatch.setattr(module, loader, context)
    for remote in ("remote_json", "remote_command", "run_on_host", "run_playbook", "run_ssh_command"):
        if hasattr(module, remote):
            monkeypatch.setattr(module, remote, _remote_call)
    monkeypatch.setattr(helpers, "run_ssh_command", _remote_call, raising=False)
    monkeypatch.setattr(helpers, "marker_is_authorized", lambda marker: True)
    if hasattr(module, "marker_is_authorized"):
        monkeypatch.setattr(module, "marker_is_authorized", lambda marker: True)
    result = getattr(module, check)(None)
    assert result.get("skipped") is True, result
    assert result.get("success", True) is True, result


def test_every_multi_subnet_check_of_the_modules_is_listed():
    """ORCH_UT_675: a check added to one of these modules must be listed here, or deliberately left out."""
    mode_agnostic = {
        # Kubernetes bootstrap, the scale validation and the credential scan run in both modes.
        "check_cluster_bootstrap",
        "check_multi_subnet_scale_validation",
        "check_no_credentials_in_logs",
        # They decide for both modes (flat or multi-subnet) and are covered by their own tests.
        "check_metallb_pools",
        "check_metallb_l2_announcers",
        "check_kube_vip_group_inventory",
        # The guard reads the recorded mode of the cluster in both modes.
        "check_existing_cluster_mode_guard",
    }
    listed = {name for names in MULTI_SUBNET_ONLY.values() for name in names}
    for module_name in (*MULTI_SUBNET_ONLY, "existing_cluster_guard_pxeboot_func", "kube_vip_inventory_pxeboot_func"):
        module = importlib.import_module(f"library.functions.{module_name}")
        defined = {
            name
            for name, value in vars(module).items()
            if name.startswith("check_") and callable(value) and getattr(value, "__module__", "") == module.__name__
        }
        assert defined <= listed | mode_agnostic, sorted(defined - listed - mode_agnostic)


@pytest.mark.parametrize(("module_name", "check"), CASES, ids=[f"{m}.{c}" for m, c in CASES])
def test_the_same_checks_are_not_skipped_by_the_mode_on_a_multi_subnet_cluster(monkeypatch, module_name, check):
    """ORCH_UT_676: the skip above comes from the mode; with the control planes in two subnets the check asks the cluster."""
    spec, rows = MULTI_LAYOUT
    module = importlib.import_module(f"library.functions.{module_name}")
    helpers = importlib.import_module("library.functions._pxeboot_helpers")
    def context(_host):
        return {"network_spec": spec}, rows, rows[0], {}

    for loader in ("_context", "kubernetes_context"):
        if hasattr(module, loader):
            monkeypatch.setattr(module, loader, context)
    for remote in ("remote_json", "remote_command", "run_on_host", "run_playbook", "run_ssh_command"):
        if hasattr(module, remote):
            monkeypatch.setattr(module, remote, _remote_call)
    monkeypatch.setattr(helpers, "marker_is_authorized", lambda marker: True)
    if hasattr(module, "marker_is_authorized"):
        monkeypatch.setattr(module, "marker_is_authorized", lambda marker: True)
    try:
        result = getattr(module, check)(None)
    except Exception:  # pylint: disable=broad-exception-caught
        return  # past the mode gate: it went on to use the cluster, which this test does not provide
    details = result.get("details")
    reason = str(result.get("reason") or (details.get("fields") if isinstance(details, dict) else details) or "")
    assert not (result.get("skipped") is True and "flat" in reason.lower()), result
