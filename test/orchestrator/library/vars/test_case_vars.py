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

"""Canonical registry for Orchestrator lifecycle test cases."""

# pylint: disable=too-many-lines
# This is a data registry file that grows with test cases; the line count
# reflects the number of test cases, not code complexity.

PRECHECK_TEST_CASES: dict[str, dict[str, str]] = {
    "deploy_precheck": {
        "id": "ORCH_FVT_PRECHECK_E001",
        "title": "Execute Orchestrator precheck lifecycle",
    },
    "precheck_hostname_domain": {
        "id": "ORCH_FVT_PRECHECK_V001",
        "title": "Verify OIM hostname and domain identity",
        "component": "OIM hostname and domain",
    },
    "precheck_admin_ipv4": {
        "id": "ORCH_FVT_PRECHECK_V002",
        "title": "Verify OIM administrative IPv4 assignment",
        "component": "OIM administrative IPv4",
    },
    "precheck_nfs_servers": {
        "id": "ORCH_FVT_PRECHECK_V003",
        "title": "Verify configured NFS server reachability",
        "component": "NFS server reachability",
    },
    "precheck_dependencies": {
        "id": "ORCH_FVT_PRECHECK_V004",
        "title": "Verify Orchestrator dependency status files",
        "component": "Dependency status files",
    },
    "precheck_inputs": {
        "id": "ORCH_FVT_PRECHECK_V005",
        "title": "Verify required Orchestrator input files",
        "component": "Orchestrator input files",
    },
    "precheck_s3_artifacts": {
        "id": "ORCH_FVT_PRECHECK_V006",
        "title": "Verify S3 boot-artifact reachability",
        "component": "S3 boot artifacts",
    },
    "precheck_repositories": {
        "id": "ORCH_FVT_PRECHECK_V007",
        "title": "Verify published repository reachability",
        "component": "Published repositories",
    },
    "precheck_mount_missing_mount_point": {
        "id": "ORCH_FVT_PRECHECK_V008",
        "title": "Verify mount entries have valid mount_point",
        "component": "Mount config mount_point",
    },
    "precheck_mount_missing_targeting": {
        "id": "ORCH_FVT_PRECHECK_V009",
        "title": "Verify mount entries have targeting configured",
        "component": "Mount config targeting",
    },
    "precheck_mount_invalid_mount_params": {
        "id": "ORCH_FVT_PRECHECK_V010",
        "title": "Verify mount_params profiles resolve correctly",
        "component": "Mount config mount_params",
    },
    "precheck_mount_missing_source": {
        "id": "ORCH_FVT_PRECHECK_V011",
        "title": "Verify mount entries have non-empty source",
        "component": "Mount config source",
    },
    "precheck_mount_node_key_without_mount_point": {
        "id": "ORCH_FVT_PRECHECK_V012",
        "title": "Verify node_mount_point is set when node_key is specified",
        "component": "Mount config node_key consistency",
    },
    # ── local_storage validation (V013-V017) — ER-ORCH-011 Story 1 ──
    "precheck_local_storage_declarations": {
        "id": "ORCH_FVT_PRECHECK_V013",
        "title": "Verify local_storage required fields and valid enums",
        "component": "local_storage field validation",
    },
    "precheck_local_storage_targeting": {
        "id": "ORCH_FVT_PRECHECK_V014",
        "title": "Verify local_storage targets only service Kubernetes groups",
        "component": "local_storage group targeting",
    },
    "precheck_local_storage_semantic_rules": {
        "id": "ORCH_FVT_PRECHECK_V015",
        "title": "Verify local_storage semantic rules — Kafka on workers, etcd no nofail",
        "component": "local_storage semantic rules",
    },
    "precheck_local_storage_etcd_nfs_fallback": {
        "id": "ORCH_FVT_PRECHECK_V016",
        "title": "Verify etcd uses NFS when no etcd disk entry is declared",
        "component": "local_storage etcd NFS fallback",
    },
    # ── OIM readiness (V100-V118) ───────────────────────────────────
    "oim_cpu_threshold": {
        "id": "ORCH_FVT_PRECHECK_V100",
        "title": "Verify OIM CPU core count meets minimum threshold",
        "component": "OIM CPU threshold",
    },
    "oim_memory_threshold": {
        "id": "ORCH_FVT_PRECHECK_V101",
        "title": "Verify OIM memory meets minimum threshold",
        "component": "OIM memory threshold",
    },
    "oim_disk_threshold": {
        "id": "ORCH_FVT_PRECHECK_V102",
        "title": "Verify OIM root filesystem meets minimum threshold",
        "component": "OIM disk threshold",
    },
    "oim_pxe_nic_present": {
        "id": "ORCH_FVT_PRECHECK_V103",
        "title": "Verify configured admin NIC exists and is UP",
        "component": "OIM admin NIC presence",
    },
    "oim_public_nic_present": {
        "id": "ORCH_FVT_PRECHECK_V104",
        "title": "Verify public/default-route NIC exists and is UP",
        "component": "OIM public NIC presence",
    },
    "oim_pxe_nic_ipv4": {
        "id": "ORCH_FVT_PRECHECK_V105",
        "title": "Verify admin NIC carries the configured IPv4 address",
        "component": "OIM admin NIC IPv4",
    },
    "oim_ssh_preflight": {
        "id": "ORCH_FVT_PRECHECK_V107",
        "title": "Verify passwordless SSH from OIM to mapped target node",
        "component": "OIM SSH preflight",
    },
    "oim_internet_reachability": {
        "id": "ORCH_FVT_PRECHECK_V108",
        "title": "Verify internet reachability via ICMP ping",
        "component": "Internet reachability",
    },
    "oim_os_version": {
        "id": "ORCH_FVT_PRECHECK_V109",
        "title": "Verify OIM OS matches expected distribution and version",
        "component": "OIM OS version",
    },
    "oim_cpu_rejection": {
        "id": "ORCH_FVT_PRECHECK_V110",
        "title": "Reject an unattainable OIM CPU threshold",
        "component": "OIM CPU threshold",
    },
    "oim_memory_rejection": {
        "id": "ORCH_FVT_PRECHECK_V111",
        "title": "Reject an unattainable OIM memory threshold",
        "component": "OIM memory threshold",
    },
    "oim_disk_rejection": {
        "id": "ORCH_FVT_PRECHECK_V112",
        "title": "Reject an unattainable OIM disk threshold",
        "component": "OIM disk threshold",
    },
    "oim_missing_nic_rejection": {
        "id": "ORCH_FVT_PRECHECK_V113",
        "title": "Reject a nonexistent admin NIC",
        "component": "OIM admin NIC",
    },
    "oim_nic_overlap_rejection": {
        "id": "ORCH_FVT_PRECHECK_V114",
        "title": "Reject a PXE NIC that equals the public NIC",
        "component": "PXE/public NIC overlap",
    },
    "oim_airgapped_internet": {
        "id": "ORCH_FVT_PRECHECK_V115",
        "title": "Accept missing internet access in air-gapped mode",
        "component": "Internet reachability",
    },
    "oim_unreachable_ssh_rejection": {
        "id": "ORCH_FVT_PRECHECK_V116",
        "title": "Reject SSH to an unreachable target",
        "component": "OIM SSH preflight",
    },
    "oim_os_mismatch_rejection": {
        "id": "ORCH_FVT_PRECHECK_V117",
        "title": "Reject a mismatched OIM OS identity",
        "component": "OIM OS version",
    },
    "ipoib_input_ipv4_only_ignores_ipv6_subnet": {
        "id": "ORCH_FVT_PRECHECK_V801",
        "title": "Accept ipv4-only IPoIB mode with ipv6_subnet configured",
        "component": "IPoIB input validation",
    },
    "ipoib_input_mode_defaults_to_ipv4_only": {
        "id": "ORCH_FVT_PRECHECK_V802",
        "title": "Accept omitted ib_addr_mode as ipv4-only",
        "component": "IPoIB input validation",
    },
    "ipoib_input_dual_stack_accepted": {
        "id": "ORCH_FVT_PRECHECK_V803",
        "title": "Accept dual-stack with IPv4 and IPv6 allocations",
        "component": "IPoIB input validation",
    },
    "ipoib_input_empty_ib_columns_skipped": {
        "id": "ORCH_FVT_PRECHECK_V804",
        "title": "Accept a mapping row with empty IB columns",
        "component": "IPoIB input validation",
    },
    "ipoib_input_ipv6_only_without_ipv4": {
        "id": "ORCH_FVT_PRECHECK_V805",
        "title": "Accept ipv6-only mapping rows without IB_IPV4",
        "component": "IPoIB input validation",
    },
    "neg_ipoib_ipv6_subnet_malformed": {
        "id": "ORCH_FVT_PRECHECK_V806",
        "title": "Reject a malformed ib_network ipv6_subnet",
        "component": "IPoIB input validation",
    },
    "neg_ipoib_ipv6_prefix_length_invalid": {
        "id": "ORCH_FVT_PRECHECK_V807",
        "title": "Reject an out-of-range ipv6_netmask_bits",
        "component": "IPoIB input validation",
    },
    "neg_ipoib_dual_stack_missing_ipv6_subnet": {
        "id": "ORCH_FVT_PRECHECK_V808",
        "title": "Reject dual-stack without an IPv6 prefix",
        "component": "IPoIB input validation",
    },
    "neg_ipoib_addr_mode_unsupported": {
        "id": "ORCH_FVT_PRECHECK_V809",
        "title": "Reject an unsupported ib_addr_mode",
        "component": "IPoIB input validation",
    },
    "neg_ipoib_gateway_input": {
        "id": "ORCH_FVT_PRECHECK_V810",
        "title": "Reject an IPoIB gateway input",
        "component": "IPoIB input validation",
    },
    "neg_ipoib_static_route_input": {
        "id": "ORCH_FVT_PRECHECK_V811",
        "title": "Reject a static IPoIB route input",
        "component": "IPoIB input validation",
    },
    "neg_ipoib_default_route_input": {
        "id": "ORCH_FVT_PRECHECK_V812",
        "title": "Reject an IB default route input",
        "component": "IPoIB input validation",
    },
    "neg_ipoib_pxe_ipv6_unparseable": {
        "id": "ORCH_FVT_PRECHECK_V813",
        "title": "Reject an unparseable IB_IPV6",
        "component": "IPoIB input validation",
    },
    "neg_ipoib_pxe_ipv4_unparseable": {
        "id": "ORCH_FVT_PRECHECK_V814",
        "title": "Reject an unparseable IB_IPV4",
        "component": "IPoIB input validation",
    },
    "neg_ipoib_pxe_ipv4_in_ipv6_column": {
        "id": "ORCH_FVT_PRECHECK_V815",
        "title": "Reject an IPv4 address in IB_IPV6",
        "component": "IPoIB input validation",
    },
    "neg_ipoib_pxe_ipv6_duplicate": {
        "id": "ORCH_FVT_PRECHECK_V816",
        "title": "Reject a duplicate IB_IPV6",
        "component": "IPoIB input validation",
    },
    "neg_ipoib_pxe_ipv6_duplicate_expanded": {
        "id": "ORCH_FVT_PRECHECK_V817",
        "title": "Reject compressed and expanded IB_IPV6 duplicates",
        "component": "IPoIB input validation",
    },
    "neg_ipoib_pxe_ipv6_without_nic_name": {
        "id": "ORCH_FVT_PRECHECK_V818",
        "title": "Reject IB_IPV6 without IB_NIC_NAME",
        "component": "IPoIB input validation",
    },
    "neg_ipoib_pxe_ipv6_outside_prefix": {
        "id": "ORCH_FVT_PRECHECK_V819",
        "title": "Reject IB_IPV6 outside the approved prefix",
        "component": "IPoIB input validation",
    },
    "neg_ipoib_pxe_dual_stack_missing_ipv6": {
        "id": "ORCH_FVT_PRECHECK_V820",
        "title": "Reject a dual-stack row without IB_IPV6",
        "component": "IPoIB input validation",
    },
    "neg_ipoib_pxe_dual_stack_missing_ipv4": {
        "id": "ORCH_FVT_PRECHECK_V821",
        "title": "Reject a dual-stack row without IB_IPV4",
        "component": "IPoIB input validation",
    },
    # ── External IP range validation precheck cases (ER-ORCH-012) ──
    "external_ip_range_dedicated_subnet_passes": {
        "id": "ORCH_FVT_PRECHECK_V822",
        "title": (
            "Verify a pool in a declared pod_external network passes "
            "network validation in BGP mode (TC-FVT-004)"
        ),
        "component": "pod_external_ip_ranges validation",
    },
    "external_ip_range_overlap_rejected": {
        "id": "ORCH_FVT_PRECHECK_V823",
        "title": (
            "Verify pod_external_ip_ranges overlapping DHCP or mapped node "
            "is rejected (TC-FVT-005)"
        ),
        "component": "pod_external_ip_ranges validation",
    },
    "external_ip_range_list_rejected": {
        "id": "ORCH_FVT_PRECHECK_V824",
        "title": (
            "Verify a missing pod_external_ip_ranges list is rejected "
            "naming the field (TC-FVT-006)"
        ),
        "component": "pod_external_ip_ranges validation",
    },
    "external_ip_range_flat_mode_placement": {
        "id": "ORCH_FVT_PRECHECK_V825",
        "title": (
            "Verify pod_external_ip_ranges flat-mode placement: inside passes, "
            "outside fails, CIDR overlap fails (TC-FVT-025)"
        ),
        "component": "pod_external_ip_ranges flat-mode validation",
    },
}

PREPARE_TEST_CASES: dict[str, dict[str, str]] = {
    "deploy_prepare": {
        "id": "ORCH_FVT_PREPARE_E001",
        "title": "Deploy Orchestrator prepare lifecycle",
    },
    "openchami_containers": {
        "id": "ORCH_FVT_PREPARE_V001",
        "title": "Verify OpenCHAMI containers are running",
    },
    "openchami_services": {
        "id": "ORCH_FVT_PREPARE_V002",
        "title": "Verify OpenCHAMI services and initialization",
    },
    "openchami_apis": {
        "id": "ORCH_FVT_PREPARE_V003",
        "title": "Verify authenticated OpenCHAMI APIs",
    },
    "openchami_storage": {
        "id": "ORCH_FVT_PREPARE_V004",
        "title": "Verify OpenCHAMI persistent volumes and TLS material",
    },
    "openchami_artifacts": {
        "id": "ORCH_FVT_PREPARE_V005",
        "title": "Verify OpenCHAMI packages and configuration artifacts",
    },
    "firewall_network": {
        "id": "ORCH_FVT_PREPARE_V006",
        "title": "Verify Orchestrator firewall and Podman network policy",
    },
    "coredhcp_network": {
        "id": "ORCH_FVT_PREPARE_V007",
        "title": "Verify CoreDHCP and CoreDNS match network_spec.yml",
    },
    "openldap_runtime": {
        "id": "ORCH_FVT_PREPARE_V009",
        "title": "Verify OpenLDAP service and container health",
    },
    "openldap_artifacts": {
        "id": "ORCH_FVT_PREPARE_V010",
        "title": "Verify OpenLDAP configuration and TLS artifacts",
    },
    "openldap_endpoint": {
        "id": "ORCH_FVT_PREPARE_V011",
        "title": "Verify OpenLDAP listeners and local endpoint",
    },
    "postgresql_readiness": {
        "id": "ORCH_FVT_PREPARE_V013",
        "title": "Verify PostgreSQL and SMD database readiness",
    },
}

