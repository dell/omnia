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

"""SVT operator-facing text: test log lines, assertion messages and stage output."""

TEST_LOG_MSGS = {
    "test_ok": "{step} passed",
    "test_failed": "{step} failed (rc={rc})",
    "blocked": "not run: {test} of this stage failed earlier",
    "resumed": "not run again: it passed in attempt {attempt}; the retry resumes at {point}",
    "skip_unless": "{key} is false: skipped (set {key}: true in the theme's test_config to run "
                   "this test)",
}

TEST_ASSERT_MSGS = {
    "test_failed": (
        "{step} failed (rc={rc}).\n"
        "HOW TO FIX:\n"
        "  1. Read the output above (also in the SVT report of the run)\n"
        "  2. Fix the cause, then ./run_validation.sh svt_{theme} {stage} --retry: it resumes at "
        "this test (the tests that passed are not run again). Or start a new run "
        "(./setup_env.sh --theme {theme} --configure)"
    ),
}

STAGE_MSGS = {
    "start": "[{stage}] started (run {run_id}, theme {theme})",
    "passed": "[{stage}] PASSED in {duration}",
    "skipped": "[{stage}] SKIPPED: {reason}",
    "failed": "[{stage}] FAILED after {duration}: {error}",
    "step": "[{stage}] {label}",
    "source_off": "source {source} is off in {path} (telemetry_sources.{source}: no "
                  "metrics_enabled or logs_enabled true); turn it on in the telemetry block "
                  "of user_inputs.yml (then ./setup_env.sh --configure and --install) to run "
                  "this stage",
    "setting_off": "{key} is false in {path}; set observability.{key}: true in "
                   "observability_test_config.yml (then ./setup_env.sh --configure) to run "
                   "this stage",
    "tests_failed": "SVT tests of stage {stage} failed (pytest rc={rc}); see the run "
                    "folder {path}",
    "step_failed": "{label} failed (rc={rc})",
    "no_previous_setup": "no previous Omnia setup ({path} missing): nothing to clean",
    "input_restore": "{domain}: {path} is missing (an earlier cleanup removed it): staging it "
                     "again, the cleanup test reads it",
    "not_installed": "nothing to remove (none of {path} exists): {label} not needed",
    "no_omnia_venv": "the Omnia venv is missing: {label} skipped (needs the Omnia venv)",
    "test_config_placed": "test_config placed: {target}",
    "theme_mismatch": (
        "{path} selects theme {config_theme!r}, not {theme!r}. HOW TO FIX: set "
        "theme: {theme} there and run ./setup_env.sh again, or run "
        "./run_validation.sh svt_{config_theme}"
    ),
    "not_ready": "the OIM is not ready for the SVT:{problems}",
    "ready": "setup checked: inputs configured, Omnia installed, test requirements and "
             "credentials set",
    "stale_input": "WARNING: {path} differs from its src input (./setup_env.sh --yes "
                   "re-stages it)",
    "repo_missing": "{path} not found: run the SVT from an Omnia checkout",
    "no_manifest": "run {run_id} has no initialization stage yet: only its report is "
                   "rendered",
    "output": "[{stage}] output: {row}",
    "state": "{label}: {created} created in this run, {leftover} left behind (statuses a run "
             "should not leave; report only)",
}

