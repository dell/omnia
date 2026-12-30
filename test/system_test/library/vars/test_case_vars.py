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

"""SVT test registry: stable IDs, titles, order, stage and the step of each test.

ID format ``SVT_<THEME>_<SEQ>`` (theme upper-case); IDs are never reused
(001-003 were the former whole-case tests; SVT_OBSERVABILITY_025 and 027 were the
iDRAC and LDMS data-flow halves, now part of 024 and 026; 028-031 are PowerScale, OME,
UFM and SFM; 032-035 are SFM with only the VictoriaMetrics sink). Order: theme base +
position (build_stream 1000, observability 2000). Each test has one of:

* ``step``: ``(domain, runner arguments)`` of ``test/<domain>/_run.py fvt_<domain>``:
  ``exec`` runs the playbook, ``verify`` runs its verification tests, selected by
  suite and marker like every other theme. The step passes when its exit status is 0.
* ``run``: the arguments of ``src/main/omnia.sh`` (theme_vars.OMNIA_RUN_TAGS), the
  product command a customer runs, e.g. ``("-r", "telemetry", "--tags", "precheck")``.

Within a stage, a test is skipped once an earlier test of the stage failed.

catalog_build (order 2000+): generated from the plan of the current run
(catalog_vars.catalog_test_cases), one stage per catalog.
"""

from typing import Any, Dict, List, Tuple

from .catalog_vars import CATALOG_PLAN, catalog_test_cases

_BS = "build_stream"
_IMG = "image_build_manager"
_TEL = "telemetry"
_SR = "orchestrator"
_ORCH = "orchestrator"