PROVISION_TEST_CASES: dict[str, dict[str, str]] = {
    "deploy_provision": {
        "id": "ORCH_FVT_PROVISION_E001",
        "title": "Deploy Orchestrator provision lifecycle",
    },
    "provision_reports": {
        "id": "ORCH_FVT_PROVISION_V001",
        "title": "Verify provisioning report and generated inventory",
        "component": "Provision report and inventory",
    },
    "smd_identity": {
        "id": "ORCH_FVT_PROVISION_V002",
        "title": "Verify SMD node and administrative interface identity",
        "component": "SMD identity",
    },
    "smd_groups": {
        "id": "ORCH_FVT_PROVISION_V003",
        "title": "Verify SMD functional-group membership",
        "component": "SMD functional-group membership",
    },
    "boot_configurations": {
        "id": "ORCH_FVT_PROVISION_V004",
        "title": "Verify Boot Service configurations",
        "component": "Boot Service configurations",
    },
    "boot_nodes": {
        "id": "ORCH_FVT_PROVISION_V005",
        "title": "Verify Boot Service node identity",
        "component": "Boot Service node identity",
    },
    "metadata_groups": {
        "id": "ORCH_FVT_PROVISION_V006",
        "title": "Verify Metadata Service functional-group data",
        "component": "Metadata Service groups",
    },
    "metadata_instances": {
        "id": "ORCH_FVT_PROVISION_V007",
        "title": "Verify Metadata Service instance identity",
        "component": "Metadata Service instances",
    },
    "network_inventory": {
        "id": "ORCH_FVT_PROVISION_V008",
        "title": "Verify CoreDHCP and CoreDNS inventory inputs",
        "component": "CoreDHCP/CoreDNS inventory",
    },
    "boot_image_identity": {
        "id": "ORCH_FVT_PROVISION_V009",
        "title": "Verify Boot Service image paths match build_status.yml",
        "component": "Boot image identity",
    },
    "boot_image_architecture": {
        "id": "ORCH_FVT_PROVISION_V010",
        "title": "Verify build_status.yml architecture key consistency",
        "component": "Boot image architecture",
    },
    "flexible_group_identity": {
        "id": "ORCH_FVT_PROVISION_V011",
        "title": "Validate flexible-group identity and platform boundary",
        "component": "Flexible group identity",
    },
    "flexible_group_routing": {
        "id": "ORCH_FVT_PROVISION_V012",
        "title": "Catalog flexible group classification, routing, and bolt-on isolation",
        "component": "Flexible group routing",
    },
    "flexible_group_integrated_fixtures": {
        "id": "ORCH_FVT_PROVISION_V013",
        "title": "Integrated flexible group catalog contract verification",
        "component": "Flexible group catalog fixtures",
    },
    "flexible_group_image_fallback": {
        "id": "ORCH_FVT_PROVISION_V014",
        "title": (
            "Verify Image Build Manager fallback contracts preserve valid "
            "fg_ identity and artifacts"
        ),
        "component": "Flexible group image fallback",
    },
    "flexible_group_standard_regression": {
        "id": "ORCH_FVT_PROVISION_V015",
        "title": (
            "Verify standard functional group fallback contracts remain "
            "compatible alongside flexible groups"
        ),
        "component": "Standard group contract regression",
    },
    "flexible_group_add": {
        "id": "ORCH_FVT_PROVISION_V016",
        "title": (
            "Verify flexible functional group add operation proceeds "
            "without repo_status.yml"
        ),
        "component": "Flexible group lifecycle",
    },
    "flexible_group_configure": {
        "id": "ORCH_FVT_PROVISION_V017",
        "title": (
            "Verify flexible functional group configure operation proceeds "
            "without repo_status.yml"
        ),
        "component": "Flexible group lifecycle",
    },
    "flexible_group_lifecycle_integration": {
        "id": "ORCH_FVT_PROVISION_V018",
        "title": "Publish flexible groups in lifecycle runs",
        "component": "Flexible group lifecycle",
    },
}

