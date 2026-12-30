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

"""Themes: what each integration flavour loads, cleans, installs and verifies.

A theme is data only. Its settings file is ``<theme>_test_config.yml`` next to
the SVT runner. Its stages run in order with ``./run_validation.sh svt_<theme>
<stage>``; each stage is a set of SVT tests (svt/<theme>/), and each SVT test
runs one FVT step ``test/<domain>/_run.py fvt_<domain> <arguments>`` (the
playbook with ``exec``, its verification tests with ``verify``) or one product
command ``./omnia.sh ...`` (a RUN step, OMNIA_RUN_TAGS). The SVT never copies FVT
logic. The tests of a stage are listed in test_case_vars.py.
"""

from typing import Dict, Tuple

from .catalog_vars import CATALOG_PLAN, catalog_soft_stages, catalog_stage_info, catalog_stages

FvtStep = Tuple[str, Tuple[str, ...]]

# Previous installation, removed in this order before the setup: BuildStream,
# then the base domains in the reverse of --prepare-base, then the Omnia setup.
# Each step is that suite's own cleanup FVT (its test_config.yml flags apply;
# ./setup_env.sh writes them from the "cleanup" block of <theme>_test_config.yml).
CLEANUP_STEPS: Tuple[FvtStep, ...] = (
    ("build_stream", ("cleanup", "test")),
    # Telemetry runs on the Kubernetes cluster the orchestrator deploys, so it is removed
    # before the orchestrator (the order of omnia.sh: telemetry first).
    ("telemetry", ("cleanup", "test")),
    ("orchestrator", ("cleanup", "test")),
    # Discovery feeds the orchestrator (bmc_pxe_mapping_file.csv), so it is removed after it
    # and before image_build_manager (the reverse of the --prepare-base / workflow order).
    ("discovery", ("cleanup", "test")),
    ("image_build_manager", ("cleanup", "test")),
    ("repo_manager", ("cleanup", "test", "--marker", "destructive")),
    ("main", ("cleanup", "test")),
)
# Cleanup flags the cleanup block of user_inputs.yml (shared by every theme) may set, per suite:
# (section of the suite's test_config.yml, "" = top level; allowed keys).
# Every value is a boolean; "enabled" (SVT only) turns the suite's cleanup
# step on or off and is never written into the suite.
CLEANUP_FLAGS: Dict[str, Tuple[str, Tuple[str, ...]]] = {
    "build_stream": ("cleanup", ("postgres_backup", "cleanup_credentials")),
    # delete_sinks_volume also removes the sink PVCs and the log, input and output
    # directories, which omnia.sh --cleanup --all needs to find empty.
    "telemetry": ("", ("delete_sinks_volume", "cleanup_credentials", "cleanup_logs")),
    "orchestrator": ("", ("cleanup_credentials", "cleanup_slurm", "cleanup_k8s",
                          "cleanup_benchmark_tools")),
    # Discovery's cleanup_credentials and cleanup_logs are playbook variables that its
    # cleanup FVT sets per test case, not test_config.yml keys: only "enabled" applies.
    "discovery": ("", ()),
    "image_build_manager": ("", ("cleanup_credentials",)),
    "repo_manager": ("", ("cleanup_credentials",)),
    # cleanup_all: omnia.sh --cleanup --all (the whole OMNIA_DATA_PATH). omnia.sh
    # runs every domain-init.sh --cleanup itself, but only after a preflight that
    # refuses while <data>/<domain>/log holds a file (the validate playbooks
    # write logs there and no domain cleanup tag removes them), so the SVT runs
    # domain-init.sh --cleanup first.
    "main": ("", ("cleanup_all",)),
}
# Orchestrator flags that empty an NFS share. A theme without nfs_shares deploys no share, so
# they are written as false for it: the orchestrator cleanup FVT would otherwise mount the share
# of the previous installation's storage_config.yml, which is the template one when that
# installation did not configure the orchestrator inputs.
NFS_CLEANUP_FLAGS = ("cleanup_slurm", "cleanup_k8s")
CLEANUP_ENABLED_KEY = "enabled"
MAIN_CLEANUP_ALL_KEY = "cleanup_all"

# Report settings written into every suite's test_config.yml (top-level keys),
# so all FVT results, the setup steps and the SVT cases go into one report.
REPORT_KEYS = ("report_path", "report_name", "run_id")
REPORT_SUITES = ("main", "repo_manager", "image_build_manager", "discovery", "orchestrator",
                 "telemetry", "build_stream")

# Domain credential stores, written by test/<theme creds_suite>/setup_env.sh
# --set-domain-creds at <domain data>/input/<project>/<file> (vault encrypted).
CREDENTIAL_FILES: Dict[str, str] = {
    "repo_manager": "repo_manager_config_credentials.yml",
    "image_build_manager": "image_build_credentials.yml",
    "discovery": "discovery_credentials.yml",
    "orchestrator": "orchestrator_credentials.yml",
    "build_stream": "build_stream_credentials.yml",
    # test/telemetry/setup_env.sh --domain-creds-stdin (one flat JSON object).
    "telemetry": "telemetry_credentials.yml",
}

