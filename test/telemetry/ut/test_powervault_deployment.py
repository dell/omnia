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

"""Security and contract tests for the PowerVault telemetry configuration and manifests."""

import base64
import copy
import json
import logging
import os
import re
from pathlib import Path

import pytest
import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined

jsonschema = pytest.importorskip("jsonschema")

TELEMETRY = Path(__file__).resolve().parents[3] / "src/telemetry"
ROLE = TELEMETRY / "roles/deploy_powervault"
SCHEMA_PATH = TELEMETRY / "plugins/module_utils/input_validation/schema/telemetry_config.json"
DIGEST_RE = re.compile(r"@sha256:[0-9a-f]{64}$")
PEM = "-----BEGIN CERTIFICATE-----\nMIIBtest\n-----END CERTIFICATE-----\n"


@pytest.fixture(name="default_config")
def fixture_default_config():
    return yaml.safe_load((TELEMETRY / "input/telemetry_config.yml").read_text(encoding="utf-8"))


@pytest.fixture(name="schema")
def fixture_schema():
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def enabled(config, **overrides):
    config = copy.deepcopy(config)
    config["telemetry_sources"]["powervault"]["metrics_enabled"] = True
    config["powervault_configuration"].update(overrides)
    return config


def schema_errors(config, schema):
    return [e.message for e in jsonschema.Draft7Validator(schema).iter_errors(config)]


# --------------------------------------------------------------------------- L1 schema
def test_default_config_validates_and_powervault_is_disabled(default_config, schema):
    assert schema_errors(default_config, schema) == []
    assert default_config["telemetry_sources"]["powervault"]["metrics_enabled"] is False


def test_legacy_config_without_powervault_keys_still_validates(default_config, schema):
    legacy = copy.deepcopy(default_config)
    legacy["telemetry_sources"].pop("powervault")
    legacy.pop("powervault_configuration")
    assert schema_errors(legacy, schema) == []


@pytest.mark.parametrize("endpoint", ["10.1.1.5", "pv-01.example.com", "pv", "fe80::1", ""])
def test_endpoint_accepts_hosts_and_addresses(default_config, schema, endpoint):
    assert schema_errors(enabled(default_config, powervault_endpoint=endpoint), schema) == []


@pytest.mark.parametrize("endpoint", [
    "http://10.1.1.5", "10.1.1.5:443", "host/path", "host@evil", "a b", "$(id)", "-bad.example.com",
    "bad-.example.com", "a..b", "x" * 254, "10.1.1.5;ls",
])
def test_endpoint_rejects_urls_paths_and_shell_characters(default_config, schema, endpoint):
    assert schema_errors(enabled(default_config, powervault_endpoint=endpoint), schema)


@pytest.mark.parametrize("path", ["api/show/system", "show", ""])
def test_request_path_must_start_with_slash(default_config, schema, path):
    requests = [{"name": "system", "path": path}]
    assert schema_errors(enabled(default_config, api_requests=requests), schema)


@pytest.mark.parametrize("name", ["System", "1abc", "a-b", "a b", "", "a;b"])
def test_request_name_is_restricted(default_config, schema, name):
    assert schema_errors(enabled(default_config, api_requests=[{"name": name, "path": "/x"}]), schema)


@pytest.mark.parametrize("label_key", ["a b", "a;b", "$(x)", "", "x" * 65])
def test_label_keys_are_restricted(default_config, schema, label_key):
    requests = [{"name": "system", "path": "/x", "label_keys": [label_key]}]
    assert schema_errors(enabled(default_config, api_requests=requests), schema)


def test_unknown_request_fields_are_rejected(default_config, schema):
    requests = [{"name": "system", "path": "/x", "method": "POST"}]
    assert schema_errors(enabled(default_config, api_requests=requests), schema)


