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

"""Unit tests for TLS verification of internal VictoriaMetrics/VictoriaLogs traffic.

Templates are rendered with the shipped telemetry input files and the
deploy_victoria role variables, so the tests follow whatever images, namespace,
replica counts and paths those files define.
"""

import copy
import os
import re
import shutil
import subprocess

import pytest
import yaml
from ansible.parsing.dataloader import DataLoader
from ansible.template import Templar, trust_as_template

_TELEMETRY = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "..", "src", "telemetry")
)
_INPUT_DIR = os.path.join(_TELEMETRY, "input")
_ROLE = os.path.join(_TELEMETRY, "roles", "deploy_victoria")
_VMAGENT_TEMPLATE = os.path.join(_ROLE, "metrics", "templates", "victoria-operator-vmagent.yaml.j2")
_VLCLUSTER_TEMPLATE = os.path.join(_ROLE, "logs", "templates", "victorialogs-operator-vlcluster.yaml.j2")
_CERT_SCRIPT_TEMPLATE = os.path.join(_ROLE, "metrics", "templates", "gen_victoria_certs.sh.j2")

_LOADER = DataLoader()
requires_openssl = pytest.mark.skipif(shutil.which("openssl") is None, reason="openssl not available")


def _trust(value):
    """Mark loaded YAML strings as templates so nested role variables resolve."""
    if isinstance(value, str):
        return trust_as_template(value)
    if isinstance(value, dict):
        return {key: _trust(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_trust(item) for item in value]
    return value


def _load_inputs():
    return {
        name: _LOADER.load_from_file(os.path.join(_INPUT_DIR, f"{name}.yml"))
        for name in ("telemetry_config", "telemetry_packages", "telemetry_storage_config")
    }


def _templar(inputs, **overrides):
    """Templar with role vars + metrics vars (as prepare.yml loads them) over the given inputs."""
    packages = inputs["telemetry_packages"]
    images = packages["images"]
    # Same mapping as roles/common/tasks/load_telemetry_config.yml
    registry = {
        "host": packages.get("container_registry", ""),
        "images": {
            "victoria": {**images["victoria_metrics"], **images["victoria_logs"]},
            "victoria_operator": {"config_reloader": images["victoria_metrics"]["config_reloader"]},
            "support": images["support"],
        },
    }
    localhost = {
        "telemetry_config": inputs["telemetry_config"],
        "telemetry_storage_config": inputs["telemetry_storage_config"],
        "telemetry_packages_config": packages,
        "telemetry_registry": registry,
        "k8s_cluster_mount": overrides.pop("k8s_cluster_mount", packages["k8s_cluster_mount"]),
    }
    variables = {
        **_trust(_LOADER.load_from_file(os.path.join(_ROLE, "vars", "main.yml"))),
        **_trust(_LOADER.load_from_file(os.path.join(_ROLE, "metrics", "vars", "main.yml"))),
        "hostvars": {"localhost": localhost},
        **overrides,
    }
    return Templar(loader=_LOADER, variables=variables)


def _render(templar, template_path):
    with open(template_path, "r", encoding="utf-8") as template:
        return templar.template(trust_as_template(template.read()))


def _value(templar, expression):
    return templar.template(trust_as_template("{{ " + expression + " }}"))


def _statefulset_replicas(templar):
    return {
        "vmstorage-victoria-cluster": int(_value(templar, "victoria_cluster.vmstorage.replicas")),
        "vlstorage-victoria-logs-cluster": int(_value(templar, "victoria_logs_cluster.vlstorage.replicas")),
        "vlagent-vlagent": int(_value(templar, "victoria_logs_cluster.vlagent.replicas")),
    }


def _expected_pod_sans(templar):
    namespace = _value(templar, "telemetry_namespace")
    names = set()
    for statefulset, replicas in _statefulset_replicas(templar).items():
        for index in range(replicas):
            pod = f"{statefulset}-{index}.{statefulset}.{namespace}"
            names |= {pod, pod + ".svc", pod + ".svc.cluster.local"}
    return names


def _cert_sans(cert_file):
    text = subprocess.run(
        ["openssl", "x509", "-in", cert_file, "-noout", "-text"],
        check=True, capture_output=True, text=True,
    ).stdout
    return set(re.findall(r"DNS:([^,\s]+)", text))


def _generate_certs(inputs, mount):
    """Render and run gen_victoria_certs.sh with k8s_cluster_mount pointed at a temp dir."""
    templar = _templar(inputs, k8s_cluster_mount=str(mount))
    script = mount / "gen_victoria_certs.sh"
    script.write_text(_render(templar, _CERT_SCRIPT_TEMPLATE))
    subprocess.run(["bash", str(script)], check=True, capture_output=True, text=True)
    return templar, _value(templar, "victoria_cert_dir")


def _scale_up(inputs):
    """Copy of the shipped inputs with every certificate-relevant StatefulSet scaled up by 2."""
    scaled = copy.deepcopy(inputs)
    storage = scaled["telemetry_storage_config"]
    for section, component in (
        ("victoria_cluster_storage", "vmstorage"),
        ("victoria_logs_cluster_storage", "vlstorage"),
        ("victoria_logs_cluster_storage", "vlagent"),
    ):
        storage[section][component]["replicas"] = int(storage[section][component]["replicas"]) + 2
    return scaled


@pytest.mark.parametrize("deployment_mode", ["cluster", "single"])
def test_vmagent_remote_write_never_skips_tls_verification(deployment_mode):
    """vmagent remote write to internal Victoria never renders insecureSkipVerify: true."""
    templar = _templar(_load_inputs(), victoria_deployment_mode=deployment_mode)
    remote_write = yaml.safe_load(_render(templar, _VMAGENT_TEMPLATE))["spec"]["remoteWrite"]
    internal = remote_write[0]
    assert internal.get("tlsConfig", {}).get("insecureSkipVerify", False) is False
    if deployment_mode == "cluster":
        assert internal["tlsConfig"]["ca"]["secret"] == {"name": "victoria-tls-certs", "key": "ca.crt"}


def test_vlcluster_storage_node_tls_is_verified_against_internal_ca():
    """vlinsert and vlselect verify vlstorage with the internal CA and never skip verification."""
    rendered = _render(_templar(_load_inputs()), _VLCLUSTER_TEMPLATE)
    assert "tlsInsecureSkipVerify" not in rendered
    spec = yaml.safe_load(rendered)["spec"]
    for component in ("vlinsert", "vlselect"):
        assert spec[component]["extraArgs"]["storageNode.tls"] == "true", component
        assert spec[component]["extraArgs"]["storageNode.tlsCAFile"] == "/etc/victoria/certs/ca.crt", component


@requires_openssl
def test_cert_covers_every_statefulset_pod_for_configured_replicas(tmp_path):
    """Server cert SANs cover every vmstorage/vlstorage/vlagent pod for scaled-up replica counts."""
    templar, cert_dir = _generate_certs(_scale_up(_load_inputs()), tmp_path)
    server_cert = os.path.join(cert_dir, "server.crt")
    assert not _expected_pod_sans(templar) - _cert_sans(server_cert)
    subprocess.run(
        ["openssl", "verify", "-CAfile", os.path.join(cert_dir, "ca.crt"), server_cert],
        check=True, capture_output=True,
    )


@requires_openssl
def test_cert_is_regenerated_when_replicas_increase_and_ca_is_preserved(tmp_path):
    """Rerun keeps the cert; scaling up regenerates it with the new pod SANs and keeps the CA."""
    inputs = _load_inputs()
    _, cert_dir = _generate_certs(inputs, tmp_path)
    ca_cert = os.path.join(cert_dir, "ca.crt")
    server_cert = os.path.join(cert_dir, "server.crt")
    with open(ca_cert, "rb") as ca_file, open(server_cert, "rb") as cert_file:
        ca_before, cert_before = ca_file.read(), cert_file.read()

    _generate_certs(inputs, tmp_path)
    with open(server_cert, "rb") as cert_file:
        assert cert_file.read() == cert_before

    scaled_templar, _ = _generate_certs(_scale_up(inputs), tmp_path)
    with open(ca_cert, "rb") as ca_file, open(server_cert, "rb") as cert_file:
        assert ca_file.read() == ca_before
        assert cert_file.read() != cert_before
    assert not _expected_pod_sans(scaled_templar) - _cert_sans(server_cert)