# RUN steps (test_case_vars "run"): the omnia.sh command lines an SVT test may run, as a
# customer runs them. "-r <domain>" (the domain's default flow) or "-r <domain> --tags <tag>"
# with a tag of this list; "--prepare-base" alone. Anything else is refused.
OMNIA_RUN_TAGS: Dict[str, Tuple[str, ...]] = {
    "repo_manager": ("execute",),
    "image_build_manager": ("build",),
    "orchestrator": ("provision", "pxeboot", "manage-functional-group"),
    "telemetry": ("precheck", "validate", "cleanup", "deploy_sinks", "external_victoria"),
}
# Extra variables a RUN step may pass with -e (exact text, per domain): "key=value", or a
# sink name, which omnia.sh turns into the sinks list of deploy_sinks / cleanup_sinks.
# telemetry cleanup keeps the stored credentials, so the next deploy reuses them;
# deploy_sinks -e victoria_metrics deploys only the VictoriaMetrics sink.
OMNIA_RUN_VARS: Dict[str, Tuple[str, ...]] = {
    "telemetry": ("cleanup_credentials=false", "victoria_metrics"),
}
OMNIA_PREPARE_BASE = ("--prepare-base",)

# A previous BuildStream installation (even a half one: Postgres up, API quadlet gone) has
# to be cleaned, or omnia.sh --cleanup --all refuses to start. Shared by every theme.
BUILD_STREAM_CLEANUP_REQUIRES: Dict[FvtStep, Tuple[str, ...]] = {
    ("build_stream", ("cleanup", "test")): (
        "/etc/containers/systemd/omnia_build_stream.container",
        "/etc/containers/systemd/omnia_postgres.container",
        "{domain_data}/postgres",
        "{domain_data}/build_stream_root",
    ),
}

