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
"""The ER-IMG-001 unit cases (TC-UT-001, 002, 003, 004, 006, 007, 008) stay mapped to their tests.

Each ER test case lists the unit tests that implement it. The map is checked three ways: every
named test exists in its file, the README table lists the same names, and no ER case is empty, so
a result recorded against a case ID always points at tests that exist.
"""

import ast
from pathlib import Path

UT_DIR = Path(__file__).resolve().parent
CONTRACT = "test_ipv6_dual_stack_contract.py"
CASES = "test_ipv6_er_unit_cases.py"
TOOLING = "test_image_tooling_validation.py"
CASE_TESTS = {
    "TC-UT-001": {
        CASES: [
            "test_every_documented_message_of_the_story_exists_in_the_role_variables",
            "test_a_missing_input_changes_no_state_before_the_check_fails",
        ],
        CONTRACT: [
            "test_failure_and_warning_messages_live_in_role_vars",
            "test_regex_search_conditions_are_explicit_booleans",
            "test_schema_does_not_add_a_bucket_property",
            "test_readme_does_not_describe_a_proxy",
        ],
    },
    "TC-UT-002": {
        CASES: [
            "test_load_config_reads_the_oim_identity_from_the_environment",
            "test_load_config_derives_the_name_when_the_export_is_absent",
            "test_load_config_falls_back_to_the_documented_defaults",
        ],
        CONTRACT: [
            "test_missing_oim_hostname_fails_naming_the_inputs",
            "test_hostname_must_resolve_to_declared_addresses",
            "test_hostname_resolving_to_both_families_passes",
            "test_precheck_also_validates_the_oim_hostname",
        ],
    },
    "TC-UT-003": {
        CASES: [
            "test_minio_and_registry_publish_only_their_own_ports_on_all_addresses",
            "test_ipv6_probes_are_skipped_in_ipv4_only_mode_and_ipv4_still_runs",
        ],
        CONTRACT: [
            "test_minio_probes_run_even_when_minio_is_already_active",
            "test_minio_ipv6_failure_names_address_and_port",
            "test_minio_console_is_probed_separately_for_each_family",
            "test_podman_ipv6_precheck_skips_external_s3",
            "test_podman_ipv6_precheck_distinguishes_a_flag_only_network",
            "test_registry_checks_each_family_and_the_container_network",
        ],
    },
    "TC-UT-004": {
        CASES: [
            "test_registry_host_is_the_oim_hostname_never_an_address",
            "test_registry_host_falls_back_to_the_fqdn_of_the_short_name_and_domain",
            "test_s3_endpoint_is_the_hostname_for_minio_and_passed_through_for_external",
        ],
        CONTRACT: [
            "test_boot_endpoint_is_derived_per_provider",
            "test_boot_endpoint_is_empty_for_local_minio",
            "test_build_status_template_uses_the_derived_value_without_an_ipv4_default",
            "test_ignored_boot_endpoint_warns_and_pauses_ten_seconds",
        ],
    },
    "TC-UT-006": {
        CASES: ["test_endpoint_url_forms_are_accepted_or_rejected"],
        CONTRACT: [
            "test_boot_endpoint_schema_rejects_ipv6_literals",
            "test_boot_endpoint_validation_covers_bracketed_and_unbracketed_ipv6",
            "test_ipv6_boot_endpoint_is_rejected_saying_it_must_be_reachable_over_ipv4",
            "test_other_malformed_boot_endpoint_gets_the_accepted_form",
            "test_valid_boot_endpoints_pass_the_schema",
        ],
    },
    "TC-UT-007": {
        TOOLING: [
            "test_the_requirements_name_the_three_components_for_rhel",
            "test_a_complete_base_satisfies_every_image",
            "test_a_group_can_supply_what_the_base_lacks_but_the_base_image_still_fails",
            "test_architecture_suffixes_and_blank_entries_are_normalised",
            "test_a_similarly_named_package_does_not_satisfy_a_component",
            "test_each_catalog_base_version_is_checked_on_its_own",
            "test_os_family_maps_the_rhel_family_and_leaves_others_unvalidated",
            "test_the_message_names_each_image_with_the_components_it_lacks",
            "test_the_role_task_passes_a_complete_configuration",
            "test_the_role_task_fails_naming_the_functional_group_and_the_component",
            "test_the_role_task_points_at_the_catalog_in_catalog_mode",
            "test_an_unknown_os_is_reported_as_not_validated_never_as_passed",
            "test_the_validation_runs_between_resolution_and_the_repository_fetch",
        ],
    },
    "TC-UT-008": {
        CASES: [
            "test_no_any_interface_fallback_when_the_admin_ipv4_is_on_no_interface",
            "test_an_ipv6_on_no_interface_fails_naming_the_available_addresses",
        ],
        CONTRACT: [
            "test_rejected_ipv6_classes_are_named",
            "test_unique_local_and_global_unicast_are_accepted",
            "test_ipv6_check_reports_class_before_interface",
            "test_ipv6_must_be_on_the_admin_interface",
            "test_minio_console_is_probed_separately_for_each_family",
        ],
    },
}


def functions_of(file_name):
    """Return the names of the module-level functions of a unit-test file."""
    tree = ast.parse((UT_DIR / file_name).read_text(encoding="utf-8"))
    return {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}


def test_every_mapped_test_exists_in_its_file():
    """A name in the map that no longer exists is reported with its case."""
    missing = [
        (case, file_name, name)
        for case, files in CASE_TESTS.items()
        for file_name, names in files.items()
        for name in names
        if name not in functions_of(file_name)
    ]
    assert not missing, missing


def test_every_er_case_has_at_least_one_test_in_each_listed_file():
    """No ER case is empty, so a recorded result always points at tests."""
    assert sorted(CASE_TESTS) == [
        "TC-UT-001",
        "TC-UT-002",
        "TC-UT-003",
        "TC-UT-004",
        "TC-UT-006",
        "TC-UT-007",
        "TC-UT-008",
    ]
    assert all(names for files in CASE_TESTS.values() for names in files.values())


def test_the_readme_table_lists_every_mapped_test():
    """The README row of a case names the same tests as the map."""
    rows = {
        line.split("|")[1].strip(): line
        for line in (UT_DIR / "README.md").read_text(encoding="utf-8").splitlines()
        if line.startswith("| TC-UT-")
    }
    for case, files in CASE_TESTS.items():
        for names in files.values():
            for name in names:
                assert f"`{name}`" in rows.get(case, ""), (case, name)