TEST_CASES = {
    # ---------------------------------------------- stage prepare_build_stream
    "build_stream_prepare_base_exec": {
        "id": "SVT_BUILD_STREAM_004", "order": 1010, "stage": "prepare_build_stream",
        "title": "Prepare base: ./omnia.sh --prepare-base (repo_manager, "
                 "image_build_manager, orchestrator)",
        "step": (_BS, ("prepare_base", "exec")),
    },
    "build_stream_prepare_base_verify": {
        "id": "SVT_BUILD_STREAM_005", "order": 1011, "stage": "prepare_build_stream",
        "title": "Prepare base: verification",
        "step": (_BS, ("prepare_base", "verify")),
    },
    "build_stream_precheck_exec": {
        "id": "SVT_BUILD_STREAM_006", "order": 1012, "stage": "prepare_build_stream",
        "title": "Precheck: build_stream.yml --tags precheck",
        "step": (_BS, ("precheck", "exec")),
    },
    "build_stream_precheck_verify": {
        "id": "SVT_BUILD_STREAM_007", "order": 1013, "stage": "prepare_build_stream",
        "title": "Precheck: verification",
        "step": (_BS, ("precheck", "verify")),
    },
    "build_stream_prepare_exec": {
        "id": "SVT_BUILD_STREAM_008", "order": 1014, "stage": "prepare_build_stream",
        "title": "Prepare BuildStream: build_stream.yml --tags prepare",
        "step": (_BS, ("prepare", "exec")),
    },
    "build_stream_prepare_verify": {
        "id": "SVT_BUILD_STREAM_009", "order": 1015, "stage": "prepare_build_stream",
        "title": "Prepare BuildStream: verification",
        "step": (_BS, ("prepare", "verify")),
    },
    "build_stream_execute_exec": {
        "id": "SVT_BUILD_STREAM_010", "order": 1016, "stage": "prepare_build_stream",
        "title": "Execute: build_stream.yml --tags execute (GitLab server, runner, project)",
        "step": (_BS, ("execute", "exec")),
    },
    "build_stream_gitlab_server_verify": {
        "id": "SVT_BUILD_STREAM_011", "order": 1017, "stage": "prepare_build_stream",
        "title": "Execute: GitLab server verification",
        "step": (_BS, ("execute", "verify", "--suite", "gitlab_server")),
    },
    "build_stream_gitlab_runner_verify": {
        "id": "SVT_BUILD_STREAM_012", "order": 1018, "stage": "prepare_build_stream",
        "title": "Execute: GitLab runner verification",
        "step": (_BS, ("execute", "verify", "--suite", "gitlab_runner")),
    },
    "build_stream_gitlab_project_verify": {
        "id": "SVT_BUILD_STREAM_013", "order": 1019, "stage": "prepare_build_stream",
        "title": "Execute: GitLab project verification",
        "step": (_BS, ("execute", "verify", "--suite", "gitlab_project")),
    },
    # ------------------------------------------------------ stage build_deploy
    # build_automatic + deploy_automatic in one FVT run: the deploy uses the
    # image the build made.
    "build_stream_build_deploy_verify": {
        "id": "SVT_BUILD_STREAM_014", "order": 1030, "stage": "build_deploy",
        "title": "Build and deploy: automatic build pipeline, then the deploy of its image",
        "step": (_BS, ("execute", "verify", "--marker", "automatic_execution")),
    },
    # ----------------------------------------------------------- stage cadence
    # The sanity set of the cadence suite: a new build first, then one cadence cycle
    # and the cadence pipeline (trigger, the seven stages, the records); the image is
    # handed to the automatic cleanup. The suite's other cases (disable / re-enable the
    # cadence live, the artifact checks) are not sanity and are not part of the SVT.
    "build_stream_cadence_verify": {
        "id": "SVT_BUILD_STREAM_015", "order": 1040, "stage": "cadence",
        "title": "Cadence: new build, cadence cycle and cadence pipeline",
        "step": (_BS, ("execute", "verify", "--suite", "cadence", "--marker", "sanity")),
    },
    # ------------------------------------------------- stage automatic_cleanup
    "build_stream_automatic_cleanup_verify": {
        "id": "SVT_BUILD_STREAM_016", "order": 1050, "stage": "automatic_cleanup",
        "title": "Automatic cleanup of the cadence image (S3, registry, NFS)",
        "step": (_BS, ("execute", "verify", "--suite", "auto_cleanup")),
    },

    # =========================================================================
    # THEME: slurm_reboot
    # =========================================================================

    # ---------------------------------------- stage reboot_cluster
    "slurm_reboot_ordered_reboot_verify": {
        "id": "SVT_SLURM_REBOOT_001", "order": 2010, "stage": "reboot_cluster",
        "title": "Ordered Slurm cluster shutdown and power-on",
        "step": (_SR, ("reboot", "verify", "--marker", "reboot+slurm")),
    },

    # ---------------------------------------- stage verify_slurm_services
    "slurm_reboot_slurm_membership_verify": {
        "id": "SVT_SLURM_REBOOT_010", "order": 2110, "stage": "verify_slurm_services",
        "title": "Verify Slurm membership after reboot",
        "step": (_SR, ("pxeboot", "verify", "--suite", "slurm_cluster",
                        "--marker", "non_disruptive")),
    },

    # ---------------------------------------- stage verify_slurm_jobs
    "slurm_reboot_ldap_jobs_verify": {
        "id": "SVT_SLURM_REBOOT_020", "order": 2210, "stage": "verify_slurm_jobs",
        "title": "Verify LDAP-owned Slurm jobs after reboot",
        "step": (_SR, ("pxeboot", "verify", "--suite", "slurm_ldap",
                        "--marker", "non_disruptive")),
    },
    "slurm_reboot_root_jobs_verify": {
        "id": "SVT_SLURM_REBOOT_021", "order": 2211, "stage": "verify_slurm_jobs",
        "title": "Verify root Slurm jobs after reboot",
        "step": (_SR, ("pxeboot", "verify", "--suite", "slurm_jobs")),
    },

    # ---------------------------------------- stage verify_gpu_jobs
    "slurm_reboot_gpu_verify": {
        "id": "SVT_SLURM_REBOOT_030", "order": 2310, "stage": "verify_gpu_jobs",
        "title": "Verify GPU inventory and job allocation after reboot",
        "step": (_SR, ("pxeboot", "verify", "--suite", "slurm_gpu")),
    },
    "slurm_reboot_dcgm_verify": {
        "id": "SVT_SLURM_REBOOT_031", "order": 2311, "stage": "verify_gpu_jobs",
        "title": "Verify DCGM integration after reboot",
        "step": (_SR, ("pxeboot", "verify", "--suite", "slurm_dcgm")),
    },

    # ---------------------------------------- stage verify_mpi_ipoib
    "slurm_reboot_openmpi_verify": {
        "id": "SVT_SLURM_REBOOT_040", "order": 2410, "stage": "verify_mpi_ipoib",
        "title": "Verify OpenMPI installation and job after reboot",
        "step": (_SR, ("pxeboot", "verify", "--suite", "slurm_openmpi")),
    },
    "slurm_reboot_infiniband_verify": {
        "id": "SVT_SLURM_REBOOT_041", "order": 2411, "stage": "verify_mpi_ipoib",
        "title": "Verify InfiniBand configuration and connectivity after reboot",
        "step": (_SR, ("pxeboot", "verify", "--suite", "slurm_infiniband")),
    },
    "slurm_reboot_ipoib_verify": {
        "id": "SVT_SLURM_REBOOT_042", "order": 2412, "stage": "verify_mpi_ipoib",
        "title": "Verify IPoIB network and peer mesh after reboot",
        "step": (_SR, ("pxeboot", "verify", "--suite", "ipoib_network")),
    },

    # =========================================================================
    # THEME: k8s_reboot
    # =========================================================================

    # ---------------------------------------- stage reboot_cluster
    "k8s_reboot_ordered_reboot_verify": {
        "id": "SVT_K8S_REBOOT_001", "order": 4010, "stage": "reboot_cluster",
        "title": "Ordered Kubernetes cluster shutdown and power-on",
        "step": (_SR, ("reboot", "verify", "--marker", "reboot+kubernetes")),
    },

    # ---------------------------------------- stage verify_k8s_cluster
    "k8s_reboot_nodes_verify": {
        "id": "SVT_K8S_REBOOT_010", "order": 4110, "stage": "verify_k8s_cluster",
        "title": "Verify Kubernetes node readiness after reboot",
        "step": (_ORCH, ("pxeboot", "verify", "--suite", "kubernetes_cluster")),
    },
    "k8s_reboot_etcd_verify": {
        "id": "SVT_K8S_REBOOT_011", "order": 4111, "stage": "verify_k8s_cluster",
        "title": "Verify Kubernetes etcd health after reboot",
        "step": (_ORCH, ("pxeboot", "verify", "--suite", "kubernetes_etcd")),
    },

    # ---------------------------------------- stage verify_k8s_storage
    "k8s_reboot_storage_verify": {
        "id": "SVT_K8S_REBOOT_020", "order": 4210, "stage": "verify_k8s_storage",
        "title": "Verify Kubernetes NFS and PowerScale storage after reboot",
        "step": (_ORCH, ("pxeboot", "verify", "--suite", "kubernetes_storage")),
    },

    # ---------------------------------------- stage verify_telemetry
    "k8s_reboot_telemetry_sinks_verify": {
        "id": "SVT_K8S_REBOOT_030", "order": 4310, "stage": "verify_telemetry",
        "title": "Verify telemetry sinks (Kafka, VictoriaMetrics, VictoriaLogs) after reboot",
        "step": ("telemetry", ("deploy", "verify", "--suite", "sinks",
                               "--marker", "sanity")),
    },
    "k8s_reboot_telemetry_sources_verify": {
        "id": "SVT_K8S_REBOOT_031", "order": 4311, "stage": "verify_telemetry",
        "title": "Verify telemetry sources (iDRAC, LDMS, OME, PowerScale, UFM, VAST) after reboot",
        "step": ("telemetry", ("deploy", "verify", "--suite", "sources",
                               "--marker", "sanity")),
    },
    "k8s_reboot_telemetry_kafka_local_storage_verify": {
        "id": "SVT_K8S_REBOOT_032", "order": 4312, "stage": "verify_telemetry",
        "title": "Verify Kafka local-storage PVCs and placement after reboot (ER-ORCH-011)",
        "step": ("telemetry", ("deploy_sinks", "verify", "--marker", "sanity")),
    },
    # ======================================================== theme observability
    # The cluster stages (prepare_base ... cluster_deploy) are skipped by default
    # (theme default_skip_stages): the theme runs on a deployed cluster.
    # ----------------------------------------------------------- stage prepare_base
    "observability_prepare_base_run": {
        "id": "SVT_OBSERVABILITY_001", "order": 2010, "stage": "prepare_base",
        "title": "Prepare base: ./omnia.sh --prepare-base",
        "run": ("--prepare-base",),
    },
    "observability_prepare_repo_manager_verify": {
        "id": "SVT_OBSERVABILITY_002", "order": 2011, "stage": "prepare_base",
        "title": "Prepare base: repo_manager prepare checks",
        "step": ("repo_manager", ("prepare", "verify", "--marker", "sanity")),
    },
    "observability_prepare_image_build_manager_verify": {
        "id": "SVT_OBSERVABILITY_003", "order": 2012, "stage": "prepare_base",
        "title": "Prepare base: image_build_manager prepare checks",
        "step": ("image_build_manager", ("prepare", "verify", "--marker", "sanity")),
    },
    "observability_prepare_orchestrator_verify": {
        "id": "SVT_OBSERVABILITY_004", "order": 2013, "stage": "prepare_base",
        "title": "Prepare base: orchestrator prepare checks",
        "step": ("orchestrator", ("prepare", "verify", "--marker", "sanity")),
    },
    # -------------------------------------------------------------- stage repo_sync
    "observability_repo_sync_run": {
        "id": "SVT_OBSERVABILITY_005", "order": 2020, "stage": "repo_sync",
        "title": "Repository sync: ./omnia.sh -r repo_manager --tags execute",
        "run": ("-r", "repo_manager", "--tags", "execute"),
    },
    "observability_repo_sync_verify": {
        "id": "SVT_OBSERVABILITY_006", "order": 2021, "stage": "repo_sync",
        "title": "Repository sync: repo_manager execute checks",
        "step": ("repo_manager", ("execute", "verify", "--marker", "sanity")),
    },
    # ------------------------------------------------------------ stage image_build
    "observability_image_build_run": {
        "id": "SVT_OBSERVABILITY_007", "order": 2030, "stage": "image_build",
        "title": "Image build: ./omnia.sh -r image_build_manager --tags build",
        "run": ("-r", "image_build_manager", "--tags", "build"),
    },
    "observability_image_build_verify": {
        "id": "SVT_OBSERVABILITY_008", "order": 2031, "stage": "image_build",
        "title": "Image build: image_build_manager build checks",
        "step": ("image_build_manager", ("build", "verify", "--marker", "sanity")),
    },
    # --------------------------------------------------------- stage cluster_deploy
    "observability_provision_run": {
        "id": "SVT_OBSERVABILITY_009", "order": 2040, "stage": "cluster_deploy",
        "title": "Cluster deploy: ./omnia.sh -r orchestrator --tags provision",
        "run": ("-r", "orchestrator", "--tags", "provision"),
    },
    "observability_provision_verify": {
        "id": "SVT_OBSERVABILITY_010", "order": 2041, "stage": "cluster_deploy",
        "title": "Cluster deploy: orchestrator provision checks",
        "step": ("orchestrator", ("provision", "verify", "--marker", "sanity")),
    },
    "observability_pxeboot_run": {
        "id": "SVT_OBSERVABILITY_011", "order": 2042, "stage": "cluster_deploy",
        "title": "Cluster deploy: ./omnia.sh -r orchestrator --tags pxeboot",
        "run": ("-r", "orchestrator", "--tags", "pxeboot"),
    },
    "observability_kubernetes_verify": {
        "id": "SVT_OBSERVABILITY_012", "order": 2043, "stage": "cluster_deploy",
        "title": "Cluster deploy: Kubernetes cluster checks",
        "step": ("orchestrator", ("pxeboot", "verify", "--suite", "kubernetes_cluster",
                                  "--marker", "sanity")),
    },
    "observability_slurm_verify": {
        "id": "SVT_OBSERVABILITY_013", "order": 2044, "stage": "cluster_deploy",
        "title": "Cluster deploy: Slurm cluster checks",
        "step": ("orchestrator", ("pxeboot", "verify", "--suite", "slurm_cluster",
                                  "--marker", "sanity")),
    },
    # ---------------------------------------------- stage observability_sfm_vm_only
    # First observability stage, skipped while configure_sfm is false: SFM must deliver its
    # metrics with only the VictoriaMetrics sink deployed. It leaves telemetry in that
    # reduced state; observability_cleanup and observability_deploy, next, bring up the
    # full telemetry. The cleanup keeps the telemetry output folder, so the external
    # Victoria export is generated again (new vminsert/vmselect addresses and CA) before
    # the SFM checks, which would otherwise reuse the old one.
    "observability_sfm_vm_only_cleanup_run": {
        "id": "SVT_OBSERVABILITY_032", "order": 2045, "stage": "observability_sfm_vm_only",
        "title": "SFM, VictoriaMetrics only: ./omnia.sh -r telemetry --tags cleanup "
                 "-e cleanup_credentials=false",
        "run": ("-r", _TEL, "--tags", "cleanup", "-e", "cleanup_credentials=false"),
    },
    "observability_sfm_vm_only_sinks_run": {
        "id": "SVT_OBSERVABILITY_033", "order": 2046, "stage": "observability_sfm_vm_only",
        "title": "SFM, VictoriaMetrics only: ./omnia.sh -r telemetry --tags deploy_sinks "
                 "-e victoria_metrics",
        "run": ("-r", _TEL, "--tags", "deploy_sinks", "-e", "victoria_metrics"),
    },
    "observability_sfm_vm_only_export_run": {
        "id": "SVT_OBSERVABILITY_034", "order": 2047, "stage": "observability_sfm_vm_only",
        "title": "SFM, VictoriaMetrics only: ./omnia.sh -r telemetry --tags external_victoria",
        "run": ("-r", _TEL, "--tags", "external_victoria"),
    },
    "observability_sfm_vm_only_verify": {
        "id": "SVT_OBSERVABILITY_035", "order": 2048, "stage": "observability_sfm_vm_only",
        "title": "SFM, VictoriaMetrics only: SFM metrics in VictoriaMetrics",
        "step": (_TEL, ("deploy", "verify", "--suite", "sources", "--marker", "sfm")),
    },
    # -------------------------------------------------- stage observability_cleanup
    # All telemetry sources and sinks deployed before (by an earlier run or by
    # observability_sfm_vm_only); hard, always runs. Credentials are kept.
    "observability_cleanup_run": {
        "id": "SVT_OBSERVABILITY_014", "order": 2050, "stage": "observability_cleanup",
        "title": "Cleanup: ./omnia.sh -r telemetry --tags cleanup -e cleanup_credentials=false",
        "run": ("-r", _TEL, "--tags", "cleanup", "-e", "cleanup_credentials=false"),
    },
    # ------------------------------------------------- stage observability_precheck
    "observability_precheck_run": {
        "id": "SVT_OBSERVABILITY_018", "order": 2060, "stage": "observability_precheck",
        "title": "Precheck: ./omnia.sh -r telemetry --tags precheck",
        "run": ("-r", _TEL, "--tags", "precheck"),
    },
    "observability_validate_run": {
        "id": "SVT_OBSERVABILITY_020", "order": 2062, "stage": "observability_precheck",
        "title": "Validate: ./omnia.sh -r telemetry --tags validate",
        "run": ("-r", _TEL, "--tags", "validate"),
    },
    "observability_validate_verify": {
        "id": "SVT_OBSERVABILITY_021", "order": 2063, "stage": "observability_precheck",
        "title": "Validate: telemetry_config.yml valid",
        "step": (_TEL, ("validate", "verify")),
    },
    # --------------------------------------------------- stage observability_deploy
    "observability_deploy_run": {
        "id": "SVT_OBSERVABILITY_022", "order": 2070, "stage": "observability_deploy",
        "title": "Deploy: ./omnia.sh -r telemetry (enabled sources and sinks)",
        "run": ("-r", _TEL),
    },
    # ---------------------------------------------------- stage observability_idrac
    # Every iDRAC check of the FVT (pods, containers, service, MySQL, receiver, Kafka,
    # VictoriaMetrics, install-mode deployment), as fvt_telemetry verify runs them.
    "observability_idrac_verify": {
        "id": "SVT_OBSERVABILITY_024", "order": 2080, "stage": "observability_idrac",
        "title": "iDRAC: pods, containers, MySQL, receiver, Kafka, VictoriaMetrics",
        "step": (_TEL, ("deploy", "verify", "--suite", "sources", "--marker", "idrac")),
    },
    # ----------------------------------------------------- stage observability_ldms
    # Every LDMS check of the FVT (aggregator, store, bridge, samplers, Kafka,
    # VictoriaMetrics).
    "observability_ldms_verify": {
        "id": "SVT_OBSERVABILITY_026", "order": 2090, "stage": "observability_ldms",
        "title": "LDMS: aggregator, store, bridge, samplers, Kafka, VictoriaMetrics",
        "step": (_TEL, ("deploy", "verify", "--suite", "sources", "--marker", "ldms")),
    },
    # The PowerScale, OME, UFM and SFM stages are not toggled: they run whenever their source
    # is on (user_inputs.yml telemetry). Like observability_idrac and
    # observability_ldms, each is skipped while its source is off (theme source_stages;
    # SFM: configure_sfm). Within a stage, a check whose channel (metrics or logs) is off
    # is skipped by the FVT. A live source needs its external appliance.
    # ----------------------------------------------- stage observability_powerscale
    # Every PowerScale check of the FVT source suite (CSM Metrics, OTEL Collector, CSI
    # driver and volume exporter, metrics, syslog and logs, install-mode deployment).
    "observability_powerscale_verify": {
        "id": "SVT_OBSERVABILITY_028", "order": 2100, "stage": "observability_powerscale",
        "title": "PowerScale: CSM Metrics, OTEL Collector, CSI exporter, VictoriaMetrics, "
                 "VictoriaLogs",
        "step": (_TEL, ("deploy", "verify", "--suite", "sources", "--marker", "powerscale")),
    },
    # ------------------------------------------------------ stage observability_ome
    # Every OME check (bridge, KafkaUser; with configure_ome: mTLS, forwarder, Kafka,
    # VictoriaMetrics, VictoriaLogs). Needs ome_ip and the OME test credentials.
    "observability_ome_verify": {
        "id": "SVT_OBSERVABILITY_029", "order": 2110, "stage": "observability_ome",
        "title": "OME: Vector-OME bridge, KafkaUser, forwarder, Kafka, VictoriaMetrics, "
                 "VictoriaLogs",
        "step": (_TEL, ("deploy", "verify", "--suite", "sources", "--marker", "ome")),
    },
    # ------------------------------------------------------ stage observability_ufm
    "observability_ufm_verify": {
        "id": "SVT_OBSERVABILITY_030", "order": 2120, "stage": "observability_ufm",
        "title": "UFM: external service, VMServiceScrape, credentials, VictoriaMetrics",
        "step": (_TEL, ("deploy", "verify", "--suite", "sources", "--marker", "ufm")),
    },
    # ------------------------------------------------------ stage observability_sfm
    # Every SFM check (with configure_sfm: switch path, Remote Write, metrics). Configures
    # the SFM appliance; needs sfm_api_ip, sfm_ssh_ip and the SFM test credentials.
    "observability_sfm_verify": {
        "id": "SVT_OBSERVABILITY_031", "order": 2130, "stage": "observability_sfm",
        "title": "SFM: VictoriaMetrics services, switch path, Remote Write, VictoriaMetrics",
        "step": (_TEL, ("deploy", "verify", "--suite", "sources", "--marker", "sfm")),
    },
    # ============================================================ theme cluster_lifecycle
    # Discovery: run the selected mechanism (ome/omrs/magellan), then verify
    # the mapping, XNAME column, status and mechanism-specific outputs.
    # Runs before SVT_CLUSTER_LIFECYCLE_014 (use_discovery_mapping), which
    # copies the mapping to the orchestrator input.
    "cluster_lifecycle_discovery_exec": {
        "id": "SVT_CLUSTER_LIFECYCLE_019", "order": 3001, "stage": "deploy_slurm_cluster",
        "title": "Discovery: execute the selected mechanism "
                 "(ome, omrs or magellan)",
        "step": ("discovery", ("execute", "exec")),
        "skip_unless": "use_discovery_mapping",
    },
    "cluster_lifecycle_discovery_verify": {
        "id": "SVT_CLUSTER_LIFECYCLE_020", "order": 3002, "stage": "deploy_slurm_cluster",
        "title": "Discovery: verify mapping, XNAME, status and "
                 "mechanism-specific outputs",
        "step": ("discovery", ("execute", "verify")),
        "skip_unless": "use_discovery_mapping",
    },
    # When use_discovery_mapping=true in the theme's test_config, the
    # orchestrator's pxe_mapping_file.csv is replaced with the latest
    # timestamped bmc_pxe_mapping_file_<ts>.csv from the discovery output.
    # When use_discovery_mapping=false (default), this test is a no-op.
    "cluster_lifecycle_use_discovery_mapping": {
        "id": "SVT_CLUSTER_LIFECYCLE_014", "order": 3005, "stage": "deploy_slurm_cluster",
        "title": "Discovery mapping: copy the latest discovery PXE mapping to orchestrator "
                 "input (use_discovery_mapping=true) or skip (use_discovery_mapping=false)",
        "step": ("svt", ("pxe_use_discovery_mapping",)),
    },
    # deploy_slurm_cluster -------------------------------------------
    "cluster_lifecycle_precheck_exec": {
        "id": "SVT_CLUSTER_LIFECYCLE_001", "order": 3010, "stage": "deploy_slurm_cluster",
        "title": "Orchestrator precheck",
        "step": (_ORCH, ("precheck", "exec")),
    },
    "cluster_lifecycle_precheck_verify": {
        "id": "SVT_CLUSTER_LIFECYCLE_002", "order": 3011, "stage": "deploy_slurm_cluster",
        "title": "Orchestrator precheck: verification",
        "step": (_ORCH, ("precheck", "verify")),
    },
    "cluster_lifecycle_prepare_exec": {
        "id": "SVT_CLUSTER_LIFECYCLE_003", "order": 3012, "stage": "deploy_slurm_cluster",
        "title": "Orchestrator prepare",
        "step": (_ORCH, ("prepare", "exec")),
    },
    "cluster_lifecycle_prepare_verify": {
        "id": "SVT_CLUSTER_LIFECYCLE_004", "order": 3013, "stage": "deploy_slurm_cluster",
        "title": "Orchestrator prepare: verification",
        "step": (_ORCH, ("prepare", "verify")),
    },
    "cluster_lifecycle_provision_exec": {
        "id": "SVT_CLUSTER_LIFECYCLE_005", "order": 3014, "stage": "deploy_slurm_cluster",
        "title": "Orchestrator provision",
        "step": (_ORCH, ("provision", "exec")),
    },
    "cluster_lifecycle_provision_verify": {
        "id": "SVT_CLUSTER_LIFECYCLE_006", "order": 3015, "stage": "deploy_slurm_cluster",
        "title": "Orchestrator provision: verification",
        "step": (_ORCH, ("provision", "verify")),
    },
    "cluster_lifecycle_pxeboot_exec": {
        "id": "SVT_CLUSTER_LIFECYCLE_007", "order": 3016, "stage": "deploy_slurm_cluster",
        "title": "Orchestrator PXE boot",
        "step": (_ORCH, ("pxeboot", "exec")),
    },
    "cluster_lifecycle_pxeboot_verify": {
        "id": "SVT_CLUSTER_LIFECYCLE_008", "order": 3017, "stage": "deploy_slurm_cluster",
        "title": "PXE boot: connectivity and cloud-init",
        "step": (_ORCH, ("pxeboot", "verify", "--suite", "connectivity")),
    },
    # slurm cluster verification (part of deploy_slurm_cluster) ------
    "cluster_lifecycle_slurm_cluster_verify": {
        "id": "SVT_CLUSTER_LIFECYCLE_009", "order": 3030, "stage": "deploy_slurm_cluster",
        "title": "Slurm cluster membership, services and scheduler",
        "step": (_ORCH, ("pxeboot", "verify", "--suite", "slurm_cluster")),
    },
    # slurm_jobs ----------------------------------------------------
    "cluster_lifecycle_slurm_jobs_verify": {
        "id": "SVT_CLUSTER_LIFECYCLE_010", "order": 3040, "stage": "slurm_jobs",
        "title": "Slurm job submission (control, login, compiler, concurrent)",
        "step": (_ORCH, ("pxeboot", "verify", "--suite", "slurm_jobs")),
    },
    "cluster_lifecycle_ipoib_verify": {
        "id": "SVT_CLUSTER_LIFECYCLE_011", "order": 3041, "stage": "slurm_jobs",
        "title": "Slurm jobs over IPoIB (IPv4/IPv6/dual-stack traffic path)",
        "step": (_ORCH, ("pxeboot", "verify", "--suite", "ipoib_network")),
    },
    # slurm_node_remove ----------------------------------------------
    "cluster_lifecycle_slurm_node_remove": {
        "id": "SVT_CLUSTER_LIFECYCLE_012", "order": 3050, "stage": "slurm_node_remove",
        "title": "Delete a Slurm compute node",
        "step": (_ORCH, ("pxeboot", "verify", "--suite", "slurm_lifecycle",
                         "--marker", "node_lifecycle+node_remove")),
    },
    "cluster_lifecycle_slurm_node_add": {
        "id": "SVT_CLUSTER_LIFECYCLE_013", "order": 3051, "stage": "slurm_node_add",
        "title": "Add a Slurm compute node",
        "step": (_ORCH, ("pxeboot", "verify", "--suite", "slurm_lifecycle",
                         "--marker", "node_lifecycle+node_add")),
    },
    # ============================================================ Kubernetes stream
    # deploy_k8s_cluster ----------------------------------------------
    "cluster_lifecycle_k8s_cluster_verify": {
        "id": "SVT_CLUSTER_LIFECYCLE_015", "order": 3060, "stage": "deploy_k8s_cluster",
        "title": "Kubernetes cluster health (membership, services, control plane, etcd, storage)",
        "step": (_ORCH, ("pxeboot", "verify", "--suite", "kubernetes_cluster")),
    },
    # k8s_telemetry ---------------------------------------------------
    "cluster_lifecycle_k8s_telemetry": {
        "id": "SVT_CLUSTER_LIFECYCLE_016", "order": 3070, "stage": "k8s_telemetry",
        "title": "Telemetry deploy and verify (offline / Pulp)",
        "step": (_TEL, ("deploy", "exec")),
    },
    "cluster_lifecycle_k8s_telemetry_sinks_verify": {
        "id": "SVT_CLUSTER_LIFECYCLE_018", "order": 3071, "stage": "k8s_telemetry",
        "title": "Telemetry deploy_sinks: Kafka local-storage sanity checks (ER-ORCH-011)",
        "step": (_TEL, ("deploy_sinks", "verify", "--marker", "sanity")),
    },
    # k8s_token_renew -------------------------------------------------
    "cluster_lifecycle_k8s_token_renew": {
        "id": "SVT_CLUSTER_LIFECYCLE_017", "order": 3090, "stage": "k8s_token_renew",
        "title": "Renew Kubernetes bootstrap tokens",
        "step": (_ORCH, ("pxeboot", "verify", "--suite", "kubernetes_cluster",
                         "--marker", "token_renew")),
    },
    # =========================================================================
    # THEME: cluster_lifecycle — Flexible Group Lifecycle (BR-21709)
    # =========================================================================
    # fg_lifecycle: sequential chain — add pipeline, cross-domain verification,
    # manage operations (configure, override, remove). A failure correctly
    # skips the later tests (they need what it set up).

    # ---- Run: manage-functional-group add ----
    "cluster_lifecycle_fg_add_run": {
        "id": "SVT_CLUSTER_LIFECYCLE_030", "order": 3100, "stage": "fg_lifecycle",
        "title": "Flexible group add: ./omnia.sh -r orchestrator "
                 "--tags manage-functional-group (TC-001 run)",
        "run": ("-r", "orchestrator", "--tags", "manage-functional-group"),
    },
    # ---- Verify: post-add cross-domain state (TC-001 to TC-007) ----
    "cluster_lifecycle_fg_lifecycle_verify": {
        "id": "SVT_CLUSTER_LIFECYCLE_031", "order": 3101, "stage": "fg_lifecycle",
        "title": "Flexible group lifecycle: E2E add pipeline, config routing, "
                 "IBM image contract, hybrid coexistence and predefined "
                 "regression (TC-001, TC-003, TC-004, TC-006, TC-007)",
        "step": (_ORCH, ("pxeboot", "verify", "--suite", "flexible_groups",
                         "--marker", "fg_lifecycle")),
    },
    "cluster_lifecycle_fg_discovery_handoff_verify": {
        "id": "SVT_CLUSTER_LIFECYCLE_032", "order": 3102, "stage": "fg_lifecycle",
        "title": "Discovery-to-Orchestrator mapping handoff: fg_ identity "
                 "preserved across domain boundary (TC-002)",
        "step": ("discovery", ("execute", "verify", "--marker", "fg_handoff")),
    },
    "cluster_lifecycle_fg_utils_collection_verify": {
        "id": "SVT_CLUSTER_LIFECYCLE_033", "order": 3103, "stage": "fg_lifecycle",
        "title": "Utils log collection: fg_ group names accepted, role-prefix "
                 "routing, graceful unreachable handling (TC-005)",
        "step": ("utils", ("collect", "verify", "--marker", "fg_log_collection")),
    },
    # ---- Verify: manage playbook contracts (TC-008 to TC-010) ----
    "cluster_lifecycle_fg_manage_verify": {
        "id": "SVT_CLUSTER_LIFECYCLE_034", "order": 3110, "stage": "fg_lifecycle",
        "title": "Flexible group manage playbook contract: configure, "
                 "image override and remove (TC-008, TC-009, TC-010)",
        "step": (_ORCH, ("pxeboot", "verify", "--suite", "flexible_groups",
                         "--marker", "fg_manage")),
    },

    # =========================================================================
    # THEME: cluster_lifecycle — Flexible Group Environment Matrix (BR-21709)
    # =========================================================================
    # fg_environment_matrix: verification of the deployment running now and the
    # release matrix. The stage is optional; enable it to run it.
    # SVT_035 evaluates only the combination and architecture that is deployed
    # (measured live, on the build that produced the images).
    "cluster_lifecycle_fg_environment_verify": {
        "id": "SVT_CLUSTER_LIFECYCLE_035", "order": 3300, "stage": "fg_environment_matrix",
        "title": "Flexible group live deployment cell: the deployed combination and "
                 "architecture evaluated on the candidate build (TC-011)",
        "step": (_ORCH, ("pxeboot", "verify", "--suite", "flexible_groups",
                         "--marker", "fg_environment")),
        "env": {"OMNIA_RELEASE_GATE": "true"},
    },
    # SVT_036 is the release matrix: every combination (pure, mixed, hybrid) on
    # both architectures on one build, plus the release-gate and pipeline
    # evidence. It needs the aarch64 environment, so it is skipped without it.
    "cluster_lifecycle_fg_release_matrix_verify": {
        "id": "SVT_CLUSTER_LIFECYCLE_036", "order": 3310, "stage": "fg_environment_matrix",
        "title": "Flexible group release matrix: all combinations x architectures on "
                 "one build, release-gate and pipeline evidence (TC-011, TC-013)",
        "skip_unless": "enable_fg_aarch64",
        "step": (_ORCH, ("pxeboot", "verify", "--suite", "flexible_groups",
                         "--marker", "fg_release_matrix")),
    },

    # ============================================================ theme external_contract
    # Phase 1 — image_build_manager stage
    "external_contract_remote_exec": {
        "id": "SVT_EXTERNAL_CONTRACT_001", "order": 4000, "stage": "image_build_manager",
        "title": "Remote: run repo_manager on OIM1, fetch contract and certificate",
        "step": (_IMG, ("validate", "exec", "--suite", "contract_remote")),
        "env": {name: "" for name in (
            "SVT_EXTERNAL_OIM_IP", "SVT_EXTERNAL_OIM_USER", "SVT_EXTERNAL_OIM_SSH_PORT",
            "SVT_EXTERNAL_OMNIA_PATH", "SVT_EXTERNAL_PROJECT_NAME",
            "SVT_EXTERNAL_OIM_KNOWN_HOSTS", "SVT_EXTERNAL_OIM_SKIP_HOST_KEY")},
    },
    "external_contract_prepare_exec": {
        "id": "SVT_EXTERNAL_CONTRACT_002", "order": 4010, "stage": "image_build_manager",
        "title": "Prepare: image_build_manager --tags prepare (registry and MinIO)",
        "step": (_IMG, ("prepare", "exec")),
    },
    "external_contract_prepare_verify": {
        "id": "SVT_EXTERNAL_CONTRACT_003", "order": 4011, "stage": "image_build_manager",
        "title": "Prepare: verification (registry, MinIO, S3 connectivity)",
        "step": (_IMG, ("prepare", "verify")),
    },
    "external_contract_validate_verify": {
        "id": "SVT_EXTERNAL_CONTRACT_004", "order": 4020, "stage": "image_build_manager",
        "title": "Contract verification: schema, semantic, parse, extensibility (20 tests)",
        "step": (_IMG, ("validate", "verify", "--suite", "contract")),
    },
    "external_contract_build_exec": {
        "id": "SVT_EXTERNAL_CONTRACT_005", "order": 4030, "stage": "image_build_manager",
        "title": "Contract build: build images on OIM2 using fetched contract, "
                 "plus negative controls",
        "step": (_IMG, ("validate", "exec", "--suite", "contract")),
        # A missing contract fails (not skips) here: contract_remote must have fetched it.
        "env": {"REQUIRE_LIVE_REPO_STATUS": "1"},
    },
    # Phase 2 — cleanup stage. "always": runs even after an earlier step in this stage failed.
    "external_contract_cleanup_remote": {
        "id": "SVT_EXTERNAL_CONTRACT_006", "order": 4040, "stage": "cleanup",
        "title": "Phase 2: clean image_build_manager and repo_manager on OIM1, verify removal",
        "step": (_IMG, ("validate", "exec", "--suite", "contract_cleanup")),
        # A missing OIM1 setting fails (not skips): the cleanup must not pass without OIM1.
        "env": {"REQUIRE_EXTERNAL_OIM": "1"},
        "always": True,
    },
    "external_contract_cleanup_local_exec": {
        "id": "SVT_EXTERNAL_CONTRACT_007", "order": 4041, "stage": "cleanup",
        "title": "Phase 2: clean image_build_manager on OIM2 (--tags cleanup)",
        "step": (_IMG, ("cleanup", "exec")),
        "always": True,
    },
    "external_contract_cleanup_local_verify": {
        "id": "SVT_EXTERNAL_CONTRACT_008", "order": 4042, "stage": "cleanup",
        "title": "Phase 2: verify the OIM2 cleanup (containers, services, S3, build_status)",
        "step": (_IMG, ("cleanup", "verify")),
        "always": True,
    },
    # Phase 3 — orchestrator stage
    "external_contract_orch_remote_exec": {
        "id": "SVT_EXTERNAL_CONTRACT_009", "order": 4050, "stage": "orchestrator",
        "title": "Phase 3: run repo_manager and image_build_manager on OIM1, fetch contracts, configure orchestrator",
        "step": (_ORCH, ("validate", "exec", "--suite", "contract_external")),
        # A missing OIM1 setting or password fails (not skips): later steps need the contracts.
        "env": {"REQUIRE_EXTERNAL_OIM": "1"},
    },
    "external_contract_orch_prepare_exec": {
        "id": "SVT_EXTERNAL_CONTRACT_010", "order": 4058, "stage": "orchestrator",
        "title": "Phase 3: image_build_manager --tags prepare on OIM2 (registry and MinIO)",
        "step": (_IMG, ("prepare", "exec")),
    },
    "external_contract_orch_prepare_verify": {
        "id": "SVT_EXTERNAL_CONTRACT_011", "order": 4059, "stage": "orchestrator",
        "title": "Phase 3: prepare verification on OIM2 (registry, MinIO, S3)",
        "step": (_IMG, ("prepare", "verify")),
    },
    "external_contract_orch_precheck_exec": {
        "id": "SVT_EXTERNAL_CONTRACT_012", "order": 4060, "stage": "orchestrator",
        "title": "Phase 3: orchestrator precheck on OIM2",
        "step": (_ORCH, ("precheck", "exec")),
    },
    "external_contract_orch_precheck_verify": {
        "id": "SVT_EXTERNAL_CONTRACT_013", "order": 4061, "stage": "orchestrator",
        "title": "Phase 3: orchestrator precheck verification",
        "step": (_ORCH, ("precheck", "verify")),
    },
    "external_contract_orch_deploy_exec": {
        "id": "SVT_EXTERNAL_CONTRACT_014", "order": 4070, "stage": "orchestrator",
        "title": "Phase 3: orchestrator provision on OIM2 with external contracts",
        "run": ("-r", "orchestrator", "--tags", "provision"),
    },
    "external_contract_orch_pxeboot_exec": {
        "id": "SVT_EXTERNAL_CONTRACT_015", "order": 4071, "stage": "orchestrator",
        "title": "Phase 3: PXE boot nodes provisioned by orchestrator",
        "run": ("-r", "orchestrator", "--tags", "pxeboot"),
    },
    "external_contract_orch_verify": {
        "id": "SVT_EXTERNAL_CONTRACT_016", "order": 4080, "stage": "orchestrator",
        "title": "Phase 3: verify provisioned cluster health",
        "step": (_ORCH, ("pxeboot", "verify")),
    },
    # Phase 4a — cleanup_pre_telemetry stage. "always": runs even after an earlier step failed.
    "external_contract_telemetry_cleanup_remote": {
        "id": "SVT_EXTERNAL_CONTRACT_017", "order": 4090, "stage": "cleanup_pre_telemetry",
        "title": "Phase 4a: clean image_build_manager and repo_manager on OIM1, verify removal",
        "step": (_IMG, ("validate", "exec", "--suite", "contract_cleanup")),
        "env": {"REQUIRE_EXTERNAL_OIM": "1"},
        "always": True,
    },
    "external_contract_telemetry_cleanup_orch_exec": {
        "id": "SVT_EXTERNAL_CONTRACT_018", "order": 4091, "stage": "cleanup_pre_telemetry",
        "title": "Phase 4a: clean orchestrator on OIM2",
        "step": (_ORCH, ("cleanup", "exec")),
        "always": True,
    },
    "external_contract_telemetry_cleanup_local_exec": {
        "id": "SVT_EXTERNAL_CONTRACT_019", "order": 4092, "stage": "cleanup_pre_telemetry",
        "title": "Phase 4a: clean image_build_manager on OIM2",
        "step": (_IMG, ("cleanup", "exec")),
        "always": True,
    },
    "external_contract_telemetry_cleanup_local_verify": {
        "id": "SVT_EXTERNAL_CONTRACT_020", "order": 4093, "stage": "cleanup_pre_telemetry",
        "title": "Phase 4a: verify OIM2 cleanup (containers, services, S3, build_status)",
        "step": (_IMG, ("cleanup", "verify")),
        "always": True,
    },
    # Phase 4b — telemetry stage
    "external_contract_telemetry_remote_exec": {
        "id": "SVT_EXTERNAL_CONTRACT_021", "order": 4100, "stage": "telemetry",
        "title": "Phase 4b: run repo_manager, image_build_manager and orchestrator on OIM1",
        "step": (_TEL, ("validate", "exec", "--suite", "contract_telemetry")),
        "env": {name: "" for name in (
            "SVT_EXTERNAL_OIM_IP", "SVT_EXTERNAL_OIM_USER", "SVT_EXTERNAL_OIM_SSH_PORT",
            "SVT_EXTERNAL_OMNIA_PATH", "SVT_EXTERNAL_PROJECT_NAME",
            "SVT_EXTERNAL_OIM_KNOWN_HOSTS", "SVT_EXTERNAL_OIM_SKIP_HOST_KEY",
            "SVT_NODE_PASSWORD", "SVT_SSH_KEY_PATH", "SVT_REPO_URL")},
    },
    "external_contract_telemetry_precheck": {
        "id": "SVT_EXTERNAL_CONTRACT_022", "order": 4101, "stage": "telemetry",
        "title": "Phase 4b: telemetry precheck on OIM2",
        "run": ("-r", "telemetry", "--tags", "precheck"),
    },
    "external_contract_telemetry_validate": {
        "id": "SVT_EXTERNAL_CONTRACT_023", "order": 4102, "stage": "telemetry",
        "title": "Phase 4b: telemetry validate on OIM2",
        "run": ("-r", "telemetry", "--tags", "validate"),
    },
    "external_contract_telemetry_deploy": {
        "id": "SVT_EXTERNAL_CONTRACT_024", "order": 4103, "stage": "telemetry",
        "title": "Phase 4b: deploy telemetry on OIM2 (all sinks and sources)",
        "run": ("-r", "telemetry"),
    },
    "external_contract_telemetry_verify": {
        "id": "SVT_EXTERNAL_CONTRACT_025", "order": 4104, "stage": "telemetry",
        "title": "Phase 4b: verify telemetry deployment (sinks, pods, services)",
        "step": (_TEL, ("deploy", "verify")),
    },
}

