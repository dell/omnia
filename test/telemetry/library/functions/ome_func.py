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
OME — Module-Specific Verification Functions.

Handles:
  - External Kafka TLS certificate extraction and verification
  - PFX certificate conversion for OME mTLS
  - OME Kafka forwarder connectivity status via REST API
  - OME DataForwardingService forwarder details
  - OME Kafka topic and data verification

All shell commands are referenced from ``OME_CMD_TEMPLATES`` in ``ome_vars.py``.
"""

import contextlib
import json
import math
import os
import time
from datetime import datetime

from omnia_auto import read_remote_yaml, run_on_host

from ..vars.common_vars import (
    KAFKA_CR_NAME,
    KAFKA_EXTERNAL_BOOTSTRAP_SVC,
    PLAYBOOK_ENTRY_POINT,
    PLAYBOOK_WORKDIR,
    TELEMETRY_NAMESPACE,
)
from ..vars.ome_vars import (
    KAFKA_BRIDGE_DEFAULT_PORT,
    KAFKA_BRIDGE_SERVICE,
    OME_CMD_TEMPLATES,
    OME_DEVICE_LIST_LIMIT,
    OME_FORWARDER_ID,
    OME_KAFKA_CERT_FILES,
    OME_KAFKA_CERT_SUBDIR,
    OME_KAFKA_CONNECTION_POLL_INTERVAL_SECONDS,
    OME_KAFKA_CONNECTION_TIMEOUT_SECONDS,
    OME_KAFKA_DATA_POLL_INTERVAL_SECONDS,
    OME_KAFKA_DATA_TIMEOUT_SECONDS,
    OME_KAFKA_DETAILS_FILE,
    OME_KAFKA_TOPIC_POLL_INTERVAL_SECONDS,
    OME_KAFKA_TOPIC_TIMEOUT_SECONDS,
    OME_KAFKA_TOPICS,
    OME_KAFKA_USER,
    OME_LOG_TOPIC_SUFFIXES,
    OME_METRIC_TOPIC_SUFFIXES,
    OME_URI_NOT_FOUND_MESSAGE_ID,
    OME_CATEGORY_TYPE_TELEMETRY_DEFAULT,
    OME_LICENSE_EVALUATION,
    OME_LICENSE_STATUS_OK,
)
from .telemetry_func import (
    get_kafka_external_bootstrap,
    get_output_path,
    load_telemetry_config_from_target,
    run_on_kube_vip,
)


def get_ome_pipeline_context(host):
    """Return the deployed OME source and bridge channel configuration.

    The source flags describe which topic families OME is expected to
    publish.  The bridge flags describe which families Vector routes to the
    Victoria backends.  Topic names use the ``ome_identifier`` from the
    deployed telemetry configuration rather than assuming the default
    ``ome`` prefix.

    Args:
        host: Testinfra host connection to the OIM.

    Returns:
        dict: Channel flags, resolved topic lists, and configuration state.
    """
    config = load_telemetry_config_from_target(host)
    sources = config.get("telemetry_sources") if isinstance(config, dict) else None
    bridges = config.get("telemetry_bridges") if isinstance(config, dict) else None
    source = sources.get("ome") if isinstance(sources, dict) else None
    bridge = bridges.get("vector_ome") if isinstance(bridges, dict) else None

    source = source if isinstance(source, dict) else {}
    bridge = bridge if isinstance(bridge, dict) else {}
    source_metrics = source.get("metrics_enabled") is True
    source_logs = source.get("logs_enabled") is True
    bridge_metrics = bridge.get("metrics_enabled") is True
    bridge_logs = bridge.get("logs_enabled") is True
    identifier = str(bridge.get("ome_identifier", "ome")).strip() or "ome"

    enabled_suffixes = set()
    if source_metrics:
        enabled_suffixes.update(OME_METRIC_TOPIC_SUFFIXES)
    if source_logs:
        enabled_suffixes.update(OME_LOG_TOPIC_SUFFIXES)

    # Preserve the established display order while applying the configured
    # identifier and filtering out disabled topic families.
    expected_topics = []
    for default_topic in OME_KAFKA_TOPICS:
        suffix = default_topic.rsplit(".", maxsplit=1)[-1]
        if suffix in enabled_suffixes:
            expected_topics.append(f"{identifier}.{suffix}")

    return {
        "config_valid": bool(source) and bool(bridge),
        "identifier": identifier,
        "source_metrics_enabled": source_metrics,
        "source_logs_enabled": source_logs,
        "source_enabled": source_metrics or source_logs,
        "bridge_metrics_enabled": bridge_metrics,
        "bridge_logs_enabled": bridge_logs,
        "bridge_enabled": bridge_metrics or bridge_logs,
        "metrics_pipeline_enabled": source_metrics and bridge_metrics,
        "logs_pipeline_enabled": source_logs and bridge_logs,
        "expected_topics": expected_topics,
    }


def _get_cert_dir(host):
    """Resolve the external_kafka cert directory on the OIM.

    Returns:
        str: e.g. /opt/omnia/telemetry/output/project_default/external_kafka
    """
    return f"{get_output_path(host)}/{OME_KAFKA_CERT_SUBDIR}"


def _is_ome_auth_error(error):
    """Return whether an OME API error represents authentication failure."""
    if not isinstance(error, dict):
        return False
    error_text = " ".join([
        str(error.get("code", "")),
        str(error.get("message", "")),
    ]).lower()
    return any(marker in error_text for marker in (
        "auth", "credential", "unauthorized", "access denied", "forbidden",
        "insufficient privilege", "401", "403",
    ))


def _is_success_http_code(http_code):
    """Return whether an HTTP status code represents success."""
    return 200 <= http_code < 300


def _is_auth_http_code(http_code):
    """Return whether an HTTP status code is an authentication failure."""
    return http_code in (401, 403)


def _format_ome_action_error(result, body, http_code):
    """Build a useful error from an OME action response."""
    detail = body.strip()
    if detail:
        try:
            response = json.loads(detail)
            api_error = response.get("error", response)
            if isinstance(api_error, dict):
                detail = str(
                    api_error.get("message")
                    or api_error.get("code")
                    or detail
                )
        except (json.JSONDecodeError, AttributeError):
            pass
    detail = detail or result.stderr.strip()
    status = f"HTTP {http_code}" if http_code else f"curl rc={result.rc}"
    return f"{status}: {detail}" if detail else status


def _run_ome_api_command(host, template_name, ome_user, ome_secret, *args):
    """Run an OME curl template with Testinfra-quoted dynamic arguments."""
    command = OME_CMD_TEMPLATES[template_name]
    authentication = f"{ome_user}:{ome_secret}"
    return run_on_host(
        host, command, authentication, *(str(value) for value in args),
    )


def verify_ome_kafka_connectivity(host, ome_ip, ome_user,
                                  ome_secret, forwarder_id=10):
    """Check OME Kafka forwarder connectivity status via REST API.

    Uses: GET /api/DataForwardingService/Forwarders({id})/ConnectivityStatus

    Args:
        host: Testinfra host connection to the OIM.
        ome_ip: OME appliance IP address (from test_config.yml).
        ome_user: OME admin username (from test_creds.yml).
        ome_secret: OME admin password (from test_creds.yml).
        forwarder_id: Forwarder ID (default: 10 for Kafka).

    Returns:
        dict with keys: success, status, time_last_connected,
        forwarder_name, forwarder_enabled, error.
    """
    # First get forwarder details
    forwarder_url = (
        f"https://{ome_ip}/api/DataForwardingService/"
        f"Forwarders({forwarder_id})"
    )
    result = _run_ome_api_command(
        host,
        "ome_get_forwarder",
        ome_user,
        ome_secret,
        forwarder_url,
    )
    forwarder_body, forwarder_http_code = _parse_http_code(result.stdout)
    forwarder_name = ""
    forwarder_enabled = False

    if _is_auth_http_code(forwarder_http_code):
        return {
            "success": False,
            "status": "AuthError",
            "error": f"OME API authentication failed (HTTP {forwarder_http_code})",
        }
    if forwarder_http_code and not _is_success_http_code(forwarder_http_code):
        return {
            "success": False,
            "status": "ApiError",
            "error": f"OME API returned HTTP {forwarder_http_code}",
        }

    if result.rc == 0 and forwarder_body:
        try:
            fwd = json.loads(forwarder_body)
            if "error" in fwd:
                api_error = fwd["error"]
                error_msg = api_error.get(
                    "message", "Unknown error"
                )
                return {
                    "success": False,
                    "status": (
                        "AuthError" if _is_ome_auth_error(api_error)
                        else "ApiError"
                    ),
                    "error": f"API error: {error_msg}",
                }
            forwarder_name = fwd.get("Name", "")
            forwarder_enabled = fwd.get("Enabled", False)
        except json.JSONDecodeError:
            pass

    # Get connectivity status
    status_url = (
        f"https://{ome_ip}/api/DataForwardingService/"
        f"Forwarders({forwarder_id})/ConnectivityStatus"
    )
    result = _run_ome_api_command(
        host,
        "ome_get_forwarder_status",
        ome_user,
        ome_secret,
        status_url,
    )
    status_body, status_http_code = _parse_http_code(result.stdout)

    if _is_auth_http_code(status_http_code):
        return {
            "success": False,
            "status": "AuthError",
            "forwarder_name": forwarder_name,
            "forwarder_enabled": forwarder_enabled,
            "error": f"OME API authentication failed (HTTP {status_http_code})",
        }
    if status_http_code and not _is_success_http_code(status_http_code):
        return {
            "success": False,
            "status": "ApiError",
            "forwarder_name": forwarder_name,
            "forwarder_enabled": forwarder_enabled,
            "error": f"OME API returned HTTP {status_http_code}",
        }

    if result.rc != 0 or not status_body:
        return {
            "success": False,
            "status": "Unreachable",
            "forwarder_name": forwarder_name,
            "forwarder_enabled": forwarder_enabled,
            "error": f"Cannot reach OME at {ome_ip}",
        }

    try:
        data = json.loads(status_body)
        if "error" in data:
            api_error = data["error"]
            error_msg = api_error.get(
                "message", "Authentication failed"
            )
            return {
                "success": False,
                "status": (
                    "AuthError" if _is_ome_auth_error(api_error)
                    else "ApiError"
                ),
                "forwarder_name": forwarder_name,
                "forwarder_enabled": forwarder_enabled,
                "error": error_msg,
            }

        # API returns {"value": [{"Status": "...", ...}]}
        status_list = data.get("value", [])
        if status_list:
            status_obj = status_list[0]
            status = status_obj.get("Status", "Unknown")
            time_connected = status_obj.get("TimeLastConnected", "")
        else:
            status = data.get("Status", "Unknown")
            time_connected = data.get("TimeLastConnected", "")

        connected = status == "Connected"

        return {
            "success": connected,
            "status": status,
            "time_last_connected": time_connected,
            "forwarder_name": forwarder_name,
            "forwarder_enabled": forwarder_enabled,
            "error": (
                "" if connected else f"Kafka status: {status}"
            ),
        }
    except json.JSONDecodeError:
        return {
            "success": False,
            "status": "ParseError",
            "error": "Invalid JSON from OME API",
        }


def get_ome_kafka_forwarder_config(host, ome_ip, ome_user, ome_secret,
                                   forwarder_id=OME_FORWARDER_ID):
    """Read the current OME Kafka forwarder configuration.

    Args:
        host: Testinfra host connection to the OIM.
        ome_ip: OME appliance IP address.
        ome_user: OME admin username.
        ome_secret: OME admin password.
        forwarder_id: OME Kafka forwarder ID.

    Returns:
        dict containing the configuration map, current broker, and error.
    """
    config_url = (
        f"https://{ome_ip}/api/DataForwardingService/"
        f"Forwarders({forwarder_id})/ForwarderConfigurations"
    )
    result = _run_ome_api_command(
        host,
        "ome_get_forwarder_config",
        ome_user,
        ome_secret,
        config_url,
    )
    body, http_code = _parse_http_code(result.stdout)

    if _is_auth_http_code(http_code):
        return {
            "success": False,
            "status": "AuthError",
            "configurations": {},
            "broker_list": "",
            "error": f"OME API authentication failed (HTTP {http_code})",
        }
    if http_code and not _is_success_http_code(http_code):
        return {
            "success": False,
            "status": "ApiError",
            "configurations": {},
            "broker_list": "",
            "error": f"OME API returned HTTP {http_code}",
        }
    if result.rc != 0 or not body:
        return {
            "success": False,
            "status": "Unreachable",
            "configurations": {},
            "broker_list": "",
            "error": f"Cannot read OME Kafka configuration at {ome_ip}",
        }

    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        return {
            "success": False,
            "status": "ParseError",
            "configurations": {},
            "broker_list": "",
            "error": "Invalid JSON from OME forwarder configuration API",
        }

    if "error" in data:
        api_error = data["error"]
        return {
            "success": False,
            "status": (
                "AuthError" if _is_ome_auth_error(api_error) else "ApiError"
            ),
            "configurations": {},
            "broker_list": "",
            "error": api_error.get("message", "OME API error"),
        }

    items = data.get("value", [])
    if not isinstance(items, list):
        return {
            "success": False,
            "status": "ParseError",
            "configurations": {},
            "broker_list": "",
            "error": "OME forwarder configuration response is not a list",
        }

    configurations = {
        item.get("ConfigurationName"): str(item.get("ConfigurationValue", ""))
        for item in items
        if isinstance(item, dict) and item.get("ConfigurationName")
    }
    return {
        "success": True,
        "status": "Available",
        "configurations": configurations,
        "broker_list": configurations.get("BrokerList", "").strip(),
        "error": "",
    }


def configure_ome_kafka_and_wait(
        host, ome_ip, ome_user, ome_secret, broker_list,
        ome_identifier="ome", forwarder_id=OME_FORWARDER_ID,
        timeout_seconds=OME_KAFKA_CONNECTION_TIMEOUT_SECONDS,
        poll_interval_seconds=OME_KAFKA_CONNECTION_POLL_INTERVAL_SECONDS,
        status_callback=None, force_configuration=False):
    """Configure OME Kafka and wait for asynchronous reconnection.

    A certificate upload can temporarily reject TestConnection or Save while
    OME reloads its trust material. Those actions are retried within one
    five-minute polling window, and ConnectivityStatus remains authoritative.

    Args:
        host: Testinfra host connection to the OIM.
        ome_ip: OME appliance IP address.
        ome_user: OME admin username.
        ome_secret: OME admin password.
        broker_list: Native Kafka mTLS bootstrap endpoint.
        ome_identifier: OME identifier sent in forwarder settings.
        forwarder_id: OME Kafka forwarder ID.
        timeout_seconds: Connectivity polling window.
        poll_interval_seconds: Delay between retry cycles.
        status_callback: Optional callable receiving attempt, max_attempts,
            and the latest status result.
        force_configuration: Run TestConnection and Save even when the
            forwarder is currently connected, used to reconcile a stale broker.

    Returns:
        Latest connectivity result plus action results and timing details.
    """
    timeout_seconds = max(0, timeout_seconds)
    poll_interval_seconds = max(0.1, poll_interval_seconds)
    max_attempts = math.ceil(timeout_seconds / poll_interval_seconds) + 1
    started_at = time.monotonic()
    attempts = 0
    test_attempts = 0
    save_attempts = 0
    test_accepted = False
    settings_saved = False
    connection_confirmed = False
    must_save_settings = force_configuration
    test_result = None
    settings_result = None
    result = {
        "success": False,
        "status": "Unknown",
        "error": "OME Kafka connectivity was not checked",
    }

    while True:
        attempts += 1
        result = verify_ome_kafka_connectivity(
            host, ome_ip, ome_user, ome_secret, forwarder_id,
        )
        if status_callback:
            status_callback(attempts, max_attempts, result)

        if result["success"] and (not must_save_settings or settings_saved):
            connection_confirmed = True
            break
        if result.get("status") == "AuthError":
            break
        if time.monotonic() - started_at >= timeout_seconds:
            break

        if not test_accepted:
            test_attempts += 1
            test_result = send_ome_kafka_test_connection(
                host, ome_ip, ome_user, ome_secret,
                broker_list, ome_identifier, forwarder_id,
            )
            test_accepted = test_result["success"]
            if _is_auth_http_code(test_result.get("http_code", 0)):
                result = {
                    "success": False,
                    "status": "AuthError",
                    "error": test_result["error"],
                }
                break

        if test_accepted and not settings_saved:
            save_attempts += 1
            settings_result = update_ome_forwarder_settings(
                host, ome_ip, ome_user, ome_secret,
                broker_list, ome_identifier, forwarder_id,
            )
            settings_saved = settings_result["success"]
            if _is_auth_http_code(settings_result.get("http_code", 0)):
                result = {
                    "success": False,
                    "status": "AuthError",
                    "error": settings_result["error"],
                }
                break

        remaining_seconds = timeout_seconds - (
            time.monotonic() - started_at
        )
        if remaining_seconds <= 0:
            break
        time.sleep(min(poll_interval_seconds, remaining_seconds))

    elapsed_seconds = time.monotonic() - started_at
    final_result = dict(result)
    if not connection_confirmed:
        final_result["success"] = False
        if result.get("success") and must_save_settings:
            final_result["status"] = "Reconnecting"
            final_result["error"] = (
                "OME Kafka connection was not confirmed after updating settings"
            )
    final_result.update({
        "attempts": attempts,
        "test_connection_attempts": test_attempts,
        "settings_update_attempts": save_attempts,
        "test_connection": test_result,
        "settings_update": settings_result,
        "elapsed_seconds": round(elapsed_seconds, 1),
        "timed_out": (
            not final_result["success"]
            and final_result.get("status") != "AuthError"
            and elapsed_seconds >= timeout_seconds
        ),
    })
    return final_result


def get_ome_forwarders(host, ome_ip, ome_user, ome_secret):
    """List all OME DataForwardingService forwarders.

    Uses: GET /api/DataForwardingService/Forwarders

    Args:
        host: Testinfra host connection to the OIM.
        ome_ip: OME appliance IP address (from test_config.yml).
        ome_user: OME admin username (from test_creds.yml).
        ome_secret: OME admin password (from test_creds.yml).

    Returns:
        dict with keys: success, forwarders (list), error.
    """
    forwarders_url = (
        f"https://{ome_ip}/api/DataForwardingService/Forwarders"
    )
    result = _run_ome_api_command(
        host,
        "ome_get_forwarders_list",
        ome_user,
        ome_secret,
        forwarders_url,
    )

    if result.rc != 0 or not result.stdout.strip():
        return {
            "success": False,
            "forwarders": [],
            "error": "Cannot reach OME",
        }

    try:
        data = json.loads(result.stdout)
        if "error" in data:
            return {
                "success": False,
                "forwarders": [],
                "error": data["error"].get("message", "Auth error"),
            }
        forwarders = data.get("value", [])
        return {
            "success": True,
            "forwarders": forwarders,
            "error": "",
        }
    except json.JSONDecodeError:
        return {
            "success": False,
            "forwarders": [],
            "error": "Invalid JSON",
        }


# -------------------------------------------------------------------------
# Feed prerequisites: data OME only sends when its own source has data
# -------------------------------------------------------------------------

def _is_ome_uri_not_found(error):
    """Return whether an OME API error says the resource URI is not implemented."""
    if not isinstance(error, dict):
        return False
    for info in error.get("@Message.ExtendedInfo", []) or []:
        if (
            isinstance(info, dict)
            and info.get("MessageId") == OME_URI_NOT_FOUND_MESSAGE_ID
        ):
            return True
    return False


def _ome_get(host, ome_ip, ome_user, ome_secret, path):
    """GET one OME REST resource and classify the outcome.

    Args:
        host: Testinfra host connection to the OIM.
        ome_ip: OME appliance IP address.
        ome_user: OME admin username.
        ome_secret: OME admin password.
        path: Resource path below ``/api/``.

    Returns:
        tuple: ``(data, status)`` where status is ``ok``, ``unsupported``
        (this OME version does not implement the URI), ``auth``, ``error`` or
        ``unreachable``.
    """
    result = _run_ome_api_command(
        host, "ome_get_forwarders_list", ome_user, ome_secret,
        f"https://{ome_ip}/api/{path}",
    )
    if result.rc != 0 or not result.stdout.strip():
        return None, "unreachable"
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError:
        return None, "unreachable"
    error = data.get("error") if isinstance(data, dict) else None
    if not error:
        return data, "ok"
    if _is_ome_auth_error(error):
        return data, "auth"
    if _is_ome_uri_not_found(error):
        return data, "unsupported"
    return data, "error"


def get_ome_version(host, ome_ip, ome_user, ome_secret):
    """Return the OME application version, or ``unknown``."""
    data, status = _ome_get(
        host, ome_ip, ome_user, ome_secret, "ApplicationService/Info",
    )
    if status == "ok" and isinstance(data, dict) and data.get("Version"):
        return str(data["Version"])
    return "unknown"


def get_ome_power_monitoring(host, ome_ip, ome_user, ome_secret):
    """Report which devices OME monitors for power and thermal telemetry.

    OME only gathers (and forwards) telemetry for devices in power monitoring,
    which is the ``PowerService`` of Power Manager. Versions or installs
    without it answer that the URI does not exist.

    Returns:
        dict with ``state`` (``monitored``, ``none``, ``unsupported`` or
        ``unknown``), ``monitored_count``, ``version`` and ``error``.
    """
    data, status = _ome_get(
        host, ome_ip, ome_user, ome_secret, "PowerService/MonitoredDevices",
    )
    result = {
        "state": "unknown", "monitored_count": 0, "version": "unknown",
        "error": "",
    }
    if status == "ok":
        devices = data.get("value", []) if isinstance(data, dict) else []
        count = data.get("@odata.count", len(devices))
        result["monitored_count"] = count if isinstance(count, int) else 0
        result["state"] = "monitored" if result["monitored_count"] else "none"
        return result
    if status == "unsupported":
        result["state"] = "unsupported"
        result["version"] = get_ome_version(
            host, ome_ip, ome_user, ome_secret,
        )
        return result
    result["error"] = f"OME PowerService query failed ({status})"
    return result


def _post_power_devices(host, ome_ip, ome_user, ome_secret, ids):
    """POST ``PowerService.AddDevices`` for ``ids``; return ``(done, error)``."""
    result = _run_ome_api_command(
        host, "ome_add_power_devices", ome_user, ome_secret,
        json.dumps({"Ids": ids}),
        f"https://{ome_ip}/api/PowerService/Actions/PowerService.AddDevices",
    )
    body, http_code = _parse_http_code(result.stdout)
    if result.rc == 0 and _is_success_http_code(http_code):
        return True, ""
    return False, _format_ome_action_error(result, body, http_code)


def _license_is_proper(entry):
    """Return whether one OME device license entry is a usable, non-evaluation one."""
    kind = entry.get("LicenseType")
    name = kind.get("Name") if isinstance(kind, dict) else kind
    return (
        str(name or "").strip().lower() != OME_LICENSE_EVALUATION
        and str(entry.get("LicenseStatus")) == OME_LICENSE_STATUS_OK
    )


def get_ome_licensed_device_ids(host, ome_ip, ome_user, ome_secret, device_ids):
    """Return the ids of the devices that hold a proper (non-evaluation) license.

    Power Manager does not accept a device with only an evaluation license, so
    these are never attempted. When the license inventory cannot be read for
    any device (an OME version without it), every id is returned, to keep the
    earlier behaviour.
    """
    licensed, readable = [], 0
    for device_id in device_ids:
        data, status = _ome_get(
            host, ome_ip, ome_user, ome_secret,
            f"DeviceService/Devices({device_id})/InventoryDetails('deviceLicense')",
        )
        if status != "ok" or not isinstance(data, dict):
            continue
        readable += 1
        if any(
            _license_is_proper(entry)
            for entry in data.get("InventoryInfo") or []
            if isinstance(entry, dict)
        ):
            licensed.append(device_id)
    return licensed if readable else list(device_ids)


def add_ome_monitored_devices(host, ome_ip, ome_user, ome_secret):
    """Add the properly licensed OME devices to power monitoring.

    Uses ``PowerService.AddDevices``. A device that has only an evaluation
    license is never attempted, and a device already monitored is left alone.
    OME rejects the whole request when one device cannot be monitored, so after
    a rejected request the devices are added one by one and the rejected ones
    are counted.

    Returns:
        dict with ``success`` (nothing failed to add and at least one device
        has a proper license), ``added``, ``already`` (monitored before),
        ``rejected`` and ``unlicensed`` (device counts) and ``error``.
    """
    result = {
        "success": False, "added": 0, "already": 0, "rejected": 0,
        "unlicensed": 0, "error": "",
    }
    data, status = _ome_get(
        host, ome_ip, ome_user, ome_secret,
        f"DeviceService/Devices?$top={OME_DEVICE_LIST_LIMIT}",
    )
    if status != "ok" or not isinstance(data, dict):
        result["error"] = f"Cannot list OME devices ({status})"
        return result
    ids = [
        device["Id"] for device in data.get("value", [])
        if isinstance(device, dict) and isinstance(device.get("Id"), int)
    ]
    if not ids:
        result["error"] = "OME reports no devices"
        return result
    licensed = get_ome_licensed_device_ids(host, ome_ip, ome_user, ome_secret, ids)
    result["unlicensed"] = len(ids) - len(licensed)
    if not licensed:
        result["error"] = "No OME device has a proper (non-evaluation) license"
        return result
    monitored_data, monitored_status = _ome_get(
        host, ome_ip, ome_user, ome_secret,
        f"PowerService/MonitoredDevices?$top={OME_DEVICE_LIST_LIMIT}",
    )
    monitored = set()
    if monitored_status == "ok" and isinstance(monitored_data, dict):
        monitored = {
            int(item["Id"]) for item in monitored_data.get("value", [])
            if isinstance(item, dict) and str(item.get("Id", "")).isdigit()
        }
    todo = [device_id for device_id in licensed if device_id not in monitored]
    result["already"] = len(licensed) - len(todo)
    if not todo:
        result["success"] = True
        return result
    done, error = _post_power_devices(host, ome_ip, ome_user, ome_secret, todo)
    if done:
        result.update(success=True, added=len(todo))
        return result
    added = 0
    for device_id in todo:
        done_one, _ = _post_power_devices(
            host, ome_ip, ome_user, ome_secret, [device_id],
        )
        added += 1 if done_one else 0
    result.update(
        success=added > 0, added=added, rejected=len(todo) - added,
        error="" if added else error,
    )
    return result


def request_ome_telemetry_transfer(host, ome_ip, ome_user, ome_secret):
    """Ask OME to send its telemetry to Kafka now (``OnDemandTransfer``, delta).

    OME forwards telemetry about every 15 minutes. A delta transfer sends what
    it collected since its last successful transfer, so the data arrives in
    seconds when OME already made a transfer before. The telemetry category
    type is read from OME, with the documented value as fallback.

    Returns:
        dict with ``success`` and ``error``.
    """
    category_type = OME_CATEGORY_TYPE_TELEMETRY_DEFAULT
    data, status = _ome_get(
        host, ome_ip, ome_user, ome_secret, "DataForwardingService/CategoryTypes",
    )
    if status == "ok" and isinstance(data, dict):
        for item in data.get("value", []):
            if (
                isinstance(item, dict)
                and str(item.get("Name", "")).lower() == "telemetry"
                and isinstance(item.get("CategoryType"), int)
            ):
                category_type = item["CategoryType"]
    result = _run_ome_api_command(
        host, "ome_add_power_devices", ome_user, ome_secret,
        json.dumps({
            "Id": OME_FORWARDER_ID, "CategoryType": category_type,
            "TransferType": "Delta",
        }),
        f"https://{ome_ip}/api/DataForwardingService/Actions/"
        "DataForwardingService.OnDemandTransfer",
    )
    body, http_code = _parse_http_code(result.stdout)
    if result.rc == 0 and _is_success_http_code(http_code):
        return {"success": True, "error": ""}
    return {
        "success": False,
        "error": _format_ome_action_error(result, body, http_code),
    }


def parse_ome_timestamp(value):
    """Parse a UTC timestamp such as ``2026-12-15 18:00:58.938`` or ISO ``...Z``.

    Returns:
        datetime (naive, UTC), or ``None`` when the value is not a timestamp.
    """
    text = str(value or "").strip().replace("T", " ").rstrip("Z")
    for time_format in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(text, time_format)
        except ValueError:
            continue
    return None


def get_kafka_created_at(host):
    """Return when the current Kafka cluster was created (UTC), or ``None``.

    A pipeline run rebuilds the cluster and Kafka, and OME does not resend
    alerts or telemetry it already sent, so only transfers after this moment
    can have reached the current Kafka.
    """
    command = (
        f"kubectl get kafka {KAFKA_CR_NAME} -n {TELEMETRY_NAMESPACE} "
        "-o jsonpath='{.metadata.creationTimestamp}'"
    )
    result = run_on_kube_vip(host, command)
    if result.rc != 0:
        return None
    return parse_ome_timestamp(result.stdout.strip().strip("'"))


def get_ome_transfer_history(host, ome_ip, ome_user, ome_secret, since=None):
    """Count the forwarder's logged data transfers per category and status.

    OME records every transfer it attempts, per category (``Telemetry``,
    ``Alerts``, ``Health`` and so on), in the data sync history of the
    forwarder (its last 1000 entries).

    Args:
        since: When given (a UTC datetime, the creation of the current Kafka),
            only transfers from the first completed transfer at or after it
            count, as that is when OME began delivering to this Kafka. A
            transfer that failed before, while OME still pointed at a Kafka
            that no longer exists, proves nothing, and an OME that delivered
            nothing yet counts as having sent nothing.

    Returns:
        dict with ``state`` (``ok`` or ``unknown``) and ``transfers``
        (``{category: {status: count}}``).
    """
    data, status = _ome_get(
        host, ome_ip, ome_user, ome_secret,
        f"DataForwardingService/Forwarders({OME_FORWARDER_ID})"
        "/DataSyncHistory?$top=1000",
    )
    if status != "ok" or not isinstance(data, dict):
        return {"state": "unknown", "transfers": {}}
    entries = [
        (
            str(entry["Category"]), str(entry.get("Status")),
            parse_ome_timestamp(entry.get("TimeStamp")),
        )
        for entry in data.get("value", [])
        if isinstance(entry, dict) and entry.get("Category")
    ]
    if since is not None:
        delivered = [
            logged for _, state, logged in entries
            if state == "COMPLETED" and logged is not None and logged >= since
        ]
        if not delivered:
            return {"state": "ok", "transfers": {}}
        began = min(delivered)
        entries = [e for e in entries if e[2] is not None and e[2] >= began]
    transfers = {}
    for category, state, _ in entries:
        counts = transfers.setdefault(category, {})
        counts[state] = counts.get(state, 0) + 1
    return {"state": "ok", "transfers": transfers}


def ome_category_attempted(history, category):
    """Return whether OME logged any transfer (done or failed) of a category."""
    return bool(history["transfers"].get(category))


def get_ome_newest_alert(host, ome_ip, ome_user, ome_secret):
    """Return the timestamp of OME's newest alert, ``none`` or ``unknown``."""
    data, status = _ome_get(
        host, ome_ip, ome_user, ome_secret,
        "AlertService/Alerts?$top=1&$orderby=TimeStamp%20desc",
    )
    if status != "ok" or not isinstance(data, dict):
        return "unknown"
    items = data.get("value", [])
    if items and isinstance(items[0], dict) and items[0].get("TimeStamp"):
        return str(items[0]["TimeStamp"])
    return "none"