SETUP_MSGS = {
    # driver
    "start": "[{action}] started (theme {theme}, log {log})",
    "passed": "[{action}] PASSED in {duration}",
    "skipped": "[{action}] SKIPPED: {reason}",
    "failed": "[{action}] FAILED after {duration}: {error}",
    "all_stopped": "setup stopped at {action}; fix it and run ./setup_env.sh again "
                   "(finished steps are repeated quickly)",
    # configure
    "configure_inputs": "configuring: {inputs} -> src/<domain>/input and src/main/omnia.env "
                        "(profile {profile})",
    "generator_failed": "the dataset generator failed (rc={rc}). HOW TO FIX: correct "
                        "user_inputs.yml as the generator output above says, then run "
                        "./setup_env.sh again",
    "configure_overlay": "dataset overlay: {count} file(s) of {folder} replace the files of "
                         "the same path in the checkout ({copied} changed)",
    "overlay_not_a_file": "{path} is a symbolic link or leaves the dataset folder; the "
                          "dataset overlay holds plain files only. HOW TO FIX: remove it from "
                          "the cluster's dataset in the pipeline project",
    "overlay_outside": "{path} is outside {tree}/ of the checkout; a dataset overlay file "
                       "replaces a file of src/ or test/ only",
    "overlay_failed": "the dataset overlay could not be copied: {error}",
    "configure_flags": "writing the cleanup flags and FVT settings of {config} into the "
                       "suites' test_config.yml",
    "configure_report": "one report for this run: {report_path}/{report_name} "
                        "(run {run_id}); written into every suite's test_config.yml",
    "configure_first": "the inputs are not configured. HOW TO FIX: ./setup_env.sh "
                       "(or ./setup_env.sh --configure)",
    "inputs_changed": (
        "{path} changed after the last configure. HOW TO FIX: ./setup_env.sh "
        "(configures and installs again)"
    ),
    # cleanup
    "cleanup_not_deployed": "{label} skipped: {domain} holds no deployed state (no file under "
                            "{root}/output or {root}/log)",
    "cleanup_disabled": "{label} skipped: cleanup.{domain}.enabled is false",
    "cleanup_nothing": "no cleanup step to run",
    "cleanup_plan": "these cleanup steps delete the previous installation of this OIM:",
    "cleanup_prompt": "Type 'yes' to run them (or re-run with --yes): ",
    "cleanup_confirmed_yes": "confirmed by --yes",
    "initializer_cleanup_plan": "every src/<domain>/domain-init.sh --cleanup "
                                "(input and log artifacts)",
    "cleanup_all_warning": (
        "cleanup_all: omnia.sh --cleanup --all deletes the whole {data} (every domain's "
        "input, output and logs, the credential stores, anything else kept there)"
    ),
    "cleanup_all_credentials": (
        "WARNING: cleanup_credentials is false for {suites}, but cleanup_all deletes "
        "the credential stores with OMNIA_DATA_PATH; ./setup_env.sh asks for them again"
    ),
    "report_inside_data": (
        "the report directory {path} is inside OMNIA_DATA_PATH, which cleanup_all "
        "deletes. HOW TO FIX: set report.report_path in <theme>_test_config.yml outside it "
        "(default: test/system_test/reports)"
    ),
    "report_failed": "WARNING: the SVT report was not updated: {error}",
    "report_written": "report: {path}",
    "cleanup_declined": "cleanup not confirmed: nothing was deleted",
    "cleanup_needs_yes": (
        "cleanup needs a confirmation and no terminal is attached. HOW TO FIX: add --yes"
    ),
    # install
    "previous_setup": "{path} exists: Omnia is set up again on top of it. For a clean "
                      "installation use ./setup_env.sh --install --force (cleanup first)",
    "force_env": "{src} differs from {path}: adding --force-env so the configured values "
                 "are used",
    "catalog_default": "catalog: user_inputs.yml main.catalog is empty; the default catalog "
                       "that omnia.sh -s installs stays active",
    "catalog_resolved": "catalog: user_inputs.yml main.catalog {selection} = {name}",
    "catalog_unknown": "user_inputs.yml main.catalog {selection!r} is not a catalog of "
                       "./omnia.sh --list-catalogs ({count} available). HOW TO FIX: use one of "
                       "the numbers or names it lists, or \"\" for the default catalog",
    "catalog_list_failed": "./omnia.sh --list-catalogs failed (rc={rc}); main.catalog "
                           "cannot be checked",
    "catalog_select": "activating catalog {name}: ./omnia.sh --select-catalog {name}",
    "catalog_select_failed": "./omnia.sh --select-catalog {name} failed (rc={rc}). HOW TO FIX: "
                             "read its output above, fix main.catalog in user_inputs.yml, run "
                             "./setup_env.sh again",
    "omnia_setup": "running ./omnia.sh {command} (it creates the Omnia venv; no activation needed)",
    "omnia_setup_failed": "omnia.sh -s failed (rc={rc}). HOW TO FIX: read its output above "
                          "(also in the log), fix the cause, run ./setup_env.sh again",
    "setup_incomplete": "omnia.sh -s finished but the setup is incomplete:",
    "pulp_cli_missing": "pulp-cli is not importable in {venv}: installing the pinned product "
                        "requirements ({requirements})",
    "pulp_cli_install_failed": "pip install of the pinned product requirements failed (rc={rc}). "
                               "HOW TO FIX: read its output above, fix the cause, run "
                               "./setup_env.sh again",
    "pulp_cli_still_missing": "pulp-cli is still not importable in {venv} after the install. "
                              "HOW TO FIX: check {requirements} and the venv, then run "
                              "./setup_env.sh again",
    "refresh_inputs": "unattended: domain-init.sh --force for {domain} (its runtime inputs "
                      "differ from src)",
    "stale_input": (
        "WARNING: {path} differs from its src input (domain-init kept the existing "
        "file). To use the src value: answer y when asked, or add --yes"
    ),
    "requirements": "installing the {domain} test requirements into {venv}",
    "requirements_current": "{domain} test requirements already in {venv} (unchanged): skipped",
    "requirements_outdated": "not installed or changed: {domains}. "
                             "HOW TO FIX: ./setup_env.sh --install",
    "install_first": "Omnia was not installed by the SVT. HOW TO FIX: ./setup_env.sh",
    "install_failed": "the last install failed ({error}). HOW TO FIX: ./setup_env.sh",
    "install_again": "the inputs were configured again after the last install. HOW TO FIX: "
                     "./setup_env.sh",
    # creds
    "setup_missing": "Omnia is not set up (omnia.sh -s has not run). HOW TO FIX: "
                     "./setup_env.sh (or ./setup_env.sh --install) first:",
    "unknown_domain": "unknown domain {domain!r}; use one of: {known}",
    "creds_run": "test/{suite}/setup_env.sh {command} in the Omnia venv (prompts are not logged)",
    "files_not_enabled": "PowerScale CSI is not enabled (enable_powerscale_csi is not true in "
                         "src/orchestrator/input/omnia_config.yml): no file is copied",
    "files_bad_path": "cluster {cluster}: {key} must be an absolute path without '..' (it is "
                      "{value!r}). HOW TO FIX: set it in user_inputs.yml (default "
                      "$ORCHESTRATOR_DATA_PATH/input/$OMNIA_PROJECT_NAME/{name}), then "
                      "./setup_env.sh --configure",
    "files_same_path": "cluster {cluster}: the secret and the values file have the same path "
                       "{path}. HOW TO FIX: give each its own path in user_inputs.yml",
    "files_no_folder": "cluster {cluster}: the folder of {key} ({folder}) does not exist. HOW TO "
                       "FIX: install first (./setup_env.sh --install), or point the path at a "
                       "folder that exists",
    "files_missing": "enable_powerscale_csi is true but {path} is missing. HOW TO FIX: put "
                     "{name} in the cluster's folder of the GitLab project "
                     "(clusters/<cluster>/<dataset>/{name}), or, run by hand, in {folder}; then "
                     "./setup_env.sh --stage-files",
    "files_empty": "enable_powerscale_csi is true but {path} has no content (only the header). "
                   "HOW TO FIX: paste the real {name} in the cluster's folder of the GitLab "
                   "project (clusters/<cluster>/<dataset>/{name}) or, run by hand, in "
                   "{folder}; then ./setup_env.sh --stage-files",
    "files_example": "enable_powerscale_csi is true but {path} is still the reference example "
                     "({example}). HOW TO FIX: edit {name} for your array (secret.yaml: "
                     "clusterName and endpoint; values.yaml: isiPath and the driver settings) in "
                     "the cluster's folder of the GitLab project "
                     "(clusters/<cluster>/<dataset>/{name}) or, run by hand, in {folder}; "
                     "then ./setup_env.sh --stage-files",
    "files_invalid": "{path} is not valid YAML: {error}. HOW TO FIX: correct {name} where you "
                     "put it, then ./setup_env.sh --stage-files",
    "files_unreadable": "omnia_config.yml is not readable: {error}. HOW TO FIX: "
                        "./setup_env.sh --configure",
    "files_copied": "  {name} -> {target} (mode 0600, plaintext: the orchestrator encrypts its "
                    "own copy)",
    "creds_state": "  {domain:<20} {state}",
    "creds_openbao": "reading {domains} from OpenBao {server} ({path}/<domain>); only the field "
                     "names are shown",
    "creds_openbao_failed": "OpenBao: {error}",
    "creds_next": "credentials stored. The 'Next steps' (./run_validation.sh fvt_...) and the "
                  "'No SSH credentials' lines above are printed by test/{suite}/setup_env.sh "
                  "for the FVT and do not apply to the SVT. Next: "
                  "./run_validation.sh svt_{theme} all",
    "creds_failed": "the credential setup failed (rc={rc}); see the output above",
    "external_creds_unattended": "{settings} is on, but its OME/SFM appliance credentials "
                                 "cannot be prompted without a terminal: run ./setup_env.sh "
                                 "--theme {theme} in a terminal (or bash setup_env.sh "
                                 "--set-external-creds in test/telemetry)",
    "external_creds_failed": "the OME/SFM appliance credentials were not set (rc={rc}); see "
                             "the output above",
    "external_creds_missing": "the OME/SFM appliance credentials file {path} was not written",
    "creds_all_set": "every domain credential store is already set "
                     "(change one with ./setup_env.sh --update-domain-creds --domain <d>)",
    "creds_need_stdin": (
        "credential stores missing: {domains}, and no terminal to ask on. HOW TO FIX: pipe "
        "the JSON keyed by domain to stdin, e.g. provider | ./setup_env.sh --yes"
    ),
    "creds_stdin_too_large": "the credential JSON on stdin exceeds {limit} bytes",
    "creds_stdin_invalid": "the credential JSON on stdin must be one object keyed by domain, "
                           "each value an object of fields, e.g. {\"telemetry\": "
                           "{\"bmc_username\": ...}} (values are never printed)",
    "creds_incomplete": "still missing: {domains}. HOW TO FIX: "
                        "./setup_env.sh --set-domain-creds --domain <domain>",
    "creds_after_install": "set after the install (./setup_env.sh)",
    "creds_missing": "{domain} credentials are missing at {path}. HOW TO FIX: "
                     "./setup_env.sh --set-domain-creds --domain {domain}",
    # checks (omnia_func)
    "no_omnia_env": "{path} is missing: omnia.sh -s has not run. "
                    "HOW TO FIX: ./setup_env.sh",
    "env_key_missing": "{key} is not set in {path}. HOW TO FIX: set it in user_inputs.yml "
                       "(main.omnia_env), then ./setup_env.sh",
    "setup_path_missing": "{path} is missing: omnia.sh -s did not complete. "
                          "HOW TO FIX: ./setup_env.sh",
    "venv_not_active": (
        "the Omnia venv {venv} is not active and could not be activated (active: {active}). "
        "HOW TO FIX: ./setup_env.sh (creates it), or {hint}"
    ),
}