PXEBOOT_TEST_CASES: dict[str, dict[str, str]] = {  # pylint: disable=syntax-error
    "deploy_pxeboot": {
        "id": "ORCH_FVT_PXEBOOT_E001",
        "title": "Execute Orchestrator PXE boot lifecycle",
    },
    "node_ping": {
        "id": "ORCH_FVT_PXEBOOT_V001",
        "title": "Verify node ICMP reachability from the OIM",
        "component": "Node ping",
    },
    "node_ssh": {
        "id": "ORCH_FVT_PXEBOOT_V002",
        "title": "Verify passwordless node SSH from the OIM",
        "component": "OIM-to-node SSH",
    },
    "node_hostname_ssh": {
        "id": "ORCH_FVT_PXEBOOT_V003",
        "title": "Verify node hostname resolution and SSH from the OIM",
        "component": "OIM hostname resolution and SSH",
    },
    "node_cloud_init": {
        "id": "ORCH_FVT_PXEBOOT_V004",
        "title": "Verify fresh boot and cloud-init completion",
        "component": "Cloud-init",
    },
    "kubernetes_nodes": {
        "id": "ORCH_FVT_PXEBOOT_V005",
        "title": "Verify Kubernetes membership and node readiness",
        "component": "Kubernetes nodes",
    },
    "kubernetes_services": {
        "id": "ORCH_FVT_PXEBOOT_V006",
        "title": "Verify Kubernetes node services",
        "component": "Kubernetes services",
    },
    "kubernetes_versions": {
        "id": "ORCH_FVT_PXEBOOT_V007",
        "title": "Verify Kubernetes component version compatibility",
        "component": "Kubernetes version compatibility",
    },
    "kubernetes_configured_versions": {
        "id": "ORCH_FVT_PXEBOOT_V519",
        "title": "Verify configured Kubernetes component versions",
        "component": "Kubernetes configured versions",
    },
    "kubernetes_control_plane": {
        "id": "ORCH_FVT_PXEBOOT_V008",
        "title": "Verify Kubernetes API and control-plane readiness",
        "component": "Kubernetes control plane",
    },
    "kubernetes_system_pods": {
        "id": "ORCH_FVT_PXEBOOT_V009",
        "title": "Verify Kubernetes system workloads",
        "component": "Kubernetes system workloads",
    },
    "kubernetes_virtual_ip": {
        "id": "ORCH_FVT_PXEBOOT_V010",
        "title": "Verify Kubernetes virtual IP ownership",
        "component": "Kubernetes virtual IP",
    },
    "kubernetes_api_endpoint": {
        "id": "ORCH_FVT_PXEBOOT_V902",
        "title": "Verify the node-local Kubernetes API endpoint on every node",
        "component": "Kubernetes node-local API endpoint",
    },
    "kubernetes_endpoint_clients": {
        "id": "ORCH_FVT_PXEBOOT_V903",
        "title": "Verify cluster and worker clients use the node-local API endpoint",
        "component": "Kubernetes API endpoint clients",
    },
    "kubernetes_haproxy_central_config": {
        "id": "ORCH_FVT_PXEBOOT_V904",
        "title": "Verify the central HAProxy configuration lists the mapped control planes",
        "component": "Kubernetes central HAProxy configuration",
    },
    "kubernetes_haproxy_config_sync": {
        "id": "ORCH_FVT_PXEBOOT_V905",
        "title": "Verify every node serves the central HAProxy configuration",
        "component": "Kubernetes HAProxy configuration sync",
    },
    "kubernetes_cross_rack_pod_networking": {
        "id": "ORCH_FVT_PXEBOOT_V906",
        "title": (
            "Verify pods reach each other across racks with IPIP only between racks (TC-FVT-018)"
        ),
        "component": "Kubernetes cross-rack pod networking",
    },
    "kubernetes_haproxy_api_server_failover": {
        "id": "ORCH_FVT_PXEBOOT_V918",
        "title": (
            "Verify the API stays reachable through the node-local HAProxy when one API server "
            "stops (TC-FVT-017)"
        ),
        "component": "Kubernetes HAProxy API server failover",
    },
    "kubernetes_haproxy_config_reload": {
        "id": "ORCH_FVT_PXEBOOT_V919",
        "title": (
            "Verify HAProxy reloads a valid shared configuration and keeps the running one when it "
            "is invalid (TC-FVT-030)"
        ),
        "component": "Kubernetes HAProxy configuration reload",
    },
    "kubernetes_haproxy_reboot_recovery": {
        "id": "ORCH_FVT_PXEBOOT_V920",
        "title": (
            "Verify a rebooted worker and control plane recover with the node-local HAProxy "
            "(AC-022)"
        ),
        "component": "Kubernetes HAProxy reboot recovery",
    },
    "kubernetes_haproxy_reboot_invalid_config": {
        "id": "ORCH_FVT_PXEBOOT_V922",
        "title": (
            "Record how a worker that reboots with an invalid shared haproxy.cfg behaves "
            "and recovers"
        ),
        "component": "Kubernetes HAProxy reboot with an invalid configuration",
    },
    "kubernetes_haproxy_after_ordered_reboot": {
        "id": "ORCH_FVT_PXEBOOT_V921",
        "title": (
            "Verify the node-local HAProxy endpoint and configuration after the ordered "
            "cluster reboot"
        ),
        "component": "Kubernetes HAProxy after ordered reboot",
    },
    # ── MetalLB BGP lab verification FVT cases (ER-ORCH-012-metallb-bgp-lab-verification) ──
    "metallb_bgp_external_ip_reachable": {
        "id": "ORCH_FVT_PXEBOOT_V907",
        "title": (
            "Verify multi-subnet BGP selects automatically and external IP "
            "is reachable from every rack (TC-FVT-008)"
        ),
        "component": "MetalLB BGP external IP reachability",
    },
    "metallb_bgp_failover": {
        "id": "ORCH_FVT_PXEBOOT_V908",
        "title": (
            "Verify failover moves the external IP to another rack (TC-FVT-010)"
        ),
        "component": "MetalLB BGP failover",
    },
    "metallb_bgp_pool_reachable_cross_rack": {
        "id": "ORCH_FVT_PXEBOOT_V909",
        "title": (
            "Verify external pool is reachable from another rack after deployment (TC-FVT-021)"
        ),
        "component": "MetalLB BGP cross-rack pool reachability",
    },
    "metallb_bgp_lb_reachable_from_oim_cp_speakers": {
        "id": "ORCH_FVT_PXEBOOT_V910",
        "title": (
            "Verify a service pool LoadBalancer IP is reachable from the OIM, "
            "a control plane and every speaker node (TC-FVT-026)"
        ),
        "component": "MetalLB BGP service pool reachability from OIM, control plane and speakers",
    },
    "metallb_bgp_speaker_placement": {
        "id": "ORCH_FVT_PXEBOOT_V911",
        "title": (
            "Verify MetalLB speakers run only on labelled nodes (TC-FVT-031)"
        ),
        "component": "MetalLB BGP speaker placement",
    },
    "metallb_bgp_peer_asn_mismatch": {
        "id": "ORCH_FVT_PXEBOOT_V912",
        "title": (
            "Verify BGP peer ASN mismatch and unconfigured ToR are reported (TC-FVT-033)"
        ),
        "component": "MetalLB BGP peer ASN mismatch reporting",
    },
    "metallb_bgp_daemonset_scoping": {
        "id": "ORCH_FVT_PXEBOOT_V913",
        "title": (
            "Verify one BGP speaker per node, DaemonSet scoping, "
            "and Calico encapsulation mode (TC-FVT-034)"
        ),
        "component": "MetalLB BGP DaemonSet scoping and Calico CrossSubnet",
    },
    "metallb_bgp_speaker_removal": {
        "id": "ORCH_FVT_PXEBOOT_V914",
        "title": (
            "Verify speaker removal and zero-match peer selector (TC-FVT-035)"
        ),
        "component": "MetalLB BGP speaker removal and zero-match selector",
    },
    "metallb_pools": {
        "id": "ORCH_FVT_PXEBOOT_V930",
        "title": "Verify one IPAddressPool per pool entry listed in the advertisement (TC-FVT-037)",
        "component": "MetalLB external address pools",
    },
    "flat_mode_resources": {
        "id": "ORCH_FVT_PXEBOOT_V935",
        "title": (
            "Verify a flat cluster keeps L2 with address pools and no BGP resources "
            "(TC-FVT-007)"
        ),
        "component": "Kubernetes flat-mode MetalLB resources",
    },
    "flat_vip_certificate": {
        "id": "ORCH_FVT_PXEBOOT_V936",
        "title": (
            "Verify the flat-mode VIP answers on 6443 with a certificate valid for its IP "
            "(TC-FVT-011)"
        ),
        "component": "Kubernetes flat-mode VIP certificate",
    },
    "existing_cluster_mode_guard": {
        "id": "ORCH_FVT_PXEBOOT_V934",
        "title": (
            "Verify the existing-cluster mode guard accepts the recorded mode and fails "
            "closed on the other (TC-FVT-016)"
        ),
        "component": "Kubernetes existing-cluster mode guard",
    },
    "kube_vip_group_inventory": {
        "id": "ORCH_FVT_PXEBOOT_V933",
        "title": (
            "Verify kube_vip_group is blank in multi-subnet mode and holds the VIP in flat "
            "mode (TC-FVT-036)"
        ),
        "component": "Kubernetes kube_vip_group inventory",
    },
    "metallb_l2_announcers": {
        "id": "ORCH_FVT_PXEBOOT_V932",
        "title": (
            "Verify only control-plane nodes announce flat-mode services when workers are "
            "outside the subnet (TC-FVT-024)"
        ),
        "component": "MetalLB L2 announcer selection",
    },
    "metallb_bgp_session_plan": {
        "id": "ORCH_FVT_PXEBOOT_V931",
        "title": "Verify every planned BGP session of every speaker is established (TC-FVT-033)",
        "component": "MetalLB BGP session plan and session check",
    },
    # ── Cluster bootstrap and rack resilience (ER-ORCH-012) ──
    "cluster_bootstrap": {
        "id": "ORCH_FVT_PXEBOOT_V915",
        "title": (
            "Verify full cluster bootstrap: all nodes joined with correct "
            "hostnames (TC-FVT-002)"
        ),
        "component": "Cluster bootstrap",
    },
    "rack_failure_resilience": {
        "id": "ORCH_FVT_PXEBOOT_V916",
        "title": (
            "Verify whole-rack failure: cluster resilient to full rack "
            "power-off (TC-FVT-032)"
        ),
        "component": "Multi-rack resilience",
    },
    "rack_failure_post_evidence": {
        "id": "ORCH_FVT_PXEBOOT_V917",
        "title": (
            "Collect post-failure evidence after rack power-off (TC-FVT-032)"
        ),
        "component": "Multi-rack resilience",
    },
    "kubernetes_workload": {
        "id": "ORCH_FVT_PXEBOOT_V011",
        "title": "Verify Kubernetes workload scheduling",
        "component": "Kubernetes workload scheduling",
    },
    "kubernetes_worker_join_file_permissions": {
        "id": "ORCH_FVT_PXEBOOT_V526",
        "title": (
            "Verify worker join scripts absent from NFS and RAM configs exist "
            "with 600 permissions"
        ),
        "component": "Kubernetes worker join file permissions",
    },
    "kubernetes_cp_join_file_permissions": {
        "id": "ORCH_FVT_PXEBOOT_V527",
        "title": "Verify CP join and generate scripts absent from NFS",
        "component": "Kubernetes control-plane join file permissions",
    },
    "kubernetes_worker_join_file_format": {
        "id": "ORCH_FVT_PXEBOOT_V528",
        "title": "Verify worker RAM join configs contain valid JoinConfiguration YAML",
        "component": "Kubernetes worker join file format",
    },
    "kubernetes_cp_join_file_format": {
        "id": "ORCH_FVT_PXEBOOT_V529",
        "title": "Verify CP RAM join configs contain JoinConfiguration with controlPlane",
        "component": "Kubernetes control-plane join file format",
    },
    "kubernetes_bootstrap_token_ttl": {
        "id": "ORCH_FVT_PXEBOOT_V530",
        "title": "Verify RAM-refreshed bootstrap tokens carry the configured TTL",
        "component": "Kubernetes bootstrap token TTL",
    },
    "kubernetes_etcd_health": {
        "id": "ORCH_FVT_PXEBOOT_V012",
        "title": "Verify Kubernetes etcd endpoint health",
        "component": "Kubernetes etcd endpoint health",
    },
    "kubernetes_etcd_topology": {
        "id": "ORCH_FVT_PXEBOOT_V013",
        "title": "Verify Kubernetes etcd membership and consistency",
        "component": "Kubernetes etcd topology",
    },
    "kubernetes_local_etcd": {
        "id": "ORCH_FVT_PXEBOOT_V014",
        "title": "Verify Kubernetes local-disk etcd",
        "component": "Kubernetes local etcd",
    },
    "kubernetes_local_etcd_integrity": {
        "id": "ORCH_FVT_PXEBOOT_V015",
        "title": "Verify Kubernetes local-etcd disk integrity",
        "component": "Kubernetes local-etcd disk integrity",
    },
    "kubernetes_local_etcd_provisioning": {
        "id": "ORCH_FVT_PXEBOOT_V520",
        "title": "Verify Kubernetes local-etcd provisioning contract",
        "component": "Kubernetes local-etcd provisioning",
    },
    "kubernetes_local_etcd_media": {
        "id": "ORCH_FVT_PXEBOOT_V523",
        "title": "Verify Kubernetes local-etcd disk media",
        "component": "Kubernetes local-etcd disk media",
    },
    "kubernetes_storage": {
        "id": "ORCH_FVT_PXEBOOT_V016",
        "title": "Verify Kubernetes NFS and CSI storage",
        "component": "Kubernetes storage",
    },
    "kubernetes_default_storage": {
        "id": "ORCH_FVT_PXEBOOT_V017",
        "title": "Verify Kubernetes default StorageClass",
        "component": "Kubernetes default storage",
    },
    "kubernetes_snapshot_controller": {
        "id": "ORCH_FVT_PXEBOOT_V018",
        "title": "Verify Kubernetes PowerScale snapshot components",
        "component": "Kubernetes snapshot components",
    },
    "kubernetes_nfs_contract": {
        "id": "ORCH_FVT_PXEBOOT_V521",
        "title": "Verify Kubernetes NFS provisioner and backend contract",
        "component": "Kubernetes NFS provisioner",
    },
    "kubernetes_nfs_dynamic": {
        "id": "ORCH_FVT_PXEBOOT_V019",
        "title": "Verify Kubernetes NFS dynamic provisioning",
        "component": "Kubernetes NFS provisioning",
    },
    "kubernetes_csi_dynamic": {
        "id": "ORCH_FVT_PXEBOOT_V020",
        "title": "Verify Kubernetes PowerScale dynamic provisioning",
        "component": "Kubernetes PowerScale provisioning",
    },
    "kubernetes_local_etcd_recovery": {
        "id": "ORCH_FVT_PXEBOOT_V021",
        "title": "Verify Kubernetes local-etcd reboot persistence",
        "component": "Kubernetes local-etcd reboot persistence",
    },
    # ── Kafka local disk — ER-ORCH-011 Story 3 ──────────────────────
    "kafka_node_label": {
        "id": "ORCH_FVT_PXEBOOT_V630",
        "title": "Verify Kafka node label follows disk status and disable-marker state",
        "component": "Kafka node label",
    },
    "kafka_disk_status_file": {
        "id": "ORCH_FVT_PXEBOOT_V631",
        "title": "Verify per-node Kafka disk status file exists and reports valid result",
        "component": "Kafka disk status file",
    },
    "kafka_hardware_slot_resolution": {
        "id": "ORCH_FVT_PXEBOOT_V632",
        "title": "Verify Kafka disk resolution via PCIe slot and SCSI target ID",
        "component": "Kafka hardware slot resolution",
    },
    "kubernetes_local_etcd_extra_mounts": {
        "id": "ORCH_FVT_PXEBOOT_V633",
        "title": "Verify local etcd volume group and extra mount points on control planes",
        "component": "Kubernetes local etcd multi-mount",
    },
    # ── TopoLVM / Kafka StorageClass — ER-ORCH-011 Story 4 ──────────────────
    "topolvm_installed_when_kafka_declared": {
        "id": "ORCH_FVT_PXEBOOT_V640",
        "title": "TC-FVT-012: TopoLVM installed only when a Kafka disk is declared",
        "component": "TopoLVM install",
    },
    "topolvm_capacity_per_node": {
        "id": "ORCH_FVT_PXEBOOT_V641",
        "title": "TC-FVT-012: TopoLVM reports declared VG capacity on Kafka-labelled nodes",
        "component": "TopoLVM capacity",
    },
    "kafka_storageclass_properties": {
        "id": "ORCH_FVT_PXEBOOT_V642",
        "title": "TC-FVT-013: Kafka StorageClass has required properties",
        "component": "Kafka StorageClass properties",
    },
    "default_storageclass_unchanged": {
        "id": "ORCH_FVT_PXEBOOT_V643",
        "title": "TC-FVT-013: Default StorageClass is unchanged after TopoLVM install",
        "component": "Default StorageClass",
    },
    "topolvm_kafka_dynamic_provisioning": {
        "id": "ORCH_FVT_PXEBOOT_V644",
        "title": "Verify a claim on the Kafka TopoLVM StorageClass binds and is removed",
        "component": "Kafka TopoLVM provisioning",
    },
    "kubernetes_recovery": {
        "id": "ORCH_FVT_PXEBOOT_V022",
        "title": "Verify Kubernetes control-plane reboot recovery",
        "component": "Kubernetes control-plane recovery",
    },
    "slurm_membership": {
        "id": "ORCH_FVT_PXEBOOT_V023",
        "title": "Verify Slurm membership and discovered hardware",
        "component": "Slurm membership",
    },
    "slurm_scheduler": {
        "id": "ORCH_FVT_PXEBOOT_V024",
        "title": "Verify Slurm compute partition readiness",
        "component": "Slurm partitions",
    },
    "slurm_services": {
        "id": "ORCH_FVT_PXEBOOT_V025",
        "title": "Verify Slurm services by node role",
        "component": "Slurm services",
    },
    "slurm_cross_ssh": {
        "id": "ORCH_FVT_PXEBOOT_V026",
        "title": "Verify Slurm cross-node passwordless SSH",
        "component": "Slurm cross-node SSH",
    },
    "slurm_configless": {
        "id": "ORCH_FVT_PXEBOOT_V027",
        "title": "Verify Slurm configless access and cluster identity",
        "component": "Slurm configless cluster identity",
    },
    "slurm_config_consistency": {
        "id": "ORCH_FVT_PXEBOOT_V028",
        "title": "Verify Slurm configuration consistency",
        "component": "Slurm configuration consistency",
    },
    "slurm_reconfigure": {
        "id": "ORCH_FVT_PXEBOOT_V029",
        "title": "Verify Slurm configuration reconfigure",
        "component": "Slurm reconfigure",
    },
    "slurm_hardware_discovery": {
        "id": "ORCH_FVT_PXEBOOT_V030",
        "title": "Verify Slurm hardware discovery policy",
        "component": "Slurm hardware discovery",
    },
    "slurm_custom_configuration": {
        "id": "ORCH_FVT_PXEBOOT_V031",
        "title": "Verify custom Slurm configuration end to end",
        "component": "Slurm custom configuration",
    },
    "slurm_basic_jobs": {
        "id": "ORCH_FVT_PXEBOOT_V032",
        "title": "Verify Slurm control-node job submission",
        "component": "Slurm control-node jobs",
    },
    "slurm_login_jobs": {
        "id": "ORCH_FVT_PXEBOOT_V033",
        "title": "Verify Slurm login-node job submission",
        "component": "Slurm login-node jobs",
    },
    "slurm_compiler_jobs": {
        "id": "ORCH_FVT_PXEBOOT_V034",
        "title": "Verify Slurm login-compiler job submission",
        "component": "Slurm login-compiler jobs",
    },
    "slurm_concurrent_jobs": {
        "id": "ORCH_FVT_PXEBOOT_V035",
        "title": "Verify Slurm concurrent batch jobs",
        "component": "Slurm concurrent jobs",
    },
    "slurm_insufficient_resources": {
        "id": "ORCH_FVT_PXEBOOT_V036",
        "title": "Verify Slurm insufficient-resource handling",
        "component": "Slurm resource rejection",
    },
    "slurm_job_queueing": {
        "id": "ORCH_FVT_PXEBOOT_V037",
        "title": "Verify Slurm full-capacity job queueing",
        "component": "Slurm job queueing",
    },
    "slurm_drain_queue": {
        "id": "ORCH_FVT_PXEBOOT_V038",
        "title": "Verify Slurm drain queue and resume behavior",
        "component": "Slurm drain and queue",
    },
    "external_ldap_proxy": {
        "id": "ORCH_FVT_PXEBOOT_V524",
        "title": "Reconcile and verify the external LDAP proxy",
        "component": "External LDAP proxy",
    },
    "external_ldap_backend": {
        "id": "ORCH_FVT_PXEBOOT_V525",
        "title": "Verify external LDAP backend reachability",
        "component": "External LDAP backend",
    },
    "slurm_pam": {
        "id": "ORCH_FVT_PXEBOOT_V039",
        "title": "Verify Slurm pam_slurm_adopt integration",
        "component": "Slurm pam_slurm_adopt integration",
    },
    "slurm_control_ldap_auth": {
        "id": "ORCH_FVT_PXEBOOT_V040",
        "title": "Verify Slurm control-node valid LDAP authentication",
        "component": "Slurm control-node valid LDAP authentication",
    },
    "slurm_control_ldap_invalid_password": {
        "id": "ORCH_FVT_PXEBOOT_V041",
        "title": "Verify Slurm control-node invalid LDAP password rejection",
        "component": "Slurm control-node invalid LDAP password",
    },
    "slurm_login_ldap_auth": {
        "id": "ORCH_FVT_PXEBOOT_V042",
        "title": "Verify Slurm login-node valid LDAP authentication",
        "component": "Slurm login-node valid LDAP authentication",
    },
    "slurm_login_ldap_invalid_password": {
        "id": "ORCH_FVT_PXEBOOT_V043",
        "title": "Verify Slurm login-node invalid LDAP password rejection",
        "component": "Slurm login-node invalid LDAP password",
    },
    "slurm_compiler_ldap_auth": {
        "id": "ORCH_FVT_PXEBOOT_V044",
        "title": "Verify Slurm login-compiler valid LDAP authentication",
        "component": "Slurm login-compiler valid LDAP authentication",
    },
    "slurm_compiler_ldap_invalid_password": {
        "id": "ORCH_FVT_PXEBOOT_V045",
        "title": "Verify Slurm login-compiler invalid LDAP password rejection",
        "component": "Slurm login-compiler invalid LDAP password",
    },
    "slurm_pam_no_job": {
        "id": "ORCH_FVT_PXEBOOT_V046",
        "title": "Verify Slurm PAM denial without an active job",
        "component": "Slurm PAM no-job access",
    },
    "slurm_invalid_ldap": {
        "id": "ORCH_FVT_PXEBOOT_V047",
        "title": "Verify Slurm invalid LDAP identity rejection",
        "component": "Slurm LDAP rejection",
    },
    "slurm_control_ldap_jobs": {
        "id": "ORCH_FVT_PXEBOOT_V048",
        "title": "Verify Slurm control-node LDAP job submission",
        "component": "Slurm control-node LDAP jobs",
    },
    "slurm_control_pam_job_access": {
        "id": "ORCH_FVT_PXEBOOT_V049",
        "title": "Verify Slurm control-node PAM job-access lifecycle",
        "component": "Slurm control-node PAM access",
    },
    "slurm_login_ldap_jobs": {
        "id": "ORCH_FVT_PXEBOOT_V050",
        "title": "Verify Slurm login-node LDAP job submission",
        "component": "Slurm login-node LDAP jobs",
    },
    "slurm_login_pam_job_access": {
        "id": "ORCH_FVT_PXEBOOT_V051",
        "title": "Verify Slurm login-node PAM job-access lifecycle",
        "component": "Slurm login-node PAM access",
    },
    "slurm_compiler_ldap_jobs": {
        "id": "ORCH_FVT_PXEBOOT_V052",
        "title": "Verify Slurm login-compiler LDAP job submission",
        "component": "Slurm login-compiler LDAP jobs",
    },
    "slurm_compiler_pam_job_access": {
        "id": "ORCH_FVT_PXEBOOT_V053",
        "title": "Verify Slurm login-compiler PAM job-access lifecycle",
        "component": "Slurm login-compiler PAM access",
    },
    "slurm_gpu_inventory": {
        "id": "ORCH_FVT_PXEBOOT_V054",
        "title": "Verify Slurm NVIDIA GPU inventory",
        "component": "Slurm NVIDIA GPU inventory",
    },
    "slurm_gpu_job": {
        "id": "ORCH_FVT_PXEBOOT_V055",
        "title": "Verify Slurm GPU allocation",
        "component": "Slurm GPU allocation",
    },
    "slurm_gpu_memory": {
        "id": "ORCH_FVT_PXEBOOT_V056",
        "title": "Verify Slurm GPU memory workload",
        "component": "Slurm GPU memory workload",
    },
    "slurm_openmpi_installation": {
        "id": "ORCH_FVT_PXEBOOT_V057",
        "title": "Verify Slurm OpenMPI installation",
        "component": "Slurm OpenMPI installation",
    },
    "slurm_openmpi_job": {
        "id": "ORCH_FVT_PXEBOOT_V058",
        "title": "Verify Slurm OpenMPI job",
        "component": "Slurm OpenMPI job",
    },
    "slurm_ucx_transport": {
        "id": "ORCH_FVT_PXEBOOT_V059",
        "title": "Verify Slurm UCX InfiniBand transport",
        "component": "Slurm UCX transport",
    },
    "slurm_ib_configuration": {
        "id": "ORCH_FVT_PXEBOOT_V060",
        "title": "Verify Slurm InfiniBand configuration",
        "component": "Slurm InfiniBand configuration",
    },
    "slurm_ib_connectivity": {
        "id": "ORCH_FVT_PXEBOOT_V061",
        "title": "Verify Slurm InfiniBand peer connectivity",
        "component": "Slurm InfiniBand connectivity",
    },
    "slurm_recovery": {
        "id": "ORCH_FVT_PXEBOOT_V062",
        "title": "Verify Slurm cluster reboot recovery",
        "component": "Slurm cluster recovery",
    },
    "apptainer_runtime": {
        "id": "ORCH_FVT_PXEBOOT_V063",
        "title": "Verify Apptainer runtime availability",
        "component": "Apptainer runtime",
    },
    "apptainer_shared_artifacts": {
        "id": "ORCH_FVT_PXEBOOT_V064",
        "title": "Verify Apptainer shared artifacts",
        "component": "Apptainer shared artifacts",
    },
    "apptainer_pulp_policy": {
        "id": "ORCH_FVT_PXEBOOT_V065",
        "title": "Verify Apptainer Pulp-only download policy",
        "component": "Apptainer Pulp download policy",
    },
    "apptainer_shared_storage": {
        "id": "ORCH_FVT_PXEBOOT_V066",
        "title": "Verify Apptainer shared storage",
        "component": "Apptainer shared storage",
    },
    "apptainer_download": {
        "id": "ORCH_FVT_PXEBOOT_V067",
        "title": "Verify Apptainer image download",
        "component": "Apptainer image download",
    },
    "apptainer_download_idempotency": {
        "id": "ORCH_FVT_PXEBOOT_V068",
        "title": "Verify Apptainer image download idempotency",
        "component": "Apptainer image download idempotency",
    },
    "apptainer_download_memory": {
        "id": "ORCH_FVT_PXEBOOT_V069",
        "title": "Verify Apptainer download memory use",
        "component": "Apptainer download memory",
    },
    "apptainer_image_inventory": {
        "id": "ORCH_FVT_PXEBOOT_V070",
        "title": "Verify Apptainer SIF inventory consistency",
        "component": "Apptainer SIF inventory",
    },
    "apptainer_sif_format": {
        "id": "ORCH_FVT_PXEBOOT_V071",
        "title": "Verify Apptainer SIF format",
        "component": "Apptainer SIF format",
    },
    "apptainer_sif_permissions": {
        "id": "ORCH_FVT_PXEBOOT_V072",
        "title": "Verify Apptainer SIF permissions",
        "component": "Apptainer SIF permissions",
    },
    "apptainer_sif_integrity": {
        "id": "ORCH_FVT_PXEBOOT_V073",
        "title": "Verify Apptainer SIF checksum consistency",
        "component": "Apptainer SIF checksum consistency",
    },
    "apptainer_ldap_readability": {
        "id": "ORCH_FVT_PXEBOOT_V074",
        "title": "Verify LDAP access to Apptainer images",
        "component": "Apptainer LDAP image access",
    },
    "apptainer_non_root_execution": {
        "id": "ORCH_FVT_PXEBOOT_V075",
        "title": "Verify unprivileged Apptainer execution",
        "component": "Apptainer unprivileged execution",
    },
    "apptainer_missing_image_contract": {
        "id": "ORCH_FVT_PXEBOOT_V076",
        "title": "Verify Apptainer missing-image failure contract",
        "component": "Apptainer missing-image handling",
    },
    "apptainer_single_node_job": {
        "id": "ORCH_FVT_PXEBOOT_V077",
        "title": "Verify targeted Apptainer jobs",
        "component": "Apptainer targeted jobs",
    },
    "apptainer_multi_node_job": {
        "id": "ORCH_FVT_PXEBOOT_V078",
        "title": "Verify multi-node Apptainer job",
        "component": "Apptainer multi-node job",
    },
    "apptainer_ldap_job": {
        "id": "ORCH_FVT_PXEBOOT_V079",
        "title": "Verify LDAP-user Apptainer jobs",
        "component": "Apptainer LDAP-user jobs",
    },
    "apptainer_concurrent_jobs": {
        "id": "ORCH_FVT_PXEBOOT_V080",
        "title": "Verify concurrent Apptainer jobs",
        "component": "Apptainer concurrent jobs",
    },
    "apptainer_invalid_sif": {
        "id": "ORCH_FVT_PXEBOOT_V081",
        "title": "Verify invalid SIF rejection",
        "component": "Apptainer invalid-SIF rejection",
    },
    "apptainer_restricted_sif": {
        "id": "ORCH_FVT_PXEBOOT_V082",
        "title": "Verify restricted SIF rejection",
        "component": "Apptainer restricted-SIF rejection",
    },
    "apptainer_nfs_visibility": {
        "id": "ORCH_FVT_PXEBOOT_V083",
        "title": "Verify Apptainer shared-storage visibility",
        "component": "Apptainer shared-storage visibility",
    },
    "apptainer_slurm_environment": {
        "id": "ORCH_FVT_PXEBOOT_V084",
        "title": "Verify Slurm environment inside Apptainer",
        "component": "Apptainer Slurm environment",
    },
    "apptainer_job_array": {
        "id": "ORCH_FVT_PXEBOOT_V085",
        "title": "Verify Apptainer Slurm job array",
        "component": "Apptainer Slurm job array",
    },
    "apptainer_failure_cleanup": {
        "id": "ORCH_FVT_PXEBOOT_V086",
        "title": "Verify Apptainer failed-job cleanup",
        "component": "Apptainer failed-job cleanup",
    },
    "apptainer_gpu_access": {
        "id": "ORCH_FVT_PXEBOOT_V087",
        "title": "Verify GPU visibility inside Apptainer",
        "component": "Apptainer GPU visibility",
    },
    "apptainer_gpu_count": {
        "id": "ORCH_FVT_PXEBOOT_V088",
        "title": "Verify Apptainer GPU count",
        "component": "Apptainer GPU count",
    },
    "apptainer_cuda_workload": {
        "id": "ORCH_FVT_PXEBOOT_V089",
        "title": "Verify NVIDIA workload inside Apptainer",
        "component": "Apptainer NVIDIA workload",
    },
    "apptainer_gpu_memory": {
        "id": "ORCH_FVT_PXEBOOT_V090",
        "title": "Verify Apptainer GPU memory release",
        "component": "Apptainer GPU memory release",
    },
    "apptainer_infiniband": {
        "id": "ORCH_FVT_PXEBOOT_V091",
        "title": "Verify InfiniBand visibility inside Apptainer",
        "component": "Apptainer InfiniBand visibility",
    },
    "apptainer_reboot_storage": {
        "id": "ORCH_FVT_PXEBOOT_V092",
        "title": "Verify Apptainer storage after compute reboot",
        "component": "Apptainer storage recovery",
    },
    "apptainer_reboot_job": {
        "id": "ORCH_FVT_PXEBOOT_V093",
        "title": "Verify Apptainer job after compute reboot",
        "component": "Apptainer post-reboot job",
    },
    "apptainer_reboot_artifacts": {
        "id": "ORCH_FVT_PXEBOOT_V094",
        "title": "Verify Apptainer artifacts after compute reboot",
        "component": "Apptainer artifact recovery",
    },
    "hpc_benchmarks_run_staging": {
        "id": "ORCH_FVT_PXEBOOT_V223",
        "title": "Execute pull_benchmarks.sh to populate staged artifacts",
        "component": "HPC benchmarks staging execution",
    },
    "hpc_benchmarks_cleanup_staging": {
        "id": "ORCH_FVT_PXEBOOT_V224",
        "title": "Remove staged benchmark tool directories after verification",
        "component": "HPC benchmarks staging cleanup",
    },
    "hpc_benchmarks_prerequisites": {
        "id": "ORCH_FVT_PXEBOOT_V225",
        "title": (
            "Verify benchmark prerequisites: script, platform, tools list, "
            "mount (NFS export informational)"
        ),
        "component": "HPC benchmarks prerequisites",
    },
    "hpc_benchmarks_staging_fingerprint_idempotency": {
        "id": "ORCH_FVT_PXEBOOT_V226",
        "title": "Verify staging idempotency with SHA-256, size, and mtime fingerprints",
        "component": "HPC benchmarks staging fingerprint idempotency",
    },
    "hpc_benchmarks_concurrent_staging": {
        "id": "ORCH_FVT_PXEBOOT_V227",
        "title": "Verify concurrent staging from two compute nodes on shared storage",
        "component": "HPC benchmarks concurrent staging",
    },
    "hpc_benchmarks_json_declaration": {
        "id": "ORCH_FVT_PXEBOOT_V200",
        "title": "Verify HPC benchmarks tool declaration (benchmark_tools.list)",
        "component": "HPC benchmarks tool declaration",
    },
    "hpc_benchmarks_local_repo_sync": {
        "id": "ORCH_FVT_PXEBOOT_V201",
        "title": "Verify benchmark tarballs reachable via Pulp offline repo URL",
        "component": "HPC benchmarks Pulp sync",
    },
    "hpc_benchmarks_tools_dir_creation": {
        "id": "ORCH_FVT_PXEBOOT_V202",
        "title": "Verify /hpc_tools directory layout and permissions",
        "component": "HPC benchmarks directory creation",
    },
    "hpc_benchmarks_artifact_copy": {
        "id": "ORCH_FVT_PXEBOOT_V203",
        "title": "Verify declared benchmark artifacts are staged per tool",
        "component": "HPC benchmarks artifact copy",
    },
    "hpc_benchmarks_msr_safe_arch_boundary": {
        "id": "ORCH_FVT_PXEBOOT_V204",
        "title": "Verify msr-safe is staged only for x86_64",
        "component": "HPC benchmarks msr-safe arch boundary",
    },
    "hpc_benchmarks_platform_script": {
        "id": "ORCH_FVT_PXEBOOT_V219",
        "title": "Verify omnia_platform.sh deployment and platform detection",
        "component": "HPC benchmarks platform script",
    },
    "hpc_benchmarks_platform_directory_structure": {
        "id": "ORCH_FVT_PXEBOOT_V221",
        "title": "Verify platform-specific directory structure exists per architecture",
        "component": "HPC benchmarks platform directory structure",
    },
    "hpc_benchmarks_offline_package_copy": {
        "id": "ORCH_FVT_PXEBOOT_V222",
        "title": "Verify offline packages are copied to slurm_config_path/packages/{arch}/",
        "component": "HPC benchmarks offline package copy",
    },
    "hpc_benchmarks_container_image_list": {
        "id": "ORCH_FVT_PXEBOOT_V220",
        "title": "Verify container_image.list deployment and content validation",
        "component": "HPC benchmarks container image list",
    },
    "hpc_benchmarks_container_first_guidance": {
        "id": "ORCH_FVT_PXEBOOT_V205",
        "title": "Verify pull_benchmarks.sh and benchmark_tools.list are deployed",
        "component": "HPC benchmarks staging artifacts",
    },
    "hpc_benchmarks_source_only_delivery": {
        "id": "ORCH_FVT_PXEBOOT_V206",
        "title": "Verify no compile or build commands are staged",
        "component": "HPC benchmarks source-only delivery",
    },
    "hpc_benchmarks_e2e_provisioning": {
        "id": "ORCH_FVT_PXEBOOT_V208",
        "title": "Verify end-to-end benchmark provisioning pipeline",
        "component": "HPC benchmarks end-to-end provisioning",
    },
    "hpc_benchmarks_nfs_accessibility": {
        "id": "ORCH_FVT_PXEBOOT_V209",
        "title": "Verify /hpc_tools NFS is mounted and readable on compute nodes",
        "component": "HPC benchmarks NFS accessibility",
    },
    "hpc_benchmarks_airgapped_staging": {
        "id": "ORCH_FVT_PXEBOOT_V210",
        "title": "Verify benchmark staging completes without external egress",
        "component": "HPC benchmarks air-gapped staging",
    },
    "hpc_benchmarks_post_staging_validation": {
        "id": "ORCH_FVT_PXEBOOT_V211",
        "title": "Verify post-staging validation of benchmark tool directories",
        "component": "HPC benchmarks post-staging validation",
    },
    "hpc_benchmarks_rhel_compatibility": {
        "id": "ORCH_FVT_PXEBOOT_V212",
        "title": "Verify benchmark staging on RHEL 10.x",
        "component": "HPC benchmarks RHEL compatibility",
    },
    "hpc_benchmarks_cuda_flow_unaffected": {
        "id": "ORCH_FVT_PXEBOOT_V213",
        "title": "Verify CUDA flow is unaffected by benchmark staging",
        "component": "HPC benchmarks CUDA flow invariance",
    },
    "hpc_benchmarks_nvhpc_flow_unaffected": {
        "id": "ORCH_FVT_PXEBOOT_V214",
        "title": "Verify NVIDIA HPC SDK flow is unaffected by benchmark staging",
        "component": "HPC benchmarks NVIDIA SDK flow invariance",
    },
    "hpc_benchmarks_container_image_unaffected": {
        "id": "ORCH_FVT_PXEBOOT_V215",
        "title": "Verify container image flow is unaffected by benchmark staging",
        "component": "HPC benchmarks container image flow invariance",
    },
    "hpc_benchmarks_openmpi_unaffected": {
        "id": "ORCH_FVT_PXEBOOT_V216",
        "title": "Verify OpenMPI/UCX are unaffected by benchmark staging",
        "component": "HPC benchmarks OpenMPI invariance",
    },
    "hpc_benchmarks_existing_dirs_preserved": {
        "id": "ORCH_FVT_PXEBOOT_V217",
        "title": "Verify pre-existing /hpc_tools directories are preserved",
        "component": "HPC benchmarks existing directory preservation",
    },
    "hpc_benchmarks_staging_idempotency": {
        "id": "ORCH_FVT_PXEBOOT_V218",
        "title": "Verify benchmark staging is idempotent",
        "component": "HPC benchmarks staging idempotency",
    },
    "coredns_container_state": {
        "id": "ORCH_FVT_PXEBOOT_V300",
        "title": "Verify coresmd container state matches dns_enabled dataset",
        "component": "CoreDNS/CoreDHCP container state",
    },
    "coredns_forward_resolution": {
        "id": "ORCH_FVT_PXEBOOT_V301",
        "title": "Verify CoreDNS forward resolution from OIM for mapped nodes",
        "component": "CoreDNS forward resolution",
    },
    "coredns_reverse_resolution": {
        "id": "ORCH_FVT_PXEBOOT_V302",
        "title": "Verify CoreDNS reverse resolution from OIM for mapped admin IPs",
        "component": "CoreDNS reverse resolution",
    },
    "coredns_dns_forwarders": {
        "id": "ORCH_FVT_PXEBOOT_V303",
        "title": "Verify DNS forwarders are configured and can resolve external domains",
        "component": "CoreDNS forwarders configuration",
    },
    "coredns_corefile_config": {
        "id": "ORCH_FVT_PXEBOOT_V304",
        "title": "Verify Corefile configuration is correctly rendered",
        "component": "CoreDNS Corefile configuration",
    },
    "coredhcp_config_file": {
        "id": "ORCH_FVT_PXEBOOT_V305",
        "title": "Verify coredhcp.yaml configuration file is correctly rendered",
        "component": "CoreDHCP configuration file",
    },
    "coredhcp_multisubnet_running_image": {
        "id": "ORCH_FVT_PXEBOOT_V306",
        "title": (
            "Verify multi-subnet coresmd containers and rendered subnet "
            "configuration (defect 843 open for live subnet validation)"
        ),
        "component": "CoreDHCP multi-subnet image and config",
    },
    "dns_compute_resolv_conf": {
        "id": "ORCH_FVT_PXEBOOT_V307",
        "title": "Verify /etc/resolv.conf on every compute uses CoreDNS as primary",
        "component": "Compute /etc/resolv.conf",
    },
    "dns_compute_forward_getent": {
        "id": "ORCH_FVT_PXEBOOT_V308",
        "title": "Verify every compute resolves peers via getent hosts",
        "component": "Compute getent hosts resolution",
    },
    "coredns_idempotency": {
        "id": "ORCH_FVT_PXEBOOT_V309",
        "title": "Verify CoreDNS/CoreDHCP state stability (no-drift)",
        "component": "CoreDNS state stability",
    },
    "dns_node_addition_pipeline": {
        "id": "ORCH_FVT_PXEBOOT_V310",
        "title": (
            "Verify SMD-to-CoreDNS pipeline readiness (existing registrations "
            "only; defect 843 open for live add-node)"
        ),
        "component": "CoreDNS node-addition pipeline readiness",
    },
    "dns_smd_unreachable_cached_resolution": {
        "id": "ORCH_FVT_PXEBOOT_V311",
        "title": "Verify CoreDNS serves cached records when SMD is unavailable",
        "component": "CoreDNS SMD-unavailable cached resolution",
    },
    "powervault_iscsi_service": {
        "id": "ORCH_FVT_PXEBOOT_V400",
        "title": "Verify iscsid is active and enabled on all PowerVault target nodes",
        "component": "PowerVault iSCSI service",
    },
    "powervault_iscsi_initiator_name": {
        "id": "ORCH_FVT_PXEBOOT_V401",
        "title": "Verify iSCSI initiator name matches config on all target nodes",
        "component": "PowerVault iSCSI initiator name",
    },
    "powervault_iscsi_discovery": {
        "id": "ORCH_FVT_PXEBOOT_V402",
        "title": "Verify iSCSI target discovery succeeds from all portal IPs",
        "component": "PowerVault iSCSI target discovery",
    },
    "powervault_iscsi_sessions": {
        "id": "ORCH_FVT_PXEBOOT_V403",
        "title": "Verify iSCSI sessions are active on all target nodes",
        "component": "PowerVault iSCSI sessions",
    },
    "powervault_iscsi_startup_automatic": {
        "id": "ORCH_FVT_PXEBOOT_V404",
        "title": "Verify iSCSI node startup is automatic on all target nodes",
        "component": "PowerVault iSCSI startup automatic",
    },
    "powervault_portal_reachability": {
        "id": "ORCH_FVT_PXEBOOT_V405",
        "title": "Verify iSCSI portal ports are reachable and sessions healthy",
        "component": "PowerVault portal reachability",
    },
    "powervault_multipath_service": {
        "id": "ORCH_FVT_PXEBOOT_V406",
        "title": "Verify multipathd is active and enabled on all target nodes",
        "component": "PowerVault multipathd service",
    },
    "powervault_multipath_device": {
        "id": "ORCH_FVT_PXEBOOT_V407",
        "title": "Verify multipath device exists and matches volume_id",
        "component": "PowerVault multipath device",
    },
    "powervault_multipath_redundancy": {
        "id": "ORCH_FVT_PXEBOOT_V408",
        "title": "Verify multipath device has multiple paths for redundancy",
        "component": "PowerVault multipath redundancy",
    },
    "powervault_gpt_partition": {
        "id": "ORCH_FVT_PXEBOOT_V409",
        "title": "Verify GPT partition exists on multipath device",
        "component": "PowerVault GPT partition",
    },
    "powervault_filesystem_type": {
        "id": "ORCH_FVT_PXEBOOT_V410",
        "title": "Verify filesystem formatted with correct type",
        "component": "PowerVault filesystem type",
    },
    "powervault_mount_point_directory": {
        "id": "ORCH_FVT_PXEBOOT_V411",
        "title": "Verify mount point directory exists on all target nodes",
        "component": "PowerVault mount point directory",
    },
    "powervault_volume_mounted": {
        "id": "ORCH_FVT_PXEBOOT_V412",
        "title": "Verify PowerVault volume is actively mounted on all target nodes",
        "component": "PowerVault volume mounted",
    },
    "powervault_mount_options": {
        "id": "ORCH_FVT_PXEBOOT_V413",
        "title": "Verify mount options applied correctly on all target nodes",
        "component": "PowerVault mount options",
    },
    "powervault_fstab_entry": {
        "id": "ORCH_FVT_PXEBOOT_V414",
        "title": "Verify persistent fstab entry created on all target nodes",
        "component": "PowerVault fstab entry",
    },
    "powervault_node_subdirectory": {
        "id": "ORCH_FVT_PXEBOOT_V415",
        "title": "Verify per-node subdirectory exists under mount point",
        "component": "PowerVault node subdirectory",
    },
    "powervault_bind_mounts": {
        "id": "ORCH_FVT_PXEBOOT_V416",
        "title": "Verify bind mount targets are active on all target nodes",
        "component": "PowerVault bind mounts",
    },
    "powervault_bind_fstab_entries": {
        "id": "ORCH_FVT_PXEBOOT_V417",
        "title": "Verify bind mount fstab entries are persistent on all target nodes",
        "component": "PowerVault bind fstab entries",
    },
    "powervault_bind_isolation": {
        "id": "ORCH_FVT_PXEBOOT_V418",
        "title": "Verify per-node data separation via bind mounts",
        "component": "PowerVault bind isolation",
    },
    "powervault_functional_group_targeting": {
        "id": "ORCH_FVT_PXEBOOT_V419",
        "title": "Verify PV mount only on correct functional groups",
        "component": "PowerVault functional group targeting",
    },
    "powervault_multiple_prefix_targeting": {
        "id": "ORCH_FVT_PXEBOOT_V420",
        "title": "Verify multiple prefixes target all groups correctly",
        "component": "PowerVault multiple prefix targeting",
    },
    "powervault_setup_log": {
        "id": "ORCH_FVT_PXEBOOT_V421",
        "title": "Verify cloud-init runcmd log exists and shows completion",
        "component": "PowerVault setup log",
    },
    "powervault_cloud_init_groups_dict": {
        "id": "ORCH_FVT_PXEBOOT_V422",
        "title": "Verify rendered iSCSI setup scripts deployed on target nodes",
        "component": "PowerVault metadata-service scripts",
    },
    "powervault_no_duplicate_fstab": {
        "id": "ORCH_FVT_PXEBOOT_V423",
        "title": "Verify no duplicate fstab entries on all target nodes",
        "component": "PowerVault no duplicate fstab",
    },
    "powervault_all_mounts_writable": {
        "id": "ORCH_FVT_PXEBOOT_V424",
        "title": "Verify all PV mounts (main + bind) are writable",
        "component": "PowerVault mounts writable",
    },
    "powervault_permissions": {
        "id": "ORCH_FVT_PXEBOOT_V425",
        "title": "Verify permissions on mount point match config",
        "component": "PowerVault permissions",
    },
    "powervault_io_write_read": {
        "id": "ORCH_FVT_PXEBOOT_V426",
        "title": "Verify write-read I/O on PV mount points",
        "component": "PowerVault I/O write-read",
    },
    "powervault_bind_io": {
        "id": "ORCH_FVT_PXEBOOT_V427",
        "title": "Verify bind-mount I/O reaches PV backing store",
        "component": "PowerVault bind I/O",
    },
    "powervault_slurm_mandatory_bind_mounts": {
        "id": "ORCH_FVT_PXEBOOT_V428",
        "title": (
            "Verify /var/lib/mysql and /var/spool/slurm "
            "configured as bind targets"
        ),
        "component": "PowerVault mandatory Slurm bind mounts",
    },
    "powervault_mysql_data_on_mount": {
        "id": "ORCH_FVT_PXEBOOT_V429",
        "title": "Verify MySQL datadir is on PowerVault mount",
        "component": "PowerVault MySQL datadir",
    },
    # ── PowerVault negative tests (V430-V431) ───────────────────────────
    "powervault_gpt_missing_label": {
        "id": "ORCH_FVT_PXEBOOT_V430",
        "title": "Verify GPT partition check correctly detects missing GPT label",
        "component": "PowerVault GPT negative validation",
    },
    "powervault_duplicate_fstab": {
        "id": "ORCH_FVT_PXEBOOT_V431",
        "title": "Verify duplicate fstab entry detection works correctly",
        "component": "PowerVault duplicate fstab negative validation",
    },
    "slurm_node_remove": {
        "id": "ORCH_FVT_PXEBOOT_V500",
        "title": "Verify Slurm compute node removal lifecycle",
        "component": "Slurm node removal",
    },
    "slurm_node_add": {
        "id": "ORCH_FVT_PXEBOOT_V501",
        "title": "Verify Slurm compute node re-addition lifecycle",
        "component": "Slurm node re-addition",
    },
    "k8s_node_remove": {
        "id": "ORCH_FVT_PXEBOOT_V531",
        "title": "Verify Kubernetes worker node removal lifecycle",
        "component": "Kubernetes node removal",
    },
    "k8s_node_add": {
        "id": "ORCH_FVT_PXEBOOT_V532",
        "title": "Verify Kubernetes worker node re-addition lifecycle",
        "component": "Kubernetes node re-addition",
    },
    # ── DCGM / CUDA verification (ORCH_FVT_PXEBOOT_V501-V518) ─────────
    "dcgm_cuda_validation": {
        "id": "ORCH_FVT_PXEBOOT_V522",
        "title": "Verify NVIDIA driver and CUDA toolkit on GPU nodes",
        "component": "CUDA driver and toolkit validation",
    },
    "dcgm_cuda_atomic_lock": {
        "id": "ORCH_FVT_PXEBOOT_V502",
        "title": "Verify CUDA toolkit installed via atomic lock",
        "component": "CUDA atomic lock installation",
    },
    "dcgm_package_installed": {
        "id": "ORCH_FVT_PXEBOOT_V503",
        "title": "Verify datacenter-gpu-manager RPM and DCGM binaries",
        "component": "DCGM package installation",
    },
    "dcgm_daemon_running": {
        "id": "ORCH_FVT_PXEBOOT_V504",
        "title": "Verify nvidia-dcgm service is active and enabled",
        "component": "DCGM daemon status",
    },
    "dcgm_gpu_discovery": {
        "id": "ORCH_FVT_PXEBOOT_V505",
        "title": "Verify dcgmi discovery enumerates GPUs with unique UUIDs",
        "component": "DCGM GPU discovery",
    },
    "dcgm_gpu_metrics": {
        "id": "ORCH_FVT_PXEBOOT_V506",
        "title": "Verify dcgmi dmon returns metric samples for each GPU",
        "component": "DCGM GPU metrics monitoring",
    },
    "dcgm_cuda_login_compiler": {
        "id": "ORCH_FVT_PXEBOOT_V507",
        "title": "Verify CUDA toolkit accessible on login_compiler nodes",
        "component": "CUDA login_compiler installation",
    },
    "dcgm_cuda_compute_node": {
        "id": "ORCH_FVT_PXEBOOT_V508",
        "title": "Verify CUDA toolkit and driver on compute nodes",
        "component": "CUDA compute node installation",
    },
    "dcgm_multi_gpu_discovery": {
        "id": "ORCH_FVT_PXEBOOT_V509",
        "title": "Verify dcgmi discovery on multi-GPU nodes",
        "component": "DCGM multi-GPU discovery",
    },
    "dcgm_multi_gpu_no_login_compiler": {
        "id": "ORCH_FVT_PXEBOOT_V510",
        "title": "Verify GPU nodes work without login_compiler present",
        "component": "Multi-GPU without login_compiler",
    },
    "dcgm_multi_login_compiler_lock": {
        "id": "ORCH_FVT_PXEBOOT_V511",
        "title": "Verify CUDA toolkit install uses atomic lock with multiple login_compilers",
        "component": "Multi login_compiler atomic lock",
    },
    "dcgm_toolkit_nfs_storage": {
        "id": "ORCH_FVT_PXEBOOT_V512",
        "title": "Verify /hpc_tools is NFS-mounted and CUDA toolkit accessible",
        "component": "CUDA NFS shared storage",
    },
    "dcgm_rhel_compatibility": {
        "id": "ORCH_FVT_PXEBOOT_V513",
        "title": "Verify GPU node OS is a supported RHEL version",
        "component": "GPU RHEL compatibility",
    },
    "dcgm_cuda_version_compatibility": {
        "id": "ORCH_FVT_PXEBOOT_V514",
        "title": "Verify CUDA toolkit and DCGM daemon version compatibility",
        "component": "CUDA version compatibility",
    },
    "dcgm_neg_cuda_prerequisite": {
        "id": "ORCH_FVT_PXEBOOT_V515",
        "title": "Verify DCGM deployment requires CUDA prerequisites",
        "component": "CUDA prerequisite enforcement",
    },
    "dcgm_neg_daemon_recovery": {
        "id": "ORCH_FVT_PXEBOOT_V516",
        "title": "Verify DCGM daemon auto-recovery after SIGKILL",
        "component": "DCGM daemon crash recovery",
    },
    "dcgm_neg_socket_inaccessible": {
        "id": "ORCH_FVT_PXEBOOT_V517",
        "title": "Verify dcgmi returns clear error when socket is removed",
        "component": "DCGM socket inaccessible",
    },
    "dcgm_neg_package_install_failure": {
        "id": "ORCH_FVT_PXEBOOT_V518",
        "title": "Verify error handling when DCGM package is unavailable",
        "component": "DCGM package install failure",
    },
    # ---- VAST Storage (TC-001 .. TC-017) ----
    "vast_vastnfs_installation": {
        "id": "ORCH_FVT_PXEBOOT_V700",
        "title": "Verify VAST NFS client installation on compute nodes",
        "component": "VAST NFS installation",
    },
    "vast_mount_points": {
        "id": "ORCH_FVT_PXEBOOT_V701",
        "title": "Verify VAST mount point directories exist on compute nodes",
        "component": "VAST mount points",
    },
    "vast_scratch_hostname_isolation": {
        "id": "ORCH_FVT_PXEBOOT_V702",
        "title": "Verify /scratch/<hostname>/ isolation across nodes",
        "component": "VAST scratch hostname isolation",
    },
    "vast_mount_options": {
        "id": "ORCH_FVT_PXEBOOT_V703",
        "title": "Verify VAST mount options proto=rdma and port=20049",
        "component": "VAST mount options",
    },
    "vast_ldapuser_scratch_directory": {
        "id": "ORCH_FVT_PXEBOOT_V704",
        "title": "Verify /scratch/<ldapuser>/ on login_compiler nodes",
        "component": "VAST LDAP scratch directory",
    },
    "vast_ldapuser_subdirectories": {
        "id": "ORCH_FVT_PXEBOOT_V705",
        "title": "Verify data/jobs/results/tmp subdirectories in scratch",
        "component": "VAST LDAP subdirectories",
    },
    "vast_ldapuser_permissions": {
        "id": "ORCH_FVT_PXEBOOT_V706",
        "title": "Verify LDAP user permission isolation on VAST scratch",
        "component": "VAST LDAP permissions",
    },
    "vast_scratch_isolation": {
        "id": "ORCH_FVT_PXEBOOT_V707",
        "title": "Verify file isolation between VAST scratch subdirectories",
        "component": "VAST scratch isolation",
    },
    "vast_control_node_no_vast": {
        "id": "ORCH_FVT_PXEBOOT_V708",
        "title": "Verify Slurm control node has no VAST storage mounted",
        "component": "VAST control node exclusion",
    },
    "vast_vastnfs_rpm_and_module": {
        "id": "ORCH_FVT_PXEBOOT_V709",
        "title": "Verify vastnfs RPM, kernel module, and service",
        "component": "VAST NFS RPM and module",
    },
    "vast_fstab_entries": {
        "id": "ORCH_FVT_PXEBOOT_V710",
        "title": "Verify /etc/fstab VAST entries with proto=rdma",
        "component": "VAST fstab entries",
    },
    "vast_rdma_mount": {
        "id": "ORCH_FVT_PXEBOOT_V711",
        "title": "Verify VAST RDMA mount and 1 GB I/O checksum",
        "component": "VAST RDMA mount and I/O",
    },
    "vast_qss_mounts": {
        "id": "ORCH_FVT_PXEBOOT_V712",
        "title": "Verify VAST QSS mounts on compute/login only",
        "component": "VAST QSS mount assignment",
    },
    "vast_slurm_logs_persistence": {
        "id": "ORCH_FVT_PXEBOOT_V713",
        "title": "Verify Slurm logs on persistent storage",
        "component": "VAST Slurm log persistence",
    },
    "vast_control_node_mounts": {
        "id": "ORCH_FVT_PXEBOOT_V714",
        "title": "Verify control node mount table (no VAST)",
        "component": "VAST control node mounts",
    },
    "vast_compute_node_mounts": {
        "id": "ORCH_FVT_PXEBOOT_V715",
        "title": "Verify compute node mount table (NFS + VAST)",
        "component": "VAST compute node mounts",
    },
    "vast_login_node_mounts": {
        "id": "ORCH_FVT_PXEBOOT_V716",
        "title": "Verify login/compiler node mount table",
        "component": "VAST login node mounts",
    },
    "additional_cloud_init_smd_groups": {
        "id": "ORCH_FVT_PXEBOOT_V600",
        "title": "Verify additional cloud-init SMD groups",
        "component": "Additional cloud-init SMD groups",
    },
    "additional_cloud_init_metadata_groups": {
        "id": "ORCH_FVT_PXEBOOT_V601",
        "title": "Verify additional cloud-init metadata-service groups",
        "component": "Additional cloud-init metadata-service groups",
    },
    "node_architecture": {
        "id": "ORCH_FVT_PXEBOOT_V097",
        "title": "Verify live node architecture matches functional group",
        "component": "Node architecture",
    },
    "node_os_version": {
        "id": "ORCH_FVT_PXEBOOT_V098",
        "title": "Verify live node OS version matches functional group",
        "component": "Node OS version",
    },

    # mount_config NFS test cases (order 500+)
    "mount_config_mount_point": {
        "id": "ORCH_FVT_PXEBOOT_V101",
        "title": "Verify NFS mount point directories exist on target nodes",
        "component": "NFS mount point directory",
    },
    "mount_config_volume_mounted": {
        "id": "ORCH_FVT_PXEBOOT_V102",
        "title": "Verify NFS volumes are actively mounted on target nodes",
        "component": "NFS volume mounted",
    },
    "mount_config_mount_options": {
        "id": "ORCH_FVT_PXEBOOT_V103",
        "title": "Verify NFS mount options match storage_config.yml",
        "component": "NFS mount options",
    },
    "mount_config_fstab": {
        "id": "ORCH_FVT_PXEBOOT_V104",
        "title": "Verify NFS fstab entries are persistent on target nodes",
        "component": "NFS fstab entry",
    },
    "mount_config_bind_mounts": {
        "id": "ORCH_FVT_PXEBOOT_V105",
        "title": "Verify NFS bind mount targets are active on target nodes",
        "component": "NFS bind mounts",
    },
    "mount_config_bind_fstab": {
        "id": "ORCH_FVT_PXEBOOT_V106",
        "title": "Verify NFS bind mount fstab entries are persistent",
        "component": "NFS bind fstab entries",
    },
    "mount_config_node_subdirectory": {
        "id": "ORCH_FVT_PXEBOOT_V107",
        "title": "Verify per-node subdirectory exists under NFS mount",
        "component": "NFS per-node subdirectory",
    },
    "mount_config_permissions": {
        "id": "ORCH_FVT_PXEBOOT_V108",
        "title": "Verify NFS mount permissions match storage_config.yml",
        "component": "NFS mount permissions",
    },
    "mount_config_fg_targeting": {
        "id": "ORCH_FVT_PXEBOOT_V109",
        "title": "Verify NFS mounts are present on target FGs and absent on others",
        "component": "NFS functional-group targeting",
    },
    "mount_config_no_duplicate_fstab": {
        "id": "ORCH_FVT_PXEBOOT_V110",
        "title": "Verify no duplicate NFS fstab entries on target nodes",
        "component": "NFS fstab uniqueness",
    },
    "mount_config_writable": {
        "id": "ORCH_FVT_PXEBOOT_V111",
        "title": "Verify NFS mounts are writable on target nodes",
        "component": "NFS mount writability",
    },
    "mount_config_oim_mount": {
        "id": "ORCH_FVT_PXEBOOT_V112",
        "title": "Verify NFS storage is mounted on the OIM",
        "component": "OIM NFS mount",
    },
    # minimal_os test cases (order 600+)
    "minimal_os_base_packages": {
        "id": "ORCH_FVT_PXEBOOT_V113",
        "title": "Verify base OS packages on OS-only nodes",
        "component": "Minimal OS base packages",
    },
    "minimal_os_ldms_packages": {
        "id": "ORCH_FVT_PXEBOOT_V114",
        "title": "Verify LDMS monitoring packages on OS-only nodes",
        "component": "Minimal OS LDMS packages",
    },
    "minimal_os_required_services": {
        "id": "ORCH_FVT_PXEBOOT_V115",
        "title": "Verify required services are active on OS-only nodes",
        "component": "Minimal OS required services",
    },

    "minimal_os_excluded_packages": {
        "id": "ORCH_FVT_PXEBOOT_V117",
        "title": "Verify workload packages are absent on OS-only nodes",
        "component": "Minimal OS excluded packages",
    },
    "minimal_os_excluded_services": {
        "id": "ORCH_FVT_PXEBOOT_V118",
        "title": "Verify workload services are inactive on OS-only nodes",
        "component": "Minimal OS excluded services",
    },
    "minimal_os_package_manager": {
        "id": "ORCH_FVT_PXEBOOT_V119",
        "title": "Verify package manager is functional on OS-only nodes",
        "component": "Minimal OS package manager",
    },
    "minimal_os_kernel_version": {
        "id": "ORCH_FVT_PXEBOOT_V120",
        "title": "Verify kernel version consistency on OS-only nodes",
        "component": "Minimal OS kernel version",
    },
    "minimal_os_network_identity": {
        "id": "ORCH_FVT_PXEBOOT_V121",
        "title": "Verify admin IP is configured on OS-only nodes",
        "component": "Minimal OS network identity",
    },
    "minimal_os_functional_group_schema": {
        "id": "ORCH_FVT_PXEBOOT_V122",
        "title": "Verify functional-group definitions on OS-only nodes",
        "component": "Minimal OS functional group schema",
    },
    "minimal_os_additional_packages": {
        "id": "ORCH_FVT_PXEBOOT_V123",
        "title": "Verify configured additional packages on OS-only nodes",
        "component": "Minimal OS additional packages",
    },
    "minimal_os_additional_packages_fallback": {
        "id": "ORCH_FVT_PXEBOOT_V124",
        "title": "Verify absent additional_packages handled on OS-only nodes",
        "component": "Minimal OS additional packages fallback",
    },
    "minimal_os_ldms_service_state": {
        "id": "ORCH_FVT_PXEBOOT_V125",
        "title": "Verify LDMS service inactive at handoff on OS-only nodes",
        "component": "Minimal OS LDMS service state",
    },
    "minimal_os_ssh_key_access": {
        "id": "ORCH_FVT_PXEBOOT_V126",
        "title": "Verify SSH key authentication on OS-only nodes",
        "component": "Minimal OS SSH key access",
    },
    "minimal_os_network_isolation": {
        "id": "ORCH_FVT_PXEBOOT_V127",
        "title": "Verify default route on management network on OS-only nodes",
        "component": "Minimal OS network isolation",
    },
    "minimal_os_no_embedded_credentials": {
        "id": "ORCH_FVT_PXEBOOT_V128",
        "title": "Verify no plaintext secrets in image on OS-only nodes",
        "component": "Minimal OS no embedded credentials",
    },
    # ── Additional cloud-init (V600 series) ──────────────────────────────
    "additional_cloud_init_write_files": {
        "id": "ORCH_FVT_PXEBOOT_V602",
        "title": "Verify additional cloud-init write_files on nodes",
        "component": "Additional cloud-init write_files",
    },
    "additional_cloud_init_runcmd": {
        "id": "ORCH_FVT_PXEBOOT_V603",
        "title": "Verify additional cloud-init runcmd on nodes",
        "component": "Additional cloud-init runcmd",
    },
    # ── Additional cloud-init: template / BSS tests ────────────────────
    "additional_cloud_init_common_template": {
        "id": "ORCH_FVT_PXEBOOT_V604",
        "title": "Verify common cloud-init template rendering with merge_how",
        "component": "Additional cloud-init common template",
    },
    "additional_cloud_init_per_fg_template": {
        "id": "ORCH_FVT_PXEBOOT_V605",
        "title": "Verify per-FG cloud-init template rendering",
        "component": "Additional cloud-init per-FG template",
    },
    "additional_cloud_init_conditional_rendering": {
        "id": "ORCH_FVT_PXEBOOT_V606",
        "title": "Verify empty sections omitted from rendered cloud-init",
        "component": "Additional cloud-init conditional rendering",
    },
    "additional_cloud_init_bss_common": {
        "id": "ORCH_FVT_PXEBOOT_V607",
        "title": "Verify BSS registration for common cloud-init group",
        "component": "Additional cloud-init BSS common",
    },
    "additional_cloud_init_bss_per_fg": {
        "id": "ORCH_FVT_PXEBOOT_V608",
        "title": "Verify BSS registration for per-FG cloud-init groups",
        "component": "Additional cloud-init BSS per-FG",
    },
    "additional_cloud_init_merge_behavior": {
        "id": "ORCH_FVT_PXEBOOT_V609",
        "title": "Verify merge_how strategy preserves platform defaults",
        "component": "Additional cloud-init merge behavior",
    },
    # ── Additional cloud-init: compatibility tests ─────────────────────
    "additional_cloud_init_rhel_compat": {
        "id": "ORCH_FVT_PXEBOOT_V610",
        "title": "Verify additional cloud-init on RHEL 10.x nodes",
        "component": "Additional cloud-init RHEL compatibility",
    },
    "additional_cloud_init_multi_fg_compat": {
        "id": "ORCH_FVT_PXEBOOT_V611",
        "title": "Verify additional cloud-init with multiple functional groups",
        "component": "Additional cloud-init multi-FG compatibility",
    },
    # ── Additional cloud-init: state stability tests ─────────────────────
    "additional_cloud_init_smd_stability": {
        "id": "ORCH_FVT_PXEBOOT_V613",
        "title": "Verify SMD group state stability",
        "component": "Additional cloud-init SMD state stability",
    },
    "additional_cloud_init_bss_stability": {
        "id": "ORCH_FVT_PXEBOOT_V614",
        "title": "Verify BSS registration state stability",
        "component": "Additional cloud-init BSS state stability",
    },
    "additional_cloud_init_pipeline_stability": {
        "id": "ORCH_FVT_PXEBOOT_V615",
        "title": "Verify full additional cloud-init pipeline state stability",
        "component": "Additional cloud-init pipeline state stability",
    },
    # ── Additional cloud-init: end-to-end node verification ────────────
    "additional_cloud_init_e2e_common_only": {
        "id": "ORCH_FVT_PXEBOOT_V616",
        "title": "Verify end-to-end cloud-init with common section only",
        "component": "Additional cloud-init e2e common only",
    },
    "additional_cloud_init_e2e_per_fg_only": {
        "id": "ORCH_FVT_PXEBOOT_V617",
        "title": "Verify end-to-end cloud-init with per-FG section only",
        "component": "Additional cloud-init e2e per-FG only",
    },
    "additional_cloud_init_e2e_combined": {
        "id": "ORCH_FVT_PXEBOOT_V618",
        "title": "Verify end-to-end cloud-init with common + per-FG combined",
        "component": "Additional cloud-init e2e combined",
    },
    "additional_cloud_init_e2e_multiple_fgs": {
        "id": "ORCH_FVT_PXEBOOT_V619",
        "title": "Verify end-to-end cloud-init with multiple functional groups",
        "component": "Additional cloud-init e2e multiple FGs",
    },
    "additional_cloud_init_e2e_mixed_directives": {
        "id": "ORCH_FVT_PXEBOOT_V620",
        "title": "Verify end-to-end cloud-init with mixed write_files and runcmd",
        "component": "Additional cloud-init e2e mixed directives",
    },
    "additional_cloud_init_e2e_packages": {
        "id": "ORCH_FVT_PXEBOOT_V621",
        "title": "Verify additional cloud-init integration with additional packages",
        "component": "Additional cloud-init packages integration",
    },
    "ipoib_address_state": {
        "id": "ORCH_FVT_PXEBOOT_V800",
        "title": "Verify each approved IPoIB address is static and healthy",
        "component": "IPoIB address state",
    },
    "ipoib_nm_profile": {
        "id": "ORCH_FVT_PXEBOOT_V801",
        "title": "Verify the IPoIB NetworkManager profile matches ib_addr_mode",
        "component": "IPoIB NetworkManager profile",
    },
    "ipoib_routes": {
        "id": "ORCH_FVT_PXEBOOT_V802",
        "title": "Verify IPoIB routing is on-link with no gateway or default route",
        "component": "IPoIB routing",
    },
    "ipoib_peer_mesh": {
        "id": "ORCH_FVT_PXEBOOT_V803",
        "title": "Verify every IPoIB node reaches every peer in each ib_addr_mode family",
        "component": "IPoIB peer reachability",
    },
    "ipoib_slurm_nodeaddr": {
        "id": "ORCH_FVT_PXEBOOT_V805",
        "title": "Verify Slurm NodeAddr follows the IPoIB allocation",
        "component": "Slurm IPoIB NodeAddr",
    },
    "ipoib_custom_slurm_conf": {
        "id": "ORCH_FVT_PXEBOOT_V806",
        "title": "Verify custom slurm.conf nodes respond over IPoIB",
        "component": "Custom slurm.conf with IPoIB",
    },
    "ipoib_powervault_coexistence": {
        "id": "ORCH_FVT_PXEBOOT_V807",
        "title": "Verify IPoIB and PowerVault iSCSI are both operational on the controller",
        "component": "IPoIB and PowerVault coexistence",
    },
    "ipoib_powervault_iscsi_path": {
        "id": "ORCH_FVT_PXEBOOT_V808",
        "title": "Verify PowerVault iSCSI traffic routes via Ethernet, not IPoIB",
        "component": "PowerVault iSCSI path isolation from IPoIB",
    },
    "ipoib_powervault_dns_resilience": {
        "id": "ORCH_FVT_PXEBOOT_V809",
        "title": "Verify IPoIB DNS injection does not break iSCSI target resolution",
        "component": "PowerVault iSCSI with IPoIB DNS configuration",
    },
    "ipoib_powervault_nfs_coexistence": {
        "id": "ORCH_FVT_PXEBOOT_V810",
        "title": "Verify controller NFS, PowerVault, and IPoIB coexist",
        "component": "Controller NFS, PowerVault, and IPoIB coexistence",
    },
    "ipoib_powervault_ib_reprovision": {
        "id": "ORCH_FVT_PXEBOOT_V811",
        "title": "Verify PowerVault binds and Slurm state survive IPoIB re-provisioning",
        "component": "PowerVault persistence across IPoIB re-provisioning",
    },
    "ipoib_failure_dual_stack": {
        "id": "ORCH_FVT_PXEBOOT_V812",
        "title": "Verify dual-stack IPv6 failure reports DEGRADED_IPV6 with IPv4 preserved",
        "component": "IPoIB dual-stack IPv6 failure mode",
    },
    "ipoib_nodeaddr_reapply": {
        "id": "ORCH_FVT_PXEBOOT_V814",
        "title": "Verify Slurm NodeAddr is unchanged after provision reapplication",
        "component": "Slurm IPoIB NodeAddr idempotent reapplication",
    },
    "ipoib_controller_reboot_recovery": {
        "id": "ORCH_FVT_PXEBOOT_V815",
        "title": "Verify Slurm controller reboot with IPoIB recovery",
        "component": "Slurm controller reboot with IPoIB recovery",
    },
    "ipoib_compute_reboot_recovery": {
        "id": "ORCH_FVT_PXEBOOT_V816",
        "title": "Verify Slurm compute node reboot with IPoIB recovery",
        "component": "Slurm compute node reboot with IPoIB recovery",
    },
    "ipoib_compute_multi_reboot_recovery": {
        "id": "ORCH_FVT_PXEBOOT_V817",
        "title": "Verify simultaneous compute reboot restores the IPoIB mesh and MPI",
        "component": "Simultaneous compute reboot with IPoIB mesh recovery",
    },
    "ipoib_slurm_comm_path": {
        "id": "ORCH_FVT_PXEBOOT_V818",
        "title": "Verify Slurm job traffic crosses IPoIB in the ib_addr_mode family, not Ethernet",
        "component": "Slurm IPoIB communication path",
    },
    "ipoib_mode_address_assignment": {
        "id": "ORCH_FVT_PXEBOOT_V819",
        "title": "Verify IB addresses assigned on each node match ib_addr_mode",
        "component": "IPoIB mode address assignment",
    },
    # ── Ordered reboot scenarios (V900 series) ─────────────────────────
    "slurm_ordered_reboot": {
        "id": "ORCH_FVT_PXEBOOT_V900",
        "title": "Verify ordered Slurm cluster shutdown and power-on",
        "component": "Slurm ordered cluster reboot",
    },
    "k8s_ordered_reboot": {
        "id": "ORCH_FVT_PXEBOOT_V901",
        "title": "Verify ordered Kubernetes cluster shutdown and power-on",
        "component": "Kubernetes ordered cluster reboot",
    },
    # ── Flexible group composition validation (V720 series, ER-MAIN-003) ──
    "fg_expected_packages": {
        "id": "ORCH_FVT_PXEBOOT_V721",
        "title": "Derive expected package list from software definition",
        "component": "FG expected package list",
    },
    "fg_scoped_validation": {
        "id": "ORCH_FVT_PXEBOOT_V722",
        "title": "Verify scoped flexible group validation and rejection of unknown groups",
        "component": "FG scoped validation",
    },
    "fg_installed_packages": {
        "id": "ORCH_FVT_PXEBOOT_V723",
        "title": "Verify installed packages on deployed flexible group nodes",
        "component": "FG installed packages",
    },
    "fg_services_and_cloudinit": {
        "id": "ORCH_FVT_PXEBOOT_V724",
        "title": "Verify service health and cloud-init completion on flexible group nodes",
        "component": "FG services and cloud-init",
    },
    "fg_unreachable_partial": {
        "id": "ORCH_FVT_PXEBOOT_V725",
        "title": "Handle unreachable flexible group nodes with partial status",
        "component": "FG unreachable and partial",
    },
    "fg_validation_results": {
        "id": "ORCH_FVT_PXEBOOT_V726",
        "title": (
            "Ensure flexible group validation results are structured per-node, "
            "per-stage, and redacted"
        ),
        "component": "FG validation results",
    },
    "fg_non_pulp_repositories": {
        "id": "ORCH_FVT_PXEBOOT_V727",
        "title": "Verify flexible group validation independence from Pulp and repo_status.yml",
        "component": "FG non-Pulp repositories",
    },
    "fg_buildstream_validate": {
        "id": "ORCH_FVT_PXEBOOT_V729",
        "title": "Verify flexible group validation in BuildStream validate stage",
        "component": "FG BuildStream validate integration",
    },
    "fg_recovery_validation": {
        "id": "ORCH_FVT_PXEBOOT_V728",
        "title": "Verify flexible group validation after ER-ORCH-009 recovery",
        "component": "FG recovery validation",
    },
    "fg_integration_matrix": {
        "id": "ORCH_FVT_PXEBOOT_V730",
        "title": (
            "Verify integration matrix deployment combinations "
            "(pure-FG, mixed, hybrid across x86_64 and aarch64)"
        ),
        "component": "FG integration matrix",
    },
    "fg_reference_slurm_node": {
        "id": "ORCH_FVT_PXEBOOT_V731",
        "title": "Verify reference Slurm node FG end-to-end validation and daemon version check",
        "component": "FG reference Slurm node",
    },
    "fg_release_qualification_single_build": {
        "id": "ORCH_FVT_PXEBOOT_V732",
        "component": "FG single-build release qualification",
        "title": "Verify minimum release suite passes on a single qualifying build",
    },
    "fg_pipeline_evidence_dual_gitlab": {
        "id": "ORCH_FVT_PXEBOOT_V733",
        "component": "FG dual GitLab pipeline evidence",
        "title": "Verify pipeline-level evidence on both hosted and external GitLab modes",
    },
    "fg_manage_configure_contract": {
        "id": "ORCH_FVT_PXEBOOT_V734",
        "component": "FG manage configure contract",
        "title": (
            "Playbook contract: configure routes BSS and metadata without "
            "re-registration (static, no live run)"
        ),
    },
    "fg_manage_image_override_contract": {
        "id": "ORCH_FVT_PXEBOOT_V735",
        "component": "FG manage image override contract",
        "title": (
            "Playbook contract: image_override bypasses the build_status image "
            "gate (static, no live run)"
        ),
    },
    "fg_active_deployment_cell": {
        "id": "ORCH_FVT_PXEBOOT_V737",
        "component": "FG live deployment cell",
        "title": "Verify the live deployment combination and architecture on the candidate build",
    },
    "fg_manage_remove_contract": {
        "id": "ORCH_FVT_PXEBOOT_V736",
        "component": "FG manage remove contract",
        "title": (
            "Playbook contract: remove targets metadata, BSS and SMD group in "
            "order (static, no live run)"
        ),
    },
}