# -------------------------------------------------------------------------
# External Kafka TLS certificates (for OME mTLS integration)
# -------------------------------------------------------------------------

def run_external_kafka_playbook():
    """Run the external_kafka_connect playbook to extract TLS certs.

    Runs: ansible-playbook telemetry.yml --tags external_kafka

    Uses omnia_auto.run_playbook which handles local/remote execution
    based on test_config.yml settings. Its verbose live stream is suppressed
    for this nested test operation; the complete output remains available in
    the returned result, and a short output tail is added to failures.

    Returns:
        dict with keys: success, output, error, duration.
    """
    from omnia_auto import run_playbook

    with (
        open(os.devnull, "w", encoding="utf-8") as hidden_output,
        contextlib.redirect_stdout(hidden_output),
    ):
        result = run_playbook(
            playbook=PLAYBOOK_ENTRY_POINT,
            tag="external_kafka",
            playbook_workdir=PLAYBOOK_WORKDIR,
        )

    error = result.get("error", "")
    if not result.get("success", False):
        output_lines = result.get("output", "").strip().splitlines()
        if output_lines:
            output_tail = "\n".join(output_lines[-20:])
            error = f"{error}\nLast playbook output:\n{output_tail}"

    return {
        "success": result.get("success", False),
        "output": result.get("output", ""),
        "error": error,
        "duration": result.get("duration", 0),
    }