RUN_MSGS = {
    "started": "run {run_id} started for theme {theme}: every step until the next "
               "./setup_env.sh --configure goes into {report_path}",
    "previous": "previous run {run_id} ({state}) stays in {report_path}",
    "none": "no SVT run is started. HOW TO FIX: ./setup_env.sh --configure starts one "
            "(./setup_env.sh with no action runs every step)",
    "theme_changed": "run {run_id} was started for theme {run_theme}, not {theme}. "
                     "HOW TO FIX: ./setup_env.sh --theme {theme} --configure starts a "
                     "run for {theme}",
    "settings_changed": "the report settings of the theme's test_config changed since run "
                        "{run_id} "
                        "was started ({field}: {old} -> {new}). HOW TO FIX: "
                        "./setup_env.sh --configure starts a new run",
    "failed": "run {run_id} has a failed step: {step} ({error}). A failed run takes no "
              "further step. HOW TO FIX: fix the cause, then ./setup_env.sh --configure "
              "starts a new run (the installation and the credentials are kept)",
    "fvt_failed": "run {run_id} has failed SVT sections: {modules}. A failed "
                  "run takes no further step. HOW TO FIX: fix the cause, then "
                  "./setup_env.sh --configure starts a new run",
    "report_theme": "{report} already holds run {run_id} of theme {report_theme}, not "
                    "{theme}. HOW TO FIX: clear report.run_id in the theme's test_config (a new "
                    "run id) or use another report_path",
    "run_id_mismatch": "--run-id {given} is not the current run {run_id} (set by "
                       "./setup_env.sh --configure). HOW TO FIX: drop --run-id, or "
                       "./setup_env.sh --configure to start a new run",
    "marked_failed": "run {run_id} is now failed at {step}; the next step needs a new run: "
                     "./setup_env.sh --configure",
    "retry_other": "--retry: run {run_id} failed at {step}, which is not what this command "
                   "runs ({allowed}). HOW TO FIX: retry that step first, or "
                   "./setup_env.sh --configure starts a new run",
    "retrying": "retrying run {run_id}: {step} failed earlier ({error}); the new attempt "
                "replaces it in the report and the earlier one is kept in its history",
    "retry_resume": "--retry resumes at {stage}: the stages before it passed in this run",
    "retry_done": "--retry: every stage of run {run_id} already passed; only summary runs",
    "skip_stages": "'all' leaves out: {stages} (theme {theme}; --skip-stages none runs every "
                   "stage, --skip-stages <a,b> leaves out others)",
    "skip_reason": "left out of 'all' (theme {theme}: its default, --skip-stages, or a stage "
                   "turned off in {theme}_test_config.yml stages:); run it by name with "
                   "./run_validation.sh svt_{theme} <stage>",
    "skip_unknown": "--skip-stages: unknown stage(s) {names}; the theme stages are: {stages} "
                    "('none' runs every stage)",
}

