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
OME Automation - Messages.

This module contains all user-facing messages for OME (OpenManage Enterprise) tests.
"""

from typing import Dict


# =============================================================================
# OME TEST NAMES
# =============================================================================

OME_TEST_NAMES: Dict[str, str] = {
    # Deployment tests
    "ome_vector_bridge": "Verify Vector-OME bridge deployment ready",
    "ome_kafka_user": "Verify OME KafkaUser CR exists",

    # Certificate tests
    "ome_external_kafka_certs": "Verify external Kafka TLS certificates exist",
    "ome_pfx_conversion": "Verify user.pfx certificate created for OME mTLS",
    "ome_upload_certs": "Verify TLS certificates uploaded to OME",

    # Connectivity tests
    "ome_kafka_connectivity": "Verify OME Kafka forwarder connectivity status",

    # Kafka topic/data tests
    "ome_kafka_topics": "Verify OME Kafka topics exist",
    "ome_telemetry_data": "Verify OME telemetry data in Kafka",
    "ome_inventory_data": "Verify OME inventory data in Kafka",
    "ome_alerts_data": "Verify OME alerts data in Kafka",
    "ome_health_data": "Verify OME health data in Kafka",
    "ome_auditlogs_data": "Verify OME audit logs data in Kafka",
}


# =============================================================================
# OME LOG MESSAGES
# =============================================================================

OME_LOG_MSGS: Dict[str, str] = {
    # Configuration gates
    "ome_source_disabled": "OME source is disabled in telemetry_config.yml",
    "ome_source_channel_disabled": (
        "OME {channel} source is disabled in telemetry_config.yml"
    ),
    "ome_bridge_disabled": (
        "Vector-OME bridge is disabled in telemetry_config.yml"
    ),
    "ome_bridge_channel_disabled": (
        "Vector-OME {channel} bridge is disabled in telemetry_config.yml"
    ),

    # Deployment
    "ome_bridge_running": "Vector-OME bridge: {count}/{expected} pods running",
    "ome_bridge_not_running": "Vector-OME bridge: only {running}/{expected} pods running",
    "ome_kafka_user_exists": "OME KafkaUser '{user}' exists",
    "ome_kafka_user_missing": "OME KafkaUser '{user}' not found",

    # Certificates
    "ome_certs_found": "All {count} TLS certificate files found in {dir}",
    "ome_certs_missing": "TLS certificate files missing: {missing}",
    "ome_pfx_created": "user.pfx certificate created at {path}",
    "ome_pfx_failed": "Failed to create user.pfx: {error}",
    "ome_certs_uploaded": "TLS certificates uploaded to OME at {ome_ip}",
    "ome_certs_upload_failed": "Failed to upload certs to OME: {error}",
    "ome_playbook_running": (
        "Running external_kafka playbook quietly ({reason}); "
        "details are shown only on failure"
    ),
    "ome_playbook_completed": "External Kafka export completed in {duration}",
    "ome_kafka_artifacts_checking": (
        "Checking external Kafka certificates and endpoints"
    ),
    "ome_kafka_artifacts_valid": (
        "External Kafka export is valid: {count} TLS certificates and both endpoints"
    ),
    "ome_kafka_artifacts_invalid": "External Kafka export is invalid: {error}",

    # Connectivity
    "ome_kafka_connected": "OME Kafka forwarder '{name}' status: Connected",
    "ome_kafka_disconnected": "OME Kafka forwarder status: {status}",
    "ome_kafka_checking": "Checking OME Kafka forwarder connectivity at {ome_ip}",
    "ome_kafka_bootstrap_discovering": (
        "Auto-discovering native Kafka mTLS bootstrap endpoint"
    ),
    "ome_kafka_bootstrap_missing": (
        "Native Kafka mTLS bootstrap service is unavailable"
    ),
    "ome_kafka_config_reading": "Checking OME saved Kafka broker configuration",
    "ome_kafka_reconciling": (
        "Reconciling OME Kafka broker from {current} to {expected}"
    ),
    "ome_kafka_configuring": "Configuring Kafka forwarder with broker {broker}",
    "ome_kafka_waiting": (
        "Polling for up to {timeout}s for OME Kafka reconnection"
    ),
    "ome_kafka_polling": (
        "Kafka connection check {attempt}/{max_attempts}: {status}"
    ),

    # Kafka topics
    "ome_topics_found": "All {count} OME Kafka topics found",
    "ome_topics_found_partial": (
        "{count} OME Kafka topics found; {excused} not expected yet"
    ),
    "ome_topics_missing": "OME Kafka topics missing: {missing}",
    "ome_topics_checking": (
        "Waiting up to {timeout}s for OME Kafka topics via REST proxy"
    ),

    # Feed prerequisites (data OME only sends when its own source has data)
    "ome_feed_none_sent": (
        "OME has sent no {category} data: it logged no {category} transfer "
        "and '{topic}' has no records"
    ),
    "ome_feed_no_power_service": (
        "OME {version} has no PowerService (Power Manager) API, so it cannot "
        "send telemetry"
    ),
    "ome_feed_no_monitored_devices": (
        "OME has no devices in power monitoring (PowerService/MonitoredDevices "
        "is empty), so it has no telemetry to forward. Add the devices with "
        "POST /api/PowerService/Actions/PowerService.AddDevices or set "
        "ome_auto_add_monitored_devices: true in test_config.yml"
    ),
    "ome_feed_monitored_waiting": (
        "OME has {count} device(s) in power monitoring but sent no telemetry in "
        "{minutes} minutes (an on-demand transfer was requested and Kafka was "
        "checked every minute); it forwards about every 15 minutes"
    ),
    "ome_feed_devices_added": (
        "OME power monitoring: {added} device(s) added, {already} already "
        "monitored, {unlicensed} not attempted (no verified proper license), "
        "{rejected} rejected by OME"
    ),
    "ome_telemetry_wait_start": (
        "Waiting up to {total} min for OME telemetry in '{topic}': OME sends "
        "about every 15 minutes, so Kafka is checked every {recheck}s"
    ),
    "ome_telemetry_requested": (
        "Asked OME for its telemetry now (on-demand transfer)"
    ),
    "ome_telemetry_request_failed": (
        "OME did not accept the on-demand transfer request ({error}); waiting "
        "for its next scheduled transfer"
    ),
    "ome_telemetry_waiting": (
        "Waiting for OME telemetry in '{topic}': not there yet (check {checks}, "
        "{elapsed} of {total} min). {last}. Next check in {seconds}s"
    ),
    "ome_telemetry_last": (
        "OME's last Telemetry transfer was at {time} UTC ({status})"
    ),
    "ome_telemetry_no_transfer": "OME logged no Telemetry transfer yet",
    "ome_telemetry_arrived": (
        "OME telemetry reached '{topic}' after {elapsed} min"
    ),
    "ome_feed_add_failed": (
        "Could not add devices to OME power monitoring: {error}"
    ),
    "ome_feed_no_alert": (
        "The newest OME alert is {newest}; OME forwards an alert only when it "
        "raises one"
    ),
    "ome_feed_not_expected": "'{topic}' is not expected yet: {reason}",

    # Kafka data verification
    "ome_data_verifying": (
        "Waiting up to {timeout}s for OME data in Kafka topic '{topic}'"
    ),
    "ome_data_found": "OME data found in Kafka topic '{topic}': {count} record(s)",
    "ome_data_missing": "No OME data found in Kafka topic '{topic}'",
    "ome_data_sample": "Sample record from '{topic}':",

    # VictoriaMetrics data verification
    "ome_vm_data_verifying": (
        "Waiting up to {timeout}s for OME topic '{topic}' in VictoriaMetrics"
    ),
    "ome_vm_data_found": (
        "OME topic '{topic}' verified in VictoriaMetrics: {count} metric(s)"
    ),
    "ome_vm_data_missing": (
        "OME topic '{topic}' has no valid data in VictoriaMetrics"
    ),

    # VictoriaLogs data verification
    "ome_vl_data_verifying": (
        "Waiting up to {timeout}s for OME topic '{topic}' in VictoriaLogs"
    ),
    "ome_vl_data_found": (
        "OME topic '{topic}' verified in VictoriaLogs: {count} record(s)"
    ),
    "ome_vl_data_missing": (
        "OME topic '{topic}' has no valid data in VictoriaLogs"
    ),

    # Cleanup
    "ome_cleaned": "No OME pods remaining",
    "ome_not_cleaned": "{count} OME pod(s) still present",
}


# =============================================================================
# OME ASSERTION MESSAGES
# =============================================================================

OME_ASSERT_MSGS: Dict[str, str] = {
    # Deployment
    "ome_bridge_not_running": (
        "Vector-OME bridge pods not running: {running}/{expected}\n"
        "HOW TO FIX:\n"
        "  1. kubectl get pods -n telemetry -l app=vector-ome\n"
        "  2. kubectl describe deploy vector-ome -n telemetry\n"
        "  3. Re-run: ansible-playbook telemetry.yml --tags deploy_ome\n"
    ),
    "ome_kafka_user_missing": (
        "OME KafkaUser CR '{user}' not found\n"
        "HOW TO FIX:\n"
        "  1. kubectl get kafkauser -n telemetry\n"
        "  2. Re-run: ansible-playbook telemetry.yml --tags deploy_ome\n"
    ),

    # Certificates
    "ome_certs_missing": (
        "TLS certificate files missing: {missing}\n"
        "HOW TO FIX:\n"
        "  1. Run: ansible-playbook telemetry.yml --tags external_kafka\n"
        "  2. Check output in /opt/omnia/telemetry/output/<project>/external_kafka/\n"
    ),
    "ome_kafka_artifacts_invalid": (
        "External Kafka connection artifacts are invalid: {error}\n"
        "HOW TO FIX:\n"
        "  1. Re-run: ansible-playbook telemetry.yml --tags external_kafka\n"
        "  2. Use kafka-kafka-external-bootstrap for OME native mTLS\n"
        "  3. Reserve bridge-bridge-lb for HTTP REST validation\n"
    ),
    "ome_pfx_failed": (
        "Failed to create user.pfx for OME mTLS\n"
        "HOW TO FIX:\n"
        "  1. Verify user.crt and user.key exist\n"
        "  2. Run manually: openssl pkcs12 -export -out user.pfx -inkey user.key -in user.crt\n"
    ),
    "ome_upload_failed": (
        "Certificate upload to OME failed: {error}\n"
        "HOW TO FIX:\n"
        "  1. Verify OME is reachable at {ome_ip}\n"
        "  2. Check OME credentials in test_creds.yml\n"
        "  3. Verify certificate files exist\n"
    ),

    # Connectivity
    "ome_kafka_not_connected": (
        "OME Kafka forwarder is {status}\n"
        "HOW TO FIX:\n"
        "  1. Check OME Data Forwarding Service configuration\n"
        "  2. Upload Kafka CA certificate via OME UI\n"
        "  3. Verify Kafka bootstrap endpoint is reachable from OME\n"
    ),

    # Kafka topics
    "ome_topics_missing": (
        "OME Kafka topics missing: {missing}\n"
        "HOW TO FIX:\n"
        "  1. Verify OME Kafka forwarder is connected\n"
        "  2. Check OME → Configuration → Data Forwarding Service\n"
        "  3. Verify OME is sending data to Kafka\n"
    ),

    # Kafka data
    "ome_data_missing": (
        "No OME data found in Kafka topic '{topic}'\n"
        "HOW TO FIX:\n"
        "  1. Verify OME Kafka forwarder status: Connected\n"
        "  2. Check OME Transfer Status shows recent activity\n"
        "  3. curl -k https://<bridge-ip>:8080/topics to list topics\n"
    ),

    # Victoria sink data
    "ome_vm_data_missing": (
        "OME topic '{topic}' was not verified in VictoriaMetrics: {error}\n"
        "HOW TO FIX:\n"
        "  1. Verify the OME Kafka topic contains data\n"
        "  2. Check the vector-ome metrics route and pod logs\n"
        "  3. Check vmagent-vector and the VictoriaMetrics endpoints\n"
    ),
    "ome_vl_data_missing": (
        "OME topic '{topic}' was not verified in VictoriaLogs: {error}\n"
        "HOW TO FIX:\n"
        "  1. Verify the OME Kafka topic contains log records\n"
        "  2. Check the vector-ome logs route and pod logs\n"
        "  3. Check vlagent-vector and the VictoriaLogs endpoints\n"
    ),

    # Cleanup
    "ome_not_cleaned": (
        "{count} OME pod(s) still present after cleanup\n"
        "HOW TO FIX:\n"
        "  1. kubectl get pods -n telemetry -l app=vector-ome\n"
        "  2. Re-run cleanup: ansible-playbook telemetry.yml --tags cleanup_ome\n"
    ),
}


# =============================================================================
# OME VICTORIA ERROR AND DETAIL MESSAGES
# =============================================================================

OME_ERROR_MSGS: dict[str, str] = {
    "pipeline_disabled": (
        "OME {data_type} routing to Victoria is disabled in telemetry_config.yml"
    ),
    "topic_invalid": "Unsupported OME {data_type} topic: {topic}",
    "vm_endpoint_missing": "VictoriaMetrics vmselect endpoint is unavailable",
    "vl_endpoint_missing": "VictoriaLogs vlselect endpoint is unavailable",
    "vm_query_failed": "VictoriaMetrics range query failed for topic {topic}",
    "vm_query_json_invalid": "VictoriaMetrics returned invalid JSON: {error}",
    "vm_query_shape_invalid": "VictoriaMetrics returned an invalid range response",
    "vm_data_missing": "No valid OME metric samples found for topic {topic}",
    "vl_query_failed": "VictoriaLogs query failed for topic {topic}",
    "vl_record_invalid": "VictoriaLogs returned an invalid JSON record",
    "vl_data_missing": "No valid OME log records found for topic {topic}",
}


OME_DETAIL_MSGS: dict[str, str] = {
    "pipeline_disabled": (
        "OME {data_type} source or vector_ome {data_type} bridge is disabled"
    ),
    "metrics_ready": (
        "VictoriaMetrics: {vmselect_ip}:{vmselect_port}\n"
        "Topic: {topic}\n"
        "Metrics found: {metric_count}\n"
        "Window: {start_display} to {end_display} ({window_seconds}s)\n\n"
        "Earliest and latest data per metric:\n{metric_results}"
    ),
    "metric_result_line": (
        "    \u2713 {metric} ({series_count} series)\n"
        "        Earliest: {earliest_display}\n"
        "            - value: {earliest_value}\n"
        "        Latest: {latest_display}\n"
        "            - value: {latest_value}\n"
        "            - age_seconds: {age:.1f}"
    ),
    "logs_ready": (
        "VictoriaLogs: {vlselect_ip}:{vlselect_port}\n"
        "Topic: {topic}\n"
        "Records found: {log_count}\n"
        "Window: {window}\n\n"
        "Log stream result:\n{log_result}"
    ),
    "log_result_line": (
        "    \u2713 {topic} ({log_count} record(s))\n"
        "        Earliest: {earliest_display}\n"
        "        Latest: {latest_display}\n"
        "            - age_seconds: {age:.1f}\n"
        "        Latest record fields:\n{field_results}"
    ),
    "log_field_line": "            - {key}: {value}",
    "log_fields_unavailable": "            - details: unavailable",
}
