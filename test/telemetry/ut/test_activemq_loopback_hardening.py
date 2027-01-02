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

"""Unit tests for ActiveMQ loopback binding and port hardening (CodeGuardian CG-232/233).

Validates that:
  - ActiveMQ STOMP connector binds strictly to 127.0.0.1 (loopback), not 0.0.0.0.
  - The unused OpenWire connector (port 61616) is completely removed.
  - No 0.0.0.0 wildcard binds exist in the broker configuration.
  - In-pod clients (receiver, kafkapump, victoriapump) connect via 127.0.0.1:61613.
  - ActiveMQ container declares no external containerPorts.
"""

from __future__ import annotations

from pathlib import Path
import re
import jinja2
import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
TEMPLATES_DIR = (
    REPO_ROOT
    / "src"
    / "telemetry"
    / "roles"
    / "deploy_idrac_telemetry"
    / "templates"
)
CONFIG_TEMPLATE = TEMPLATES_DIR / "activemq-config.yaml.j2"
STATEFULSET_TEMPLATE = TEMPLATES_DIR / "idrac_telemetry_statefulset.yaml.j2"


def _render_config(messagebus_http_port: int = 61613) -> str:
    """Render activemq-config.yaml.j2 and return the activemq.xml content."""
    template = jinja2.Template(
        CONFIG_TEMPLATE.read_text(encoding="utf-8"),
        undefined=jinja2.StrictUndefined,
    )
    rendered = template.render({
        "telemetry_namespace": "telemetry",
        "messagebus_http_port": messagebus_http_port,
    })
    docs = list(yaml.safe_load_all(rendered))
    cm = next(d for d in docs if d and d.get("kind") == "ConfigMap")
    return cm.get("data", {}).get("activemq.xml", "")


def _render_statefulset() -> dict:
    """Render idrac_telemetry_statefulset.yaml.j2 strictly with exact template variables."""
    context = {
        "telemetry_namespace": "telemetry",
        "idrac_telemetry_k8s_name": "idrac-telemetry",
        "idrac_telemetry_service_name": "idrac-telemetry-svc",
        "idrac_replica_count": 1,
        "mysqldb_secrets_name": "mysqldb-secrets",
        "mysqldb_name": "idrac",
        "mysqldb_container_port1": 3306,
        "mysqldb_container_port2": 33060,
        "mysqldb_storage": {"size": "50Gi", "storage_class": "nfs-client"},
        "activemq_image": "apache/activemq:6.4.1",
        "idrac_telemetry_receiver_image": "receiver:1.4",
        "kafkapump_image": "kafkapump:1.4",
        "victoriapump_image": "victoriapump:1.4",
        "mysql_image": "mysql:9.7.4.1",
        "messagebus_http_port": 61613,
        "configui_http_port": 8082,
        "telemetry_config": {
            "telemetry_sources": {
                "idrac": {
                    "collection_targets": ["kafka", "victoria_metrics"]
                }
            }
        },
        "idrac_telemetry_resources": {
            "mysqldb": {
                "requests": {"cpu": "100m", "memory": "256Mi"},
                "limits": {"cpu": "1", "memory": "1Gi"},
            },
            "activemq": {
                "requests": {"cpu": "100m", "memory": "256Mi"},
                "limits": {"cpu": "1", "memory": "1Gi"},
            },
            "receiver": {
                "requests": {"cpu": "100m", "memory": "256Mi"},
                "limits": {"cpu": "1", "memory": "1Gi"},
            },
            "kafka_pump": {
                "requests": {"cpu": "100m", "memory": "256Mi"},
                "limits": {"cpu": "1", "memory": "1Gi"},
            },
            "victoria_pump": {
                "requests": {"cpu": "100m", "memory": "256Mi"},
                "limits": {"cpu": "1", "memory": "1Gi"},
            },
        },
        "kafka": {"topics": {"idrac": {"name": "idrac"}}},
    }
    template = jinja2.Template(
        STATEFULSET_TEMPLATE.read_text(encoding="utf-8"),
        undefined=jinja2.StrictUndefined,
    )
    rendered = template.render(context)
    docs = list(yaml.safe_load_all(rendered))
    return next(d for d in docs if d and d.get("kind") == "StatefulSet")