# =========================================================================
# THEME: discovery_mechanism_selection  (TEST-DISC-MECH-SEL v2.2.0)
# =========================================================================
# One block per plan test case (TC-001 .. TC-011) plus the section 1.4 preflight. Every
# step is one FVT step, one omnia.sh run or one local assertion of selection_func.py.
# "skip_unless" names a bool of the theme's test_config: a skipped case is "not evidenced"
# (plan 5.2). Each stage ends with an "always" step that puts the lab inputs back.
_DISC = "discovery"
_SEL = "discovery_mechanism_selection"
_EXEC = (_DISC, ("execute", "exec"))
_VERIFY = (_DISC, ("execute", "verify"))
_VERIFY_MAGELLAN = _VERIFY  # the selected mechanism chooses the Magellan tests (no magellan marker)
_STAGE = ("svt", ("pxe_use_discovery_mapping_nodes",))
_PRECHECK = (_ORCH, ("precheck", "exec"))
_PRECHECK_VERIFY = (_ORCH, ("precheck", "verify", "--suite", "inputs"))
_PREPARE = (_ORCH, ("prepare", "exec"))
_PREPARE_VERIFY = (_ORCH, ("prepare", "verify", "--suite", "openchami"))
_PROVISION = (_ORCH, ("provision", "exec"))
_PXEBOOT = (_ORCH, ("pxeboot", "exec"))
_PXEBOOT_VERIFY = (_ORCH, ("pxeboot", "verify"))
_PROVISION_VERIFY = (_ORCH, ("provision", "verify", "--suite", "openchami"))
_DUPLICATE_RE = r"Duplicate XNAME values found in PXE mapping file: x\d+c\d+s\d+b\d+n0"
_ANY_FAILURE_RE = r"(?s).+"
_DMS: List[Tuple[str, str, str, Dict[str, Any]]] = []


