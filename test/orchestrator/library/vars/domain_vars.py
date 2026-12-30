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

"""Orchestrator validation-runner configuration."""


# =====================================================================
# Domain identity
# =====================================================================

DOMAIN_NAME: str = "orchestrator"

# =====================================================================
# FVT tags — each maps to a subdirectory under fvt/
# =====================================================================

FVT_TAGS: list[str] = [
    "precheck",
    "prepare",
    "provision",
    "pxeboot",
    "reboot",
    "cleanup",
    "validate",
]

# =====================================================================
# Pytest markers supported by this domain
# =====================================================================

MARKERS: list[str] = [
    "sanity",
    "buildstream",
    "functional",
    "deploy",
    "openldap",
    "connectivity",
    "cloudinit",
    "kubernetes",
    "slurm",
    "apptainer",
    "benchmark",
    "additional_cloud_init",
    "mount_config",
    "minimal_os",
    "boot_image",
    "powervault_infrastructure",
    "powervault_mounts",
    "powervault_binds",
    "powervault_cloudinit",
    "vast_installation",
    "vast_mounts",
    "vast_targeting",
    "vast_scratch",
    "vast_persistence",
    "image_download",
    "negative",
    "non_disruptive",
    "reboot",
    "node_lifecycle",
    "scheduler_state",
    "destructive",
    "nft",
    "performance",
    "idempotency",
    "security",
    "lifecycle",
    "ipoib",
    "fault_injection",
    "reprovision",
    "local_storage",
    "node_remove",
    "node_add",
    "token_renew",
    "topolvm",
    "fg_lifecycle",
    "fg_manage",
    "fg_environment",
    "fg_release_matrix",
    "scale",
    "airgap",
    "multi_subnet_destructive",
    "resilience",
]

# =====================================================================
# Suite directories per FVT tag
# =====================================================================

SUITES: dict[str, list[str]] = {
    "precheck": [
        "environment",
        "oim_readiness",
        "storage",
        "dependencies",
        "inputs",
        "ipoib_inputs",
    ],
    "prepare": [
        "openchami",
        "network",
        "openldap",
    ],
    "provision": [
        "openchami",
    ],
    "reboot": [],
    "pxeboot": [
        "connectivity",
        "cloudinit",
        "additional_cloud_init",
        "mount_config",
        "minimal_os",
        "powervault",
        "coredns_coredhcp",
        "kubernetes_cluster",
        "kubernetes_etcd",
        "kubernetes_storage",
        "slurm_cluster",
        "slurm_jobs",
        "slurm_ldap",
        "slurm_gpu",
        "slurm_dcgm",
        "slurm_openmpi",
        "slurm_ucx",
        "slurm_infiniband",
        "slurm_apptainer",
        "slurm_hpc_benchmarks",
        "vast_storage",
        "kubernetes_recovery",
        "slurm_recovery",
        "slurm_lifecycle",
        "kubernetes_lifecycle",
        "ipoib_network",
        "ipoib_resilience",
        "flexible_groups",
    ],
    "cleanup": [
        "openchami",
        "openldap",
        "slurm",
        "kubernetes",
        "artifacts",
        "credentials",
        "nfs_shares",
    ],
}

# Each lifecycle owns one playbook execution followed by independent checks.
ALL_EXEC_TAGS: list[str] = ["precheck", "prepare", "provision", "pxeboot"]
ALL_EXEC_MARKER: str = ""
ALL_VERIFY_EXCLUDE_MARKERS: list[str] = []

VERIFY_ONLY_TAGS: list[str] = []

REQUIRED_SUITE_TAGS: list[str] = []
VERIFY_ONLY_SUITES: dict[str, list[str]] = {}

SUITE_EXEC_OWNERS: dict[str, list[str]] = {}

# =====================================================================
# Tags excluded from "all" verify (run only when explicit)
# =====================================================================

EXCLUDE_TAGS: list[str] = ["cleanup", "validate"]