def verify_external_kafka_certs(host):
    """Verify external Kafka TLS certificate files exist.

    Checks for ca.crt, user.crt, user.key in the external_kafka
    output directory on the OIM (dynamically resolved from env vars).

    Args:
        host: Testinfra host connection to the OIM.

    Returns:
        dict with keys: success, found, missing, cert_dir.
    """
    cert_dir = _get_cert_dir(host)
    found = []
    missing = []

    for cert_file in OME_KAFKA_CERT_FILES:
        path = f"{cert_dir}/{cert_file}"
        cmd = OME_CMD_TEMPLATES["file_exists"]
        result = run_on_host(host, cmd, path)
        if result.rc == 0 and "exists" in result.stdout:
            found.append(cert_file)
        else:
            missing.append(cert_file)

    return {
        "success": len(missing) == 0,
        "found": found,
        "missing": missing,
        "cert_dir": cert_dir,
    }


def verify_external_kafka_connection_details(host):
    """Verify the exported native Kafka and HTTP Bridge endpoints.

    The native mTLS bootstrap is the endpoint configured in OME. The HTTP
    Bridge is a separate REST endpoint used only by validation consumers.

    Args:
        host: Testinfra host connection to the OIM.

    Returns:
        dict containing the exported and live endpoints plus any mismatches.
    """
    details_path = f"{_get_cert_dir(host)}/{OME_KAFKA_DETAILS_FILE}"
    details_error = ""
    try:
        details = read_remote_yaml(host, details_path)
    except (RuntimeError, ValueError) as exc:
        details = {}
        details_error = str(exc)
    kafka_details = details.get("kafka", {}) if isinstance(details, dict) else {}
    if not isinstance(kafka_details, dict):
        kafka_details = {}

    bridge_details = kafka_details.get("bridge", {})
    if not isinstance(bridge_details, dict):
        bridge_details = {}

    exported_bootstrap = str(kafka_details.get("bootstrap_server", ""))
    exported_bootstrap_service = str(
        kafka_details.get("loadbalancer_service", "")
    )
    exported_bridge = str(bridge_details.get("endpoint", ""))
    exported_bridge_service = str(
        bridge_details.get("loadbalancer_service", "")
    )

    expected_bootstrap = get_kafka_external_bootstrap(host)
    bridge_ip = get_kafka_bridge_ip(host)
    bridge_port = get_kafka_bridge_port(host) if bridge_ip else ""
    expected_bridge = (
        f"https://{bridge_ip}:{bridge_port}"
        if bridge_ip and bridge_port else ""
    )

    mismatches = []
    if details_error:
        mismatches.append(details_error)
    elif not details:
        mismatches.append(f"Connection details file is missing: {details_path}")
    if not expected_bootstrap:
        mismatches.append("Native Kafka bootstrap service is unavailable")
    elif exported_bootstrap != expected_bootstrap:
        mismatches.append(
            f"bootstrap_server is '{exported_bootstrap}', expected "
            f"'{expected_bootstrap}'"
        )
    if exported_bootstrap_service != KAFKA_EXTERNAL_BOOTSTRAP_SVC:
        mismatches.append(
            f"loadbalancer_service is '{exported_bootstrap_service}', expected "
            f"'{KAFKA_EXTERNAL_BOOTSTRAP_SVC}'"
        )
    if not expected_bridge:
        mismatches.append("Kafka HTTP Bridge service is unavailable")
    elif exported_bridge != expected_bridge:
        mismatches.append(
            f"bridge.endpoint is '{exported_bridge}', expected "
            f"'{expected_bridge}'"
        )
    if exported_bridge_service != KAFKA_BRIDGE_SERVICE:
        mismatches.append(
            f"bridge.loadbalancer_service is '{exported_bridge_service}', "
            f"expected '{KAFKA_BRIDGE_SERVICE}'"
        )

    return {
        "success": len(mismatches) == 0,
        "details_path": details_path,
        "bootstrap_server": exported_bootstrap,
        "expected_bootstrap": expected_bootstrap,
        "bridge_endpoint": exported_bridge,
        "expected_bridge": expected_bridge,
        "mismatches": mismatches,
        "error": "; ".join(mismatches),
    }