CLEANUP_TEST_CASES: dict[str, dict[str, str]] = {
    "deploy_cleanup": {
        "id": "ORCH_FVT_CLEANUP_E001",
        "title": "Execute full Orchestrator cleanup",
    },
    "cleanup_openchami": {
        "id": "ORCH_FVT_CLEANUP_V001",
        "title": "Verify OpenCHAMI removal",
    },
    "cleanup_openldap": {
        "id": "ORCH_FVT_CLEANUP_V002",
        "title": "Verify OpenLDAP removal",
    },
    "cleanup_slurm": {
        "id": "ORCH_FVT_CLEANUP_V003",
        "title": "Verify Slurm shared-data and storage cleanup",
    },
    "cleanup_kubernetes": {
        "id": "ORCH_FVT_CLEANUP_V004",
        "title": "Verify Kubernetes shared-data and storage cleanup",
    },
    "cleanup_kafka_local_storage": {
        "id": "ORCH_FVT_CLEANUP_V011",
        "title": "Verify Kafka local storage teardown postconditions",
    },
    "cleanup_etcd_local_storage": {
        "id": "ORCH_FVT_CLEANUP_V012",
        "title": "Verify etcd local storage teardown postconditions",
    },
    "cleanup_artifacts": {
        "id": "ORCH_FVT_CLEANUP_V005",
        "title": "Verify cleanup artifacts and preserved inputs",
    },
    "cleanup_credentials": {
        "id": "ORCH_FVT_CLEANUP_V006",
        "title": "Verify cleanup credential policy",
    },
    "cleanup_nfs_slurm": {
        "id": "ORCH_FVT_CLEANUP_V007",
        "title": "Empty the Slurm NFS share when cleanup_slurm is true",
    },
    "cleanup_nfs_k8s": {
        "id": "ORCH_FVT_CLEANUP_V008",
        "title": "Empty the Kubernetes NFS share when cleanup_k8s is true",
    },
    "cleanup_nfs_slurm_detached": {
        "id": "ORCH_FVT_CLEANUP_V009",
        "title": "Verify the Slurm NFS share is unmounted and not in fstab",
    },
    "cleanup_nfs_k8s_detached": {
        "id": "ORCH_FVT_CLEANUP_V010",
        "title": "Verify the Kubernetes NFS share is unmounted and not in fstab",
    },
}

