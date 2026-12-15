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
Discovery — Functions

Common utilities come from the omnia_auto package.
Module-specific functions remain here.
"""

from typing import Any, Dict

# --- Common (from omnia_auto package) ---
from omnia_auto import (
    Colors,
    Symbols,
    log,
    set_debug_mode,
    TestLogger,
    get_test_output,
    get_testinfra_host,
    load_test_config,
    load_test_credentials,
    get_module_root,
    run_on_host,
    is_local_execution,
    TestReport,
    get_current_report,
    set_current_report,
    build_report_name,
    record_playbook_failure,
    run_playbook as _run_playbook,
)
from ..vars.common_vars import PLAYBOOK_ENTRY_POINT, PLAYBOOK_WORKDIR

# --- Discovery verification ---
from .discovery_func import (
    check_input_config_exists,
    check_network_spec_exists,
    check_credentials_present,
    check_output_dir_exists,
    check_pxe_mapping_created,
    check_pxe_mapping_columns,
    check_pxe_mapping_has_rows,
    check_discovery_report_created,
    check_pxe_mapping_symlink,
    check_clone_status,
    check_output_dir_removed,
    check_credentials_removed,
    check_credentials_preserved,
    check_pxe_mapping_files_removed,
    check_discovery_report_files_removed,
    check_status_files_removed,
    check_log_files_removed,
    check_log_files_preserved,
    # PXE Mapping Validation (V007-V009, V014)
    check_functional_groups_supported,
    check_flexible_group_mapping,
    check_ip_correlation,
    check_parent_service_tag,
    check_pxe_mapping_orchestrator_contract,
    # IB Validation (V016-V021)
    check_ib_conditional_population,
    check_ib_ipv4_format,
    check_ib_ipv6_format,
    check_ib_ip_uniqueness,
    check_pxe_mapping_all_columns,
    check_bmc_mac_populated,
    # XNAME and Status Validation (V022-V024)
    check_xname_column_present,
    check_xname_values_unique,
    check_discovery_status_mechanism,
    # Magellan Validation (V025-V036)
    check_magellan_admin_inventory_validated,
    check_magellan_admin_inventory_carryforward,
    check_magellan_inventory_expansion_ips,
    check_magellan_inventory_expansion_slots,
    check_magellan_redfish_config_loaded,
    check_magellan_idrac_collection_service_tags,
    check_magellan_idrac_collection_mac_addresses,
    check_magellan_credential_no_leak,
    check_magellan_credential_re_encrypted,
    check_magellan_group_from_inventory,
    check_magellan_xname_location_based,
)

# --- OME Integration (V010-V013) ---
from .ome_func import (
    check_ome_static_groups_match,
    check_ome_unassigned_devices,
    check_admin_mac_validation,
    check_ib_nic_name_validation,
    clear_ome_cache,
    close_ome_session,
    get_discovery_mechanism,
)

# --- Dual-Stack Input Validation (V004-V012) ---
from .dual_stack_func import (
    check_console_address_accepted,
    check_console_address_rejected,
    check_dual_stack_network_spec_valid,
    check_network_spec_rejected,
    check_omrs_ipv6_url_bracketed,
    check_magellan_bmc_ipv6_empty,
    check_canonical_header_layout,
    # Real-input checks (read actual config from target host)
    check_real_console_address,
    check_real_console_address_not_invalid,
    check_real_network_spec_validation,
    check_real_network_spec_prefix,
    check_real_omrs_console_address,
    check_real_omrs_address_not_invalid,
    check_real_magellan_bmc_ipv6,
    check_real_canonical_header,
    check_real_alias_conflict,
)

# --- Dual-Stack Output Validation (ER-DISC-001 V041-V044) ---
from .discovery_func import (
    check_ipv6_columns_in_mapping,
    check_admin_ipv6_derivation,
    check_discovery_report_ipv6_status,
    check_bmc_ipv6_column,
)

# --- Validation ---
from .validation_func import (
    validate_test_config,
    validate_all,
    ConfigValidationError,
)


def run_playbook(extra_vars=None, **kwargs) -> Dict[str, Any]:
    """Wrapper that injects module-specific playbook and workdir."""
    return _run_playbook(
        playbook=kwargs.pop("playbook", PLAYBOOK_ENTRY_POINT),
        playbook_workdir=kwargs.pop("playbook_workdir", PLAYBOOK_WORKDIR),
        extra_vars=extra_vars,
        **kwargs,
    )