def convert_certs_to_pfx(host, pfx_secret=""):
    """Convert user.crt + user.key to user.pfx for OME mTLS.

    Runs openssl pkcs12 -export to create the PFX file.

    Args:
        host: Testinfra host connection to the OIM.
        pfx_secret: Password for the PFX file (empty = no password).

    Returns:
        dict with keys: success, pfx_path, error.
    """
    cert_dir = _get_cert_dir(host)
    pfx_path = f"{cert_dir}/user.pfx"
    cmd = OME_CMD_TEMPLATES["openssl_create_pfx"]
    result = run_on_host(
        host,
        cmd,
        pfx_path,
        f"{cert_dir}/user.key",
        f"{cert_dir}/user.crt",
        f"pass:{pfx_secret}",
    )
    if result.rc != 0:
        return {
            "success": False,
            "pfx_path": pfx_path,
            "error": result.stderr or f"rc={result.rc}",
        }

    # Verify PFX file was created
    verify_cmd = OME_CMD_TEMPLATES["file_exists"]
    verify_result = run_on_host(host, verify_cmd, pfx_path)
    exists = (
        verify_result.rc == 0
        and "exists" in verify_result.stdout
    )

    return {
        "success": exists,
        "pfx_path": pfx_path,
        "error": "" if exists else "PFX file not created",
    }