def _local(action: str, *args: str) -> Dict[str, Any]:
    return {"step": ("svt", (action, *args))}


def _case(stage: str, name: str, title: str, spec: Dict[str, Any], gate: str = "") -> None:
    """Append one SVT case (its id and order follow the call order)."""
    _DMS.append((stage, name, title, {**spec, **({"skip_unless": gate} if gate else {})}))


def _restore(stage: str, gate: str = "") -> None:
    _case(stage, f"{stage}_restore", "Restore the lab inputs changed by this stage",
          {**_local("disc_restore_inputs"), "always": True}, gate)


def _handoff(stage: str, prefix: str, tc: str, mech: str, label: str, gate: str, *,
             inventory: str = "", xname: Tuple[str, ...] = (), marker: bool = False) -> None:
    """Discovery with ``mech``, status/header/secret checks, staging and Orchestrator validation."""
    _case(stage, f"{prefix}_set", f"{tc}: select discovery_mechanism={label}",
          _local("pxe_set_discovery_mechanism", mech), gate)
    if inventory:
        _case(stage, f"{prefix}_inventory", f"{tc}: admin_inventory.csv ({inventory})",
              _local("disc_prepare_inventory", inventory), gate)
    _case(stage, f"{prefix}_exec", f"{tc}: run Discovery with {label}", {"step": _EXEC}, gate)
    _case(stage, f"{prefix}_verify", f"{tc}: Discovery output verification",
          {"step": _VERIFY_MAGELLAN if marker else _VERIFY}, gate)
    _case(stage, f"{prefix}_status", f"{tc}: status records {label} and success",
          _local("disc_check_status", mech, "success"), gate)
    _case(stage, f"{prefix}_header", f"{tc}: header is the canonical one plus XNAME (FR-5.1)",
          _local("disc_check_header"), gate)
    if xname:
        _case(stage, f"{prefix}_xname", f"{tc}: XNAME values ({' '.join(xname)})",
              _local("disc_check_xname", *xname), gate)
    _case(stage, f"{prefix}_secrets", f"{tc}: no credentials or tokens in logs or status",
          _local("disc_check_no_secrets"), gate)
    _case(stage, f"{prefix}_prompt", f"{tc}: no credential prompt occurred",
          _local("svt_assert_no_prompt", f"{prefix}_exec"), gate)
    _case(stage, f"{prefix}_stage", f"{tc}: stage the mapping to the Orchestrator",
          {"step": _STAGE}, gate)
    _case(stage, f"{prefix}_validate", f"{tc}: Orchestrator validation of the staged mapping",
          {"step": _PRECHECK}, gate)
    _case(stage, f"{prefix}_inputs", f"{tc}: Orchestrator accepts the mapping inputs",
          {"step": _PRECHECK_VERIFY}, gate)
    _case(stage, f"{prefix}_evidence", f"{tc}: collect evidence",
          _local("svt_collect_evidence", prefix), gate)