NFT_TEST_CASES: dict[str, dict[str, str]] = {
    "precheck_performance": {
        "id": "ORCH_NFT_001",
        "title": "Measure Orchestrator precheck duration",
    },
    "prepare_performance": {
        "id": "ORCH_NFT_002",
        "title": "Measure Orchestrator prepare duration",
    },
    "provision_performance": {
        "id": "ORCH_NFT_003",
        "title": "Measure Orchestrator provision duration",
    },
    "cleanup_performance": {
        "id": "ORCH_NFT_004",
        "title": "Measure Orchestrator cleanup duration",
    },
    "prepare_idempotency": {
        "id": "ORCH_NFT_005",
        "title": "Verify Orchestrator prepare idempotency",
    },
    "precheck_idempotency": {
        "id": "ORCH_NFT_006",
        "title": "Verify Orchestrator precheck idempotency",
    },
    "cleanup_idempotency": {
        "id": "ORCH_NFT_007",
        "title": "Verify Orchestrator cleanup idempotency",
    },
    "credential_file_permissions": {
        "id": "ORCH_NFT_008",
        "title": "Verify Orchestrator credential-file permissions",
    },
    "ssh_private_key_permissions": {
        "id": "ORCH_NFT_009",
        "title": "Verify OIM SSH private-key permissions",
    },
    "log_file_permissions": {
        "id": "ORCH_NFT_010",
        "title": "Verify Orchestrator log-file permissions",
    },
    "vault_encryption": {
        "id": "ORCH_NFT_011",
        "title": "Verify Orchestrator vault encryption",
    },
    "clean_baseline": {
        "id": "ORCH_NFT_012",
        "title": "Verify clean OIM baseline before fresh install",
    },
    "lifecycle_fresh_install": {
        "id": "ORCH_NFT_013",
        "title": "Verify complete fresh-install lifecycle from clean baseline",
    },
    "lifecycle_provision_verify": {
        "id": "ORCH_NFT_014",
        "title": "Verify provision and node state after fresh-install lifecycle",
    },    "ipoib_allocation_validation_latency": {
        "id": "ORCH_NFT_015",
        "title": "Measure IPoIB allocation validation latency at scale",
    },
    "ipoib_artifact_generation_throughput": {
        "id": "ORCH_NFT_016",
        "title": "Measure IPoIB artifact generation throughput at scale",
    },
    "fg_validation_node_latency": {
        "id": "ORCH_NFT_017",
        "title": "Verify flexible group per-node validation completes within 60s",
    },
    "fg_validation_batch_duration": {
        "id": "ORCH_NFT_018",
        "title": "Verify 100-node flexible group validation completes within 15m",
    },
    "fg_validation_redaction_security": {
        "id": "ORCH_NFT_019",
        "title": "Verify secret redaction and credential protection in validation output",
    },
    "fg_validation_safe_parsing": {
        "id": "ORCH_NFT_020",
        "title": "Verify safe parsing and exact group matching in validation",
    },
    "fg_validate_stage_limit": {
        "id": "ORCH_NFT_021",
        "title": (
            "Verify flexible group validation completes within 150-minute "
            "validate stage limit"
        ),
    },
    "metallb_rendered_no_credentials": {
        "id": "ORCH_NFT_025",
        "title": "Verify MetalLB rendered resources contain no credentials (TC-NFT-005)",
    },
    # ── MetalLB BGP lab verification NFT cases (ER-ORCH-012-metallb-bgp-lab-verification) ──
    "metallb_bgp_peer_session_count": {
        "id": "ORCH_NFT_026",
        "title": (
            "Verify peer session count stays proportional to subnet count (TC-NFT-003)"
        ),
    },
    "metallb_bgp_rerun_idempotency": {
        "id": "ORCH_NFT_027",
        "title": "Verify rerun with unchanged inputs changes nothing (TC-NFT-006)",
    },
    "metallb_bgp_no_internet_access": {
        "id": "ORCH_NFT_028",
        "title": "Verify run completes with no internet access (TC-NFT-008)",
    },
    "metallb_bgp_node_identity_labels": {
        "id": "ORCH_NFT_029",
        "title": (
            "Verify node identity cannot change speaker or subnet labels (TC-NFT-009)"
        ),
    },
    # ── Multi-subnet NFT cases (ER-ORCH-012) ──
    "multi_subnet_scale_validation": {
        "id": "ORCH_NFT_022",
        "title": (
            "Scale validation: ≤60s; >50 nodes accepted; duplicate IP "
            "rejected (TC-NFT-001)"
        ),
    },
    "etcd_stability_during_cp_restart": {
        "id": "ORCH_NFT_023",
        "title": (
            "CP etcd stability during restart; endpoint reachable "
            "throughout (TC-NFT-004)"
        ),
    },
    "no_credentials_in_logs": {
        "id": "ORCH_NFT_024",
        "title": (
            "No credential in logs; no_log on all credential tasks "
            "(TC-NFT-007)"
        ),
    },
    # TC-NFT-003 (updated): per-speaker routerID and distinct router IDs
    "metallb_bgp_per_speaker_router_id": {
        "id": "ORCH_NFT_030",
        "title": (
            "Verify one BGPPeer per speaker with distinct routerID values (TC-NFT-003 "
            "updated AC-026)"
        ),
    },
}