def verify_ome_kafka_user_cr(host):
    """Verify the OME KafkaUser CR exists in the telemetry namespace.

    Args:
        host: Testinfra host connection to the OIM.

    Returns:
        dict with keys: success, name, error.
    """
    cmd = OME_CMD_TEMPLATES["kafka_user_exists"].format(
        user=OME_KAFKA_USER, namespace=TELEMETRY_NAMESPACE,
    )
    result = run_on_kube_vip(host, cmd)
    # Command returns KafkaUser name if exists, empty if not
    exists = result.rc == 0 and OME_KAFKA_USER in result.stdout
    return {
        "success": exists,
        "name": OME_KAFKA_USER,
        "error": "" if exists else "KafkaUser not found",
    }


def _read_file_base64(host, file_path):
    """Read a file and return its base64-encoded content.

    Args:
        host: Testinfra host connection.
        file_path: Path to the file to read.

    Returns:
        str: Base64-encoded content, or empty string on error.
    """
    result = run_on_host(host, "base64 -w0 %s 2>/dev/null", file_path)
    if result.rc == 0:
        return result.stdout.strip()
    return ""


def _parse_http_code(output):
    """Extract HTTP code from curl output with -w 'HTTP_CODE:%{http_code}'.

    Args:
        output: Raw curl output string.

    Returns:
        tuple: (body, http_code) where http_code is int or 0 on error.
    """
    if "HTTP_CODE:" in output:
        parts = output.rsplit("HTTP_CODE:", 1)
        body = parts[0].strip()
        try:
            http_code = int(parts[1].strip())
        except ValueError:
            http_code = 0
        return body, http_code
    return output, 0


