# Copyright 2025 Dell Inc. or its subsidiaries. All Rights Reserved.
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
Dell iDRAC Telemetry - FAST Enable All Reports.

Optimized with parallel processing and connection pooling.
Supports iDRAC 9 and iDRAC 10.
"""

DOCUMENTATION = r'''
---
module: enable_telemetry_service
short_description: Enable all telemetry reports on iDRAC nodes via Redfish
version_added: "2.3.0"
description:
  - Enables the Redfish TelemetryService and all available
    MetricReportDefinitions on one or more iDRAC nodes.
  - Uses parallel processing (ThreadPoolExecutor) at both the server and
    report level for high throughput across large fleets.
  - Supports iDRAC 9 and iDRAC 10 firmware with 37 known report types.
options:
  idrac_ips:
    description: List of iDRAC IP addresses to configure.
    type: list
    elements: str
    required: true
  username:
    description: iDRAC username for Redfish authentication.
    type: str
    required: true
  password:
    description: iDRAC password for Redfish authentication.
    type: str
    required: true
  parallel_jobs:
    description: Maximum number of servers to configure in parallel.
    type: int
    default: 64
  timeout:
    description: HTTP request timeout in seconds per Redfish call.
    type: int
    default: 30
  exclude_reports:
    description: List of report names to skip during enablement.
    type: list
    elements: str
    default: []
author:
  - Dell Technologies (@dell)
'''

EXAMPLES = r'''
- name: Enable telemetry on all iDRAC nodes
  omnia.telemetry.enable_telemetry_service:
    idrac_ips: "{{ telemetry_idrac_ips }}"
    username: "{{ idrac_username }}"
    password: "{{ idrac_password }}"
    parallel_jobs: 32

- name: Enable telemetry excluding GPU reports
  omnia.telemetry.enable_telemetry_service:
    idrac_ips: "{{ telemetry_idrac_ips }}"
    username: "{{ idrac_username }}"
    password: "{{ idrac_password }}"
    exclude_reports:
      - GPUMetrics
      - GPUStatistics
'''

RETURN = r'''
changed:
  description: Whether telemetry was enabled on any server.
  type: bool
  returned: always
success_count:
  description: Number of servers successfully configured.
  type: int
  returned: always
  sample: 10
failed_count:
  description: Number of servers that failed configuration.
  type: int
  returned: always
  sample: 2
total_reports_enabled:
  description: Total individual reports enabled across all servers.
  type: int
  returned: always
  sample: 370
total_reports_failed:
  description: Total individual reports that failed to enable.
  type: int
  returned: always
  sample: 0
total_reports_skipped:
  description: Total individual reports skipped (excluded).
  type: int
  returned: always
  sample: 20
duration_seconds:
  description: Wall-clock duration of the operation in seconds.
  type: float
  returned: always
  sample: 45.32
success_results:
  description: Per-server results for successful configurations.
  type: list
  elements: dict
  returned: always
failed_results:
  description: Per-server results for failed configurations.
  type: list
  elements: dict
  returned: always
msg:
  description: Summary message.
  type: str
  returned: always
  sample: "Telemetry enabled on 10/12 servers (370 reports)"
'''

import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Dict, List, Optional, Any, Tuple
import requests
import urllib3
from ansible.module_utils.basic import AnsibleModule
# pylint: disable-next=import-error,no-name-in-module
from ansible.module_utils.bmc_address import format_url_host

# Disable SSL warnings
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
#####################################################
# ALL 37 TELEMETRY REPORTS (iDRAC 9 & 10)
#####################################################

ALL_REPORTS: List[str] = [
    "AggregationMetrics", "CPUMemMetrics", "CPURegisters",
    "CPUSensor", "MemoryMetrics", "MemorySensor",
    "NVMeSMARTData", "StorageDiskSMARTData", "StorageSensor",
    "NICSensor", "NICStatistics", "FCPortStatistics",
    "FCSensor", "SFPTransceiver", "InfiniBandStatistics",
    "PSUMetrics", "PowerMetrics", "PowerStatistics",
    "FanSensor", "ThermalMetrics", "ThermalSensor",
    "GPUMetrics", "GPUStatistics", "GPUSubsystemPower", "FPGASensor",
    "Sensor", "SerialLog", "SystemUsage", "x86SubsystemPower",
    "OME-ISM-MetricsData", "OME-PMP-Power-B",
    "OME-SFPTransceiver-Metrics", "OME-Telemetry-FCPortStatistics",
    "OME-Telemetry-GPU-Aggregate", "OME-Telemetry-GPU-Aggregate-1",
    "OME-Telemetry-NIC-Statistics", "OME-Telemetry-SMARTData",
]

def get_report_definitions(
    ip_address: str,
    user: str,
    password: str,
    session: requests.Session,
    timeout: int,
) -> Tuple[Optional[List[str]], str]:
    """Fetch available report definitions from iDRAC.

    Returns:
        (report names or None, error reason when report names are None)
    """
    url = (
        f"https://{format_url_host(ip_address)}"
        "/redfish/v1/TelemetryService/MetricReportDefinitions"
    )
    try:
        response = session.get(
            url,
            auth=(user, password),
            verify=False,  # nosec B501 - iDRAC BMC uses self-signed certificates
            timeout=timeout,
        )
        if response.status_code != 200:
            return None, f"HTTP {response.status_code}"
        data = response.json()
        return [
            member['@odata.id'].split('/')[-1]
            for member in data.get('Members', [])
        ], ""
    except (requests.exceptions.RequestException, ValueError, KeyError) as exc:
        return None, f"{type(exc).__name__}: {exc}"


def enable_report(
    session: requests.Session,
    url: str,
    user: str,
    password: str,
    timeout: int,
) -> bool:
    """Enable a single telemetry report."""
    try:
        data = {
            "MetricReportDefinitionEnabled": True,
            "Status": {"State": "Enabled"}
        }
        response = session.patch(
            url,
            json=data,
            auth=(user, password),
            verify=False,  # nosec B501 - iDRAC BMC uses self-signed certificates
            timeout=timeout,
        )
        return response.status_code in [200, 202, 204]
    except requests.exceptions.RequestException as exc:
        logging.warning("Failed to enable report at %s: %s", url, exc)
        return False


def enable_reports_parallel(
    session: requests.Session,
    base_url: str,
    reports_to_enable: List[str],
    user: str,
    password: str,
    timeout: int,
    report_workers: int = 10,
) -> Tuple[List[str], List[str]]:
    """Enable multiple reports in parallel."""
    enabled_reports: List[str] = []
    failed_reports: List[str] = []

    report_urls = {
        report: f"{base_url}/MetricReportDefinitions/{report}"
        for report in reports_to_enable
    }

    with ThreadPoolExecutor(max_workers=report_workers) as executor:
        future_to_report = {
            executor.submit(enable_report, session, url, user, password, timeout): report
            for report, url in report_urls.items()
        }
        for future in as_completed(future_to_report):
            report_name = future_to_report[future]
            if future.result():
                enabled_reports.append(report_name)
            else:
                failed_reports.append(report_name)

    return enabled_reports, failed_reports


def configure_server(
    ip_address: str,
    user: str,
    password: str,
    timeout: int,
    exclude_reports: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Configure telemetry for a single server."""
    session = requests.Session()
    session.verify = False  # nosec B501 - iDRAC BMC uses self-signed certificates
    exclude_reports = exclude_reports or []

    try:
        base_url = f"https://{format_url_host(ip_address)}/redfish/v1/TelemetryService"

        # Step 1: Enable Telemetry Service
        response = session.patch(
            base_url,
            json={"ServiceEnabled": True},
            auth=(user, password),
            timeout=timeout,
        )

        if response.status_code not in [200, 202, 204]:
            return {
                "ip": ip_address,
                "status": "failed",
                "message": f"Service HTTP {response.status_code}"
            }

        # Step 2: Get available reports
        available_reports, reports_error = get_report_definitions(
            ip_address, user, password, session, timeout
        )
        if not available_reports:
            return {
                "ip": ip_address,
                "status": "failed",
                "message": f"Cannot get report definitions: {reports_error or 'none available'}"
            }

        # Step 3: Filter out excluded reports
        reports_to_enable = [
            r for r in available_reports if r not in exclude_reports
        ]
        skipped_reports = [
            r for r in available_reports if r in exclude_reports
        ]

        # Step 4: Enable reports in parallel
        enabled_reports, failed_reports = enable_reports_parallel(
            session, base_url, reports_to_enable, user, password, timeout
        )

        return {
            "ip": ip_address,
            "status": "success",
            "message": f"{len(enabled_reports)}/{len(available_reports)} enabled",
            "total_reports": len(available_reports),
            "enabled_reports": enabled_reports,
            "skipped_reports": skipped_reports,
            "failed_reports": failed_reports,
        }

    except Exception as exc:  # pylint: disable=broad-exception-caught
        return {
            "ip": ip_address,
            "status": "failed",
            "message": f"{type(exc).__name__}: {exc}"
        }

    finally:
        try:
            session.close()
        except OSError as close_error:
            logging.warning("Warning: failed to close session for %s: %s", ip_address, close_error)

