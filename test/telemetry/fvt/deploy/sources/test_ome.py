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
Telemetry Deploy — OME Source Verification Tests.

OME Architecture:
    OME itself is external (NOT deployed by Omnia).
    Omnia deploys the Vector-OME bridge that reads from OME's Kafka
    broker and writes to VictoriaMetrics/VictoriaLogs via
    vmagent-vector/vlagent-vector.

    OME connects to Kafka via mTLS (port 9094). The test suite can
    optionally run the external_kafka playbook to extract TLS certs,
    convert to PFX, and verify OME connectivity.

    Data pipeline:
        OME -> Kafka (mTLS) -> Vector-OME -> VictoriaMetrics/VictoriaLogs

Always-run checks validate the Vector-OME bridge and KafkaUser. When
``configure_ome=true``, the suite also validates the exported mTLS artifacts,
PFX conversion and upload, OME connectivity, certificate identity, topic
creation, and data in each OME Kafka topic.

TEL_FVT_DEPLOY_V088 validates the already-disabled OME state without changing
the deployed configuration.
"""

from datetime import datetime
import textwrap
import time
from uuid import uuid4

import pytest

from library.functions import (
    TestLogger,
    add_ome_monitored_devices,
    configure_ome_kafka_and_wait,
    convert_certs_to_pfx,
    get_kafka_created_at,
    get_kafka_external_bootstrap,
    get_ome_kafka_forwarder_config,
    get_ome_newest_alert,
    get_ome_power_monitoring,
    get_ome_transfer_history,
    request_ome_telemetry_transfer,
    get_ome_pipeline_context,
    load_telemetry_config_from_target,
    load_test_config,
    load_test_credentials,
    ome_category_attempted,
    run_external_kafka_playbook,
    upload_ome_client_cert,
    upload_ome_server_cert,
    verify_deploy_ready,
    verify_external_kafka_certs,
    verify_external_kafka_connection_details,
    verify_ome_data_in_kafka,
    verify_ome_kafka_connectivity,
    verify_ome_kafka_topics,
    verify_ome_kafka_user_cr,
    verify_ome_logs_in_victoria,
    verify_ome_metrics_in_victoria,
    view_ome_client_cert,
)
from library.functions.k8s_func import (
    verify_enabled_shared_sinks,
    verify_workloads_stopped,
)
from library.functions.ome_lifecycle_func import (
    publish_ome_lifecycle_records,
    query_ome_lifecycle_data,
)
from library.messages import (
    OME_ASSERT_MSGS,
    OME_LOG_MSGS,
)
from library.messages import (
    TEST_ASSERT_MSGS as ASSERT_MSGS,
)
from library.messages import (
    TEST_LOG_MSGS as LOG_MSGS,
)
from library.vars import (
    OME_KAFKA_CERT_FILES,
    OME_KAFKA_CONNECTION_TIMEOUT_SECONDS,
    OME_KAFKA_DATA_TIMEOUT_SECONDS,
    OME_KAFKA_TOPIC_TIMEOUT_SECONDS,
    OME_MAX_ENTRIES_SHOWN,
    OME_MAX_FIELDS_SHOWN,
    OME_MAX_METRICS_SHOWN,
    OME_VICTORIA_POLL_TIMEOUT_SECONDS,
    TELEMETRY_NAMESPACE,
    VECTOR_OME_APP_NAME,
)
from library.vars import (
    TEST_CASES as TC,
)
from library.vars.ome_vars import (
    OME_TELEMETRY_TOPIC_SUFFIX,
    OME_FEED_PROBE_TIMEOUT_SECONDS,
    OME_KAFKA_TOPIC_RECHECK_SECONDS,
    OME_TELEMETRY_RECHECK_SECONDS,
    OME_TELEMETRY_WAIT_SECONDS,
    OME_TRANSFER_CATEGORIES,
)

# Module-level state for test dependencies
_ome_certs_uploaded = None  # None=not run, True=success, False=failed
_ome_certs_error = ""
_ome_feed_reasons = {}  # topic suffix -> why OME sent no data ("" = expected)


def _skip_with_log(test_log, message, details=None):
    """Record a visible skip with its whole reason (the headline is cut at 100 characters)."""
    if test_log:
        test_log.skipped(
            message.partition(":")[0],
            details or "\n".join(textwrap.fill(line, 96) for line in message.splitlines()),
        )
    pytest.skip(message)


def _skip_if_ome_source_disabled(host, channel=None, test_log=None):
    """Skip unless either source or one requested source channel is enabled."""
    context = get_ome_pipeline_context(host)
    if channel:
        enabled = context[f"source_{channel}_enabled"]
        message = OME_LOG_MSGS["ome_source_channel_disabled"].format(
            channel=channel,
        )
    else:
        enabled = context["source_enabled"]
        message = OME_LOG_MSGS["ome_source_disabled"]
    if not enabled:
        _skip_with_log(test_log, message)
    return context


def _skip_if_ome_bridge_disabled(host, channel=None, test_log=None):
    """Skip unless either bridge or one requested bridge channel is enabled."""
    context = get_ome_pipeline_context(host)
    if channel:
        enabled = context[f"bridge_{channel}_enabled"]
        message = OME_LOG_MSGS["ome_bridge_channel_disabled"].format(
            channel=channel,
        )
    else:
        enabled = context["bridge_enabled"]
        message = OME_LOG_MSGS["ome_bridge_disabled"]
    if not enabled:
        _skip_with_log(test_log, message)
    return context


def _skip_if_certs_not_uploaded(test_log=None):
    """Skip test if certificate upload failed."""
    if _ome_certs_uploaded is False:
        _skip_with_log(
            test_log,
            f"cert upload failed - {_ome_certs_error}",
        )


def _skip_if_configure_ome_false(test_log=None):
    """Skip test if configure_ome is false in test_config."""
    test_cfg = load_test_config()
    if not test_cfg.get("configure_ome", False):
        _skip_with_log(
            test_log,
            "configure_ome=false in test_config.yml",
        )


def _progress(test_log, message):
    """Show a progress line in the test output."""
    if test_log:
        test_log.check(message)
    else:
        print(message)


def _prepare_power_monitoring(host, access, test_log):
    """Read the power monitoring state; with the opt-in, add the missing devices.

    Safe to leave on: monitored devices are skipped, unlicensed ones never
    attempted, and the counts are printed. Returns (state, add result or None).
    """
    monitoring = get_ome_power_monitoring(host, *access)
    if monitoring["state"] in ("unsupported", "unknown") or not load_test_config().get(
            "ome_auto_add_monitored_devices", False):
        return monitoring, None
    added = add_ome_monitored_devices(host, *access)
    if added["success"]:
        _progress(test_log, OME_LOG_MSGS["ome_feed_devices_added"].format(**added))
        if added["added"]:
            monitoring = get_ome_power_monitoring(host, *access)
    return monitoring, added


def _telemetry_hint(monitoring, added):
    """Explain why OME has no telemetry (context for the skip reason)."""
    state = monitoring["state"]
    if state == "unsupported":
        return OME_LOG_MSGS["ome_feed_no_power_service"].format(
            version=monitoring["version"],
        )
    if state == "monitored":
        waiting = OME_LOG_MSGS["ome_feed_monitored_waiting"].format(
            count=monitoring["monitored_count"],
            minutes=OME_TELEMETRY_WAIT_SECONDS // 60,
        )
        if added and added["success"]:
            return OME_LOG_MSGS["ome_feed_devices_added"].format(**added) + ". " + waiting
        return waiting
    if state != "none":
        return ""
    hint = OME_LOG_MSGS["ome_feed_no_monitored_devices"]
    if added and not added["success"]:
        hint += ". " + OME_LOG_MSGS["ome_feed_add_failed"].format(error=added["error"])
    return hint


def _last_telemetry_transfer(host, access):
    """Describe OME's newest Telemetry transfer."""
    latest = get_ome_transfer_history(host, *access)["latest"].get("Telemetry")
    if not latest:
        return OME_LOG_MSGS["ome_telemetry_no_transfer"]
    logged, state = latest
    return OME_LOG_MSGS["ome_telemetry_last"].format(
        time=f"{logged:%H:%M:%S}", status=state,
    )