def upload_ome_server_cert(host, ome_ip, ome_user, ome_secret):
    """Upload CA certificate (server cert) to OME via REST API.

    Uses OME REST API:
        POST /api/ApplicationService/Actions/
            ApplicationService.UploadServerCertificate
        Content-Type: application/json
        Body: {"CertData": "<base64>", "CertFormat": "X_509",
               "ClientType": "KAFKA"}

    Args:
        host: Testinfra host connection to the OIM.
        ome_ip: OME appliance IP address.
        ome_user: OME admin username.
        ome_secret: OME admin password.

    Returns:
        dict with keys: success, http_code, error.
    """
    cert_dir = _get_cert_dir(host)
    ca_crt_path = f"{cert_dir}/ca.crt"

    # Read CA cert content and encode as base64 for the JSON payload
    ca_b64 = _read_file_base64(host, ca_crt_path)
    if not ca_b64:
        return {
            "success": False,
            "http_code": 0,
            "error": f"Cannot read {ca_crt_path}",
        }

    payload = json.dumps({
        "CertData": ca_b64,
        "CertFormat": "X_509",
        "ClientType": "KAFKA",
    })
    upload_url = (
        f"https://{ome_ip}/api/ApplicationService/Actions/"
        "ApplicationService.UploadServerCertificate"
    )
    result = _run_ome_api_command(
        host,
        "ome_upload_server_cert",
        ome_user,
        ome_secret,
        payload,
        upload_url,
    )
    _, http_code = _parse_http_code(result.stdout)

    # 204 No Content = success
    success = http_code == 204
    error = "" if success else f"HTTP {http_code}"

    return {
        "success": success,
        "http_code": http_code,
        "error": error,
    }


def upload_ome_client_cert(host, ome_ip, ome_user, ome_secret,
                           pfx_secret=""):
    """Upload client certificate (PFX) to OME via REST API.

    Uses OME REST API:
        POST /api/ApplicationService/Actions/
            ApplicationService.UploadClientCertificate
        Content-Type: application/json
        Body: {"CertData": "<base64>", "CertFormat": "PKCS_12",
               "ClientType": "KAFKA", "Passphrase": "<password>"}

    Args:
        host: Testinfra host connection to the OIM.
        ome_ip: OME appliance IP address.
        ome_user: OME admin username.
        ome_secret: OME admin password.
        pfx_secret: Password for the PFX file.

    Returns:
        dict with keys: success, http_code, error.
    """
    cert_dir = _get_cert_dir(host)
    pfx_path = f"{cert_dir}/user.pfx"

    # Read PFX content and encode as base64 for the JSON payload
    pfx_b64 = _read_file_base64(host, pfx_path)
    if not pfx_b64:
        return {
            "success": False,
            "http_code": 0,
            "error": f"Cannot read {pfx_path}",
        }

    payload = json.dumps({
        "CertData": pfx_b64,
        "CertFormat": "PKCS_12",
        "ClientType": "KAFKA",
        "Passphrase": pfx_secret,
    })
    upload_url = (
        f"https://{ome_ip}/api/ApplicationService/Actions/"
        "ApplicationService.UploadClientCertificate"
    )
    result = _run_ome_api_command(
        host,
        "ome_upload_client_cert",
        ome_user,
        ome_secret,
        payload,
        upload_url,
    )
    _, http_code = _parse_http_code(result.stdout)

    # 204 No Content = success
    success = http_code == 204
    error = "" if success else f"HTTP {http_code}"

    return {
        "success": success,
        "http_code": http_code,
        "error": error,
    }


def view_ome_client_cert(host, ome_ip, ome_user, ome_secret):
    """View the uploaded client certificate details from OME.

    Uses OME REST API:
        POST /api/ApplicationService/Actions/
            ApplicationService.ViewClientCertificate
        Body: {"ClientType": "KAFKA"}

    Args:
        host: Testinfra host connection to the OIM.
        ome_ip: OME appliance IP address.
        ome_user: OME admin username.
        ome_secret: OME admin password.

    Returns:
        dict with keys: success, cert_info, error.
    """
    payload = json.dumps({"ClientType": "KAFKA"})
    view_url = (
        f"https://{ome_ip}/api/ApplicationService/Actions/"
        "ApplicationService.ViewClientCertificate"
    )
    result = _run_ome_api_command(
        host,
        "ome_view_client_cert",
        ome_user,
        ome_secret,
        payload,
        view_url,
    )

    if result.rc != 0 or not result.stdout.strip():
        return {
            "success": False,
            "cert_info": None,
            "error": "Cannot reach OME",
        }

    try:
        data = json.loads(result.stdout)
        if isinstance(data, list) and len(data) > 0:
            cert_info = data[0]
            issued_to = cert_info.get("IssuedTo") or {}
            issued_by = cert_info.get("IssuedBy") or {}
            return {
                "success": True,
                "cert_info": cert_info,
                "issued_to": issued_to.get("DistinguishedName", ""),
                "issued_by": issued_by.get("DistinguishedName", ""),
                "issued_by_org": issued_by.get("BusinessName", ""),
                "valid_from": cert_info.get("ValidFrom", ""),
                "valid_to": cert_info.get("ValidTo", ""),
                "error": "",
            }
        return {
            "success": False,
            "cert_info": None,
            "error": "No certificate found",
        }
    except json.JSONDecodeError:
        return {
            "success": False,
            "cert_info": None,
            "error": "Invalid JSON response",
        }


def send_ome_kafka_test_connection(
    host, ome_ip, ome_user, ome_secret, broker_list,
    ome_identifier="ome", forwarder_id=10,
):
    """Test OME Kafka connection via REST API.

    Uses OME REST API:
        POST /api/DataForwardingService/Actions/
            DataForwardingService.TestConnection

    Args:
        host: Testinfra host connection to the OIM.
        ome_ip: OME appliance IP address.
        ome_user: OME admin username.
        ome_secret: OME admin password.
        broker_list: Kafka bootstrap server (e.g., "192.168.13.161:9094").
        ome_identifier: OME identifier string (default: "ome").
        forwarder_id: Forwarder ID (default: 10 for Kafka).

    Returns:
        dict with keys: success, http_code, error.
    """
    payload = json.dumps({
        "Id": forwarder_id,
        "ForwarderConfigurations": [
            {
                "ConfigurationName": "OMEIdentifier",
                "ConfigurationValue": ome_identifier,
            },
            {
                "ConfigurationName": "ClientType",
                "ConfigurationValue": "KAFKA",
            },
            {
                "ConfigurationName": "BrokerList",
                "ConfigurationValue": broker_list,
            },
            {
                "ConfigurationName": "AuthMode",
                "ConfigurationValue": "2",
            },
            {
                "ConfigurationName": "ServerCert",
                "ConfigurationValue": "true",
            },
            {
                "ConfigurationName": "ClientCert",
                "ConfigurationValue": "true",
            },
        ],
    })
    action_url = (
        f"https://{ome_ip}/api/DataForwardingService/Actions/"
        "DataForwardingService.TestConnection"
    )
    result = _run_ome_api_command(
        host,
        "ome_test_kafka_connection",
        ome_user,
        ome_secret,
        payload,
        action_url,
    )
    body, http_code = _parse_http_code(result.stdout)

    # The supported OME TestConnection action documents HTTP 200 as success.
    success = result.rc == 0 and http_code == 200
    error = "" if success else _format_ome_action_error(
        result, body, http_code,
    )

    return {
        "success": success,
        "http_code": http_code,
        "error": error,
    }


def update_ome_forwarder_settings(host, ome_ip, ome_user, ome_secret,
                                  broker_list, ome_identifier="ome",
                                  forwarder_id=10):
    """Update OME Kafka forwarder settings via REST API.

    Uses OME REST API:
        POST /api/DataForwardingService/Actions/
            DataForwardingService.ForwarderSettings

    Args:
        host: Testinfra host connection to the OIM.
        ome_ip: OME appliance IP address.
        ome_user: OME admin username.
        ome_secret: OME admin password.
        broker_list: Kafka bootstrap server (e.g., "192.168.13.161:9094").
        ome_identifier: OME identifier string (default: "ome").
        forwarder_id: Forwarder ID (default: 10 for Kafka).

    Returns:
        dict with keys: success, http_code, error.
    """
    payload = json.dumps({
        "Id": forwarder_id,
        "Enabled": True,
        "ForwarderConfigurations": [
            {
                "ConfigurationName": "OMEIdentifier",
                "ConfigurationValue": ome_identifier,
            },
            {
                "ConfigurationName": "ClientType",
                "ConfigurationValue": "KAFKA",
            },
            {
                "ConfigurationName": "BrokerList",
                "ConfigurationValue": broker_list,
            },
            {
                "ConfigurationName": "AuthMode",
                "ConfigurationValue": "2",
            },
            {
                "ConfigurationName": "ServerCert",
                "ConfigurationValue": "true",
            },
            {
                "ConfigurationName": "ClientCert",
                "ConfigurationValue": "true",
            },
            {
                "ConfigurationName": "HeartBeat",
                "ConfigurationValue": "120",
            },
        ],
    })
    action_url = (
        f"https://{ome_ip}/api/DataForwardingService/Actions/"
        "DataForwardingService.ForwarderSettings"
    )
    result = _run_ome_api_command(
        host,
        "ome_update_forwarder",
        ome_user,
        ome_secret,
        payload,
        action_url,
    )
    body, http_code = _parse_http_code(result.stdout)

    # The supported OME ForwarderSettings action documents HTTP 200 as success.
    success = result.rc == 0 and http_code == 200
    error = "" if success else _format_ome_action_error(
        result, body, http_code,
    )

    return {
        "success": success,
        "http_code": http_code,
        "error": error,
    }