def run_parallel(
    idrac_ips: List[str],
    username: str,
    password: str,
    parallel_jobs: int,
    timeout: int,
    exclude_reports: Optional[List[str]] = None,
) -> Tuple[List[Dict], List[Dict]]:
    """Run telemetry configuration in parallel."""
    success_results = []
    failed_results = []

    workers = max(1, min((os.cpu_count() or 1) + 1, parallel_jobs))
    with ThreadPoolExecutor(max_workers=workers) as executor:
        future_to_ip = {
            executor.submit(
                configure_server, ip, username, password, timeout, exclude_reports
            ): ip for ip in idrac_ips
        }

        for future in as_completed(future_to_ip):
            # Every iDRAC must end up in success or failed with a reason.
            try:
                result = future.result()
            except Exception as exc:  # pylint: disable=broad-exception-caught
                result = {
                    "ip": future_to_ip[future],
                    "status": "failed",
                    "message": f"{type(exc).__name__}: {exc}",
                }
            if result.get("status") == "success":
                success_results.append(result)
            else:
                failed_results.append(result)

    return success_results, failed_results

def main() -> None:
    """Main function for Ansible module."""
    module_args = {
        "idrac_ips": {"type": "list", "required": True, "elements": "str"},
        "username": {"type": "str", "required": True, "no_log": True},
        "password": {"type": "str", "required": True, "no_log": True},
        "parallel_jobs": {"type": "int", "default": 64},
        "timeout": {"type": "int", "default": 30},
        "exclude_reports": {"type": "list", "required": False, "elements": "str", "default": []},
    }

    module = AnsibleModule(argument_spec=module_args, supports_check_mode=True)

    idrac_ips = module.params["idrac_ips"]
    username = module.params["username"]
    password = module.params["password"]
    parallel_jobs = module.params["parallel_jobs"]
    timeout = module.params["timeout"]
    exclude_reports = module.params["exclude_reports"]

    if module.check_mode:
        module.exit_json(changed=False, msg="Check mode - no changes made")

    if not idrac_ips:
        module.exit_json(msg="No iDRAC IPs provided")

    start_time = time.time()
    # Route every unexpected error through fail_json so no_log arguments are masked.
    try:
        success_results, failed_results = run_parallel(
            idrac_ips, username, password, parallel_jobs, timeout, exclude_reports
        )
    except Exception as exc:  # pylint: disable=broad-exception-caught
        module.fail_json(msg=f"Failed to enable telemetry on iDRACs: {type(exc).__name__}: {exc}")

    duration = time.time() - start_time

    # Calculate total reports enabled/failed
    total_enabled = sum(len(r.get("enabled_reports", [])) for r in success_results)
    total_failed = sum(len(r.get("failed_reports", [])) for r in success_results)
    total_skipped = sum(len(r.get("skipped_reports", [])) for r in success_results)

    module.exit_json(
        changed=len(success_results) > 0,
        success_count=len(success_results),
        failed_count=len(failed_results),
        total_reports_enabled=total_enabled,
        total_reports_failed=total_failed,
        total_reports_skipped=total_skipped,
        duration_seconds=round(duration, 2),
        success_results=success_results,
        failed_results=failed_results,
        msg=(
            f"Telemetry enabled on {len(success_results)}/{len(idrac_ips)} servers "
            f"({total_enabled} reports)"
        ),
    )

if __name__ == "__main__":
    main()