def _registration(stage: str, prefix: str, tc: str, what: str,
                  gate: str = "registration_enabled") -> None:
    """Deploy the Orchestrator (prepare), register the nodes (provision), check the SMD records.

    The run deploys OpenCHAMI itself and needs an empty identity store (plan TC-005);
    the nodes are booted by the separate ``pxe_boot`` stage.
    """
    _case(stage, f"{prefix}_prepare", f"{tc}: Orchestrator prepare (deploys OpenCHAMI: SMD, BSS, "
          "CoreDHCP, CoreDNS)", {"step": _PREPARE}, gate)
    _case(stage, f"{prefix}_prepare_ok", f"{tc}: OpenCHAMI is deployed and healthy",
          {"step": _PREPARE_VERIFY}, gate)
    _case(stage, f"{prefix}_register", f"{tc}: Orchestrator node registration ({what})",
          {"step": _PROVISION}, gate)
    _case(stage, f"{prefix}_smd", f"{tc}: SMD node records show the XNAMEs ({what})",
          {"step": _PROVISION_VERIFY}, gate)
    _case(stage, f"{prefix}_baseline", f"{tc}: the registered state is the restore point of "
          "this stage", _local("orch_rebaseline"), gate)
    _case(stage, f"{prefix}_registered_evidence", f"{tc}: collect the registered state",
          _local("svt_collect_evidence", f"{prefix}_registered"), gate)