THEMES: Dict[str, Dict] = {
    "build_stream": {
        # Theme name shown on top of the SVT report and in the pipeline email.
        "title": "BuildStream End-to-End Lifecycle",
        # Starts from scratch: its own first CI job (clean_install) runs the shared cleanup and
        # omnia.sh -s again, so it must be the first or the last theme of a cluster (the other
        # themes share one initialization).
        "clean_install": True,
        "description": "BuildStream: base domains, BuildStream and GitLab, build and "
                       "deploy, cadence, automatic cleanup",
        # dataset_generator/profiles/<profile>.yml: user_inputs.yml -> src inputs.
        "profile": "build_stream",
        "cleanup_steps": CLEANUP_STEPS,
        # cleanup.nfs flag -> name of the storage_config.yml mount whose NFS share the
        # cleanup empties (nfs_func.py).
        "nfs_shares": {"slurm_share": "nfs_slurm", "k8s_share": "nfs_k8s"},
        # Suites whose requirements go into the Omnia venv, in --prepare-base
        # order (./setup_env.sh --install), then BuildStream.
        "fvt_domains": ("repo_manager", "image_build_manager", "discovery", "orchestrator",
                        "telemetry", "build_stream"),
        # Domains whose input folder omnia.sh -s creates and whose credential
        # store the tests need (./setup_env.sh --set-domain-creds).
        "credential_domains": ("repo_manager", "image_build_manager", "orchestrator",
                               "build_stream"),
        # The FVT suite whose setup_env.sh writes the credential stores.
        "creds_suite": "build_stream",
        # Cleanup steps that only run when the product they remove is installed:
        # step -> the files and folders it leaves; the step runs when ANY of them exists
        # ({domain_data} is the data folder of the step's domain). A half installed
        # product (BuildStream: Postgres up, API quadlet gone) still has to be cleaned,
        # or omnia.sh --cleanup --all refuses to start.
        "cleanup_requires": BUILD_STREAM_CLEANUP_REQUIRES,
        # Cleanup steps of products this theme does not deploy but a previous installation may
        # have: they run only when the domain holds deployed state (a file under its
        # output/ or log/ in the data path, the rule omnia.sh --cleanup --all applies).
        "cleanup_when_deployed": ("telemetry", "discovery"),
        # ./run_validation.sh svt_build_stream <stage>, in this order (after
        # initialization, before summary).
        "stages": ("prepare_build_stream", "build_deploy", "cadence", "automatic_cleanup"),
        # Stages that do not stop the ones after them when they fail: the later stage
        # still runs (in the pipeline, allow_failure) and the summary still fails. A
        # stage not listed here is a hard stage: when it fails, the stages after it do
        # not run. initialization and prepare_build_stream are hard: everything after
        # them needs the installed BuildStream.
        "soft_stages": ("build_deploy", "cadence", "automatic_cleanup"),
        # Title and one-line description of each theme stage (report, pipeline).
        "stage_info": {
            "prepare_build_stream": (
                "Prepare BuildStream",
                "omnia.sh --prepare-base, then build_stream.yml precheck, prepare and "
                "execute; GitLab server, runner and project verified"),
            "build_deploy": (
                "Build and Deploy",
                "Catalog commit -> automatic build pipeline, then the deploy, restart and "
                "validate of the image it built"),
            "cadence": (
                "Cadence",
                "A new build, one cadence cycle (repo sync, catalog bump) and the cadence "
                "pipeline"),
            "automatic_cleanup": (
                "Automatic Cleanup",
                "The cadence image marked FAILED, one cleanup_cron pass, then S3, registry "
                "and NFS checked"),
        },
        # Read-only probe of the product state, run before and after every theme
        # stage and in summary: what a stage created or changed becomes its
        # "outputs" (run.json and the report); summary lists what this run left.
        # command: argument list, no shell on the host; prints one row per line,
        # fields separated by "|", in the order of columns; key: the row identity;
        # created: the column holding the creation time; leftover: statuses a
        # run should not leave behind.
        "state_probe": {
            "label": "BuildStream image groups",
            "command": ("podman", "exec", "omnia_postgres", "sh", "-c",
                        'psql -U "$POSTGRES_USER" -d build_stream_db -At -F "|" -c "'
                        "select g.id, g.job_id, g.status, coalesce(j.job_state, ''), "
                        "g.created_at from image_groups g left join jobs j "
                        'on j.job_id = g.job_id order by g.created_at"'),
            "columns": ("image_group_id", "job_id", "group_status", "job_state", "created_at"),
            "key": "image_group_id",
            "created": "created_at",
            "leftover": {"group_status": ("BUILT", "FAILED"), "job_state": ("IN_PROGRESS",)},
        },
        # <theme>_test_config.yml block -> the FVT suite's test_config.yml,
        # written by ./setup_env.sh --configure:
        # key -> (suite, section, key there, kind).
        "fvt_settings": {
            "catalog": ("build_stream", "installation", "catalog", "catalog"),
            "cadence_catalog": ("build_stream", "installation", "cadence_catalog", "catalog"),
            "allow_pipeline_cancel": ("build_stream", "pipeline", "allow_pipeline_cancel",
                                      "bool"),
            "debug_mode": ("build_stream", "", "debug_mode", "bool"),
        },
    },
    "slurm_reboot": {
        "title": "Slurm Ordered Reboot Verification",
        "description": "Ordered Slurm cluster shutdown and power-on, then Slurm "
                       "services, LDAP jobs, GPU jobs, MPI jobs, and IPoIB verification",
        "profile": "slurm_reboot",
        "cleanup_steps": (),
        "nfs_shares": {"slurm_share": "nfs_slurm", "k8s_share": "nfs_k8s"},
        "fvt_domains": ("orchestrator",),
        "credential_domains": ("orchestrator",),
        "creds_suite": "orchestrator",
        "stages": (
            "reboot_cluster",
            "verify_slurm_services",
            "verify_slurm_jobs",
            "verify_gpu_jobs",
            "verify_mpi_ipoib",
        ),
        "soft_stages": (
            "verify_slurm_services",
            "verify_slurm_jobs",
            "verify_gpu_jobs",
            "verify_mpi_ipoib",
        ),
        "stage_info": {
            "reboot_cluster": (
                "Ordered Cluster Reboot",
                "Graceful shutdown (compute -> login/compiler -> controller), then "
                "Redfish power-on (controller -> login/compiler -> compute) with "
                "per-group cloud-init verification"),
            "verify_slurm_services": (
                "Slurm Services Verification",
                "Slurm membership, scheduler, services, cross-node SSH, configless "
                "mode, and configuration consistency on all node roles"),
            "verify_slurm_jobs": (
                "LDAP Job Verification",
                "LDAP-owned Slurm jobs submitted from controller, login, and "
                "login-compiler nodes with PAM access checks"),
            "verify_gpu_jobs": (
                "GPU Job Verification",
                "GPU inventory, GPU job allocation, and bounded GPU memory stress "
                "workload through Slurm"),
            "verify_mpi_ipoib": (
                "MPI and IPoIB Verification",
                "OpenMPI installation and job, InfiniBand configuration and "
                "connectivity, IPoIB peer mesh and Slurm NodeAddr"),
        },
        "fvt_settings": {},
    },
    "k8s_reboot": {
        "title": "Kubernetes Ordered Reboot Verification",
        "description": "Ordered Kubernetes cluster shutdown and power-on, then "
                       "Kubernetes cluster health, storage, PowerScale, and "
                       "telemetry verification",
        "profile": "k8s_reboot",
        "cleanup_steps": (),
        "nfs_shares": {"slurm_share": "nfs_slurm", "k8s_share": "nfs_k8s"},
        "fvt_domains": ("orchestrator", "telemetry"),
        "credential_domains": ("orchestrator",),
        "creds_suite": "orchestrator",
        "stages": (
            "reboot_cluster",
            "verify_k8s_cluster",
            "verify_k8s_storage",
            "verify_telemetry",
        ),
        "soft_stages": (
            "verify_k8s_storage",
            "verify_telemetry",
        ),
        "stage_info": {
            "reboot_cluster": (
                "Ordered Cluster Reboot",
                "Graceful shutdown (worker -> control-plane), then "
                "Redfish power-on (control-plane -> worker) with "
                "per-group cloud-init verification"),
            "verify_k8s_cluster": (
                "Kubernetes Cluster Verification",
                "Node readiness, control-plane readiness, system pods, "
                "etcd health, and virtual IP ownership"),
            "verify_k8s_storage": (
                "Kubernetes Storage Verification",
                "NFS and CSI storage, default StorageClass, PowerScale "
                "snapshot components and dynamic provisioning"),
            "verify_telemetry": (
                "Telemetry Verification",
                "PowerScale telemetry deployment, metrics, logs, and "
                "CSI driver health after reboot; Kafka local-storage PVCs "
                "still bound on the TopoLVM StorageClass"),
        },
        "fvt_settings": {},
    },
    "observability": {
        "title": "Observability End-to-End (iDRAC, LDMS, PowerScale, OME, UFM, SFM)",
        "description": "Telemetry of a deployed cluster: the enabled sources deployed with "
                       "omnia.sh -r telemetry, then the telemetry FVT checks per source",
        "profile": "observability",
        "cleanup_steps": CLEANUP_STEPS,
        "nfs_shares": {"slurm_share": "nfs_slurm", "k8s_share": "nfs_k8s"},
        # build_stream: its setup_env.sh writes the repo_manager, image_build_manager and
        # orchestrator stores (creds_suite), and its cleanup FVT removes a previous BuildStream.
        "fvt_domains": ("repo_manager", "image_build_manager", "discovery", "orchestrator",
                        "telemetry", "build_stream"),
        "credential_domains": ("repo_manager", "image_build_manager", "orchestrator",
                               "telemetry"),
        "creds_suite": "build_stream",
        # Stores written by another suite than creds_suite: the suite takes one flat JSON
        # object on --domain-creds-stdin and has no --domain option.
        "creds_suites": {"telemetry": "telemetry"},
        # Theme settings that turn on an external appliance: when one is true, the credential
        # step sets the appliance credentials (test_creds.yml) of the telemetry suite too.
        "external_credentials": ("configure_ome", "configure_sfm"),
        "cleanup_requires": BUILD_STREAM_CLEANUP_REQUIRES,
        "cleanup_when_deployed": ("telemetry", "discovery"),
        # Cluster stages first (repo_manager -> image_build_manager -> orchestrator, the order
        # omnia.sh recommends), then observability last: telemetry needs the Kubernetes and
        # Slurm nodes the orchestrator brings up. observability_sfm_vm_only runs first and
        # leaves only VictoriaMetrics; observability_cleanup (hard, always runs) then removes
        # it and the deploy stage brings up the full telemetry for the source stages.
        "stages": ("prepare_base", "repo_sync", "image_build", "cluster_deploy",
                   "observability_sfm_vm_only", "observability_cleanup",
                   "observability_precheck", "observability_deploy", "observability_idrac",
                   "observability_ldms", "observability_powerscale", "observability_ome",
                   "observability_ufm", "observability_sfm"),
        "soft_stages": ("observability_sfm_vm_only", "observability_idrac",
                        "observability_ldms", "observability_powerscale", "observability_ome",
                        "observability_ufm", "observability_sfm"),
        # Default: an already deployed cluster. ./run_validation.sh svt_observability all and
        # the pipeline leave these stages out (--skip-stages none / skip_stages "none" runs them),
        # and the pipeline does no clean reinstall unless clean_reinstall is "true".
        "default_skip_stages": ("initialization", "prepare_base", "repo_sync", "image_build",
                                "cluster_deploy"),
        # Stages <theme>_test_config.yml stages: turns on or off. Off by default, unless listed
        # in optional_stages_on. The source stages (idrac, ldms, powerscale, ome, ufm, sfm) are
        # not optional: they run whenever their source is on (see source_stages);
        # observability_cleanup always runs.
        "optional_stages": ("observability_sfm_vm_only",),
        "optional_stages_on": ("observability_sfm_vm_only",),
        # Stages that check one source: skipped (recorded with the reason, in 'all', by name
        # and in the pipeline) when it is off. ("source", <name>): telemetry_sources.<name>
        # of the deployed telemetry_config.yml (user_inputs.yml block telemetry) has neither
        # metrics_enabled nor logs_enabled true. ("setting", <suite>, <key>): <key> of
        # test/<suite>/test_config.yml is false (SFM is not a telemetry source).
        "source_stages": {
            "observability_idrac": ("source", "idrac"),
            "observability_ldms": ("source", "ldms"),
            "observability_powerscale": ("source", "powerscale"),
            "observability_ome": ("source", "ome"),
            "observability_ufm": ("source", "ufm"),
            "observability_sfm": ("setting", "telemetry", "configure_sfm"),
            "observability_sfm_vm_only": ("setting", "telemetry", "configure_sfm"),
        },
        "default_clean_reinstall": False,
        # omnia.sh -r <domain> RUN steps allowed in this theme (OMNIA_RUN_TAGS).
        "run_domains": ("repo_manager", "image_build_manager", "orchestrator", "telemetry"),
        "stage_info": {
            "prepare_base": (
                "Prepare Base",
                "omnia.sh --prepare-base (repo_manager, image_build_manager, orchestrator), "
                "then their prepare checks"),
            "repo_sync": (
                "Repository Sync",
                "omnia.sh -r repo_manager --tags execute, then its checks"),
            "image_build": (
                "Image Build",
                "omnia.sh -r image_build_manager --tags build, then its checks"),
            "cluster_deploy": (
                "Cluster Deploy",
                "omnia.sh -r orchestrator provision and PXE boot: Kubernetes and Slurm nodes "
                "up"),
            "observability_sfm_vm_only": (
                "SFM with VictoriaMetrics Only",
                "Telemetry cleanup (credentials kept), then only the VictoriaMetrics sink "
                "(deploy_sinks -e victoria_metrics), a new external Victoria export, and "
                "the SFM checks: SFM metrics reach VictoriaMetrics without the other sinks "
                "and sources"),
            "observability_cleanup": (
                "Observability Cleanup",
                "The telemetry sources and sinks deployed before removed "
                "(omnia.sh -r telemetry --tags cleanup -e cleanup_credentials=false)"),
            "observability_precheck": (
                "Observability Precheck",
                "omnia.sh -r telemetry --tags precheck and validate: the cluster is healthy "
                "and the telemetry inputs are valid"),
            "observability_deploy": (
                "Observability Deploy",
                "omnia.sh -r telemetry (enabled sources and sinks), then Kafka, "
                "VictoriaMetrics, VictoriaLogs and the telemetry pods"),
            "observability_idrac": (
                "iDRAC Telemetry",
                "iDRAC pods and containers, then iDRAC data in MySQL, Kafka and "
                "VictoriaMetrics"),
            "observability_ldms": (
                "LDMS Telemetry",
                "LDMS aggregator, store and bridge, then the samplers and LDMS data in Kafka "
                "and VictoriaMetrics"),
            "observability_powerscale": (
                "PowerScale Telemetry",
                "CSM Metrics PowerScale, OTEL Collector, CSI driver and exporter, then "
                "PowerScale metrics in VictoriaMetrics and logs in VictoriaLogs"),
            "observability_ome": (
                "OME Telemetry",
                "Vector-OME bridge and KafkaUser, then (configure_ome) OME mTLS, Kafka "
                "forwarder, OME data in Kafka, VictoriaMetrics and VictoriaLogs"),
            "observability_ufm": (
                "UFM Telemetry",
                "UFM external service, VMServiceScrape and credentials, then UFM InfiniBand "
                "metrics in VictoriaMetrics"),
            "observability_sfm": (
                "SFM Telemetry",
                "VictoriaMetrics workloads and services, then (configure_sfm) the SFM switch "
                "path, Remote Write and SFM metrics in VictoriaMetrics"),
        },
        # kind: bool; host (IP or host name, "" = not set); port (1-65535).
        "fvt_settings": {
            "sync_telemetry_input": ("telemetry", "", "sync_telemetry_input", "bool"),
            "configure_ome": ("telemetry", "", "configure_ome", "bool"),
            "ome_ip": ("telemetry", "", "ome_ip", "host"),
            "force_external_kafka_playbook": ("telemetry", "", "force_external_kafka_playbook",
                                              "bool"),
            "configure_sfm": ("telemetry", "", "configure_sfm", "bool"),
            "sfm_api_ip": ("telemetry", "", "sfm_api_ip", "host"),
            "sfm_api_port": ("telemetry", "", "sfm_api_port", "port"),
            "sfm_ssh_ip": ("telemetry", "", "sfm_ssh_ip", "host"),
            "sfm_ssh_port": ("telemetry", "", "sfm_ssh_port", "port"),
            "force_external_victoria_playbook": ("telemetry", "",
                                                 "force_external_victoria_playbook", "bool"),
        },
        # fvt_settings the theme config does not set. Fixed: the deployed telemetry inputs
        # are the ones ./setup_env.sh installs, so the FVT never pushes a dataset. Derived:
        # the value of another setting (the OME client certificates and the external Victoria
        # export are made again whenever OME or SFM is configured).
        "fixed_fvt_settings": {"sync_telemetry_input": False},
        "derived_fvt_settings": {"force_external_kafka_playbook": "configure_ome",
                                 "force_external_victoria_playbook": "configure_sfm"},
    },
    "catalog_build": {
        "title": "Catalog Build",
        "description": "Catalog build: for every catalog, ./omnia.sh --select-catalog, then "
                       "the repo_manager and image_build_manager FVT steps",
        "profile": "catalog_build",
        # Same cleanup as build_stream: an earlier BuildStream, telemetry or orchestrator
        # deployment must not block omnia.sh --cleanup --all.
        "cleanup_steps": CLEANUP_STEPS,
        "nfs_shares": {},
        # discovery, orchestrator, telemetry and build_stream: their requirements are installed
        # only for their cleanup FVT; they get no stage and no credentials.
        "fvt_domains": ("repo_manager", "image_build_manager", "discovery", "orchestrator",
                        "telemetry", "build_stream"),
        "credential_domains": ("repo_manager", "image_build_manager"),
        "creds_suite": "build_stream",
        "cleanup_requires": {
            ("build_stream", ("cleanup", "test")): (
                "/etc/containers/systemd/omnia_build_stream.container",
                "/etc/containers/systemd/omnia_postgres.container",
                "{domain_data}/postgres",
                "{domain_data}/build_stream_root",
            ),
        },
        "cleanup_when_deployed": ("telemetry", "discovery"),
        # One stage per catalog of the plan --configure wrote (catalog_vars.py); the
        # stage titles name the catalog. With continue_on_failure every catalog stage is
        # soft: a failed catalog does not stop the next one, the summary still fails.
        "stages": catalog_stages(CATALOG_PLAN),
        "soft_stages": catalog_soft_stages(CATALOG_PLAN),
        "stage_info": catalog_stage_info(CATALOG_PLAN),
        # The theme block is the catalog settings (catalog_settings.py), not FVT settings.
        "catalog_plan": True,
        "fvt_settings": {},
    },
    "cluster_lifecycle": {
        "title": "Cluster Lifecycle (Slurm + Kubernetes)",
        "description": "Cluster lifecycle: discovery, deploy Slurm and Kubernetes clusters, "
                       "run workloads, remove/add nodes, flexible-group provisioning and "
                       "day-2 operations, telemetry and token renewal",
        "profile": "cluster_lifecycle",
        "cleanup_steps": CLEANUP_STEPS,
        "nfs_shares": {"slurm_share": "nfs_slurm", "k8s_share": "nfs_k8s"},
        "fvt_domains": ("discovery", "orchestrator", "telemetry",
                        "image_build_manager", "utils"),
        "credential_domains": ("discovery", "orchestrator"),
        "creds_suite": "build_stream",
        "creds_suites": {"discovery": "discovery"},
        "cleanup_requires": {},
        "cleanup_when_deployed": ("telemetry", "discovery"),
        # fg_lifecycle (BR-21709): sequential chain add -> cross-domain verification
        # -> manage operations (configure, override, remove); a failure correctly
        # skips the rest.
        # fg_environment_matrix (BR-21709): environment-gated verification
        # (multi-platform, scale, cross-BR, air-gap); the stage is optional and
        # off by default.
        "stages": ("deploy_slurm_cluster", "slurm_jobs",
                   "slurm_node_remove", "slurm_node_add",
                   "fg_lifecycle", "fg_environment_matrix",
                   "deploy_k8s_cluster", "k8s_telemetry",
                   "k8s_token_renew"),
        "soft_stages": ("slurm_jobs", "slurm_node_remove", "slurm_node_add",
                        "fg_environment_matrix",
                        "k8s_telemetry",
                        "k8s_token_renew"),
        # fg_environment_matrix is optional and off by default. Enable it
        # when at least one special environment (aarch64, scale, cross-BR
        # or air-gap) is available. FVT tests skip internally when their
        # specific environment is absent.
        "optional_stages": ("fg_environment_matrix",),
        "optional_stages_on": (),
        "run_domains": ("orchestrator",),
        "stage_info": {
            "deploy_slurm_cluster": (
                "Deploy Slurm Cluster",
                "Discovery, then Orchestrator precheck, prepare, provision, "
                "PXE boot and Slurm cluster verification (membership, "
                "services, configuration consistency, hardware discovery)"),
            "slurm_jobs": (
                "Run Jobs",
                "Job submission from control, login and compiler nodes; "
                "IPoIB traffic path (IPv4/IPv6/dual-stack)"),
            "slurm_node_remove": (
                "Delete Slurm Node",
                "Remove a Slurm compute node from the PXE mapping, "
                "re-provision and verify removal"),
            "slurm_node_add": (
                "Add Slurm Node",
                "Restore the removed node, re-provision and verify "
                "re-addition to Slurm membership"),
            "fg_lifecycle": (
                "Flexible Group Lifecycle (BR-21709)",
                "End-to-end fg_ add pipeline (catalog -> Discovery -> Main -> "
                "Orchestrator -> OpenCHAMI), cross-domain verification (Discovery "
                "handoff, config routing, IBM contract, hybrid coexistence, "
                "predefined regression, Utils log collection), and manage "
                "operations (configure, image override, remove)"),
            "fg_environment_matrix": (
                "Flexible Group Environment Matrix (BR-21709)",
                "Live deployment cell (the deployed combination and architecture "
                "on the candidate build) and, when the aarch64 environment is "
                "enabled, the release matrix: every combination x architecture "
                "on one build with release-gate and pipeline evidence"),
            "deploy_k8s_cluster": (
                "Deploy Kubernetes Cluster",
                "Verify Kubernetes cluster health: node membership, "
                "services, control plane, system pods, VIP, etcd and storage"),
            "k8s_telemetry": (
                "Telemetry (Offline + Kafka Local Storage)",
                "Deploy telemetry in offline mode, then verify Kafka "
                "local-storage sanity (PVCs bound on TopoLVM, placement, "
                "security context, non-Kafka PVCs, static node pools)"),
            "k8s_token_renew": (
                "Renew Tokens",
                "Run the bootstrap token refresh script and verify "
                "each renewed token has the configured TTL"),
        },
        "state_probe": None,
        "fvt_settings": {
            "discovery_mechanism": ("discovery", "", "discovery_mechanism",
                                  "choice:ome,omrs,magellan"),
        },
    },
    "external_contract": {
        "title": "External Contract",
        "description": "Phase 1: Repo Manager on OIM1, fetch and build on OIM2.  "
                       "Phase 2: cleanup on both OIMs.  "
                       "Phase 3: Repo Manager + Image Build Manager on OIM1, fetch both "
                       "contracts, Orchestrator on OIM2.  "
                       "Phase 4: cleanup, then all three on OIM1, fetch orchestrator "
                       "outputs, deploy and verify Telemetry on OIM2.  "
                       "Needs the external_oim block, orchestrator credentials, and "
                       "bare-metal nodes reachable from OIM2.",
        "profile": "external_contract",
        "cleanup_steps": CLEANUP_STEPS,
        "nfs_shares": {"slurm_share": "nfs_slurm", "k8s_share": "nfs_k8s"},
        "fvt_domains": ("image_build_manager", "orchestrator", "telemetry"),
        "credential_domains": ("image_build_manager", "orchestrator"),
        "creds_suite": "build_stream",
        "cleanup_requires": {},
        "cleanup_when_deployed": (),
        "stages": ("image_build_manager", "cleanup", "orchestrator",
                   "cleanup_pre_telemetry", "telemetry"),
        "soft_stages": (),
        "run_domains": ("orchestrator", "telemetry"),
        "stage_info": {
            "image_build_manager": (
                "Phase 1: Image Build Manager",
                "Run repo_manager on OIM1, fetch repo_status.yml and certificate to "
                "OIM2, prepare infrastructure, validate the contract, and build images"),
            "cleanup": (
                "Phase 2: Cleanup",
                "Clean image_build_manager and repo_manager on OIM1 over SSH and verify "
                "the contracts are removed, then clean image_build_manager on OIM2"),
            "orchestrator": (
                "Phase 3: Orchestrator",
                "Run repo_manager and image_build_manager on OIM1, fetch both contracts "
                "to OIM2, then orchestrator precheck, provision and PXE boot on OIM2"),
            "cleanup_pre_telemetry": (
                "Phase 4a: Cleanup Before Telemetry",
                "Clean orchestrator, image_build_manager and repo_manager on both OIMs "
                "to prepare for a fresh telemetry deployment from OIM1"),
            "telemetry": (
                "Phase 4b: Telemetry",
                "Run repo_manager, image_build_manager and orchestrator on OIM1, fetch "
                "orchestrator outputs to OIM2, configure telemetry inputs, deploy and "
                "verify telemetry on OIM2 against the OIM1 cluster"),
        },
        "state_probe": None,
        "fvt_settings": {
            "external_oim_ip": ("image_build_manager", "external_oim", "ip", "text"),
            "external_oim_ssh_user": ("image_build_manager", "external_oim", "ssh_user", "text"),
            "external_oim_ssh_port": ("image_build_manager", "external_oim", "ssh_port", "text"),
            "external_oim_omnia_path": (
                "image_build_manager", "external_oim", "omnia_path", "text"),
            "external_oim_project_name": (
                "image_build_manager", "external_oim", "project_name", "text"),
            "orch_external_oim_ip": ("orchestrator", "external_oim", "ip", "text"),
            "orch_external_oim_ssh_user": (
                "orchestrator", "external_oim", "ssh_user", "text"),
            "orch_external_oim_ssh_port": (
                "orchestrator", "external_oim", "ssh_port", "text"),
            "orch_external_oim_omnia_path": (
                "orchestrator", "external_oim", "omnia_path", "text"),
            "orch_external_oim_project_name": (
                "orchestrator", "external_oim", "project_name", "text"),
            "tel_external_oim_ip": ("telemetry", "external_oim", "ip", "text"),
            "tel_external_oim_ssh_user": (
                "telemetry", "external_oim", "ssh_user", "text"),
            "tel_external_oim_ssh_port": (
                "telemetry", "external_oim", "ssh_port", "text"),
            "tel_external_oim_omnia_path": (
                "telemetry", "external_oim", "omnia_path", "text"),
            "tel_external_oim_project_name": (
                "telemetry", "external_oim", "project_name", "text"),
        },
        "derived_fvt_settings": {
            "orch_external_oim_ip": "external_oim_ip",
            "orch_external_oim_ssh_user": "external_oim_ssh_user",
            "orch_external_oim_ssh_port": "external_oim_ssh_port",
            "orch_external_oim_omnia_path": "external_oim_omnia_path",
            "orch_external_oim_project_name": "external_oim_project_name",
            "tel_external_oim_ip": "external_oim_ip",
            "tel_external_oim_ssh_user": "external_oim_ssh_user",
            "tel_external_oim_ssh_port": "external_oim_ssh_port",
            "tel_external_oim_omnia_path": "external_oim_omnia_path",
            "tel_external_oim_project_name": "external_oim_project_name",
        },
    },
    # =========================================================================
    # THEME: discovery_mechanism_selection  (TEST-DISC-MECH-SEL v1.1.0)
    # =========================================================================
    # Cross-domain black-box tests of the Discovery → Orchestrator handoff
    # across all three discovery mechanisms (OME, OMRS, iDRAC/Magellan),
    # XNAME production and consumption, backward compatibility, and scale.
    # Source requirements: GH-5995 (ER-DISC-002) and GH-5996 (ER-DISC-003).
    "discovery_mechanism_selection": {
        "title": "Discovery Mechanism Selection (OME / OMRS / iDRAC)",
        "description": "Cross-domain handoff: Discovery produces mappings with each "
                       "mechanism, Orchestrator validates and consumes them. Covers "
                       "mechanism switching, XNAME production and consumption, "
                       "previous-release compatibility, scale and status consistency.",
        "profile": "discovery_mechanism_selection",
        "cleanup_steps": CLEANUP_STEPS,
        "nfs_shares": {},
        "fvt_domains": ("discovery", "orchestrator"),
        "credential_domains": ("discovery", "orchestrator"),
        "run_domains": ("discovery",),
        "creds_suite": "build_stream",
        "creds_suites": {"discovery": "discovery"},
        "cleanup_requires": {},
        "cleanup_when_deployed": ("discovery",),
        "stages": (
            "preflight",
            "handoff_ome", "handoff_omrs", "handoff_idrac", "mechanism_switching",
            "xname_e2e", "ome_xname_compat", "ome_xname_location",
            "previous_release_compat", "scale_ome", "scale_idrac", "status_consistency",
            "pxe_boot",
        ),
        # preflight is hard: without the build's Orchestrator XNAME support every
        # XNAME-dependent case is blocked (RISK-005). The cases are independent otherwise.
        "soft_stages": (
            "handoff_ome", "handoff_omrs", "handoff_idrac", "mechanism_switching",
            "xname_e2e", "ome_xname_compat", "ome_xname_location",
            "previous_release_compat", "scale_ome", "scale_idrac", "status_consistency",
            "pxe_boot",
        ),
        "stage_info": {
            "preflight": (
                "Preflight: cross-domain dependencies (plan 1.4)",
                "Build commit recorded; the build's Orchestrator accepts Discovery XNAMEs, "
                "allocates 2,000 sequential XNAMEs (chassis 0-7) and rejects duplicates"),
            "handoff_ome": (
                "TC-001: OME Discovery to Orchestrator handoff",
                "Status, canonical header plus XNAME, no secrets, Orchestrator validation"),
            "handoff_omrs": (
                "TC-002: OMRS Discovery to Orchestrator handoff",
                "Same contract as OME; only OMRS credentials, no OME prompt"),
            "handoff_idrac": (
                "TC-003: iDRAC (Magellan) Discovery to Orchestrator handoff",
                "Admin inventory with location data, XNAMEs populated, Orchestrator validation"),
            "mechanism_switching": (
                "TC-004: Mechanism switching (OME, OMRS, iDRAC)",
                "Three runs on one project; each mapping validated by the Orchestrator and "
                "each status records its mechanism"),
            "xname_e2e": (
                "TC-005: End-to-end XNAME verification",
                "Location XNAMEs, boundary values, SMD registration, sequential fallback and "
                "duplicate rejection with the mapping left unmodified"),
            "ome_xname_compat": (
                "TC-006: OME with XNAME column (backward compatibility)",
                "Empty XNAME cells filled sequentially by the Orchestrator and registered"),
            "ome_xname_location": (
                "TC-007: OME with populated XNAMEs from location data",
                "OME Aisle/Rack/Slot reduced to XNAMEs, accepted by the Orchestrator"),
            "previous_release_compat": (
                "TC-008: Previous-release OME-only configuration",
                "Omnia 2.3.0 inputs run unchanged, default mechanism ome, XNAME column added"),
            "scale_ome": (
                "TC-009: OME scale (500 and 2,000 nodes)",
                "At most 600 s, at most 110 percent of the baseline, Orchestrator validation "
                "within 120 s, all nodes mapped"),
            "scale_idrac": (
                "TC-010: iDRAC scale (500 and 2,000 nodes)",
                "Bounded concurrency, report generation time, all XNAMEs valid, Orchestrator "
                "validation within 120 s"),
            "pxe_boot": (
                "PXE boot of the registered nodes (continues TC-002 / TC-005)",
                "The Orchestrator pxeboot phase boots the nodes registered by an earlier stage "
                "(through their BMCs); every applicable pxeboot suite verifies them"),
            "status_consistency": (
                "TC-011: Cross-mechanism status consistency",
                "Success and failure status of all three mechanisms share one contract and "
                "hold no secrets"),
        },
        "state_probe": None,
        # Extra top-level keys of <theme>_test_config.yml: key -> kind (bool, list, float,
        # text, choice:a,b). The bool keys gate test cases through their "skip_unless"; a
        # skipped case is "not evidenced" (plan 5.2), never a pass.
        "config_values": {
            "ome_available": "bool", "omrs_available": "bool", "idrac_available": "bool",
            "all_mechanisms_available": "bool", "registration_enabled": "bool",
            "ome_location_data_available": "bool", "status_failure_cases": "bool",
            "previous_release_available": "bool", "omrs_registration_enabled": "bool",
            "pxeboot_enabled": "bool",
            "ome_scale_500_ready": "bool", "ome_scale_2000_ready": "bool",
            "idrac_scale_500_ready": "bool", "idrac_scale_2000_ready": "bool",
            "node_service_tags": "list", "group_name_assignments": "list",
            "admin_ip_assignments": "list",
            "ome_expected_xnames": "list", "previous_release_dir": "text",
            "ome_baseline_seconds_500": "float", "ome_baseline_seconds_2000": "float",
            "ome_evidence": "choice:real,simulator,mock",
            "omrs_evidence": "choice:real,simulator,mock",
            "idrac_evidence": "choice:real,simulator,mock",
        },
        "fvt_settings": {
            "discovery_mechanism": ("discovery", "", "discovery_mechanism",
                                    "choice:ome,omrs,magellan"),
        },
    },
}
# Sections every theme has (title, description); the theme stages come from
# THEMES[theme]["stage_info"]. In the report, cleanup and install (run by
# ./setup_env.sh) are shown inside the Initialization stage.
COMMON_STAGE_INFO: Dict[str, Tuple[str, str]] = {
    "theme_result": (
        "Theme Result",
        "The theme's SVT summary and verdict, kept for the cluster summary"),
    "initialization": (
        "Initialization",
        "Clean reinstall of this OIM (./setup_env.sh: cleanup, install), then the "
        "readiness checks"),
    "cleanup": (
        "Cleanup",
        "The previous installation removed: each suite's cleanup FVT, then "
        "omnia.sh --cleanup"),
    "install": (
        "Install",
        "omnia.sh -s (venv, domain-init, catalog, omnia-cli), then the FVT suites' test "
        "requirements in the Omnia venv"),
    "readiness": (
        "Readiness",
        "Inputs configured, Omnia installed, test requirements and credential stores "
        "present"),
    "summary": (
        "Summary",
        "The run printed and its report rendered; fails when any stage of the run failed"),
}