def test_insecure_options_do_not_exist_in_the_schema(schema):
    properties = schema["properties"]["powervault_configuration"]["properties"]
    assert "scheme" not in properties and "tls_mode" not in properties
    assert "powervault_ca_cert_path" in properties
    config_text = (TELEMETRY / "input/telemetry_config.yml").read_text(encoding="utf-8")
    powervault_part = config_text[config_text.index("powervault_configuration:"):]
    assert "self_signed" not in powervault_part and 'scheme:' not in powervault_part


# --------------------------------------------------------------------------- L2 validator
@pytest.fixture(name="validate")
def fixture_validate(tmp_path):
    ansible = pytest.importorskip("ansible")
    module_utils = pytest.importorskip("ansible.module_utils")
    path = str(TELEMETRY / "plugins/module_utils")
    if path not in module_utils.__path__:
        module_utils.__path__.append(path)
    from ansible.module_utils.input_validation.validators import telemetry_validation  # pylint: disable=import-outside-toplevel

    assert ansible is not None
    input_dir = tmp_path / "input" / "project_default"
    input_dir.mkdir(parents=True)

    def run(config):
        errors = telemetry_validation.validate_telemetry_config(
            str(input_dir / "telemetry_config.yml"), config, logging.getLogger("test"), None,
            str(tmp_path), path, "project_default",
        )
        return [e["error_key"] + ": " + e["error_msg"] for e in errors if "powervault" in e["error_key"]]

    run.input_dir = input_dir
    return run


def write_ca(directory, name="powervault_ca.pem", content=PEM):
    path = directory / name
    path.write_text(content, encoding="utf-8")
    return str(path)


def test_disabled_powervault_needs_no_certificate(validate, default_config):
    assert validate(default_config) == []


def test_valid_enabled_config_passes(validate, default_config):
    ca = write_ca(validate.input_dir)
    assert validate(enabled(default_config, powervault_endpoint="10.1.1.5", powervault_ca_cert_path=ca)) == []


def test_enabled_without_endpoint_or_certificate_fails(validate, default_config):
    errors = validate(enabled(default_config))
    assert any("powervault_endpoint" in e for e in errors)
    assert any("powervault_ca_cert_path is required" in e for e in errors)


@pytest.mark.parametrize("endpoint", ["https://10.1.1.5", "10.1.1.5:443", "a/b", "x y", "10.1.1.5;id"])
def test_bad_endpoint_is_rejected_by_l2(validate, default_config, endpoint):
    ca = write_ca(validate.input_dir)
    errors = validate(enabled(default_config, powervault_endpoint=endpoint, powervault_ca_cert_path=ca))
    assert any("must be an IP address or hostname" in e for e in errors)


def test_relative_ca_path_is_rejected(validate, default_config):
    errors = validate(enabled(default_config, powervault_endpoint="10.1.1.5", powervault_ca_cert_path="ca.pem"))
    assert any("absolute path" in e for e in errors)


def test_parent_reference_in_ca_path_is_rejected(validate, default_config):
    ca = write_ca(validate.input_dir)
    sneaky = str(validate.input_dir / "sub" / ".." / Path(ca).name)
    errors = validate(enabled(default_config, powervault_endpoint="10.1.1.5", powervault_ca_cert_path=sneaky))
    assert any("without '..'" in e for e in errors)


def test_symlinked_ca_file_is_rejected(validate, default_config, tmp_path):
    real = tmp_path / "elsewhere.pem"
    real.write_text(PEM, encoding="utf-8")
    link = validate.input_dir / "link.pem"
    link.symlink_to(real)
    errors = validate(enabled(default_config, powervault_endpoint="10.1.1.5", powervault_ca_cert_path=str(link)))
    assert any("symlink" in e for e in errors)


def test_ca_file_reached_through_symlinked_directory_is_rejected(validate, default_config, tmp_path):
    real_dir = tmp_path / "realdir"
    real_dir.mkdir()
    write_ca(real_dir)
    link_dir = validate.input_dir / "linkdir"
    link_dir.symlink_to(real_dir)
    errors = validate(enabled(default_config, powervault_endpoint="10.1.1.5",
                              powervault_ca_cert_path=str(link_dir / "powervault_ca.pem")))
    assert any("symlink" in e for e in errors)