# ---- preflight: plan 1.4, the dependencies to verify before testing
_case("preflight", "preflight_build", "Preflight: record the commit of the build under test",
      _local("disc_record_build"))
_case("preflight", "preflight_xname", "Preflight: the build's Orchestrator accepts XNAMEs, "
      "allocates 2,000 sequential ones and rejects duplicates", _local("disc_preflight_xname"))

# ---- Tier 1
_handoff("handoff_ome", "ome", "TC-001", "ome", "ome", "ome_available")
_restore("handoff_ome", "ome_available")
_case("handoff_omrs", "omrs_real", "TC-002: only a real OMRS counts (a mock is not evidenced)",
      _local("svt_evidence_gate", "omrs"), "omrs_available")
_handoff("handoff_omrs", "omrs", "TC-002", "omrs", "omrs", "omrs_available")
_registration("handoff_omrs", "omrs_smd", "TC-002 (extended)", "OMRS nodes, sequential XNAMEs",
              "omrs_registration_enabled")
_restore("handoff_omrs", "omrs_available")
_handoff("handoff_idrac", "idrac", "TC-003", "magellan", "idrac", "idrac_available",
         inventory="location", xname=("populated",), marker=True)
_restore("handoff_idrac", "idrac_available")
for _prefix, _mech, _label in (("switch_ome", "ome", "ome"), ("switch_omrs", "omrs", "omrs"),
                               ("switch_idrac", "magellan", "idrac")):
    _handoff("mechanism_switching", _prefix, "TC-004", _mech, _label, "all_mechanisms_available",
             inventory="location" if _mech == "magellan" else "")