def configure_ome_kafka_full(host, ome_ip, ome_user, ome_secret,
                             broker_list, pfx_secret="",
                             ome_identifier="ome", forwarder_id=10):
    """Full OME Kafka configuration: upload certs, test, and save settings.

    This function performs the complete OME Kafka configuration:
    1. Run external_kafka_connect playbook to extract TLS certs
    2. Convert certs to PFX format
    3. Upload server certificate (CA) to OME
    4. Upload client certificate (PFX) to OME
    5. Test Kafka connection
    6. Save forwarder settings

    Args:
        host: Testinfra host connection to the OIM.
        ome_ip: OME appliance IP address.
        ome_user: OME admin username.
        ome_secret: OME admin password.
        broker_list: Kafka bootstrap server (e.g., "192.168.13.161:9094").
        pfx_secret: Password for the PFX file.
        ome_identifier: OME identifier string (default: "ome").
        forwarder_id: Forwarder ID (default: 10 for Kafka).

    Returns:
        dict with keys: success, steps_completed, error.
    """
    steps = []

    # Step 1: Run external_kafka playbook
    playbook_result = run_external_kafka_playbook()
    if not playbook_result["success"]:
        return {
            "success": False,
            "steps_completed": steps,
            "error": f"Playbook failed: {playbook_result['error']}",
        }
    steps.append("external_kafka_playbook")

    # Step 2: Verify certs exist
    certs_result = verify_external_kafka_certs(host)
    if not certs_result["success"]:
        return {
            "success": False,
            "steps_completed": steps,
            "error": f"Missing certs: {certs_result['missing']}",
        }
    steps.append("verify_certs")

    # Step 3: Convert to PFX
    pfx_result = convert_certs_to_pfx(host, pfx_secret)
    if not pfx_result["success"]:
        return {
            "success": False,
            "steps_completed": steps,
            "error": f"PFX conversion failed: {pfx_result['error']}",
        }
    steps.append("convert_pfx")

    # Step 4: Upload server cert (CA)
    server_result = upload_ome_server_cert(
        host, ome_ip, ome_user, ome_secret,
    )
    if not server_result["success"]:
        return {
            "success": False,
            "steps_completed": steps,
            "error": f"Server cert upload failed: {server_result['error']}",
        }
    steps.append("upload_server_cert")

    # Step 5: Upload client cert (PFX)
    client_result = upload_ome_client_cert(
        host, ome_ip, ome_user, ome_secret, pfx_secret,
    )
    if not client_result["success"]:
        return {
            "success": False,
            "steps_completed": steps,
            "error": f"Client cert upload failed: {client_result['error']}",
        }
    steps.append("upload_client_cert")

    # Step 6: Test connection
    test_result = send_ome_kafka_test_connection(
        host, ome_ip, ome_user, ome_secret,
        broker_list, ome_identifier, forwarder_id,
    )
    if not test_result["success"]:
        return {
            "success": False,
            "steps_completed": steps,
            "error": f"Connection test failed: {test_result['error']}",
        }
    steps.append("test_connection")

    # Step 7: Save forwarder settings
    settings_result = update_ome_forwarder_settings(
        host, ome_ip, ome_user, ome_secret,
        broker_list, ome_identifier, forwarder_id,
    )
    if not settings_result["success"]:
        return {
            "success": False,
            "steps_completed": steps,
            "error": f"Settings update failed: {settings_result['error']}",
        }
    steps.append("update_settings")

    return {
        "success": True,
        "steps_completed": steps,
        "error": "",
    }


# =========================================================================
# OME Kafka Data Verification Functions
# =========================================================================

def get_kafka_bridge_ip(host):
    """Get the Kafka bridge LoadBalancer IP.

    Args:
        host: Testinfra host connection to the OIM.

    Returns:
        str: Bridge IP or empty string if not found.
    """
    cmd = OME_CMD_TEMPLATES["get_bridge_lb_ip"].format(
        namespace=TELEMETRY_NAMESPACE,
        service=KAFKA_BRIDGE_SERVICE,
    )
    result = run_on_kube_vip(host, cmd)
    if result.rc == 0:
        return result.stdout.strip()
    return ""


def get_kafka_bridge_port(host):
    """Get the Kafka bridge LoadBalancer port from service.

    Args:
        host: Testinfra host connection to the OIM.

    Returns:
        str: Bridge port or default port if not found.
    """
    cmd = OME_CMD_TEMPLATES["get_bridge_lb_port"].format(
        namespace=TELEMETRY_NAMESPACE,
        service=KAFKA_BRIDGE_SERVICE,
    )
    result = run_on_kube_vip(host, cmd)
    if result.rc == 0 and result.stdout.strip():
        return result.stdout.strip()
    return KAFKA_BRIDGE_DEFAULT_PORT


def verify_ome_kafka_topics(
        host, timeout_seconds=OME_KAFKA_TOPIC_TIMEOUT_SECONDS,
        poll_interval_seconds=OME_KAFKA_TOPIC_POLL_INTERVAL_SECONDS,
        expected_topics=None):
    """Verify OME Kafka topics exist via REST proxy.

    Polls until the requested OME topics are present or the timeout expires.
    OME creates topics asynchronously after the forwarder reconnects.  When
    no explicit list is supplied, all canonical OME topics are checked for
    backward compatibility.

    Args:
        host: Testinfra host connection to the OIM.
        timeout_seconds: Maximum time to wait for all topics.
        poll_interval_seconds: Delay between topic-list requests.
        expected_topics: Topic names required by the enabled source channels.

    Returns:
        dict with topic results, endpoint, attempts, elapsed time, and error.
    """
    required_topics = list(
        OME_KAFKA_TOPICS if expected_topics is None else expected_topics
    )
    if not required_topics:
        return {
            "success": True,
            "found_topics": [],
            "missing_topics": [],
            "all_topics": [],
            "expected_topics": [],
            "bridge_ip": "",
            "port": "",
            "attempts": 0,
            "elapsed_seconds": 0.0,
            "error": "",
        }

    bridge_ip = get_kafka_bridge_ip(host)
    if not bridge_ip:
        return {
            "success": False,
            "error": "Kafka bridge IP not found",
            "found_topics": [],
            "missing_topics": required_topics,
            "expected_topics": required_topics,
        }

    port = get_kafka_bridge_port(host)
    cmd = OME_CMD_TEMPLATES["rest_list_topics"].format(
        bridge_ip=bridge_ip,
        port=port,
    )
    timeout_seconds = max(0, timeout_seconds)
    poll_interval_seconds = max(0.1, poll_interval_seconds)
    started_at = time.monotonic()
    attempts = 0
    all_topics = []
    found_topics = []
    missing_topics = list(required_topics)
    last_error = ""

    while True:
        attempts += 1
        result = run_on_kube_vip(host, cmd)
        if result.rc != 0:
            last_error = (
                f"Failed to get topics: {result.stderr.strip() or 'curl failed'}"
            )
        else:
            try:
                parsed_topics = json.loads(result.stdout)
                if isinstance(parsed_topics, list):
                    last_error = ""
                    all_topics = parsed_topics
                    found_topics = [
                        topic for topic in required_topics
                        if topic in all_topics
                    ]
                    missing_topics = [
                        topic for topic in required_topics
                        if topic not in all_topics
                    ]
                    if not missing_topics:
                        break
                else:
                    last_error = "Kafka Bridge returned a non-list topic response"
            except json.JSONDecodeError:
                last_error = "Failed to parse topics JSON"

        elapsed_seconds = time.monotonic() - started_at
        remaining_seconds = timeout_seconds - elapsed_seconds
        if remaining_seconds <= 0:
            break
        time.sleep(min(poll_interval_seconds, remaining_seconds))

    return {
        "success": len(missing_topics) == 0,
        "found_topics": found_topics,
        "missing_topics": missing_topics,
        "all_topics": all_topics,
        "expected_topics": required_topics,
        "bridge_ip": bridge_ip,
        "port": port,
        "attempts": attempts,
        "elapsed_seconds": round(time.monotonic() - started_at, 1),
        "error": last_error,
    }