def test_ca_file_outside_input_directory_is_rejected(validate, default_config, tmp_path):
    outside = write_ca(tmp_path, "outside.pem")
    errors = validate(enabled(default_config, powervault_endpoint="10.1.1.5", powervault_ca_cert_path=outside))
    assert any("inside the telemetry input directory" in e for e in errors)


def test_missing_and_non_pem_ca_files_are_rejected(validate, default_config):
    missing = str(validate.input_dir / "missing.pem")
    errors = validate(enabled(default_config, powervault_endpoint="10.1.1.5", powervault_ca_cert_path=missing))
    assert any("existing regular file" in e for e in errors)
    junk = write_ca(validate.input_dir, "junk.pem", "not a certificate")
    errors = validate(enabled(default_config, powervault_endpoint="10.1.1.5", powervault_ca_cert_path=junk))
    assert any("PEM-format" in e for e in errors)


def test_directory_as_ca_path_is_rejected(validate, default_config):
    errors = validate(enabled(default_config, powervault_endpoint="10.1.1.5",
                              powervault_ca_cert_path=str(validate.input_dir)))
    assert errors


# --------------------------------------------------------------------------- manifests
class FakeAnsible:
    """Ansible filters needed by the PowerVault templates."""

    filters = {
        "to_json": lambda value: json.dumps(value),
        "b64encode": lambda value: base64.b64encode(str(value).encode()).decode(),
    }


@pytest.fixture(name="render")
def fixture_render(default_config):
    env = Environment(loader=FileSystemLoader(str(ROLE / "templates")), undefined=StrictUndefined,
                      trim_blocks=True, keep_trailing_newline=True)
    env.filters.update(FakeAnsible.filters)
    role_vars = yaml.safe_load((ROLE / "vars/main.yml").read_text(encoding="utf-8"))
    exporter_vars = dict(role_vars["powervault_exporter"])
    exporter_vars["image"] = "docker.io/library/python:3.12-slim@sha256:" + "a" * 64

    def run(template, **config_overrides):
        config = copy.deepcopy(default_config["powervault_configuration"])
        config.update(powervault_endpoint="10.1.1.5", powervault_ca_cert_path="/x/ca.pem")
        config.update(config_overrides)
        context = {
            "powervault_exporter": exporter_vars, "telemetry_namespace": "telemetry",
            "_powervault_detailed_config": config, "powervault_ca_cert_content": PEM,
            "hostvars": {"localhost": {"powervault_username": "monitor", "powervault_password": 'p"w$d'}},
        }
        return [d for d in yaml.safe_load_all(env.get_template(template).render(**context)) if d]

    return run


def deployment(render, **overrides):
    return next(d for d in render("powervault-exporter.yaml.j2", **overrides) if d["kind"] == "Deployment")


def test_pod_is_hardened(render):
    pod = deployment(render)["spec"]["template"]["spec"]
    container = pod["containers"][0]
    assert pod["automountServiceAccountToken"] is False
    assert pod["securityContext"]["runAsNonRoot"] is True
    assert pod["securityContext"]["seccompProfile"] == {"type": "RuntimeDefault"}
    assert container["securityContext"]["allowPrivilegeEscalation"] is False
    assert container["securityContext"]["readOnlyRootFilesystem"] is True
    assert container["securityContext"]["capabilities"] == {"drop": ["ALL"]}
    assert not container["securityContext"].get("privileged")
    assert not pod.get("hostNetwork") and not pod.get("hostPID") and not pod.get("hostIPC")
    assert "limits" in container["resources"]


def test_ca_certificate_is_always_mounted_and_used(render):
    spec = deployment(render)["spec"]["template"]["spec"]
    env = {e["name"]: e.get("value") for e in spec["containers"][0]["env"]}
    assert env["POWERVAULT_CA_FILE"] == "/etc/powervault-ca/ca.crt"
    assert {m["name"] for m in spec["containers"][0]["volumeMounts"]} >= {"ca-cert", "exporter-script"}
    assert "POWERVAULT_SCHEME" not in env and "POWERVAULT_TLS_MODE" not in env