# ---------------------------------------------------------------------------
# FVT test-cases added by story ER-ORCH-012-bgp-id-and-per-speaker-peers
# ---------------------------------------------------------------------------
FVT_BGP_PEER_TEST_CASES: dict[str, dict[str, str]] = {
    # TC-FVT-038 (AC-026): one BGPPeer per speaker on a live cluster
    "metallb_bgp_one_peer_per_speaker": {
        "id": "ORCH_FVT_PXEBOOT_V923",
        "title": (
            "Verify one BGPPeer per speaker: count, routerID, selector, and no stale "
            "per-subnet peers (TC-FVT-038, AC-026)"
        ),
        "component": "MetalLB BGP per-speaker BGPPeer",
    },
    # BFD conditional rendering — ER NFR-3; pending dedicated test-plan ID (spec PR)
    "metallb_bgp_bfd_profile_conditional": {
        "id": "ORCH_FVT_PXEBOOT_V924",
        "title": (
            "Verify BFDProfile rendered only when bfd.enabled=true and peers reference it "
            "(ER NFR-3, sub-check of TC-FVT-038)"
        ),
        "component": "MetalLB BGP BFDProfile conditional rendering",
    },
    # Speaker-IP label — AC-026 FR-7; pending dedicated test-plan ID (spec PR)
    "metallb_bgp_speaker_ip_label": {
        "id": "ORCH_FVT_PXEBOOT_V925",
        "title": (
            "Verify omnia.dell.com/bgp-speaker-ip label applied to speaker nodes and "
            "absent from non-speakers (AC-026 FR-7, sub-check of TC-FVT-038)"
        ),
        "component": "MetalLB BGP speaker-IP node label",
    },
}