_restore("mechanism_switching", "all_mechanisms_available")

# ---- Tier 2
# TC-005: location XNAMEs and SMD registration, sequential fallback, duplicate rejection
_handoff("xname_e2e", "loc", "TC-005 (location)", "magellan", "idrac", "idrac_available",
         inventory="location", marker=True,
         xname=("populated", "x1002c1s1b3n0", "x1002c7s255b255n0"))
_case("xname_e2e", "loc_filled", "TC-005: the XNAMEs Discovery wrote are kept by the Orchestrator",
      _local("orch_check_filled", "preserved"), "idrac_available")
_registration("xname_e2e", "loc", "TC-005", "location XNAMEs")
_handoff("xname_e2e", "seq", "TC-005 (no location)", "magellan", "idrac", "idrac_available",
         inventory="no_location", xname=("empty",))
_case("xname_e2e", "seq_filled", "TC-005: empty XNAME cells filled sequentially (chassis 0-7), unique",
      _local("orch_check_filled", "sequential"), "idrac_available")
_case("xname_e2e", "dup_set", "TC-005 (duplicates): select discovery_mechanism=idrac",
      _local("pxe_set_discovery_mechanism", "magellan"), "idrac_available")
_case("xname_e2e", "dup_inventory", "TC-005 (duplicates): inventory with duplicate ROW/RACK/USLOT",
      _local("disc_prepare_inventory", "duplicates"), "idrac_available")
# The product's Discovery rejects duplicate locations itself (before any mapping exists).
_case("xname_e2e", "dup_discovery_rejects", "TC-005 (duplicates): Discovery rejects the duplicate "
      "location in the inventory", {"step": _EXEC, "expect_failure": r"duplicate USLOT"},
      "idrac_available")
_case("xname_e2e", "dup_inventory_ok", "TC-005 (duplicates): valid location inventory again",
      _local("disc_prepare_inventory", "location"), "idrac_available")
_case("xname_e2e", "dup_exec", "TC-005 (duplicates): run Discovery", {"step": _EXEC},
      "idrac_available")
_case("xname_e2e", "dup_stage", "TC-005 (duplicates): stage the mapping", {"step": _STAGE},
      "idrac_available")
# Operator edit between Discovery and the Orchestrator: the only way a duplicate gets there.
_case("xname_e2e", "dup_edit", "TC-005 (duplicates): the operator gives two nodes the same XNAME",
      _local("orch_duplicate_staged_xname"), "idrac_available")
_case("xname_e2e", "dup_snapshot", "TC-005 (duplicates): checksum of the staged mapping",
      _local("orch_snapshot_staged"), "idrac_available")
_case("xname_e2e", "dup_reject", "TC-005 (duplicates): Orchestrator validation rejects the "
      "mapping naming the duplicated XNAME", {"step": _PRECHECK, "expect_failure": _DUPLICATE_RE},
      "idrac_available")
_case("xname_e2e", "dup_unchanged", "TC-005 (duplicates): the mapping file is not modified",
      _local("orch_assert_staged_unchanged"), "idrac_available")
_case("xname_e2e", "dup_evidence", "TC-005: collect evidence",
      _local("svt_collect_evidence", "tc005_duplicates"), "idrac_available")
_restore("xname_e2e", "idrac_available")
# TC-006: OME without location data
_handoff("ome_xname_compat", "ome_xname", "TC-006", "ome", "ome", "ome_available",
         xname=("empty",))
_case("ome_xname_compat", "ome_xname_filled", "TC-006: empty XNAME cells filled sequentially "
      "(chassis 0-7)", _local("orch_check_filled", "sequential"), "ome_available")
_registration("ome_xname_compat", "ome_xname", "TC-006", "sequential XNAMEs")
_restore("ome_xname_compat", "ome_available")
# TC-007: OME with location data
_handoff("ome_xname_location", "ome_loc", "TC-007", "ome", "ome", "ome_location_data_available",
         xname=("configured",))
_case("ome_xname_location", "ome_loc_kept", "TC-007: Orchestrator keeps the populated XNAMEs "
      "and fills the empty ones", _local("orch_check_filled", "preserved"),
      "ome_location_data_available")
_restore("ome_xname_location", "ome_location_data_available")

# ---- Tier 3
# TC-008: previous-release inputs, Discovery run without a discovery_mechanism override
_case("previous_release_compat", "prev_inputs", "TC-008: previous-release discovery_config.yml "
      "(only ome_ip) and OME-only credential file", _local("disc_use_previous_release"),
      "previous_release_available")
_case("previous_release_compat", "prev_run", "TC-008: run Discovery as the previous release did "
      "(no discovery_mechanism given)", {"run": ("-r", "discovery")}, "previous_release_available")
for _name, _title, _spec in (
        ("prev_status", "TC-008: the default mechanism is ome", _local("disc_check_status", "ome",
                                                                      "success")),
        ("prev_header", "TC-008: previous outputs plus the XNAME column (FR-5.1)",
         _local("disc_check_header")),
        ("prev_xname", "TC-008: XNAME cells empty for OME without location data",
         _local("disc_check_xname", "mixed")),
        ("prev_prompt", "TC-008: no OMRS or iDRAC credential prompt",
         _local("svt_assert_no_prompt", "prev_run")),
        ("prev_secrets", "TC-008: no credentials or tokens in logs or status",
         _local("disc_check_no_secrets")),
        ("prev_stage", "TC-008: stage the mapping to the Orchestrator", {"step": _STAGE}),
        ("prev_validate", "TC-008: Orchestrator validation", {"step": _PRECHECK}),
        ("prev_inputs_ok", "TC-008: Orchestrator accepts the mapping inputs",
         {"step": _PRECHECK_VERIFY}),
        ("prev_evidence", "TC-008: collect evidence", _local("svt_collect_evidence", "tc008"))):
    _case("previous_release_compat", _name, _title, _spec, "previous_release_available")
_case("previous_release_compat", "prev_restore_inputs", "TC-008: restore the lab Discovery inputs",
      {**_local("disc_restore_previous_release"), "always": True}, "previous_release_available")