def _wait_for_telemetry(host, access, topic_name, test_log):
    """Ask OME for its telemetry now, then check Kafka until it arrives or 20 minutes pass.

    Every check prints the Kafka result and OME's last Telemetry transfer.
    Returns whether the telemetry reached Kafka.
    """
    total = OME_TELEMETRY_WAIT_SECONDS // 60
    _progress(test_log, OME_LOG_MSGS["ome_telemetry_wait_start"].format(
        total=total, topic=topic_name, recheck=OME_TELEMETRY_RECHECK_SECONDS))
    requested = request_ome_telemetry_transfer(host, *access)
    _progress(test_log, OME_LOG_MSGS["ome_telemetry_requested"] if requested["success"]
              else OME_LOG_MSGS["ome_telemetry_request_failed"].format(
                  error=requested["error"]))
    start = time.monotonic()
    checks = 0
    while True:
        checks += 1
        checked_at = time.monotonic()
        probe = verify_ome_data_in_kafka(
            host, topic=topic_name, timeout_seconds=OME_FEED_PROBE_TIMEOUT_SECONDS,
        )
        elapsed = time.monotonic() - start
        if probe["success"]:
            _progress(test_log, OME_LOG_MSGS["ome_telemetry_arrived"].format(
                topic=topic_name, elapsed=int(elapsed // 60)))
            return True
        if elapsed >= OME_TELEMETRY_WAIT_SECONDS:
            return False
        spare = max(0, OME_TELEMETRY_RECHECK_SECONDS - (time.monotonic() - checked_at))
        _progress(test_log, OME_LOG_MSGS["ome_telemetry_waiting"].format(
            topic=topic_name, checks=checks, elapsed=int(elapsed // 60), total=total,
            last=_last_telemetry_transfer(host, access), seconds=int(spare)))
        time.sleep(spare)


def _ome_feed_reason(host, topic, test_log=None):
    """Return why OME sent no data to ``topic`` (``""`` when it is expected).

    Data is expected when OME's transfer history shows a transfer of that
    category since it began delivering to the current Kafka, or the topic holds
    records. For telemetry with monitored devices an on-demand transfer is
    requested and Kafka is checked for up to 20 minutes, printing the progress.
    Only when OME sent nothing is the topic "not expected", with the reason; an
    unreadable OME or Kafka never skips. Cached per topic family.
    """
    suffix = topic.rsplit(".", maxsplit=1)[-1]
    category = OME_TRANSFER_CATEGORIES.get(suffix)
    if category is None:
        return ""
    if suffix in _ome_feed_reasons:
        return _ome_feed_reasons[suffix]
    reason = ""
    ome_ip, ome_user, ome_secret = _get_ome_credentials()
    if ome_ip and ome_secret:
        access = (ome_ip, ome_user, ome_secret)
        history = get_ome_transfer_history(
            host, *access, since=get_kafka_created_at(host),
        )
        if history["state"] == "ok" and not ome_category_attempted(
                history, category):
            name = f"{get_ome_pipeline_context(host)['identifier']}.{suffix}"
            probe = verify_ome_data_in_kafka(
                host, topic=name,
                timeout_seconds=OME_FEED_PROBE_TIMEOUT_SECONDS,
            )
            if not probe["success"] and probe.get("attempts", 0) > 0:
                if suffix == OME_TELEMETRY_TOPIC_SUFFIX:
                    monitoring, added = _prepare_power_monitoring(
                        host, access, test_log,
                    )
                    if monitoring["state"] == "monitored" and _wait_for_telemetry(
                            host, access, name, test_log):
                        probe["success"] = True
                    hint = _telemetry_hint(monitoring, added)
                else:
                    hint = OME_LOG_MSGS["ome_feed_no_alert"].format(
                        newest=get_ome_newest_alert(host, *access),
                    )
                if not probe["success"]:
                    reason = OME_LOG_MSGS["ome_feed_none_sent"].format(
                        category=category, topic=name,
                    )
                    reason += f". {hint}" if hint else ""
    _ome_feed_reasons[suffix] = reason
    return reason


def _recheck_feed_topics(host, missing):
    """List the OME feed topics again and return ``(now_found, still_missing)``.

    OME creates ``ome.telemetry`` and ``ome.alerts`` on its first transfer, which the
    feed wait can bring after the first topic listing was taken. Other topics are not
    listed again, and an unreadable listing keeps every topic missing.
    """
    feed = [t for t in missing if t.rsplit(".", maxsplit=1)[-1] in OME_TRANSFER_CATEGORIES]
    if not feed:
        return [], list(missing)
    recheck = verify_ome_kafka_topics(
        host, expected_topics=feed, timeout_seconds=OME_KAFKA_TOPIC_RECHECK_SECONDS,
    )
    if recheck.get("error"):
        return [], list(missing)
    still = set(recheck.get("missing_topics", []))
    found = [t for t in feed if t not in still]
    return found, [t for t in missing if t not in found]


def _skip_if_ome_feed_not_expected(host, topic, test_log=None):
    """Skip when OME sent no data of this kind (see ``_ome_feed_reason``)."""
    reason = _ome_feed_reason(host, topic, test_log)
    if reason:
        _skip_with_log(test_log, reason)


def _get_ome_credentials():
    """Read OME credentials from test_creds.yml.

    Returns:
        tuple: (ome_ip, ome_user, ome_secret) or empty values.
    """
    test_cfg = load_test_config()
    ome_ip = test_cfg.get("ome_ip", "")

    ome_user = "admin"
    ome_secret = ""
    try:
        creds = load_test_credentials()
        # Flat structure: ome_username, ome_password
        ome_user = creds.get("ome_username", "admin")
        ome_secret = creds.get("ome_password", "")
    except Exception:
        pass

    return ome_ip, ome_user, ome_secret


def _get_ome_config(host=None):
    """Read OME configuration from test_config.yml and test_creds.yml.

    Args:
        host: Testinfra host connection (for Kafka bootstrap auto-discovery).

    Returns:
        dict with keys: ome_ip, ome_identifier, pfx_secret.
    """
    test_cfg = load_test_config()

    # pfx_secret comes from test_creds.yml
    pfx_secret = ""
    try:
        creds = load_test_credentials()
        pfx_secret = creds.get("pfx_secret", "")
    except Exception:
        pass

    return {
        "ome_ip": test_cfg.get("ome_ip", ""),
        "ome_identifier": test_cfg.get("ome_identifier", "ome"),
        "pfx_secret": pfx_secret,
    }


def _ldms_uses_vector_vmagent(config):
    """Return whether the shared Vector vmagent must remain active for LDMS."""
    sources = config.get("telemetry_sources", {})
    bridges = config.get("telemetry_bridges", {})
    ldms = sources.get("ldms", {}) if isinstance(sources, dict) else {}
    vector_ldms = (
        bridges.get("vector_ldms", {}) if isinstance(bridges, dict) else {}
    )
    return (
        isinstance(ldms, dict)
        and ldms.get("metrics_enabled") is True
        and isinstance(vector_ldms, dict)
        and vector_ldms.get("metrics_enabled") is True
    )


# =========================================================================
# TEL_FVT_DEPLOY_V070: Verify Vector-OME bridge deployment ready
#   Runs when either Vector-OME bridge channel is enabled
# =========================================================================

@pytest.mark.source
@pytest.mark.sanity
@pytest.mark.ome
@pytest.mark.order(80)
@pytest.mark.functional
def test_ome_vector_bridge(host):
    """Verify Vector-OME bridge deployment ready."""
    tc = TC["ome_vector_bridge"]
    tl = TestLogger(tc["title"], tc["id"])
    _skip_if_ome_bridge_disabled(host, test_log=tl)

    tl.check("Verifying Vector-OME bridge deployment")
    result = verify_deploy_ready(host, VECTOR_OME_APP_NAME)

    if result["success"]:
        tl.passed(
            LOG_MSGS["pods_running"].format(
                component="Vector-OME bridge",
                count=result["ready_replicas"],
                expected=result["expected"],
            ),
            f"\u2713 Ready: {result['ready_replicas']}"
            f"/{result['expected']}",
        )
    else:
        tl.failed(
            LOG_MSGS["pods_not_running"].format(
                component="Vector-OME bridge",
                running=result["ready_replicas"],
                expected=result["expected"],
            ),
            f"\u2717 Ready: {result['ready_replicas']}"
            f"/{result['expected']}",
        )

    assert result["success"], ASSERT_MSGS["pods_not_running"].format(
        component="Vector-OME bridge",
        expected=result["expected"],
        running=result["ready_replicas"],
    )


# =========================================================================
# TEL_FVT_DEPLOY_V071: Verify OME KafkaUser CR exists
#   Runs when either Vector-OME bridge channel is enabled
# =========================================================================

@pytest.mark.source
@pytest.mark.sanity
@pytest.mark.ome
@pytest.mark.order(81)
def test_ome_kafka_user(host):
    """Verify OME KafkaUser CR exists."""
    tc = TC["ome_kafka_user"]
    tl = TestLogger(tc["title"], tc["id"])
    _skip_if_ome_bridge_disabled(host, test_log=tl)

    tl.check("Checking OME KafkaUser CR")
    result = verify_ome_kafka_user_cr(host)

    if result["success"]:
        tl.passed(
            LOG_MSGS["health_ok"].format(component="OME KafkaUser"),
            f"\u2713 KafkaUser '{result['name']}': exists",
        )
    else:
        tl.failed(
            LOG_MSGS["health_failed"].format(
                component="OME KafkaUser"
            ),
            f"\u2717 KafkaUser '{result['name']}': MISSING",
        )

    assert result["success"], ASSERT_MSGS["service_missing"].format(
        service=result["name"],
        namespace=TELEMETRY_NAMESPACE,
    )


# =========================================================================
# TEL_FVT_DEPLOY_V072: Verify external Kafka connection artifacts
#   Only runs when configure_ome=true
#   Runs external_kafka playbook first, then checks certs and endpoints
# =========================================================================

@pytest.mark.source
@pytest.mark.functional
@pytest.mark.ome
@pytest.mark.order(82)
def test_ome_external_kafka_certs(host):
    """Verify external Kafka TLS certificates and exported endpoints.

    If artifacts are missing or invalid, or the force flag is true, runs the
    external_kafka playbook to export them from the Kubernetes cluster.
    """
    tc = TC["ome_external_kafka_certs"]
    tl = TestLogger(tc["title"], tc["id"])
    _skip_if_ome_source_disabled(host, test_log=tl)
    _skip_if_configure_ome_false(tl)

    test_cfg = load_test_config()
    force_playbook = test_cfg.get("force_external_kafka_playbook", False)

    # Check whether the complete export already exists and matches live K8s.
    tl.check(OME_LOG_MSGS["ome_kafka_artifacts_checking"])
    result = verify_external_kafka_certs(host)
    details_result = verify_external_kafka_connection_details(host)

    # Run the playbook if any artifact is invalid or the force flag is set.
    if not result["success"] or not details_result["success"] or force_playbook:
        if force_playbook:
            reason = "force_external_kafka_playbook=true"
        elif not result["success"]:
            reason = "certificates missing"
        else:
            reason = "connection endpoint export invalid"
        tl.check(OME_LOG_MSGS["ome_playbook_running"].format(reason=reason))
        pb_result = run_external_kafka_playbook()
        if not pb_result["success"]:
            tl.failed(
                OME_LOG_MSGS["ome_kafka_artifacts_invalid"].format(
                    error=pb_result["error"],
                ),
                f"Playbook error: {pb_result['error']}",
            )
            assert False, OME_ASSERT_MSGS[
                "ome_kafka_artifacts_invalid"
            ].format(
                error=pb_result["error"],
            )

        tl.info(
            OME_LOG_MSGS["ome_playbook_completed"].format(
                duration=f"{pb_result['duration']:.1f}s",
            )
        )

        # Re-check all generated artifacts after the playbook.
        result = verify_external_kafka_certs(host)
        details_result = verify_external_kafka_connection_details(host)

    detail_lines = [
        f"  \u2713 {f}" if f in result["found"]
        else f"  \u2717 {f}: MISSING"
        for f in OME_KAFKA_CERT_FILES
    ]
    if details_result["success"]:
        detail_lines.extend([
            f"  \u2713 OME Kafka bootstrap: "
            f"{details_result['bootstrap_server']}",
            f"  \u2713 Validation HTTP Bridge: "
            f"{details_result['bridge_endpoint']}",
        ])
    else:
        detail_lines.extend(
            f"  \u2717 {mismatch}"
            for mismatch in details_result["mismatches"]
        )
    artifact_details = "\n".join(detail_lines)
    artifacts_valid = result["success"] and details_result["success"]

    if artifacts_valid:
        tl.passed(
            OME_LOG_MSGS["ome_kafka_artifacts_valid"].format(
                count=len(result["found"]),
            ),
            artifact_details,
        )
    else:
        tl.failed(
            OME_LOG_MSGS["ome_kafka_artifacts_invalid"].format(
                error=(
                    details_result["error"]
                    or ", ".join(result["missing"])
                ),
            ),
            artifact_details,
        )

    assert artifacts_valid, OME_ASSERT_MSGS[
        "ome_kafka_artifacts_invalid"
    ].format(
        error=details_result["error"] or ", ".join(result["missing"]),
    )


# =========================================================================
# TEL_FVT_DEPLOY_V073: Verify user.pfx certificate created for OME mTLS
#   Only runs when configure_ome=true, after certs are verified
# =========================================================================

@pytest.mark.source
@pytest.mark.functional
@pytest.mark.ome
@pytest.mark.order(83)
def test_ome_pfx_conversion(host):
    """Verify user.pfx certificate created for OME mTLS."""
    tc = TC["ome_pfx_conversion"]
    tl = TestLogger(tc["title"], tc["id"])
    _skip_if_ome_source_disabled(host, test_log=tl)
    _skip_if_configure_ome_false(tl)

    # Get pfx_secret from credentials
    ome_cfg = _get_ome_config()
    pfx_secret = ome_cfg.get("pfx_secret", "")

    tl.check("Converting user.crt + user.key to user.pfx")
    result = convert_certs_to_pfx(host, pfx_secret)

    if result["success"]:
        tl.passed(
            LOG_MSGS["ome_pfx_created"].format(
                path=result["pfx_path"]
            ),
            f"\u2713 {result['pfx_path']}",
        )
    else:
        tl.failed(
            LOG_MSGS["ome_pfx_failed"].format(
                error=result["error"]
            ),
            f"\u2717 {result['pfx_path']}: {result['error']}",
        )

    assert result["success"], ASSERT_MSGS["ome_pfx_failed"]


# =========================================================================
# TEL_FVT_DEPLOY_V074: Verify TLS certificates uploaded to OME
#   Fails clearly when configure_ome=true but OME access is not configured
#   Uploads both server cert (CA) and client cert (PFX)
# =========================================================================

@pytest.mark.source
@pytest.mark.functional
@pytest.mark.ome
@pytest.mark.order(84)
def test_ome_upload_certs(host):
    """Verify TLS certificates uploaded to OME.

    Uploads:
    - ca.crt as server certificate (X.509 format)
    - user.pfx as client certificate (PKCS12 format)

    Uses OME REST API:
    - ApplicationService.UploadServerCertificate
    - ApplicationService.UploadClientCertificate

    Requires ome_ip and OME credentials.
    """
    global _ome_certs_uploaded, _ome_certs_error

    tc = TC["ome_upload_certs"]
    tl = TestLogger(tc["title"], tc["id"])
    _skip_if_ome_source_disabled(host, test_log=tl)
    _skip_if_configure_ome_false(tl)

    ome_ip, ome_user, ome_secret = _get_ome_credentials()
    ome_cfg = _get_ome_config()
    pfx_secret = ome_cfg.get("pfx_secret", "")

    if not ome_ip:
        _ome_certs_uploaded = False
        _ome_certs_error = "OME IP not configured"
        message = "OME IP not configured in test_config.yml"
        tl.failed(message, "Set ome_ip to the OME appliance API address")
        pytest.fail(message)
    if not ome_secret:
        _ome_certs_uploaded = False
        _ome_certs_error = "OME credentials not configured"
        message = "OME credentials not configured in test_creds.yml"
        tl.failed(
            message,
            "Run: bash setup_env.sh --set-creds",
        )
        pytest.fail(message)

    # Upload server certificate (CA)
    tl.check(f"Uploading server certificate (CA) to OME at {ome_ip}")
    server_result = upload_ome_server_cert(
        host, ome_ip, ome_user, ome_secret,
    )

    if not server_result["success"]:
        _ome_certs_uploaded = False
        _ome_certs_error = f"Server cert: {server_result['error']}"
        tl.failed(
            LOG_MSGS["ome_certs_upload_failed"].format(
                error=server_result["error"]
            ),
            f"\u2717 Server cert upload failed: {server_result['error']}",
        )
        assert False, (
            f"Server certificate upload to OME at {ome_ip} failed: "
            f"{server_result['error']}"
        )

    # Upload client certificate (PFX)
    tl.check(f"Uploading client certificate (PFX) to OME at {ome_ip}")
    client_result = upload_ome_client_cert(
        host, ome_ip, ome_user, ome_secret, pfx_secret,
    )

    if not client_result["success"]:
        _ome_certs_uploaded = False
        _ome_certs_error = f"Client cert: {client_result['error']}"
        tl.failed(
            LOG_MSGS["ome_certs_upload_failed"].format(
                error=client_result["error"]
            ),
            f"\u2717 Client cert upload failed: {client_result['error']}",
        )
        assert False, (
            f"Client certificate upload to OME at {ome_ip} failed: "
            f"{client_result['error']}"
        )

    # Verify client cert was uploaded
    tl.check("Verifying client certificate uploaded to OME")
    view_result = view_ome_client_cert(
        host, ome_ip, ome_user, ome_secret,
    )

    details = [
        f"\u2713 Server cert (CA) uploaded: HTTP {server_result['http_code']}",
        f"\u2713 Client cert (PFX) uploaded: HTTP {client_result['http_code']}",
    ]
    if view_result["success"]:
        details.append(
            f"\u2713 Client cert verified: {view_result.get('issued_to', 'N/A')}"
        )
        details.append(
            f"  Valid: {view_result.get('valid_from', '')} to "
            f"{view_result.get('valid_to', '')}"
        )

    # Mark certs as successfully uploaded
    _ome_certs_uploaded = True
    _ome_certs_error = ""

    tl.passed(
        LOG_MSGS["ome_certs_uploaded"].format(ome_ip=ome_ip),
        "\n".join(details),
    )

    assert server_result["success"] and client_result["success"], (
        f"Certificate upload to OME at {ome_ip} failed"
    )


# =========================================================================
# TEL_FVT_DEPLOY_V075: Verify OME Kafka forwarder connectivity status
#   Only runs when configure_ome=true and ome_ip is set
#   If not connected, attempts to configure and test the connection
# =========================================================================

@pytest.mark.source
@pytest.mark.functional
@pytest.mark.ome
@pytest.mark.order(85)
def test_ome_kafka_connectivity(host):
    """Verify OME Kafka forwarder connectivity status.

    Uses OME REST API to check the Kafka forwarder is connected.
    If not connected and kafka_bootstrap_server is configured,
    attempts to test and save the forwarder settings.

    Requires ome_ip and OME credentials in test config/creds.
    Skipped if certificate upload failed (TEL_FVT_DEPLOY_V074).
    """
    tc = TC["ome_kafka_connectivity"]
    tl = TestLogger(tc["title"], tc["id"])
    context = _skip_if_ome_source_disabled(host, test_log=tl)
    _skip_if_configure_ome_false(tl)
    _skip_if_certs_not_uploaded(tl)

    ome_ip, ome_user, ome_secret = _get_ome_credentials()
    ome_identifier = context["identifier"]

    if not ome_ip:
        _skip_with_log(
            tl,
            "OME IP not configured in test_config.yml",
            "Set ome_ip in test_config.yml",
        )

    if not ome_secret:
        _skip_with_log(
            tl,
            "OME credentials not configured in test_creds.yml",
            "Run: bash setup_env.sh --set-creds",
        )

    # Check both live connectivity and the saved native Kafka endpoint.
    tl.check(OME_LOG_MSGS["ome_kafka_checking"].format(ome_ip=ome_ip))
    result = verify_ome_kafka_connectivity(
        host, ome_ip, ome_user, ome_secret,
    )

    kafka_bootstrap = ""
    configured_broker = ""
    configuration_required = False
    config_result = None
    test_result = None
    settings_result = None
    if result.get("status") != "AuthError":
        tl.check(OME_LOG_MSGS["ome_kafka_bootstrap_discovering"])
        kafka_bootstrap = get_kafka_external_bootstrap(host)
        if not kafka_bootstrap:
            tl.failed(
                OME_LOG_MSGS["ome_kafka_bootstrap_missing"],
                OME_ASSERT_MSGS["ome_kafka_not_connected"].format(
                    status="bootstrap endpoint unavailable",
                ),
            )
            result = dict(result)
            result.update({
                "success": False,
                "status": "BootstrapUnavailable",
                "error": OME_LOG_MSGS["ome_kafka_bootstrap_missing"],
            })
        else:
            tl.check(OME_LOG_MSGS["ome_kafka_config_reading"])
            config_result = get_ome_kafka_forwarder_config(
                host, ome_ip, ome_user, ome_secret,
            )
            configured_broker = config_result.get("broker_list", "")
            configuration_required = (
                not config_result["success"]
                or configured_broker != kafka_bootstrap
            )
            if configuration_required:
                tl.check(OME_LOG_MSGS["ome_kafka_reconciling"].format(
                    current=configured_broker or "unavailable",
                    expected=kafka_bootstrap,
                ))

    if (not result["success"] or configuration_required) and kafka_bootstrap:
        tl.check(OME_LOG_MSGS["ome_kafka_configuring"].format(
            broker=kafka_bootstrap,
        ))

        # Retry TestConnection/Save while certificates reload, and use the
        # authoritative ConnectivityStatus as the final result.
        tl.check(OME_LOG_MSGS["ome_kafka_waiting"].format(
            timeout=OME_KAFKA_CONNECTION_TIMEOUT_SECONDS,
        ))

        def _report_connectivity(attempt, max_attempts, status_result):
            tl.check(OME_LOG_MSGS["ome_kafka_polling"].format(
                attempt=attempt,
                max_attempts=max_attempts,
                status=status_result.get("status", "Unknown"),
            ))

        result = configure_ome_kafka_and_wait(
            host, ome_ip, ome_user, ome_secret, kafka_bootstrap,
            ome_identifier=ome_identifier,
            status_callback=_report_connectivity,
            force_configuration=configuration_required,
        )
        test_result = result.get("test_connection")
        settings_result = result.get("settings_update")

        # Connectivity is only valid when OME saved the requested native
        # bootstrap endpoint, not a stale HTTP Bridge or previous cluster IP.
        if result["success"]:
            config_result = get_ome_kafka_forwarder_config(
                host, ome_ip, ome_user, ome_secret,
            )
            configured_broker = config_result.get("broker_list", "")
            if (
                    not config_result["success"]
                    or configured_broker != kafka_bootstrap):
                result = dict(result)
                result.update({
                    "success": False,
                    "status": "ConfigMismatch",
                    "error": config_result.get("error") or (
                        f"OME saved broker '{configured_broker}', expected "
                        f"'{kafka_bootstrap}'"
                    ),
                })

    status_icon = "\u2713" if result["success"] else "\u2717"
    details_lines = [
        f"{status_icon} Kafka connectivity: "
        f"{result.get('status')}",
        f"OME endpoint: https://{ome_ip}",
        f"Forwarder: {result.get('forwarder_name', 'N/A')}",
        f"Enabled: {result.get('forwarder_enabled', 'N/A')}",
        f"Status: {result.get('status', 'Unknown')}",
    ]
    if kafka_bootstrap:
        details_lines.append(f"Desired Kafka broker: {kafka_bootstrap}")
    if config_result is not None:
        details_lines.append(
            f"Saved Kafka broker: {configured_broker or 'unavailable'}"
        )
    if test_result and not test_result["success"]:
        details_lines.append(
            f"TestConnection response: {test_result['error']}"
        )
    if settings_result and not settings_result["success"]:
        details_lines.append(
            f"Save response: {settings_result['error']}"
        )
    if "attempts" in result:
        details_lines.append(
            f"Connection checks: {result['attempts']} over "
            f"{result['elapsed_seconds']}s"
        )
        details_lines.append(
            f"TestConnection attempts: "
            f"{result['test_connection_attempts']}"
        )
        details_lines.append(
            f"Save attempts: {result['settings_update_attempts']}"
        )
    time_connected = result.get("time_last_connected", "")
    if time_connected:
        details_lines.append(f"Last connected: {time_connected}")
    if result.get("error"):
        details_lines.append(f"Error: {result['error']}")
    details = "\n".join(details_lines)

    if result["success"]:
        tl.passed(
            LOG_MSGS["ome_kafka_connected"].format(
                name=result.get("forwarder_name", ""),
            ),
            details,
        )
    else:
        tl.failed(
            LOG_MSGS["ome_kafka_disconnected"].format(
                status=result.get("status", "Unknown"),
            ),
            details,
        )

    assert result["success"], (
        ASSERT_MSGS["ome_kafka_not_connected"].format(
            status=result.get("status", "Unknown"),
        )
    )


# =========================================================================
# TEL_FVT_DEPLOY_V077: Verify enabled OME Kafka topics exist
#   Checks only topic families enabled by the OME source flags
# =========================================================================

@pytest.mark.source
@pytest.mark.functional
@pytest.mark.ome
@pytest.mark.order(87)
@pytest.mark.sanity
def test_ome_kafka_topics(host):
    """Verify OME Kafka topics exist.

    Checks only the metric and log topic families enabled for the OME source.
    """
    tc = TC["ome_kafka_topics"]
    tl = TestLogger(tc["title"], tc["id"])
    context = _skip_if_ome_source_disabled(host, test_log=tl)
    _skip_if_configure_ome_false(tl)
    _skip_if_certs_not_uploaded(tl)

    tl.check(OME_LOG_MSGS["ome_topics_checking"].format(
        timeout=OME_KAFKA_TOPIC_TIMEOUT_SECONDS,
    ))
    result = verify_ome_kafka_topics(
        host,
        expected_topics=context["expected_topics"],
        timeout_seconds=OME_KAFKA_TOPIC_TIMEOUT_SECONDS,
    )

    if result.get("error"):
        tl.failed(
            OME_LOG_MSGS["ome_topics_missing"].format(
                missing=", ".join(result.get("missing_topics", [])),
            ),
            f"Error: {result['error']}",
        )
        assert False, result["error"]

    found = list(result.get("found_topics", []))
    missing = result.get("missing_topics", [])
    expected = result.get("expected_topics", context["expected_topics"])

    # OME creates ome.telemetry and ome.alerts only when it has such data to
    # send; a topic missing for that reason is not a failure of the pipeline.
    excused = {
        topic: reason for topic in missing
        if (reason := _ome_feed_reason(host, topic, tl))
    }
    missing = [topic for topic in missing if topic not in excused]
    if missing and not result["success"]:
        # The feed wait above can have created a topic after the first listing.
        rechecked, missing = _recheck_feed_topics(host, missing)
        found.extend(rechecked)
    success = result["success"] or not missing

    details = [
        f"Kafka bridge IP  : {result.get('bridge_ip')}:{result.get('port')}",
        f"Topics found     : {len(found)}/{len(expected)}",
        f"Not expected yet : {len(excused)}",
        f"Checks           : {result.get('attempts', 0)} over "
        f"{result.get('elapsed_seconds', 0)}s",
        "",
        "Topic verification:",
    ]
    for topic in expected:
        if topic in found:
            details.append(f"  \u2713 '{topic}': exists")
        elif topic in excused:
            details.append(
                "  - " + OME_LOG_MSGS["ome_feed_not_expected"].format(
                    topic=topic, reason=excused[topic],
                )
            )
        else:
            details.append(f"  \u2717 '{topic}': MISSING")

    if success and excused:
        tl.passed(
            OME_LOG_MSGS["ome_topics_found_partial"].format(
                count=len(found), excused=len(excused),
            ),
            "\n".join(details),
        )
    elif success:
        tl.passed(
            OME_LOG_MSGS["ome_topics_found"].format(count=len(found)),
            "\n".join(details),
        )
    else:
        tl.failed(
            OME_LOG_MSGS["ome_topics_missing"].format(missing=", ".join(missing)),
            "\n".join(details),
        )

    assert success, OME_ASSERT_MSGS["ome_topics_missing"].format(
        missing=", ".join(missing),
    )


# =========================================================================
# TEL_FVT_DEPLOY_V078 - TEL_FVT_DEPLOY_V082: Verify OME data per Kafka topic
#   One test case per OME topic so a single stalled data stream is
#   reported independently of the others.
# =========================================================================

def _verify_topic_data(host, test_log, topic, channel):
    """Run the OME Kafka data check for a single topic.

    Args:
        host: Testinfra host connection to the OIM.
        test_log: TestLogger owned by the public test function.
        topic: Canonical Kafka topic name to consume from.
        channel: OME source channel required by the topic.
    """
    tl = test_log
    context = _skip_if_ome_source_disabled(
        host, channel, test_log=tl,
    )
    _skip_if_configure_ome_false(tl)
    _skip_if_certs_not_uploaded(tl)
    topic = f"{context['identifier']}.{topic.rsplit('.', maxsplit=1)[-1]}"
    _skip_if_ome_feed_not_expected(host, topic, tl)

    tl.check(OME_LOG_MSGS["ome_data_verifying"].format(
        topic=topic,
        timeout=OME_KAFKA_DATA_TIMEOUT_SECONDS,
    ))
    result = verify_ome_data_in_kafka(
        host,
        topic=topic,
        timeout_seconds=OME_KAFKA_DATA_TIMEOUT_SECONDS,
    )

    details = _build_ome_summary_lines(result, topic)
    for summary in result.get("record_summaries", []):
        details.extend(_build_ome_record_lines(summary))

    if result["success"]:
        tl.passed(
            OME_LOG_MSGS["ome_data_found"].format(
                topic=topic, count=result["records_found"],
            ),
            "\n".join(details),
        )
    else:
        tl.failed(
            OME_LOG_MSGS["ome_data_missing"].format(topic=topic),
            "\n".join(details),
        )

    assert result["success"], OME_ASSERT_MSGS["ome_data_missing"].format(
        topic=topic,
    )


def _format_kafka_ts(kafka_ts):
    """Format a Kafka record timestamp to a human-readable string.

    The Kafka REST proxy reports milliseconds since the epoch, while OME
    metric timestamps are already formatted strings.

    Args:
        kafka_ts: Epoch timestamp in seconds or milliseconds.

    Returns:
        str: ``<raw> (<YYYY-MM-DD HH:MM:SS>)`` or the raw value.
    """
    try:
        epoch = float(kafka_ts)
    except (TypeError, ValueError):
        return str(kafka_ts)

    # Kafka reports milliseconds; anything past year ~5138 in seconds is ms
    if epoch > 1e11:
        epoch /= 1000
    try:
        human = datetime.fromtimestamp(epoch).strftime("%Y-%m-%d %H:%M:%S")
    except (ValueError, OSError):
        return str(kafka_ts)
    return f"{kafka_ts} ({human})"


def _build_ome_summary_lines(result, topic):
    """Build the summary header lines for an OME topic data test.

    Args:
        result: Return value of ``verify_ome_data_in_kafka``.
        topic: Kafka topic name under test.

    Returns:
        list: Header detail lines.
    """
    records = result.get("records_found", 0)
    lines = [
        f"Kafka bridge IP  : {result.get('bridge_ip', '')}:"
        f"{result.get('port', '')}",
        f"Topic            : {topic}",
        f"Records consumed : {records}",
        f"Entries sampled  : {result.get('total_entries', 0)}",
        f"Checks           : {result.get('attempts', 0)}",
        f"Wait elapsed     : {result.get('elapsed_seconds', 0)}s",
    ]
    if result.get("error"):
        lines.append(f"Error            : {result['error']}")
    lines.append("")
    lines.append(
        "Record details:" if records else "Record details: (no records)"
    )
    return lines


def _build_ome_record_lines(summary):
    """Build detail lines for a single consumed OME Kafka record.

    Args:
        summary: One entry from ``result['record_summaries']``.

    Returns:
        list: Indented detail lines describing the record.
    """
    entries = summary.get("entries", [])
    icon = "\u2713" if entries else "\u2717"
    lines = [
        f"  {icon} partition {summary.get('partition')} /"
        f" offset {summary.get('offset')}"
    ]
    lines.append(
        f"      Kafka Time  : {_format_kafka_ts(summary.get('timestamp'))}"
    )
    if summary.get("payload_key"):
        lines.append(f"      Payload     : {summary['payload_key']}")
    lines.append(f"      Entries     : {summary.get('entry_count', 0)}")

    for entry in entries[:OME_MAX_ENTRIES_SHOWN]:
        lines.extend(_build_ome_entry_lines(entry))

    remaining = len(entries) - OME_MAX_ENTRIES_SHOWN
    if remaining > 0:
        lines.append(f"        ... {remaining} more entry(s)")
    return lines


def _build_ome_entry_lines(entry):
    """Build detail lines for one device/alert/log entry in a record.

    Args:
        entry: One entry from ``summary['entries']``.

    Returns:
        list: Indented detail lines describing the entry.
    """
    metrics = entry.get("metrics", [])
    fields = entry.get("fields", {})
    label = entry.get("identifier") or "(no identifier)"

    if metrics:
        lines = [f"        \u2713 {label} ({len(metrics)} metrics)"]
        for m in metrics[:OME_MAX_METRICS_SHOWN]:
            component = f" [{m['component']}]" if m.get("component") else ""
            when = f" @ {m['timestamp']}" if m.get("timestamp") else ""
            lines.append(
                f"            - {m['name']}{component}: {m['value']}{when}"
            )
        remaining = len(metrics) - OME_MAX_METRICS_SHOWN
        if remaining > 0:
            lines.append(f"            ... {remaining} more metric(s)")
        return lines

    lines = [f"        \u2713 {label}"]
    for key, value in list(fields.items())[:OME_MAX_FIELDS_SHOWN]:
        lines.append(f"            - {key}: {value}")
    return lines


@pytest.mark.source
@pytest.mark.functional
@pytest.mark.ome
@pytest.mark.order(88)
def test_ome_telemetry_data(host):
    """Verify OME telemetry metrics reach the ome.telemetry Kafka topic."""
    tc = TC["ome_telemetry_data"]
    tl = TestLogger(tc["title"], tc["id"])
    _verify_topic_data(
        host, tl, "ome.telemetry", "metrics",
    )


@pytest.mark.source
@pytest.mark.functional
@pytest.mark.ome
@pytest.mark.order(89)
def test_ome_inventory_data(host):
    """Verify OME inventory data reaches the ome.inventory Kafka topic."""
    tc = TC["ome_inventory_data"]
    tl = TestLogger(tc["title"], tc["id"])
    _verify_topic_data(
        host, tl, "ome.inventory", "metrics",
    )


@pytest.mark.source
@pytest.mark.functional
@pytest.mark.ome
@pytest.mark.order(90)
def test_ome_alerts_data(host):
    """Verify OME alerts reach the ome.alerts Kafka topic."""
    tc = TC["ome_alerts_data"]
    tl = TestLogger(tc["title"], tc["id"])
    _verify_topic_data(host, tl, "ome.alerts", "logs")


@pytest.mark.source
@pytest.mark.functional
@pytest.mark.ome
@pytest.mark.order(91)
def test_ome_health_data(host):
    """Verify OME health data reaches the ome.health Kafka topic."""
    tc = TC["ome_health_data"]
    tl = TestLogger(tc["title"], tc["id"])
    _verify_topic_data(host, tl, "ome.health", "metrics")


@pytest.mark.source
@pytest.mark.functional
@pytest.mark.ome
@pytest.mark.order(92)
def test_ome_auditlogs_data(host):
    """Verify OME audit logs reach the ome.auditlogs Kafka topic."""
    tc = TC["ome_auditlogs_data"]
    tl = TestLogger(tc["title"], tc["id"])
    _verify_topic_data(host, tl, "ome.auditlogs", "logs")


# =========================================================================
# TEL_FVT_DEPLOY_V083 - TEL_FVT_DEPLOY_V085: Verify OME metrics per VictoriaMetrics topic
#   Metric names are generated from OME payloads, so each source topic is
#   validated independently and every discovered metric is reported.
# =========================================================================

def _verify_victoria_metric_topic(host, test_log, topic):
    """Run the OME VictoriaMetrics check for one metric-bearing topic."""
    tl = test_log
    _skip_if_ome_source_disabled(host, "metrics", test_log=tl)
    _skip_if_ome_bridge_disabled(host, "metrics", test_log=tl)
    _skip_if_configure_ome_false(tl)
    _skip_if_certs_not_uploaded(tl)
    _skip_if_ome_feed_not_expected(host, topic, tl)
    # Note: Sink enablement check is done in verify_ome_metrics_in_victoria()

    tl.check(
        OME_LOG_MSGS["ome_vm_data_verifying"].format(
            topic=topic,
            timeout=OME_VICTORIA_POLL_TIMEOUT_SECONDS,
        )
    )
    result = verify_ome_metrics_in_victoria(host, topic)

    if result.get("skipped", False):
        tl.skipped(result["details"])
        pytest.skip(result["details"])
    if result["success"]:
        tl.passed(
            OME_LOG_MSGS["ome_vm_data_found"].format(
                topic=topic,
                count=result["metric_count"],
            ),
            result["details"],
        )
    else:
        tl.failed(
            OME_LOG_MSGS["ome_vm_data_missing"].format(topic=topic),
            result.get("details") or result["error"],
        )

    assert result["success"], OME_ASSERT_MSGS["ome_vm_data_missing"].format(
        topic=topic,
        error=result["error"],
    )


@pytest.mark.source
@pytest.mark.functional
@pytest.mark.ome
@pytest.mark.order(93)
def test_ome_telemetry_metrics_in_victoria(host):
    """Verify ome.telemetry metrics and timestamps in VictoriaMetrics."""
    tc = TC["ome_telemetry_metrics_in_vm"]
    tl = TestLogger(tc["title"], tc["id"])
    _verify_victoria_metric_topic(
        host, tl, "ome.telemetry",
    )


@pytest.mark.source
@pytest.mark.functional
@pytest.mark.ome
@pytest.mark.order(94)
def test_ome_inventory_metrics_in_victoria(host):
    """Verify ome.inventory metrics and timestamps in VictoriaMetrics."""
    tc = TC["ome_inventory_metrics_in_vm"]
    tl = TestLogger(tc["title"], tc["id"])
    _verify_victoria_metric_topic(
        host, tl, "ome.inventory",
    )


@pytest.mark.source
@pytest.mark.functional
@pytest.mark.ome
@pytest.mark.order(95)
def test_ome_health_metrics_in_victoria(host):
    """Verify ome.health metrics and timestamps in VictoriaMetrics."""
    tc = TC["ome_health_metrics_in_vm"]
    tl = TestLogger(tc["title"], tc["id"])
    _verify_victoria_metric_topic(
        host, tl, "ome.health",
    )


# =========================================================================
# TEL_FVT_DEPLOY_V086 - TEL_FVT_DEPLOY_V087: Verify OME logs per VictoriaLogs topic
#   OME alerts and auditlogs are event-driven and validated independently.
# =========================================================================

def _verify_victoria_log_topic(host, test_log, topic):
    """Run the OME VictoriaLogs check for one log-bearing topic."""
    tl = test_log
    _skip_if_ome_source_disabled(host, "logs", test_log=tl)
    _skip_if_ome_bridge_disabled(host, "logs", test_log=tl)
    _skip_if_configure_ome_false(tl)
    _skip_if_certs_not_uploaded(tl)
    _skip_if_ome_feed_not_expected(host, topic, tl)
    # Note: Sink enablement check is done in verify_ome_logs_in_victoria()

    tl.check(
        OME_LOG_MSGS["ome_vl_data_verifying"].format(
            topic=topic,
            timeout=OME_VICTORIA_POLL_TIMEOUT_SECONDS,
        )
    )
    result = verify_ome_logs_in_victoria(host, topic)

    if result.get("skipped", False):
        tl.skipped(result["details"])
        pytest.skip(result["details"])
    if result["success"]:
        tl.passed(
            OME_LOG_MSGS["ome_vl_data_found"].format(
                topic=topic,
                count=result["log_count"],
            ),
            result["details"],
        )
    else:
        tl.failed(
            OME_LOG_MSGS["ome_vl_data_missing"].format(topic=topic),
            result.get("details") or result["error"],
        )

    assert result["success"], OME_ASSERT_MSGS["ome_vl_data_missing"].format(
        topic=topic,
        error=result["error"],
    )


@pytest.mark.source
@pytest.mark.functional
@pytest.mark.ome
@pytest.mark.order(96)
def test_ome_alerts_logs_in_victoria(host):
    """Verify ome.alerts entries and timestamps in VictoriaLogs."""
    tc = TC["ome_alerts_logs_in_vl"]
    tl = TestLogger(tc["title"], tc["id"])
    _verify_victoria_log_topic(host, tl, "ome.alerts")


@pytest.mark.source
@pytest.mark.functional
@pytest.mark.ome
@pytest.mark.order(97)
def test_ome_auditlogs_logs_in_victoria(host):
    """Verify ome.auditlogs entries and timestamps in VictoriaLogs."""
    tc = TC["ome_auditlogs_logs_in_vl"]
    tl = TestLogger(tc["title"], tc["id"])
    _verify_victoria_log_topic(
        host, tl, "ome.auditlogs",
    )


# =========================================================================
# TEL_FVT_DEPLOY_V088: Verify configured-disabled OME state
# =========================================================================

@pytest.mark.source
@pytest.mark.sanity
@pytest.mark.ome
@pytest.mark.order(98)
def test_ome_disabled_state(host):
    """Verify disabled OME routing is inactive and shared sinks stay healthy."""
    context = get_ome_pipeline_context(host)
    if context["source_enabled"]:
        pytest.skip("OME source is enabled; disabled-state check is not applicable")

    tc = TC["ome_disabled_state"]
    tl = TestLogger(tc["title"], tc["id"])
    tl.check("Verifying the configured-disabled OME reconciliation state")

    config = load_telemetry_config_from_target(host)
    ldms_uses_vmagent = _ldms_uses_vector_vmagent(config)
    workloads = [
        {
            "kind": "deployment",
            "name": VECTOR_OME_APP_NAME,
            "selector": f"app={VECTOR_OME_APP_NAME}",
        },
        {
            "kind": "deployment",
            "name": "vlagent-vector",
            "selector": "app=vlagent-vector",
        },
    ]
    if not ldms_uses_vmagent:
        workloads.append({
            "kind": "deployment",
            "name": "vmagent-vector",
            "selector": "app=vmagent-vector",
        })

    stopped = verify_workloads_stopped(host, workloads)
    shared = verify_enabled_shared_sinks(host)
    ldms_forwarder = (
        verify_deploy_ready(host, "vmagent-vector")
        if ldms_uses_vmagent else {"success": True, "ready_replicas": 0}
    )

    check_metrics = shared["sinks"]["victoria_metrics"]["checked"]
    check_logs = shared["sinks"]["victoria_logs"]["checked"]
    marker = f"ome-fvt-disabled-{uuid4().hex}"
    marker_started = time.time() - 1
    if check_metrics or check_logs:
        # Publish markers ONLY to ome.* topics that already exist. With OME
        # disabled there are no KafkaTopic CRs, so producing to a non-existent
        # topic would auto-create an orphaned topic (broker has
        # auto.create.topics.enable=true). only_existing=True keeps this a
        # genuine negative check when topics exist, and a no-op (no topics
        # created) when they do not.
        published = publish_ome_lifecycle_records(
            host, marker, only_existing=True,
        )
        if published["success"] and published["topics"]:
            time.sleep(20)
            observed = query_ome_lifecycle_data(
                host,
                marker,
                marker_started,
                time.time(),
                check_metrics=check_metrics,
                check_logs=check_logs,
            )
        elif published["success"]:
            # No OME topics exist, so nothing was published or created.
            observed = {
                "success": True,
                "metric_counts": {},
                "log_counts": {},
                "error": "",
            }
        else:
            observed = {
                "success": False,
                "metric_counts": {},
                "log_counts": {},
                "error": published["error"],
            }
    else:
        published = {"success": True, "topics": {}, "skipped": [], "error": ""}
        observed = {
            "success": True,
            "metric_counts": {},
            "log_counts": {},
            "error": "",
        }
    marker_absent = (
        observed["success"]
        and not any(observed["metric_counts"].values())
        and not any(observed["log_counts"].values())
    )

    detail_lines = [
        "Configured state: OME metrics_enabled=false, logs_enabled=false",
    ]
    for state in stopped["workloads"]:
        detail_lines.append(
            f"{state['name']}: {'retained' if state['exists'] else 'absent'}, "
            f"desired={state['replicas']}, active={state['active_replicas']}, "
            f"pods={len(state['pods'])}"
        )
    if ldms_uses_vmagent:
        detail_lines.append(
            "vmagent-vector: retained for enabled LDMS bridge, "
            f"ready={ldms_forwarder['ready_replicas']}"
        )
    detail_lines.extend([
        (
            f"OME Kafka marker published: {published['success']} "
            f"(published_topics={sorted(published.get('topics', {}))}, "
            f"skipped_absent_topics={sorted(published.get('skipped', []))})"
        ),
        (
            "Disabled metrics marker counts: "
            f"{observed['metric_counts'] if check_metrics else 'not checked'}"
        ),
        (
            "Disabled logs marker counts: "
            f"{observed['log_counts'] if check_logs else 'not checked'}"
        ),
    ])
    detail_lines.extend(
        f"Shared {name}: {result['details']}"
        for name, result in shared["sinks"].items()
    )
    details = "\n".join(detail_lines)
    success = (
        stopped["success"]
        and shared["success"]
        and ldms_forwarder["success"]
        and marker_absent
    )

    if success:
        tl.passed("OME disabled state is correctly reconciled", details)
    else:
        errors = [stopped["error"], shared["error"]]
        if not ldms_forwarder["success"]:
            errors.append("vmagent-vector is not ready for the enabled LDMS bridge")
        if not marker_absent:
            errors.append(
                observed.get("error")
                or "a disabled OME marker reached VictoriaMetrics or VictoriaLogs"
            )
        tl.failed(
            "OME disabled-state reconciliation is incorrect",
            "\n".join(filter(None, [details, *errors])),
        )

    assert success, "; ".join(filter(None, errors if not success else []))