TEST_CASES: dict[str, dict[str, str]] = {
    **PRECHECK_TEST_CASES,
    **PREPARE_TEST_CASES,
    **PROVISION_TEST_CASES,
    **PXEBOOT_TEST_CASES,
    **CLEANUP_TEST_CASES,
    **NFT_TEST_CASES,
    "deploy_full_playbook": {
        "id": "ORCH_FVT_FULL_PLAYBOOK_E001",
        "title": "Deploy orchestrator (complete playbook, no tags)",
    },
    # ── Validate — Phase 3: external contract orchestrator ─────────────
    "deploy_external_orchestrator_contracts": {
        "id": "ORCH_FVT_VALIDATE_E001",
        "title": "Phase 3: run repo_manager + image_build_manager on OIM1, fetch contracts",
    },
    "ipv6_ib_dual_stack_nmcli_profile": {
        "id": "ORCH_FVT_IPV6_E030",
        "title": "Dual-stack NM profile correctly rendered",
        "component": "IPoIB IPv6 publication",
    },
    "ipv6_ib_no_ipoib_gateway": {
        "id": "ORCH_FVT_IPV6_E031",
        "title": "No IPoIB gateway or default route created",
        "component": "IPoIB IPv6 publication",
    },
    "ipv6_ib_privacy_extensions_disabled": {
        "id": "ORCH_FVT_IPV6_E032",
        "title": "Privacy extensions disabled on IPoIB interface",
        "component": "IPoIB IPv6 publication",
    },
    "ipv6_ib_gateway_in_allocation_rejected": {
        "id": "ORCH_FVT_IPV6_E033",
        "title": "Routed input rejected with specific error",
        "component": "IPoIB IPv6 publication",
    },
    "ipv6_ib_smd_receives_both_families": {
        "id": "ORCH_FVT_IPV6_E034",
        "title": "SMD includes all applicable approved addresses",
        "component": "IPoIB IPv6 publication",
    },
    "ipv6_ib_smd_multi_rail": {
        "id": "ORCH_FVT_IPV6_E035",
        "title": "Multi-rail node has two SMD interface entries",
        "component": "IPoIB IPv6 publication",
    },
    "ipv6_ib_reapplication_same_output": {
        "id": "ORCH_FVT_IPV6_E040",
        "title": "Reapplying unchanged snapshot is idempotent",
        "component": "IPoIB IPv6 publication",
    },
    "ipv6_ib_changed_snapshot_triggers_reapplication": {
        "id": "ORCH_FVT_IPV6_E041",
        "title": "Changed snapshot triggers reapplication",
        "component": "IPoIB IPv6 publication",
    },
    "ipv6_ib_dual_stack_accepted": {
        "id": "ORCH_FVT_IPV6_E001",
        "title": "Dual-stack mode accepts both IPv4 and IPv6",
        "component": "IPoIB IPv6 allocation",
    },
    "ipv6_ib_dual_stack_missing_ipv6_prefix_rejected": {
        "id": "ORCH_FVT_IPV6_E002",
        "title": "Missing IPv6 prefix in dual-stack is rejected",
        "component": "IPoIB IPv6 allocation",
    },
    "ipv6_ib_ipv6_only_mode_accepted": {
        "id": "ORCH_FVT_IPV6_E003",
        "title": "IPv6-only mode works without IPv4 addresses",
        "component": "IPoIB IPv6 allocation",
    },
    "ipv6_ib_ipv6_only_no_ipv4_required": {
        "id": "ORCH_FVT_IPV6_E004",
        "title": "IPv6-only interface has no IPv4 requirement",
        "component": "IPoIB IPv6 allocation",
    },
    "ipv6_ib_ipv4_only_passes_validation": {
        "id": "ORCH_FVT_IPV6_E005",
        "title": "Existing IPv4-only configurations not disrupted",
        "component": "IPoIB IPv6 allocation",
    },
    "ipv6_ib_ipv4_only_legacy_adapter_works": {
        "id": "ORCH_FVT_IPV6_E006",
        "title": "IPv4-only interface projects to flat IB_IPV4",
        "component": "IPoIB IPv6 allocation",
    },
    "ipv6_ib_malformed_prefix_rejected": {
        "id": "ORCH_FVT_IPV6_E007",
        "title": "Malformed prefix rejected before provisioning",
        "component": "IPoIB IPv6 allocation",
    },
    "ipv6_ib_overlapping_prefix_addresses_detected": {
        "id": "ORCH_FVT_IPV6_E008",
        "title": "Overlapping prefix addresses are detected",
        "component": "IPoIB IPv6 allocation",
    },
    "ipv6_ib_ipv4_prefix_for_ipv6_family_rejected": {
        "id": "ORCH_FVT_IPV6_E009",
        "title": "Wrong address family prefix is rejected",
        "component": "IPoIB IPv6 allocation",
    },
    "ipv6_ib_single_interface_produces_one_item": {
        "id": "ORCH_FVT_IPV6_E010",
        "title": "Single-interface host produces one-item collection",
        "component": "IPoIB IPv6 allocation",
    },
    "ipv6_ib_multi_interface_produces_multi_item": {
        "id": "ORCH_FVT_IPV6_E011",
        "title": "Multi-interface host produces multi-item collection",
        "component": "IPoIB IPv6 allocation",
    },
    "ipv6_ib_multi_interface_same_workflow": {
        "id": "ORCH_FVT_IPV6_E012",
        "title": "Both interfaces use the same normalization path",
        "component": "IPoIB IPv6 allocation",
    },
    "ipv6_ib_reserved_allocation_rejected": {
        "id": "ORCH_FVT_IPV6_E013",
        "title": "Reserved allocation not rendered",
        "component": "IPoIB IPv6 allocation",
    },
    "ipv6_ib_retired_allocation_rejected": {
        "id": "ORCH_FVT_IPV6_E014",
        "title": "Retired allocation not rendered",
        "component": "IPoIB IPv6 allocation",
    },
    "ipv6_ib_invalid_address_rejected_with_identity": {
        "id": "ORCH_FVT_IPV6_E015",
        "title": "Invalid address rejected with full identity",
        "component": "IPoIB IPv6 allocation",
    },
    "ipv6_ib_address_outside_prefix_rejected": {
        "id": "ORCH_FVT_IPV6_E016",
        "title": "Address outside approved_prefix rejected",
        "component": "IPoIB IPv6 allocation",
    },
    "ipv6_ib_prohibited_loopback_address_rejected": {
        "id": "ORCH_FVT_IPV6_E017",
        "title": "Loopback address rejected in semantic check",
        "component": "IPoIB IPv6 allocation",
    },
    "ipv6_ib_compressed_expanded_duplicates": {
        "id": "ORCH_FVT_IPV6_E018",
        "title": "Compressed and expanded IPv6 are duplicates",
        "component": "IPoIB IPv6 allocation",
    },
    "ipv6_ib_different_addresses_not_duplicate": {
        "id": "ORCH_FVT_IPV6_E019",
        "title": "Different addresses are not flagged as duplicates",
        "component": "IPoIB IPv6 allocation",
    },
    "ipv6_ib_same_snapshot_produces_same_output": {
        "id": "ORCH_FVT_IPV6_E020",
        "title": "Reapplying unchanged snapshot is idempotent",
        "component": "IPoIB IPv6 allocation",
    },
    "ipv6_ib_same_snapshot_revalidation": {
        "id": "ORCH_FVT_IPV6_E021",
        "title": "Same snapshot re-validates without errors",
        "component": "IPoIB IPv6 allocation",
    },
    "ipv6_ib_failed_node_no_artifacts_valid_node_proceeds": {
        "id": "ORCH_FVT_IPV6_E022",
        "title": "Failed node produces no artifacts",
        "component": "IPoIB IPv6 allocation",
    },
    "ipv6_ib_multiple_errors_on_one_node_all_collected": {
        "id": "ORCH_FVT_IPV6_E023",
        "title": "Multiple errors on one node are all reported",
        "component": "IPoIB IPv6 allocation",
    },
    "ipv6_ib_file_load_and_full_pipeline": {
        "id": "ORCH_FVT_IPV6_E024",
        "title": "End-to-end pipeline from file to validated nodes",
        "component": "IPoIB IPv6 allocation",
    },
    "ipv6_ib_engine_schema_validation": {
        "id": "ORCH_FVT_IPV6_E025",
        "title": "Validation engine dispatches L1 correctly",
        "component": "IPoIB IPv6 allocation",
    },
    "ipv6_ib_engine_semantic_validation": {
        "id": "ORCH_FVT_IPV6_E026",
        "title": "Validation engine dispatches L2 correctly",
        "component": "IPoIB IPv6 allocation",
    },
    "ipv6_ib_engine_schema_rejects_invalid": {
        "id": "ORCH_FVT_IPV6_E027",
        "title": "Validation engine L1 rejects invalid input",
        "component": "IPoIB IPv6 allocation",
    },
}