def stage_info(theme: str, name: str) -> Tuple[str, str]:
    """Return (title, description) of a section of ``theme`` (common or theme stage)."""
    info = {**COMMON_STAGE_INFO, **(THEMES.get(theme, {}).get("stage_info") or {})}
    return info.get(name, (name.replace("_", " ").title(), ""))


def soft_stages(theme: str) -> Tuple[str, ...]:
    """Return the stages of ``theme`` whose failure does not stop the following stages."""
    return tuple(THEMES.get(theme, {}).get("soft_stages") or ())


def theme_title(theme: str) -> str:
    """Return the display name of ``theme``."""
    return str(THEMES.get(theme, {}).get("title") or theme.replace("_", " ").title())


def starts_clean(theme: str) -> bool:
    """Return whether ``theme`` cleans and installs Omnia again in its own first job."""
    return bool(THEMES.get(theme, {}).get("clean_install", False))


def default_skip_stages(theme: str) -> Tuple[str, ...]:
    """Return the stages of ``theme`` that 'all' and the pipeline leave out by default."""
    return tuple(THEMES.get(theme, {}).get("default_skip_stages") or ())


def default_clean_reinstall(theme: str) -> bool:
    """Return whether the pipeline's initialization does a clean reinstall by default."""
    return bool(THEMES.get(theme, {}).get("default_clean_reinstall", True))


def creds_suite_of(theme: str, domain: str) -> str:
    """Return the FVT suite whose setup_env.sh writes the credential store of ``domain``."""
    return str((THEMES[theme].get("creds_suites") or {}).get(domain)
               or THEMES[theme]["creds_suite"])


# Suites that run from their own bootstrap .venv, never from the Omnia venv
# (test/main: omnia.sh --cleanup removes the Omnia venv it would run from).
OWN_VENV_DOMAINS = frozenset({"main"})
