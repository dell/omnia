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

"""
Build Stream — Test Case Registry

All TC IDs and titles for the build_stream FVT.
Keys match test function names without the ``test_`` prefix.
"""

from typing import Dict

TEST_CASES: Dict[str, Dict[str, str]] = {
    # =================================================================
    # Execute: GitLab server, runner and project
    # =================================================================
    "gitlab_packages_installed": {
        "id": "BSM_FVT_EXECUTE_V001",
        "title": "Verify GitLab packages installed",
    },
    "gitlab_server_reachable": {
        "id": "BSM_FVT_EXECUTE_V002",
        "title": "Verify GitLab server reachable from OIM",
    },
    "gitlab_runner_container": {
        "id": "BSM_FVT_EXECUTE_V009",
        "title": "Verify gitlab-runner container running",
    },
    "gitlab_runner_quadlet_exists": {
        "id": "BSM_FVT_EXECUTE_V010",
        "title": "Verify gitlab-runner quadlet file exists",
    },
    "gitlab_runner_services_status": {
        "id": "BSM_FVT_EXECUTE_V011",
        "title": "Verify GitLab runner services running",
    },
    "gitlab_url_accessible": {
        "id": "BSM_FVT_EXECUTE_V003",
        "title": "Verify GitLab URL accessible from OIM",
    },
    "gitlab_services_running": {
        "id": "BSM_FVT_EXECUTE_V005",
        "title": "Verify all GitLab services running",
    },
    "gitlab_resources": {
        "id": "BSM_FVT_EXECUTE_V006",
        "title": "Verify GitLab resource requirements met",
    },
    "puma_workers": {
        "id": "BSM_FVT_EXECUTE_V007",
        "title": "Verify puma workers configured",
    },
    "sidekiq_concurrency": {
        "id": "BSM_FVT_EXECUTE_V008",
        "title": "Verify sidekiq concurrency configured",
    },
    "gitlab_project_exists": {
        "id": "BSM_FVT_EXECUTE_V013",
        "title": "Verify GitLab project exists",
    },
    "gitlab_project_visibility": {
        "id": "BSM_FVT_EXECUTE_V014",
        "title": "Verify GitLab project visibility",
    },
    "gitlab_default_branch": {
        "id": "BSM_FVT_EXECUTE_V015",
        "title": "Verify GitLab default branch",
    },
    "gitlab_pipeline_file_exists": {
        "id": "BSM_FVT_EXECUTE_V017",
        "title": "Verify .gitlab-ci.yml exists in repo",
    },
    "gitlab_pipeline_variables": {
        "id": "BSM_FVT_EXECUTE_V016",
        "title": "Verify GitLab pipeline variables configured",
    },
    "gitlab_ci_build_file_exists": {
        "id": "BSM_FVT_EXECUTE_V018",
        "title": "Verify .gitlab-ci-build.yml exists",
    },
    "gitlab_ci_deploy_file_exists": {
        "id": "BSM_FVT_EXECUTE_V019",
        "title": "Verify .gitlab-ci-deploy.yml exists",
    },
    "gitlab_ci_cleanup_file_exists": {
        "id": "BSM_FVT_EXECUTE_V020",
        "title": "Verify .gitlab-ci-cleanup.yml exists",
    },
    "gitlab_deploy_child_template_exists": {
        "id": "BSM_FVT_EXECUTE_V022",
        "title": "Verify deploy child template exists",
    },
    "gitlab_cleanup_child_template_exists": {
        "id": "BSM_FVT_EXECUTE_V023",
        "title": "Verify cleanup child template exists",
    },
    "omnia_env_exists": {
        "id": "BSM_FVT_EXECUTE_V024",
        "title": "Verify omnia.env exists in GitLab repo",
    },
    "domain_input_dirs_in_repo": {
        "id": "BSM_FVT_EXECUTE_V025",
        "title": ("Verify domain input files in repo: repo_manager, "
                  "image_build_manager, orchestrator"),
    },

    # --- Prepare: BuildStream service health ---
    "build_stream_enabled": {
        "id": "BSM_FVT_PREPARE_V001",
        "title": "Verify build_stream enabled in config",
    },
    "build_stream_health": {
        "id": "BSM_FVT_PREPARE_V004",
        "title": "Verify BSM API /health endpoint",
    },
    "postgres_tables": {
        "id": "BSM_FVT_PREPARE_V005",
        "title": "Verify Postgres tables exist",
    },
    "gitlab_server_running": {
        "id": "BSM_FVT_EXECUTE_V004",
        "title": "Verify GitLab server running",
    },
    "gitlab_runner_running": {
        "id": "BSM_FVT_EXECUTE_V012",
        "title": "Verify GitLab runner running",
    },
    "omnia_venv_exists": {
        "id": "BSM_FVT_PREPARE_V007",
        "title": "Verify shared Python venv exists",
    },
    "bsm_tls_certificate_valid": {
        "id": "BSM_FVT_PREPARE_V008",
        "title": "Verify BSM TLS certificate valid",
    },
    "nfs_queue_directory_accessible": {
        "id": "BSM_FVT_PREPARE_V009",
        "title": "Verify NFS queue directory accessible",
    },
    "playbook_watcher_running": {
        "id": "BSM_FVT_PREPARE_V006",
        "title": "Verify playbook watcher running",
    },
    "gitlab_ci_cadence_file_exists": {
        "id": "BSM_FVT_EXECUTE_V021",
        "title": "Verify .gitlab-ci-cadence.yml exists",
    },

    # =================================================================
    # Cleanup: GitLab
    # =================================================================
    "gitlab_packages_removed": {
        "id": "BSM_FVT_CLEANUP_V001",
        "title": "Verify GitLab packages removed",
    },
    "gitlab_runner_container_removed": {
        "id": "BSM_FVT_CLEANUP_V002",
        "title": "Verify gitlab-runner container removed",
    },
    "gitlab_runner_quadlet_removed": {
        "id": "BSM_FVT_CLEANUP_V003",
        "title": "Verify gitlab-runner quadlet removed",
    },
    "gitlab_runner_services_stopped": {
        "id": "BSM_FVT_CLEANUP_V004",
        "title": "Verify GitLab runner services stopped",
    },
    "gitlab_url_not_accessible": {
        "id": "BSM_FVT_CLEANUP_V005",
        "title": "Verify GitLab URL not accessible",
    },
    "gitlab_directories_removed": {
        "id": "BSM_FVT_CLEANUP_V006",
        "title": "Verify GitLab directories removed",
    },
    "gitlab_services_stopped": {
        "id": "BSM_FVT_CLEANUP_V007",
        "title": "Verify all GitLab services stopped",
    },
    "gitlab_port_free": {
        "id": "BSM_FVT_CLEANUP_V008",
        "title": "Verify GitLab HTTPS port free",
    },

    # =================================================================
    # Cleanup: External GitLab (gitlab_mode: external)
    # =================================================================
    "external_cleanup_project_removed": {
        "id": "BSM_FVT_CLEANUP_V031",
        "title": "Verify the Omnia project is deleted from the external GitLab",
    },
    "external_cleanup_namespace_preserved": {
        "id": "BSM_FVT_CLEANUP_V032",
        "title": "Verify the external GitLab group/namespace is preserved",
    },
    "external_cleanup_ci_resources_removed": {
        "id": "BSM_FVT_CLEANUP_V033",
        "title": "Verify the omnia-ci token, trigger and CI/CD variables are removed",
    },
    "external_cleanup_local_state_removed": {
        "id": "BSM_FVT_CLEANUP_V034",
        "title": "Verify the external setup journal, lock and trigger token are removed",
    },

    # =================================================================
    # Cleanup: BuildStream service and data
    # =================================================================
    "buildstream_container_stopped": {
        "id": "BSM_FVT_CLEANUP_V009",
        "title": "Verify omnia_build_stream container stopped",
    },
    "buildstream_container_removed": {
        "id": "BSM_FVT_CLEANUP_V010",
        "title": "Verify omnia_build_stream container removed",
    },
    "buildstream_quadlet_files_removed": {
        "id": "BSM_FVT_CLEANUP_V011",
        "title": "Verify omnia_build_stream quadlet files removed",
    },
    "buildstream_services_stopped": {
        "id": "BSM_FVT_CLEANUP_V012",
        "title": "Verify omnia_build_stream services stopped",
    },
    "playbook_watcher_service_stopped": {
        "id": "BSM_FVT_CLEANUP_V013",
        "title": "Verify playbook-watcher stopped",
    },
    "playbook_watcher_service_disabled": {
        "id": "BSM_FVT_CLEANUP_V029",
        "title": "Verify playbook-watcher disabled",
    },
    "playbook_watcher_service_file_removed": {
        "id": "BSM_FVT_CLEANUP_V015",
        "title": "Verify playbook-watcher file removed",
    },
    "postgres_container_stopped": {
        "id": "BSM_FVT_CLEANUP_V016",
        "title": "Verify omnia_postgres container stopped",
    },
    "postgres_container_removed": {
        "id": "BSM_FVT_CLEANUP_V017",
        "title": "Verify omnia_postgres container removed",
    },
    "postgres_quadlet_files_removed": {
        "id": "BSM_FVT_CLEANUP_V018",
        "title": "Verify omnia_postgres quadlet files removed",
    },
    "postgres_services_stopped": {
        "id": "BSM_FVT_CLEANUP_V019",
        "title": "Verify omnia_postgres services stopped",
    },
    "buildstream_directories_removed": {
        "id": "BSM_FVT_CLEANUP_V020",
        "title": "Verify BuildStream runtime directories removed",
    },
    "buildstream_runtime_caches_removed": {
        "id": "BSM_FVT_CLEANUP_V021",
        "title": "Verify runtime preserved and Python caches removed",
    },

    # =================================================================
    # NFT: resilience and security
    # =================================================================
    "gitlab_cancel_then_create_new_job": {
        "id": "BSM_NFT_001",
        "title": "Cancel GitLab pipeline and create an independent BSM job",
    },
    "bsm_container_restart_recovery": {
        "id": "BSM_NFT_002",
        "title": "Verify BSM container and persisted job recover after restart",
    },
    "bsm_restart_during_active_stage": {
        "id": "BSM_NFT_003",
        "title": "Verify active BSM job survives API container restart",
    },
    "watcher_restart_during_queued_request": {
        "id": "BSM_NFT_004",
        "title": "Verify watcher restart preserves queued job isolation",
    },
    "protected_endpoints_reject_invalid_tokens": {
        "id": "BSM_NFT_005",
        "title": "Verify protected endpoints reject invalid bearer tokens",
    },
    "scope_authorization_enforced": {
        "id": "BSM_NFT_006",
        "title": "Verify read-only OAuth scope cannot mutate jobs",
    },
    "upload_path_and_filename_protection": {
        "id": "BSM_NFT_007",
        "title": "Verify upload whitelist blocks path traversal",
    },
    "oversized_upload_rejected_without_partial_state": {
        "id": "BSM_NFT_008",
        "title": "Verify oversized upload leaves no partial artifact",
    },
    "secret_redaction_in_logs_and_responses": {
        "id": "BSM_NFT_009",
        "title": "Verify authentication secrets are absent from logs",
    },
    "postgres_quadlet_permissions": {
        "id": "BSM_NFT_010",
        "title": "Verify omnia_postgres quadlet is 0600 root:root",
    },
    "build_stream_quadlet_permissions": {
        "id": "BSM_NFT_011",
        "title": "Verify omnia_build_stream quadlet is 0600 root:root",
    },

    # =========================================================================
    # Prepare Base (./omnia.sh --prepare-base prerequisites)
    # =========================================================================
    "precheck_prepare_base": {
        "id": "BSM_FVT_PREPARE_BASE_E001",
        "title": "Precheck: omnia.env, venv, omnia.sh and base domain credentials",
    },
    "deploy_prepare_base": {
        "id": "BSM_FVT_PREPARE_BASE_E002",
        "title": "Deploy ./omnia.sh --prepare-base",
    },
    "repo_manager_ready": {
        "id": "BSM_FVT_PREPARE_BASE_V001",
        "title": "Verify repo_manager ready: Pulp quadlet, service and container",
    },
    "image_build_manager_ready": {
        "id": "BSM_FVT_PREPARE_BASE_V002",
        "title": "Verify image_build_manager ready: MinIO and registry serving",
    },
    "orchestrator_ready": {
        "id": "BSM_FVT_PREPARE_BASE_V003",
        "title": "Verify orchestrator ready: OpenCHAMI units, containers, volumes, OpenLDAP",
    },

    # =========================================================================
    # Precheck (build_stream.yml --tags precheck)
    # =========================================================================
    "deploy_precheck": {
        "id": "BSM_FVT_PRECHECK_E001",
        "title": "Deploy build_stream.yml --tags precheck",
    },
    "precheck_environment_variables": {
        "id": "BSM_FVT_PRECHECK_V001",
        "title": "Verify omnia.env sets SYSTEM_*, OMNIA_DATA_PATH and OMNIA_PROJECT_NAME",
    },
    "precheck_oim_identity": {
        "id": "BSM_FVT_PRECHECK_V002",
        "title": "Verify hostname -s and hostname -d match omnia.env",
    },
    "precheck_admin_ipv4": {
        "id": "BSM_FVT_PRECHECK_V003",
        "title": "Verify SYSTEM_ADMIN_NIC_IPV4 is assigned to an OIM interface",
    },
    "precheck_data_path_export": {
        "id": "BSM_FVT_PRECHECK_V004",
        "title": "Verify no NFS export lets remote root write OMNIA_DATA_PATH",
    },
    "precheck_containers": {
        "id": "BSM_FVT_PRECHECK_V005",
        "title": "Verify pulp, minio-server and registry containers are running",
    },
    "precheck_credentials": {
        "id": "BSM_FVT_PRECHECK_V006",
        "title": "Verify repo_manager and image_build_manager credential stores exist",
    },
    "precheck_repo_manager_files": {
        "id": "BSM_FVT_PRECHECK_V007",
        "title": "Verify repo_manager credential store, vault key and GitLab input files",
    },
    "precheck_image_build_manager_files": {
        "id": "BSM_FVT_PRECHECK_V008",
        "title": "Verify image_build_manager credential store, vault key and GitLab input files",
    },
    "precheck_orchestrator_files": {
        "id": "BSM_FVT_PRECHECK_V009",
        "title": "Verify orchestrator credential store, vault key and GitLab input files",
    },

    # =========================================================================
    # Prepare (build_stream.yml --tags prepare)
    # =========================================================================
    "deploy_prepare": {
        "id": "BSM_FVT_PREPARE_E001",
        "title": "Deploy build_stream.yml --tags prepare",
    },
    "prepare_containers": {
        "id": "BSM_FVT_PREPARE_V002",
        "title": "Verify omnia_build_stream and omnia_postgres containers and quadlets",
    },
    "prepare_services": {
        "id": "BSM_FVT_PREPARE_V003",
        "title": "Verify omnia_postgres, omnia_build_stream and playbook-watcher services",
    },
    "prepare_status_file": {
        "id": "BSM_FVT_PREPARE_V010",
        "title": "Verify build_stream_status.yml reports prepared with all endpoints",
    },
    "buildstream_directories_present": {
        "id": "BSM_FVT_PREPARE_V011",
        "title": "Verify BuildStream runtime directories exist (ssl, build_stream_root, "
                 "playbook_queue, postgres)",
    },
    "api_runs_non_root": {
        "id": "BSM_FVT_PREPARE_V012",
        "title": "Verify the BuildStream API container runs as a non-root user",
    },
    "no_host_networking": {
        "id": "BSM_FVT_PREPARE_V013",
        "title": "Verify no container uses host networking and only the API port is published",
    },
    "images_pinned_by_digest": {
        "id": "BSM_FVT_PREPARE_V014",
        "title": "Verify the BuildStream and Postgres images are pinned by digest",
    },
    "database_by_container_name": {
        "id": "BSM_FVT_PREPARE_V015",
        "title": "Verify the API reaches Postgres by container name",
    },
    "api_least_privilege": {
        "id": "BSM_FVT_PREPARE_V016",
        "title": "Verify the non-root API user has only the access it needs",
    },
    "shared_path_permissions": {
        "id": "BSM_FVT_PREPARE_V017",
        "title": "Verify host permissions of the paths shared with the API container",
    },

    # =========================================================================
    # Execute (build_stream.yml --tags execute)
    # =========================================================================
    "deploy_execute": {
        "id": "BSM_FVT_EXECUTE_E001",
        "title": "Deploy build_stream.yml --tags execute",
    },
    # --- Execute: GitLab mode (hosted / external) ---
    "gitlab_mode_detected": {
        "id": "BSM_FVT_EXECUTE_V104",
        "title": "Verify gitlab_mode and its inputs in the build_stream input file",
    },
    # --- Execute: build/deploy (automatic + manual), cadence, image cleanup ---
    "build_trigger_pipeline": {
        "id": "BSM_FVT_EXECUTE_V026",
        "title": ("Automatic build: commit the selected catalog (next unused version); "
                  "verify the push started build_pipeline and a job"),
    },
    "build_upload_stage": {
        "id": "BSM_FVT_EXECUTE_V027",
        "title": ("Automatic build: verify upload stage (DB, API) and the committed "
                  "catalog on the host"),
    },
    "build_parse_catalog_stage": {
        "id": "BSM_FVT_EXECUTE_V028",
        "title": "Automatic build: verify parse-catalog stage (DB, API, stage log)",
    },
    "build_create_local_repository_stage": {
        "id": "BSM_FVT_EXECUTE_V029",
        "title": ("Automatic build: verify create-local-repository stage (DB, API, "
                  "stage log)"),
    },
    "build_build_image_stage": {
        "id": "BSM_FVT_EXECUTE_V030",
        "title": "Automatic build: verify build-image stage (DB, API, stage log)",
    },
    "build_repo_manager_status": {
        "id": "BSM_FVT_EXECUTE_V031",
        "title": ("Automatic build: verify Repo Manager repo_status.yml overall_status "
                  "success"),
    },
    "build_image_build_manager_artifacts": {
        "id": "BSM_FVT_EXECUTE_V032",
        "title": ("Automatic build: verify registry image (regctl) and S3 boot files "
                  "for every role"),
    },
    "build_pipeline_records": {
        "id": "BSM_FVT_EXECUTE_V033",
        "title": ("Automatic build: verify GitLab pipeline result and jobs, "
                  "image_groups, images rows"),
    },
    "build_oauth_client_registered": {
        "id": "BSM_FVT_EXECUTE_V077",
        "title": ("Automatic build: verify the OAuth client is registered (BSM_CLIENT_ID, "
                  "BSM_CLIENT_SECRET in GitLab) and created the job"),
    },
    "build_manual_trigger_pipeline": {
        "id": "BSM_FVT_EXECUTE_V034",
        "title": ("Manual build: commit the selected catalog with [skip ci], trigger "
                  "PIPELINE_TYPE=build through the API; verify the pipeline and job "
                  "started"),
    },
    "build_manual_upload_stage": {
        "id": "BSM_FVT_EXECUTE_V035",
        "title": ("Manual build: verify upload stage (DB, API) and the committed "
                  "catalog on the host"),
    },
    "build_manual_parse_catalog_stage": {
        "id": "BSM_FVT_EXECUTE_V036",
        "title": "Manual build: verify parse-catalog stage (DB, API, stage log)",
    },
    "build_manual_create_local_repository_stage": {
        "id": "BSM_FVT_EXECUTE_V037",
        "title": ("Manual build: verify create-local-repository stage (DB, API, stage "
                  "log)"),
    },
    "build_manual_build_image_stage": {
        "id": "BSM_FVT_EXECUTE_V038",
        "title": "Manual build: verify build-image stage (DB, API, stage log)",
    },
    "build_manual_repo_manager_status": {
        "id": "BSM_FVT_EXECUTE_V039",
        "title": ("Manual build: verify Repo Manager repo_status.yml overall_status "
                  "success"),
    },
    "build_manual_image_build_manager_artifacts": {
        "id": "BSM_FVT_EXECUTE_V040",
        "title": ("Manual build: verify registry image (regctl) and S3 boot files for "
                  "every role"),
    },
    "build_manual_pipeline_records": {
        "id": "BSM_FVT_EXECUTE_V041",
        "title": ("Manual build: verify GitLab pipeline result and jobs, image_groups, "
                  "images rows"),
    },
    "build_manual_oauth_client_registered": {
        "id": "BSM_FVT_EXECUTE_V078",
        "title": ("Manual build: verify the OAuth client is registered (BSM_CLIENT_ID, "
                  "BSM_CLIENT_SECRET in GitLab) and created the job"),
    },
    "deploy_trigger_pxe_change": {
        "id": "BSM_FVT_EXECUTE_V042",
        "title": ("Automatic deploy: swap PXE mapping rows in GitLab; verify the push "
                  "started deploy_pipeline"),
    },
    "deploy_select_image": {
        "id": "BSM_FVT_EXECUTE_V043",
        "title": ("Automatic deploy: select the image group; verify the select_image "
                  "job chose it"),
    },
    "deploy_deploy_stage": {
        "id": "BSM_FVT_EXECUTE_V044",
        "title": ("Automatic deploy: play the deploy job; verify deploy stage (DB, API, "
                  "stage log)"),
    },
    "deploy_restart_stage": {
        "id": "BSM_FVT_EXECUTE_V045",
        "title": "Automatic deploy: verify restart stage (DB, API, stage log)",
    },
    "deploy_restart_node_results": {
        "id": "BSM_FVT_EXECUTE_V046",
        "title": ("Automatic deploy: verify restart node-results and failed-nodes "
                  "artifacts"),
    },
    "deploy_validate_stage": {
        "id": "BSM_FVT_EXECUTE_V047",
        "title": "Automatic deploy: verify validate stage (DB, API, stage log)",
    },
    "deploy_pipeline_records": {
        "id": "BSM_FVT_EXECUTE_V048",
        "title": ("Automatic deploy: verify pipeline result, summary PASSED, image "
                  "group PASSED, deploy_count"),
    },
    "deploy_job_image_group_mapping": {
        "id": "BSM_FVT_EXECUTE_V079",
        "title": ("Automatic deploy: verify the job maps to exactly one image group, the "
                  "deployed one"),
    },
    "deploy_manual_trigger_pipeline": {
        "id": "BSM_FVT_EXECUTE_V049",
        "title": ("Manual deploy: trigger PIPELINE_TYPE=deploy through the API for the "
                  "image group; verify the deploy pipeline started"),
    },
    "deploy_manual_select_image": {
        "id": "BSM_FVT_EXECUTE_V050",
        "title": ("Manual deploy: select the image group; verify the select_image job "
                  "chose it"),
    },
    "deploy_manual_deploy_stage": {
        "id": "BSM_FVT_EXECUTE_V051",
        "title": ("Manual deploy: play the deploy job; verify deploy stage (DB, API, "
                  "stage log)"),
    },
    "deploy_manual_restart_stage": {
        "id": "BSM_FVT_EXECUTE_V052",
        "title": "Manual deploy: verify restart stage (DB, API, stage log)",
    },
    "deploy_manual_restart_node_results": {
        "id": "BSM_FVT_EXECUTE_V053",
        "title": "Manual deploy: verify restart node-results and failed-nodes artifacts",
    },
    "deploy_manual_validate_stage": {
        "id": "BSM_FVT_EXECUTE_V054",
        "title": "Manual deploy: verify validate stage (DB, API, stage log)",
    },
    "deploy_manual_pipeline_records": {
        "id": "BSM_FVT_EXECUTE_V055",
        "title": ("Manual deploy: verify pipeline result, summary PASSED, image group "
                  "PASSED, deploy_count"),
    },
    "deploy_manual_job_image_group_mapping": {
        "id": "BSM_FVT_EXECUTE_V080",
        "title": ("Manual deploy: verify the job maps to exactly one image group, the "
                  "deployed one"),
    },
    "cadence_pipeline_trigger_cycle": {
        "id": "BSM_FVT_EXECUTE_V056",
        "title": ("Cadence: build a new image first, upload the selected catalog ([skip "
                  "ci]), trigger a cycle; verify repo sync, bump, commit, pipeline and "
                  "job"),
    },
    "cadence_pipeline_upload_stage": {
        "id": "BSM_FVT_EXECUTE_V057",
        "title": "Cadence: verify upload stage (DB, API, stage log)",
    },
    "cadence_pipeline_parse_catalog_stage": {
        "id": "BSM_FVT_EXECUTE_V058",
        "title": "Cadence: verify parse-catalog stage (DB, API, stage log)",
    },
    "cadence_pipeline_create_local_repository_stage": {
        "id": "BSM_FVT_EXECUTE_V059",
        "title": "Cadence: verify create-local-repository stage (DB, API, stage log)",
    },
    "cadence_pipeline_build_image_stage": {
        "id": "BSM_FVT_EXECUTE_V060",
        "title": "Cadence: verify build-image stage (DB, API, stage log)",
    },
    "cadence_pipeline_deploy_stage": {
        "id": "BSM_FVT_EXECUTE_V061",
        "title": "Cadence: verify deploy stage (DB, API, stage log)",
    },
    "cadence_pipeline_restart_stage": {
        "id": "BSM_FVT_EXECUTE_V062",
        "title": "Cadence: verify restart stage (DB, API, stage log)",
    },
    "cadence_pipeline_validate_stage": {
        "id": "BSM_FVT_EXECUTE_V063",
        "title": "Cadence: verify validate stage (DB, API, stage log)",
    },
    "cadence_pipeline_records": {
        "id": "BSM_FVT_EXECUTE_V064",
        "title": "Cadence: verify GitLab pipeline result, image group PASSED and API job",
    },
    "cadence_pipeline_artifacts": {
        "id": "BSM_FVT_EXECUTE_V081",
        "title": ("Cadence: verify registry image and S3 boot files for every role "
                  "of the cadence image"),
    },
    "cadence_pipeline_restart_node_results": {
        "id": "BSM_FVT_EXECUTE_V082",
        "title": "Cadence: verify restart node-results and failed-nodes artifacts",
    },
    "cadence_disable_takes_effect_live": {
        "id": "BSM_FVT_EXECUTE_V065",
        "title": ("Disable cadence (no restart); trigger a cycle; verify it is skipped "
                  "and no cadence commit or pipeline reaches GitLab"),
    },
    "cadence_reenable_resumes_cycle": {
        "id": "BSM_FVT_EXECUTE_V066",
        "title": ("Re-enable cadence (no restart); trigger a cycle; verify it completes "
                  "and starts the cadence pipeline and a BuildStream job"),
    },
    "pipeline_cleanup_build_image": {
        "id": "BSM_FVT_EXECUTE_V084",
        "title": ("Cleanup pipeline: build a dedicated image group for it (no build when "
                  "pipeline.cleanup_image_group_id is set)"),
    },
    "pipeline_cleanup_trigger_select": {
        "id": "BSM_FVT_EXECUTE_V067",
        "title": ("Cleanup pipeline: take the image group (config or the one built for it), "
                  "trigger PIPELINE_TYPE=cleanup; verify the select_image job chose it"),
    },
    "pipeline_cleanup_run_cleanup_job": {
        "id": "BSM_FVT_EXECUTE_V068",
        "title": ("Cleanup pipeline: play the cleanup job; verify the image group goes "
                  "CLEANING -> CLEANED and the summary reports SUCCESS"),
    },
    "pipeline_cleanup_db_cleaned": {
        "id": "BSM_FVT_EXECUTE_V069",
        "title": ("Cleanup pipeline: verify image_groups CLEANED and cleanup "
                  "audit events (tombstone reported only)"),
    },
    "pipeline_cleanup_s3_deleted": {
        "id": "BSM_FVT_EXECUTE_V070",
        "title": ("Cleanup pipeline: verify no s3://boot-images object of the image "
                  "group is left"),
    },
    "pipeline_cleanup_registry_deleted": {
        "id": "BSM_FVT_EXECUTE_V071",
        "title": "Cleanup pipeline: verify no registry tag of the image group is left",
    },
    "pipeline_cleanup_nfs_removed": {
        "id": "BSM_FVT_EXECUTE_V072",
        "title": "Cleanup pipeline: verify the job's NFS artifact directory is removed",
    },
    "auto_cleanup_precheck": {
        "id": "BSM_FVT_EXECUTE_V073",
        "title": ("Automated cleanup: verify retention settings, BuildStream container "
                  "and playbook-watcher"),
    },
    "auto_cleanup_build_image": {
        "id": "BSM_FVT_EXECUTE_V083",
        "title": ("Automated cleanup: build a dedicated image group for it (no build when "
                  "pipeline.auto_cleanup_image_group_id is set)"),
    },
    "auto_cleanup_run_pass": {
        "id": "BSM_FVT_EXECUTE_V074",
        "title": ("Automated cleanup: mark the image FAILED, run one cleanup_cron pass; "
                  "wait until none is CLEANING"),
    },
    "auto_cleanup_db_updated": {
        "id": "BSM_FVT_EXECUTE_V075",
        "title": ("Automated cleanup: verify build_stream_db (cleaned groups CLEANED, "
                  "audited, tombstone reported only; others kept)"),
    },
    "auto_cleanup_artifacts_removed": {
        "id": "BSM_FVT_EXECUTE_V076",
        "title": ("Automated cleanup: verify S3 objects, registry tags (regctl) and NFS "
                  "artifacts of cleaned groups removed, others untouched"),
    },

    # =========================================================================
    # Cleanup (build_stream.yml --tags cleanup)
    # =========================================================================
    "deploy_cleanup": {
        "id": "BSM_FVT_CLEANUP_E001",
        "title": "Deploy build_stream.yml --tags cleanup",
    },
    "buildstream_api_port_closed": {
        "id": "BSM_FVT_CLEANUP_V025",
        "title": "Verify nothing listens on the BuildStream API port after cleanup",
    },
    "postgres_data_per_backup_flag": {
        "id": "BSM_FVT_CLEANUP_V026",
        "title": "Verify Postgres data and volumes deleted (postgres_backup: false) or "
                 "preserved (true)",
    },
    "buildstream_credentials_per_flag": {
        "id": "BSM_FVT_CLEANUP_V027",
        "title": "Verify build_stream credentials deleted (cleanup_credentials: true) or "
                 "kept (false)",
    },
    "job_data_per_backup_flag": {
        "id": "BSM_FVT_CLEANUP_V030",
        "title": "Verify build_stream_root deleted with Postgres (postgres_backup: false) or "
                 "only the artifact files PostgreSQL references kept (true)",
    },

    # --- Execute: pipeline log observability (ER-BSM-003, suite log_query) ---
    "log_query_target": {
        "id": "BSM_FVT_EXECUTE_V085",
        "title": "Log query: resolve the job under test and its published stage logs",
    },
    "log_query_default_and_custom_tail": {
        "id": "BSM_FVT_EXECUTE_V086",
        "title": "TC-FVT-013: Log query applies the default, custom and boundary tail_lines",
    },
    "log_query_full_retrieval": {
        "id": "BSM_FVT_EXECUTE_V087",
        "title": "TC-FVT-014: Log query full=true returns each complete, bounded stage log",
    },
    "log_query_stage_filter": {
        "id": "BSM_FVT_EXECUTE_V088",
        "title": "TC-FVT-015: Log query stage filter returns exactly that stage",
    },
    "log_query_error_handling": {
        "id": "BSM_FVT_EXECUTE_V090",
        "title": "TC-FVT-016: Log query rejects invalid requests with the documented errors",
    },
    "log_query_scope_enforced": {
        "id": "BSM_FVT_EXECUTE_V091",
        "title": "Log query requires job:read or job:write (403 insufficient_scope)",
    },
    "log_query_stage_log_metadata": {
        "id": "BSM_FVT_EXECUTE_V092",
        "title": "TC-FVT-018: GET /jobs/{id} has_log and log_lines agree with the log query API",
    },
    "log_query_write_time_redaction": {
        "id": "BSM_FVT_EXECUTE_V093",
        "title": "TC-FVT-019: Stage logs on disk hold no secret; published copies are 0644",
    },
    "log_query_ci_console_preview": {
        "id": "BSM_FVT_EXECUTE_V094",
        "title": "TC-FVT-021: CI jobs preview the last BSM_LOG_TAIL_LINES execution-log lines",
    },
    "log_query_ci_cli_templates": {
        "id": "BSM_FVT_EXECUTE_V095",
        "title": "TC-FVT-022: CI jobs print curl templates with <TOKEN> and no credential",
    },
    "log_query_missing_log_file": {
        "id": "BSM_FVT_EXECUTE_V096",
        "title": "TC-FVT-018: A deleted stage log reports has_log=false and returns 404",
    },
    "log_query_unavailable_reasons": {
        "id": "BSM_FVT_EXECUTE_V097",
        "title": "Log query reports pending, legacy, unpublished and binary logs as unavailable",
    },
    "log_query_response_redaction": {
        "id": "BSM_FVT_EXECUTE_V098",
        "title": "TC-FVT-020: Log query redacts secrets at response time; disk is unchanged",
    },
    "log_query_full_truncation": {
        "id": "BSM_FVT_EXECUTE_V099",
        "title": "TC-FVT-014: Log query full=true truncates a log above max_log_response_bytes",
    },
    "log_query_path_escape_rejected": {
        "id": "BSM_FVT_EXECUTE_V100",
        "title": "TC-FVT-016: A stored log path outside the job directory returns 409",
    },
    "log_query_non_owned_job": {
        "id": "BSM_FVT_EXECUTE_V101",
        "title": "TC-FVT-016: Another client's job returns 404 Job not found",
    },
    "log_query_concurrency_limit": {
        "id": "BSM_FVT_EXECUTE_V102",
        "title": "Log query above log_query_max_concurrent returns 503 with Retry-After",
    },
    "log_query_rate_limit": {
        "id": "BSM_FVT_EXECUTE_V103",
        "title": "TC-FVT-017: Log query above log_query_rate_limit returns 429 with Retry-After",
    },

    # --- Execute: external (customer-managed) GitLab ---
    "external_credentials": {
        "id": "BSM_FVT_EXECUTE_V105",
        "title": "Verify external GitLab credentials in the credential store",
    },
    "external_ca_bundle": {
        "id": "BSM_FVT_EXECUTE_V106",
        "title": "Verify the external GitLab CA bundle",
    },
    "external_gitlab_api": {
        "id": "BSM_FVT_EXECUTE_V107",
        "title": "Verify external GitLab version, token and group role over verified TLS",
    },
    "external_project": {
        "id": "BSM_FVT_EXECUTE_V108",
        "title": "Verify the Omnia project in the external GitLab namespace",
    },
    "external_runner": {
        "id": "BSM_FVT_EXECUTE_V109",
        "title": "Verify an operator-provided runner is online for the project",
    },
    "external_ci_token": {
        "id": "BSM_FVT_EXECUTE_V110",
        "title": "Verify the omnia-ci project access token",
    },
    "external_trigger_variables": {
        "id": "BSM_FVT_EXECUTE_V111",
        "title": "Verify the pipeline trigger and CI/CD variables",
    },
    "external_journal": {
        "id": "BSM_FVT_EXECUTE_V112",
        "title": "Verify the external GitLab setup journal",
    },
    "gitlab_runner_network": {
        "id": "BSM_FVT_EXECUTE_V119",
        "title": "Verify GitLab runner network isolation",
    },
    "gitlab_runner_images": {
        "id": "BSM_FVT_EXECUTE_V120",
        "title": "Verify GitLab runner images are digest pinned",
    },
    "gitlab_runner_security": {
        "id": "BSM_FVT_EXECUTE_V121",
        "title": "Verify GitLab runner startup security controls",
    },
    "gitlab_runner_job_network": {
        "id": "BSM_FVT_EXECUTE_V122",
        "title": "Verify executor build and helper containers use the dedicated network",
    },

    # --- Execute: configurable redaction policy (ER-BSM-003 FR-3.3, AC-010) ---
    "redaction_policy_baseline_shipped": {
        "id": "BSM_FVT_EXECUTE_V113",
        "title": "Redaction baseline policy is deployed and loads with its documented rules",
    },
    "redaction_policy_services_start": {
        "id": "BSM_FVT_EXECUTE_V114",
        "title": "API and playbook watcher run with no redaction policy failure",
    },
    "redaction_policy_live_policy": {
        "id": "BSM_FVT_EXECUTE_V115",
        "title": "Installed config builds a policy that redacts baseline data and additions",
    },
    "redaction_policy_invalid_additions": {
        "id": "BSM_FVT_EXECUTE_V116",
        "title": "Invalid operator redaction additions are skipped and reported by id only",
    },
    "redaction_policy_fail_closed": {
        "id": "BSM_FVT_EXECUTE_V117",
        "title": "A broken baseline stops the load; unsafe patterns are refused with a reason",
    },
    "redaction_policy_audit_logs": {
        "id": "BSM_FVT_EXECUTE_V118",
        "title": "Job and event audit logs are redacted with the shared policy",
    },
    "deploy_full_playbook": {
        "id": "BSM_FVT_FULL_PLAYBOOK_E001",
        "title": "Deploy build_stream (complete playbook, no tags)",
    },

    # --- Execute: BuildStream validate stage GitLab setup (ER-MAIN-003 FR-10.2, AC-023) ---
    "gitlab_runner_validate_setup": {
        "id": "BSM_FVT_EXECUTE_V127",
        "title": "Verify GitLab runner connectivity and CA trust for validate stage",
    },
    "gitlab_runner_token_redaction": {
        "id": "BSM_NFT_014",
        "title": "Verify zero GitLab credentials or CA material in logs, report or console",
    },

    # --- Execute: BuildStream GitLab parity and resilience (ER-MAIN-003 FR-10.2, AC-023) ---
    "gitlab_hosted_external_parity": {
        "id": "BSM_FVT_EXECUTE_V128",
        "title": "Verify hosted and external GitLab validate stage parity",
    },
    "gitlab_token_expiry_resilience": {
        "id": "BSM_FVT_EXECUTE_V129",
        "title": "Verify validate stage result resilience on external GitLab token expiry",
    },
    "nft_oci_redaction": {
        "id": "BSM_NFT_012",
        "title": "NFT-009: No regctl command line in the build logs carries an unredacted "
                 "credential",
    },
    "nft_oci_action_lines": {
        "id": "BSM_NFT_013",
        "title": "NFT-009: Each OCI push or package line names its tags and digest",
    },
    # --- Execute: OCI image name (ER-BSM-004, suite oci_metadata) ---
    "oci_registered_names": {
        "id": "BSM_FVT_EXECUTE_V123",
        "title": "TC-FVT-005: Each image stores the OCI name its build_status.yml names, "
                 "next to the S3 name",
    },
    "oci_api_names": {
        "id": "BSM_FVT_EXECUTE_V124",
        "title": "TC-FVT-005: GET /api/v1/images returns image_name and oci_image_name "
                 "matching the table",
    },
    "oci_reader_contract": {
        "id": "BSM_FVT_EXECUTE_V125",
        "title": "TC-FVT-005: The reader selects the local reference, rejects missing, "
                 "invalid and non-success files, and drops over-length names",
    },
    "oci_migration_round_trip": {
        "id": "BSM_FVT_EXECUTE_V126",
        "title": "TC-FVT-006: Migration 012 adds a nullable oci_image_name, keeps rows, "
                 "and downgrades cleanly",
    },
    # --- Execute: hosted GitLab dual-stack and external GitLab URL (ER-BSM-006, suite gitlab_dual_stack) ---
    "gitlab_https_families": {
        "id": "BSM_FVT_EXECUTE_V127",
        "title": "ER-BSM-006 TC-FVT-006: Hosted GitLab answers HTTPS at gitlab_host over each "
                 "declared address family",
    },
    "gitlab_certificate_names_host": {
        "id": "BSM_FVT_EXECUTE_V128",
        "title": "ER-BSM-006 TC-FVT-006: The GitLab certificate names gitlab_host (IP entry only "
                 "for a literal, DNS entry for a hostname) and passes the openssl reissue check",
    },
    "gitlab_nginx_listen": {
        "id": "BSM_FVT_EXECUTE_V129",
        "title": "ER-BSM-006 TC-FVT-006: external_url brackets an IPv6 literal; nginx listens on "
                 "[::] when the GitLab host has IPv6",
    },
    "ipv6_literal_not_reissued": {
        "id": "BSM_FVT_EXECUTE_V130",
        "title": "ER-BSM-006 TC-FVT-006: A certificate that names an IPv6 literal passes the "
                 "openssl -checkip reissue check (stand-in)",
    },
    "oim_identities_only_on_oim": {
        "id": "BSM_FVT_EXECUTE_V131",
        "title": "ER-BSM-006 TC-FVT-007: OIM name and OIM IPv6 are in the GitLab certificate only "
                 "when GitLab runs on the OIM",
    },
    "literal_not_on_host_fails": {
        "id": "BSM_FVT_EXECUTE_V132",
        "title": "ER-BSM-006 TC-FVT-007: An IPv6 gitlab_host not assigned on the GitLab host fails "
                 "the precheck naming the host and address",
    },
    "gitlab_urls_bracketed": {
        "id": "BSM_FVT_EXECUTE_V133",
        "title": "ER-BSM-006 TC-FVT-007: The playbooks, upload role and scheduling service bracket "
                 "an IPv6 gitlab_host (https://[fd00::60]:443)",
    },
    "gitlab_ssh_pinned": {
        "id": "BSM_FVT_EXECUTE_V134",
        "title": "ER-BSM-006 TC-FVT-008: The GitLab host key is pinned for gitlab_host and strict "
                 "SSH succeeds over each declared family",
    },
    "host_key_mismatch_stops": {
        "id": "BSM_FVT_EXECUTE_V135",
        "title": "ER-BSM-006 TC-FVT-008: A host key that differs from the pinned key is refused "
                 "(stand-in)",
    },
    "external_url_forms": {
        "id": "BSM_FVT_EXECUTE_V136",
        "title": "ER-BSM-006 TC-FVT-012: gitlab_external_url accepts a bracketed IPv6 literal and "
                 "rejects an unbracketed one",
    },

}