_restore("previous_release_compat", "previous_release_available")
# TC-009 OME scale and TC-010 iDRAC scale: 500 and 2,000 nodes
for _count in (500, 2000):
    _gate, _tag = f"ome_scale_{_count}_ready", f"scale_ome_{_count}"
    _case("scale_ome", f"{_tag}_set", f"TC-009: select discovery_mechanism=ome ({_count} nodes)",
          _local("pxe_set_discovery_mechanism", "ome"), _gate)
    _case("scale_ome", f"{_tag}_exec", f"TC-009: Discovery with {_count} nodes", {"step": _EXEC},
          _gate)
    _case("scale_ome", f"{_tag}_time", f"TC-009: {_count} nodes within 600 seconds",
          _local("svt_assert_duration", f"{_tag}_exec", "600"), _gate)
    _case("scale_ome", f"{_tag}_baseline", f"TC-009: {_count} nodes at most 110 percent of the "
          "previous-release baseline", _local("svt_assert_duration", f"{_tag}_exec",
                                              f"rel:ome_baseline_seconds_{_count}:1.10"), _gate)
    _case("scale_ome", f"{_tag}_verify", f"TC-009: Discovery output verification",
          {"step": _VERIFY}, _gate)
    _case("scale_ome", f"{_tag}_rows", f"TC-009: all {_count} nodes in the mapping and the status",
          _local("disc_check_rows", str(_count)), _gate)
    _case("scale_ome", f"{_tag}_status", "TC-009: status records success and the server count",
          _local("disc_check_status", "ome", "success"), _gate)
    _case("scale_ome", f"{_tag}_stage", "TC-009: stage the mapping", {"step": _STAGE}, _gate)
    _case("scale_ome", f"{_tag}_validate", "TC-009: Orchestrator validation",
          {"step": _PRECHECK}, _gate)
    _case("scale_ome", f"{_tag}_orch_time", f"TC-009: Orchestrator validation within 120 seconds "
          f"({_count} nodes)", _local("svt_assert_duration", f"{_tag}_validate", "120"), _gate)
    _case("scale_ome", f"{_tag}_evidence", "TC-009: collect evidence",
          _local("svt_collect_evidence", _tag), _gate)
_restore("scale_ome")
_case("scale_idrac", "scale_idrac_workers", "TC-010: Discovery collection uses a bounded worker "
      "pool", _local("disc_check_bounded_concurrency"))
_case("scale_idrac", "scale_idrac_report", "TC-010: report generation time at 500 and 2,000 "
      "servers (2,000 under 4x the 500 time)", _local("disc_report_scaling"))
for _count in (500, 2000):
    _gate, _tag = f"idrac_scale_{_count}_ready", f"scale_idrac_{_count}"
    _case("scale_idrac", f"{_tag}_set", f"TC-010: select discovery_mechanism=idrac ({_count})",
          _local("pxe_set_discovery_mechanism", "magellan"), _gate)
    _case("scale_idrac", f"{_tag}_inventory", f"TC-010: admin_inventory.csv with {_count} "
          "service tags and IP ranges", _local("disc_prepare_inventory", f"scale:{_count}"), _gate)
    _case("scale_idrac", f"{_tag}_exec", f"TC-010: Discovery with {_count} iDRACs",
          {"step": _EXEC}, _gate)
    _case("scale_idrac", f"{_tag}_verify", "TC-010: Discovery output verification",
          {"step": _VERIFY_MAGELLAN}, _gate)
    _case("scale_idrac", f"{_tag}_rows", f"TC-010: all {_count} nodes in the mapping and the status",
          _local("disc_check_rows", str(_count)), _gate)
    _case("scale_idrac", f"{_tag}_stage", "TC-010: stage the mapping", {"step": _STAGE}, _gate)
    _case("scale_idrac", f"{_tag}_validate", "TC-010: Orchestrator validation",
          {"step": _PRECHECK}, _gate)
    _case("scale_idrac", f"{_tag}_orch_time", f"TC-010: Orchestrator validation within 120 "
          f"seconds ({_count} nodes)", _local("svt_assert_duration", f"{_tag}_validate", "120"),
          _gate)
    _case("scale_idrac", f"{_tag}_xnames", f"TC-010: every XNAME generated and valid "
          f"({_count} nodes)", _local("orch_check_filled", "sequential"), _gate)
    _case("scale_idrac", f"{_tag}_evidence", "TC-010: collect evidence",
          _local("svt_collect_evidence", _tag), _gate)
    _restore("scale_idrac", _gate)
# PXE boot: continues from the nodes an earlier stage registered (reboots them through their BMCs)
_case("pxe_boot", "pxe_boot_exec", "PXE boot the registered nodes (Orchestrator pxeboot phase)",
      {"step": _PXEBOOT}, "pxeboot_enabled")
_case("pxe_boot", "pxe_boot_verify", "Every applicable pxeboot suite verifies the booted nodes",
      {"step": _PXEBOOT_VERIFY}, "pxeboot_enabled")
_case("pxe_boot", "pxe_boot_evidence", "Collect the booted state",
      _local("svt_collect_evidence", "pxe_boot"), "pxeboot_enabled")
# TC-011: success and failure status of the three mechanisms
for _mech, _label in (("ome", "ome"), ("omrs", "omrs"), ("magellan", "idrac")):
    _case("status_consistency", f"status_ok_{_label}_set", f"TC-011: select {_label}",
          _local("pxe_set_discovery_mechanism", _mech), "all_mechanisms_available")
    if _mech == "magellan":
        _case("status_consistency", "status_ok_idrac_inventory", "TC-011: admin inventory",
              _local("disc_prepare_inventory", "location"), "all_mechanisms_available")
    _case("status_consistency", f"status_ok_{_label}_exec", f"TC-011: Discovery with {_label}",
          {"step": _EXEC}, "all_mechanisms_available")
    _case("status_consistency", f"status_ok_{_label}_check", f"TC-011: {_label} status records the "
          "mechanism, success, mapping path and server count, no secrets",
          _local("disc_check_status", _mech, "success"), "all_mechanisms_available")
    _case("status_consistency", f"status_ok_{_label}_evidence", "TC-011: collect the status",
          _local("svt_collect_evidence", f"status_ok_{_label}"), "all_mechanisms_available")
_case("status_consistency", "status_ok_contract", "TC-011: the success status contract is "
      "identical across mechanisms", _local("svt_check_contract", "success", "status_ok_ome",
                                           "status_ok_omrs", "status_ok_idrac"),
      "all_mechanisms_available")
_restore("status_consistency", "all_mechanisms_available")
for _mech, _label in (("ome", "ome"), ("omrs", "omrs"), ("magellan", "idrac")):
    _case("status_consistency", f"status_fail_{_label}_break", f"TC-011: break {_label} "
          "(unreachable address)", _local("disc_break_config", _mech), "status_failure_cases")
    _case("status_consistency", f"status_fail_{_label}_set", f"TC-011: select {_label}",
          _local("pxe_set_discovery_mechanism", _mech), "status_failure_cases")
    _case("status_consistency", f"status_fail_{_label}_exec", f"TC-011: Discovery with {_label} "
          "fails", {"step": _EXEC, "expect_failure": _ANY_FAILURE_RE}, "status_failure_cases")
    _case("status_consistency", f"status_fail_{_label}_check", f"TC-011: {_label} status records "
          "the mechanism, failed, the failed task and the reason, no secrets",
          _local("disc_check_status", _mech, "failed"), "status_failure_cases")
    _case("status_consistency", f"status_fail_{_label}_evidence", "TC-011: collect the status",
          _local("svt_collect_evidence", f"status_fail_{_label}"), "status_failure_cases")
    _case("status_consistency", f"status_fail_{_label}_restore", f"TC-011: restore the lab "
          "inputs", {**_local("disc_restore_inputs"), "always": True}, "status_failure_cases")
_case("status_consistency", "status_fail_contract", "TC-011: the failure status contract is "
      "identical across mechanisms", _local("svt_check_contract", "failed", "status_fail_ome",
                                           "status_fail_omrs", "status_fail_idrac"),
      "status_failure_cases")

TEST_CASES.update({
    f"{_SEL}_{_name}": {"id": f"SVT_DISC_MECH_SEL_{_index:03d}", "order": 5000 + 10 * _index,
                        "stage": _stage, "title": _title, **_spec}
    for _index, (_stage, _name, _title, _spec) in enumerate(_DMS, 1)})
# ------------------------------------------------------ theme catalog_build
TEST_CASES.update(catalog_test_cases(CATALOG_PLAN))
