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
# ------------------------------------------------------ theme catalog_build
TEST_CASES.update(catalog_test_cases(CATALOG_PLAN))