def test_activemq_config_binds_to_loopback():
    """TEL_UT_239: Verify STOMP connector uri binds strictly to 127.0.0.1:61613."""
    xml = _render_config(messagebus_http_port=61613)
    stomp_regex = (
        r'<transportConnector\s+[^>]*name=["\']stomp["\'][^>]*uri=["\']([^"\']+)["\']'
    )
    stomp_match = re.search(stomp_regex, xml)
    assert stomp_match is not None, "STOMP transportConnector missing from activemq.xml"
    uri = stomp_match.group(1)
    assert uri.startswith("stomp://127.0.0.1:61613"), (
        f"STOMP connector must start with stomp://127.0.0.1:61613, got: {uri}"
    )


def test_activemq_config_has_no_openwire_connector():
    """TEL_UT_240: Verify unused openwire connector (port 61616) is removed."""
    xml = _render_config()
    openwire_match = re.search(r'<transportConnector\s+[^>]*name=["\']openwire["\']', xml)
    assert openwire_match is None, "Unused openwire connector must not be present in activemq.xml"
    assert "61616" not in xml, "Port 61616 must not be present in activemq.xml"


def test_activemq_config_has_no_wildcard_binds():
    """TEL_UT_241: Assert activemq.xml contains no wildcard, hostname, or external connectors."""
    xml = _render_config()
    assert "0.0.0.0" not in xml, f"Insecure wildcard 0.0.0.0 listener found in activemq.xml: {xml}"
    assert "jetty.xml" not in xml, "jetty.xml must not be imported in activemq.xml"

    # Verify all transportConnector URIs strictly match stomp://127.0.0.1:<port>
    connectors = re.findall(r'<transportConnector\s+([^>]+)/>', xml)
    assert len(connectors) == 1, f"Expected exactly 1 connector, found: {connectors}"

    conn_attrs = connectors[0]
    uri_match = re.search(r'uri=["\']([^"\']+)["\']', conn_attrs)
    assert uri_match is not None, "transportConnector must define a uri"
    uri = uri_match.group(1)

    # Strictly assert exact loopback host: must not use hostname, empty host, or other protocols
    assert re.match(r"^stomp://127\.0\.0\.1:\d+", uri), (
        f"Connector URI must match 'stomp://127.0.0.1:<port>', got: {uri}"
    )
    for forbidden in ("openwire", "amqp", "mqtt", "ws", "ssl"):
        assert f'name="{forbidden}"' not in conn_attrs, f"Forbidden connector type: {forbidden}"


def test_statefulset_clients_use_loopback_stomp():
    """TEL_UT_242: In-pod clients connect to message bus at 127.0.0.1:61613."""
    sset = _render_statefulset()
    containers = sset["spec"]["template"]["spec"]["containers"]
    client_names = {"idrac-telemetry-receiver", "kafka-pump", "victoria-pump"}
    checked = 0

    for c in containers:
        if c["name"] in client_names:
            env = {
                item["name"]: item.get("value")
                for item in c.get("env", [])
                if "name" in item
            }
            assert env.get("MESSAGEBUS_HOST") == "127.0.0.1", (
                f"{c['name']} must connect to 127.0.0.1"
            )
            assert str(env.get("MESSAGEBUS_PORT")) == "61613", (
                f"{c['name']} must connect to port 61613"
            )
            checked += 1

    assert checked == 3, f"Expected to check 3 in-pod client containers, checked {checked}"


def test_statefulset_activemq_container_has_no_external_ports():
    """TEL_UT_243: ActiveMQ container exposes no external containerPorts."""
    sset = _render_statefulset()
    containers = sset["spec"]["template"]["spec"]["containers"]
    activemq = next(c for c in containers if c["name"] == "activemq")
    assert "ports" not in activemq or not activemq["ports"], (
        f"ActiveMQ container should not expose containerPorts, found: {activemq.get('ports')}"
    )