# =====================================================================
# Pytest execution order blocks
# =====================================================================
# Every test's @pytest.mark.order value lies inside its suite's block:
#
#   block start = lifecycle base + suite slot * ORDER_BLOCK_SIZE
#   order       = block start + position in suite (1..99)
#
# Lifecycle bases are 10000 apart, so values are unique across lifecycles.
# "root" holds the lifecycle execution case at the block start itself. Suites
# are listed in dependency order: reachability and node state first, then
# cluster health, temporary workloads, and finally reboot or node-removal
# suites. Within a suite, reboot and destructive cases come last. Add a
# test by taking the next free number in its suite block; add a suite by
# appending a new block.
ORDER_BLOCK_SIZE = 100

TEST_ORDER_BLOCKS: dict[str, dict[str, int]] = {
    "precheck": {
        "root": 10000,
        "environment": 10100,
        "oim_readiness": 10200,
        "storage": 10300,
        "dependencies": 10400,
        "inputs": 10500,
        "ipoib_inputs": 10600,
    },
    "prepare": {
        "root": 20000,
        "openchami": 20100,
        "network": 20200,
        "openldap": 20300,
    },
    "provision": {
        "root": 30000,
        "openchami": 30100,
    },
    "pxeboot": {
        "root": 40000,
        "connectivity": 40100,
        "cloudinit": 40200,
        "additional_cloud_init": 40300,
        "mount_config": 40400,
        "minimal_os": 40500,
        "powervault": 40600,
        "coredns_coredhcp": 40700,
        "kubernetes_cluster": 40800,
        "kubernetes_etcd": 40900,
        "kubernetes_storage": 41000,
        "slurm_cluster": 41100,
        "slurm_jobs": 41200,
        "slurm_ldap": 41300,
        "slurm_gpu": 41400,
        "slurm_dcgm": 41500,
        "slurm_openmpi": 41600,
        "slurm_ucx": 41700,
        "slurm_infiniband": 41800,
        "slurm_apptainer": 41900,
        "slurm_hpc_benchmarks": 42000,
        "vast_storage": 42100,
        "kubernetes_recovery": 42200,
        "slurm_recovery": 42300,
        "slurm_ordered_reboot": 42350,
        "k8s_ordered_reboot": 42360,
        "slurm_lifecycle": 42400,
        "ipoib_network": 42500,
        "ipoib_resilience": 42600,
        "flexible_groups": 42700,
    },
    "cleanup": {
        "root": 50000,
        "openchami": 50100,
        "openldap": 50200,
        "slurm": 50300,
        "kubernetes": 50400,
        "artifacts": 50500,
        "credentials": 50600,
    },
    "nft": {
        "root": 60000,
        "ipoib": 60100,
    },
    "validate": {
        "root": 70000,
        "ipv6_ib": 70100,
    },
}