def verify_ome_data_in_kafka(
        host, topic="ome.telemetry",
        timeout_seconds=OME_KAFKA_DATA_TIMEOUT_SECONDS,
        poll_interval_seconds=OME_KAFKA_DATA_POLL_INTERVAL_SECONDS):
    """Verify OME data is flowing to Kafka topic.

    Uses Kafka REST proxy to create a consumer, subscribe to topic,
    and consume records to verify data presence.

    Args:
        host: Testinfra host connection to the OIM.
        topic: Kafka topic to consume from (default: ome.telemetry).
        timeout_seconds: Timeout for consuming records (default 120s).
        poll_interval_seconds: Delay between consume requests (default 2s).

    Returns:
        dict with keys: success, records_found, sample_records, error.
    """
    bridge_ip = get_kafka_bridge_ip(host)
    if not bridge_ip:
        return {
            "success": False,
            "error": "Kafka bridge IP not found",
            "records_found": 0,
            "sample_records": [],
        }

    port = get_kafka_bridge_port(host)
    consumer_group = f"ome-verify-{int(time.time()) % 10000}"
    consumer_name = "ome-verify-consumer"
    records_found = []
    sample_records = []
    last_consume_error = ""
    consume_attempts = 0

    try:
        # Step 1: Create consumer with 'earliest' offset to get existing data
        create_cmd = OME_CMD_TEMPLATES["rest_create_consumer"].format(
            bridge_ip=bridge_ip,
            port=port,
            consumer_group=consumer_group,
            consumer_name=consumer_name,
            offset="earliest",
        )
        result = run_on_kube_vip(host, create_cmd)
        if result.rc != 0 or "error_code" in result.stdout:
            error_detail = result.stdout.strip() or result.stderr.strip()
            return {
                "success": False,
                "error": f"Failed to create consumer: {error_detail}",
                "records_found": 0,
                "sample_records": [],
                "bridge_ip": bridge_ip,
                "port": port,
                "topic": topic,
                "attempts": 0,
                "elapsed_seconds": 0.0,
            }

        # Step 2: Subscribe to topic
        subscribe_cmd = OME_CMD_TEMPLATES["rest_subscribe_topic"].format(
            bridge_ip=bridge_ip,
            port=port,
            consumer_group=consumer_group,
            consumer_name=consumer_name,
            topic=topic,
        )
        subscribe_result = run_on_kube_vip(host, subscribe_cmd)
        if subscribe_result.rc != 0:
            error_detail = (
                subscribe_result.stdout.strip()
                or subscribe_result.stderr.strip()
            )
            return {
                "success": False,
                "error": f"Failed to subscribe to '{topic}': {error_detail}",
                "records_found": 0,
                "sample_records": [],
                "bridge_ip": bridge_ip,
                "port": port,
                "topic": topic,
                "attempts": 0,
                "elapsed_seconds": 0.0,
            }

        # Step 3: Consume records with timeout
        consume_cmd = OME_CMD_TEMPLATES["rest_consume_records"].format(
            bridge_ip=bridge_ip,
            port=port,
            consumer_group=consumer_group,
            consumer_name=consumer_name,
        )

        timeout_seconds = max(0, timeout_seconds)
        poll_interval_seconds = max(0.1, poll_interval_seconds)
        start_time = time.monotonic()
        while time.monotonic() - start_time < timeout_seconds:
            consume_attempts += 1
            result = run_on_kube_vip(host, consume_cmd)

            if result.rc != 0:
                last_consume_error = (
                    result.stderr.strip() or f"curl failed with rc={result.rc}"
                )
            elif result.stdout.strip().startswith("["):
                try:
                    records = json.loads(result.stdout)
                    last_consume_error = ""
                    for record in records:
                        records_found.append(record)
                        # Keep up to 3 sample records
                        if len(sample_records) < 3:
                            sample_records.append(record)
                except json.JSONDecodeError:
                    last_consume_error = "Kafka Bridge returned invalid JSON"
            else:
                last_consume_error = (
                    "Kafka Bridge returned an unexpected records response"
                )

            # If we found records, we can stop
            if records_found:
                break

            remaining_seconds = timeout_seconds - (
                time.monotonic() - start_time
            )
            if remaining_seconds <= 0:
                break
            time.sleep(min(poll_interval_seconds, remaining_seconds))

    finally:
        # Step 4: Delete consumer (cleanup)
        delete_cmd = OME_CMD_TEMPLATES["rest_delete_consumer"].format(
            bridge_ip=bridge_ip,
            port=port,
            consumer_group=consumer_group,
            consumer_name=consumer_name,
        )
        run_on_kube_vip(host, delete_cmd)

    summaries = [_summarize_ome_record(r) for r in sample_records]
    total_entries = sum(s["entry_count"] for s in summaries)

    return {
        "success": len(records_found) > 0,
        "records_found": len(records_found),
        "sample_records": sample_records,
        "record_summaries": summaries,
        "total_entries": total_entries,
        "topic": topic,
        "bridge_ip": bridge_ip,
        "port": port,
        "attempts": consume_attempts,
        "elapsed_seconds": round(time.monotonic() - start_time, 1),
        "error": (
            "" if records_found
            else last_consume_error
            or f"No data found in topic '{topic}' within {timeout_seconds}s"
        ),
    }


def _summarize_ome_record(record):
    """Normalise one OME Kafka record into a display-friendly summary.

    OME uses a different payload shape per topic: ``ome.telemetry`` sends a
    bare list of devices, while the remaining topics wrap the list in a
    single ``System`` or ``Data`` key. Both shapes are flattened here so
    callers can render every topic the same way.

    Args:
        record: Raw record returned by the Kafka REST proxy.

    Returns:
        dict with keys: partition, offset, timestamp, payload_key,
        entry_count, entries.
    """
    value = record.get("value")
    payload_key = ""

    if isinstance(value, dict) and len(value) == 1:
        payload_key = next(iter(value))
        value = value[payload_key]

    entries = value if isinstance(value, list) else [value]
    entries = [e for e in entries if isinstance(e, dict)]

    return {
        "partition": record.get("partition"),
        "offset": record.get("offset"),
        "timestamp": record.get("timestamp"),
        "payload_key": payload_key,
        "entry_count": len(entries),
        "entries": [_summarize_ome_entry(e) for e in entries],
    }


def _summarize_ome_entry(entry):
    """Reduce a single OME payload entry to an identifier plus key fields.

    Args:
        entry: One device/alert/log entry from an OME payload.

    Returns:
        dict with keys: identifier, metrics, fields.
    """
    identifier = ""
    for key in ("Identifier", "AlertIdentifier", "AlertId", "Id"):
        if entry.get(key):
            identifier = str(entry[key])
            break

    metrics = [
        {
            "name": m.get("MetricId", ""),
            "component": m.get("ComponentId", ""),
            "value": _first_or_value(m.get("MetricValue")),
            "timestamp": _first_or_value(m.get("TimeStamp")),
        }
        for m in entry.get("Metric", []) or []
        if isinstance(m, dict)
    ]

    # Non-metric scalar fields give useful context for alerts/logs/health
    skip = {"Metric", "Component", "MessageArguments"}
    fields = {
        k: v for k, v in entry.items()
        if k not in skip and not isinstance(v, (list, dict))
    }

    return {"identifier": identifier, "metrics": metrics, "fields": fields}


def _first_or_value(value):
    """Return the first element of a list, or the value itself.

    OME reports ``MetricValue``/``TimeStamp`` as parallel lists of samples;
    the newest single sample is enough for reporting.

    Args:
        value: A list of samples or a scalar.

    Returns:
        The first sample, or the original scalar.
    """
    if isinstance(value, list):
        return value[0] if value else ""
    return value if value is not None else ""