CATALOG_MSGS = {
    "invalid": "{path}: catalog_build.{key}: {problem}",
    "unknown_catalog": "catalog {selection!r} is not in ./omnia.sh --list-catalogs. "
                       "HOW TO FIX: use one of the names or numbers it lists",
    "catalog_file_missing": "catalog file {path} not found",
    "skip_aarch64": "skipped: contains aarch64 ({layers}); include_aarch64 is false",
    "aarch64_host_missing": "include_aarch64 is true but "
                            "image_build_manager.image_build_config.aarch64_inventory_host_ip "
                            "is empty in user_inputs.yml. HOW TO FIX: set it, then "
                            "./setup_env.sh --theme catalog_build",
    "plan_header": "catalog plan ({count} catalog(s), {run} to run) -> {path}:",
    "plan_line": "  {stage:<12} {mark:<5} {catalog}{reason}",
    "steps_header": "steps per catalog (exec, then verify): {steps}",
    "settings": "settings: {settings}",
    "plan_missing": "no catalog plan for run {run_id} ({path}). HOW TO FIX: "
                    "./setup_env.sh --theme catalog_build --configure",
    "plan_other_run": "the catalog plan {path} belongs to run {plan_run}, not {run_id}. "
                      "HOW TO FIX: ./setup_env.sh --theme catalog_build --configure",
    "inputs_written": "runtime inputs: {details}",
    "override_applied": "override: {source} -> {target}",
    "repo_missing": "repo_policies: {key} is not a repository of {path}",
    "no_runtime_input": "{path} is missing: run ./setup_env.sh --theme catalog_build first",
    "leftovers_stopped": "stopped what the failed {domain} step left running "
                         "(orphaned ansible-playbook and children): pids {pids}",
}