def test_credentials_come_from_the_secret_only(render):
    env = deployment(render)["spec"]["template"]["spec"]["containers"][0]["env"]
    by_name = {e["name"]: e for e in env}
    assert "value" not in by_name["POWERVAULT_AUTH_PASSWORD"]
    assert by_name["POWERVAULT_AUTH_PASSWORD"]["valueFrom"]["secretKeyRef"]["key"] == "password"
    assert "p\"w$d" not in json.dumps(env)


def test_secret_contains_credentials_and_ca(render):
    secret = render("powervault-telemetry-secret.yaml.j2")[0]
    assert secret["kind"] == "Secret"
    assert base64.b64decode(secret["data"]["username"]) == b"monitor"
    assert base64.b64decode(secret["data"]["password"]) == b'p"w$d'
    assert base64.b64decode(secret["data"]["ca.crt"]).decode() == PEM


def test_hostile_values_stay_single_yaml_strings(render):
    spec = deployment(render, powervault_endpoint='x"\n- evil: true', login_path='/a"\n  b: c')[
        "spec"]["template"]["spec"]["containers"][0]
    env = {e["name"]: e.get("value") for e in spec["env"]}
    assert env["POWERVAULT_ENDPOINT"] == 'x"\n- evil: true'
    assert env["POWERVAULT_LOGIN_PATH"] == '/a"\n  b: c'
    assert len(spec["env"]) == len({e["name"] for e in spec["env"]})


def test_requests_round_trip_through_the_environment(render, default_config):
    env = {e["name"]: e.get("value") for e in
           deployment(render)["spec"]["template"]["spec"]["containers"][0]["env"]}
    assert json.loads(env["POWERVAULT_REQUESTS"]) == default_config["powervault_configuration"]["api_requests"]


def test_service_is_cluster_internal_and_named_for_scraping(render):
    service = next(d for d in render("powervault-exporter.yaml.j2") if d["kind"] == "Service")
    assert service["spec"].get("type") in (None, "ClusterIP")
    assert service["spec"]["ports"][0]["name"] == "metrics"
    assert service["metadata"]["labels"]["app"] == "powervault-exporter"


# --------------------------------------------------------------------------- image pinning / files
def test_exporter_image_is_pinned_by_digest_everywhere():
    packages = yaml.safe_load((TELEMETRY / "input/telemetry_packages.yml").read_text(encoding="utf-8"))
    from_packages = packages["images"]["powervault"]["exporter"]
    role_vars = (ROLE / "vars/main.yml").read_text(encoding="utf-8")
    from_role = re.search(r"default\('([^']+)'\)", role_vars.split("image:")[1].splitlines()[0]).group(1)
    assert DIGEST_RE.search(from_packages) and DIGEST_RE.search(from_role)
    assert from_packages == from_role


def test_rendered_credential_manifest_is_not_world_readable():
    tasks = yaml.safe_load((ROLE / "tasks/generate_manifests.yml").read_text(encoding="utf-8"))
    render_task = next(t for t in tasks if "Render PowerVault telemetry manifests" in t["name"])
    assert render_task["ansible.builtin.template"]["mode"] == "0600"
    assert render_task["no_log"] is True


def test_enable_tasks_check_ca_path_without_following_symlinks():
    text = (ROLE / "tasks/enable.yml").read_text(encoding="utf-8")
    assert "follow: false" in text and "islnk" in text and "realpath" in text and "input_project_dir" in text


def test_exporter_documents_its_wildcard_bind():
    source = (ROLE / "files/powervault_exporter.py").read_text(encoding="utf-8")
    assert "0.0.0.0" in source and "no authentication" in source
    assert os.path.exists(ROLE / "README.md")