LOCK_MSGS = {
    "held": "another SVT step is running on this OIM: {step} (pid {pid}, run {run_id}, "
            "heartbeat {heartbeat}). HOW TO FIX: wait for it, or stop it; a lock whose "
            "process is gone is taken over automatically",
    "interrupted": "WARNING: the previous step {step} (pid {pid}) ended without an outcome "
                   "(interrupted: kill, lost SSH session or reboot; last heartbeat "
                   "{heartbeat}); it is recorded as interrupted",
    "other_process": "WARNING: another test process is running on this OIM and may "
                     "interfere: {process}",
    "ctrl_c": "interrupted by Ctrl-C",
}

CONFIG_MSGS = {
    "unknown_key": "{path}: unknown key(s) {names}. Known: {known}",
    "invalid_catalog": "{path}: {where} must be a catalog number of ./omnia.sh "
                       "--list-catalogs, the absolute path of a catalog file, or \"\" "
                       "(got {value!r})",
    "settings_current": "  the FVT settings of the theme already match",
    "unreadable": "{path}: cannot read ({error})",
    "invalid_yaml": "{path}: invalid YAML: {error}",
    "not_mapping": "{path}: {where} must be a key: value mapping",
    "not_bool": "{path}: {where} must be true or false, not {value!r}",
    "invalid_host": "{path}: {where} must be an IP address or host name, or \"\" "
                    "(got {value!r})",
    "invalid_port": "{path}: {where} must be a port number 1-65535 (got {value!r})",
    "unknown_theme": "{path}: theme {theme!r} is not supported (supported: {known})",
    "unknown_suite": "{path}: cleanup has unknown suite(s) {names} (known: {known})",
    "cleanup_moved": (
        "{theme_path} has a cleanup block. The cleanup is shared by every theme and is set only "
        "in the cleanup block of {path}: move it there and delete it from the theme file"
    ),
    "unknown_flag": "{path}: cleanup.{suite} has unknown key(s) {names} (known: {known})",
    "suite_section_missing": "{path}: has no {section!r} section to write the cleanup flags into",
    "suite_key_missing": "{path}: has no {key!r} key; the suite no longer supports this flag",
    "flag_set": "  {path}: {key}: {old} -> {new}",
    "drift": "WARNING: {count} value(s) of the suites' test_config.yml no longer matched this "
             "run (edited since configure); written again:",
    "flags_current": "  every suite's cleanup flags already match <theme>_test_config.yml",
    "report_current": "  every suite already writes into this report and run",
    "unknown_report_key": "{path}: report has unknown key(s) {names} (known: {known})",
    "invalid_report_value": "{path}: report.{key} has an invalid value {value!r}",
    "unknown_openbao_key": "{path}: openbao has unknown key(s) {names} (known: {known})",
    "invalid_openbao_value": "{path}: openbao.{key} has an invalid value {value!r}: {why}",
    "invalid_choice": "{path}: {where} must be one of {choices} (got {value!r})",
}
