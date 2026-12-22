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

"""TC-UT-007: watcher unit and API container identity (ER-BSM-006 FR-4.1, FR-4.2).

The playbook watcher and the API container receive the OIM canonical name and
the OIM IPv6; the API reaches MinIO by the OIM name pinned to the admin IPv4;
the deployment health check also calls the API hostname; the precheck reports
a watcher whose identity differs from omnia.env.
"""

import importlib.util
import re
from pathlib import Path

import jinja2
import pytest
import yaml

pytestmark = pytest.mark.unit

BS = Path(__file__).resolve().parents[5] / "src" / "build_stream"
BSM = BS / "roles" / "deploy_bsm"
PRECHECK = BS / "roles" / "precheck_build_stream" / "tasks" / "main.yml"
WATCHER_ENV = BS / "plugins" / "module_utils" / "build_stream_api" / "watcher_env.py"
OIM_NAME, OIM_IPV4, OIM_IPV6 = "omniacp.omnia.test", "172.16.107.254", "fd00::150"


def _text(path):
    return Path(path).read_text(encoding="utf-8")


def _yaml(path):
    return yaml.safe_load(_text(path))


def _render(text, **ctx):
    env = jinja2.Environment(undefined=jinja2.StrictUndefined)
    env.filters["regex_replace"] = lambda s, pat, rep: re.sub(pat, rep, s)
    return env.from_string(text).render(**ctx)


@pytest.fixture(name="role_vars", scope="module")
def fixture_role_vars():
    return _yaml(BSM / "vars" / "main.yml")


@pytest.fixture(name="watcher_env", scope="module")
def fixture_watcher_env():
    spec = importlib.util.spec_from_file_location("bsm_watcher_env", WATCHER_ENV)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _var(role_vars, name, **ctx):
    """Render one role variable with the given context."""
    return _render(role_vars[name], **ctx).strip()


class TestOimName:
    """FR-4.1: MinIO by the OIM canonical name; the short host name alone is never used."""

    @pytest.mark.parametrize(("oim", "short", "domain", "expected"), [
        (OIM_NAME, "oim", "lab", OIM_NAME),
        ("", "omniacp", "omnia.test", OIM_NAME),
        ("", "omniacp", "", ""),
    ])
    def test_canonical_name(self, role_vars, oim, short, domain, expected):
        assert _var(role_vars, "build_stream_oim_name", system_oim_hostname=oim,
                    system_hostname=short, system_domain_name=domain) == expected

    @pytest.mark.parametrize(("name", "expected"), [(OIM_NAME, OIM_NAME), ("", OIM_IPV4)])
    def test_minio_host(self, role_vars, name, expected):
        """GIVEN the OIM name THEN MinIO is reached by it; the admin IPv4 only without a name."""
        assert _var(role_vars, "build_stream_minio_host", build_stream_oim_name=name,
                    system_admin_nic_ipv4=OIM_IPV4) == expected

    @pytest.mark.parametrize(("name", "ipv4", "expected"), [
        (OIM_NAME, OIM_IPV4, f"['{OIM_NAME}:{OIM_IPV4}']"), ("", OIM_IPV4, "[]"), (OIM_NAME, "", "[]"),
    ])
    def test_container_pins_the_name_to_the_admin_ipv4(self, role_vars, name, ipv4, expected):
        assert _var(role_vars, "build_stream_container_host_entries", build_stream_oim_name=name,
                    system_admin_nic_ipv4=ipv4) == expected


class TestUnitTemplates:
    """FR-4.2: the watcher unit and the API quadlet carry the OIM name and IPv6."""

    def test_watcher_unit_exports_identity(self):
        text = _text(BSM / "templates" / "playbook_watcher.service.j2")
        assert 'Environment="SYSTEM_OIM_HOSTNAME={{ system_oim_hostname }}"' in text
        assert 'Environment="SYSTEM_ADMIN_NIC_IPV6={{ system_admin_nic_ipv6 }}"' in text

    def test_api_quadlet_identity_minio_and_pinned_name(self):
        text = _text(BSM / "templates" / "build_stream.j2")
        assert "Environment=SYSTEM_OIM_HOSTNAME={{ system_oim_hostname }}" in text
        assert "Environment=SYSTEM_ADMIN_NIC_IPV6={{ system_admin_nic_ipv6 }}" in text
        assert "Environment=MINIO_HOST={{ build_stream_minio_host }}:9000" in text
        assert "PodmanArgs=--add-host={{ entry }}" in text
        assert "AddHost=" not in text.replace("instead of AddHost=", "")

    def test_health_check_calls_the_api_hostname(self, role_vars):
        """FR-4.1: after the per-address checks, the API is called by the advertised hostname."""
        tasks = _yaml(BSM / "tasks" / "deploy_build_stream.yml")
        names = [task.get("name", "") for task in tasks]
        check = tasks[names.index("Check API health by the API hostname")]
        assert names.index("Verify API health on each bound address") < names.index(check["name"])
        assert check["ansible.builtin.uri"]["validate_certs"] is True
        assert "build_stream_api_name_url_host" in check["ansible.builtin.uri"]["url"]
        assert "build_stream_api_name" not in role_vars, "role vars would override the add_host value"
        for name, expected in ((OIM_NAME, OIM_NAME), ("fd00::150", "[fd00::150]")):
            assert _var(role_vars, "build_stream_api_name_url_host", build_stream_api_name=name) == expected


class TestStaleWatcher:
    """FR-4.2: the precheck reports a watcher deployed with another OIM identity."""

    def test_parse_systemctl_environment(self, watcher_env):
        text = f'PATH=/usr/bin SYSTEM_OIM_HOSTNAME={OIM_NAME} "LOG_LEVEL=INFO X" SYSTEM_ADMIN_NIC_IPV6='
        parsed = watcher_env.parse_unit_environment(text)
        assert parsed["SYSTEM_OIM_HOSTNAME"] == OIM_NAME
        assert parsed["SYSTEM_ADMIN_NIC_IPV6"] == ""
        assert parsed["LOG_LEVEL"] == "INFO X"

    def test_current_watcher_is_not_stale(self, watcher_env):
        """Same identity, or an earlier unit without the keys on an IPv4-only OIM, is current."""
        unit = {"SYSTEM_OIM_HOSTNAME": OIM_NAME, "SYSTEM_ADMIN_NIC_IPV6": OIM_IPV6}
        assert watcher_env.stale_keys(unit, dict(unit)) == [] and watcher_env.stale_message([]) == ""
        assert watcher_env.stale_keys({}, {"SYSTEM_ADMIN_NIC_IPV6": ""}) == []

    def test_watcher_deployed_before_ipv6_was_declared(self, watcher_env):
        unit = {"SYSTEM_OIM_HOSTNAME": OIM_NAME, "SYSTEM_ADMIN_NIC_IPV6": ""}
        current = {"SYSTEM_OIM_HOSTNAME": OIM_NAME, "SYSTEM_ADMIN_NIC_IPV6": OIM_IPV6}
        differences = watcher_env.stale_keys(unit, current)
        assert differences == [("SYSTEM_ADMIN_NIC_IPV6", "", OIM_IPV6)]
        message = watcher_env.stale_message(differences)
        assert message.startswith("playbook-watcher environment is stale; redeploy Build Stream")
        assert OIM_IPV6 in message and "<unset>" in message

    def test_read_omnia_env(self, watcher_env, tmp_path):
        env = tmp_path / "omnia.env"
        env.write_text(f'# comment\nSYSTEM_OIM_HOSTNAME="{OIM_NAME}"\nexport SYSTEM_ADMIN_NIC_IPV6={OIM_IPV6}\n'
                       "OTHER=1\n", encoding="utf-8")
        assert watcher_env.read_omnia_env(str(env)) == {"SYSTEM_OIM_HOSTNAME": OIM_NAME,
                                                        "SYSTEM_ADMIN_NIC_IPV6": OIM_IPV6}
        assert watcher_env.read_omnia_env(str(tmp_path / "missing.env")) is None

    def test_precheck_reports_and_does_not_fail(self):
        tasks = _yaml(PRECHECK)
        names = [task.get("name", "") for task in tasks]
        compare = tasks[names.index("Compare the playbook-watcher environment with omnia.env")]
        assert "build_stream_watcher_env" in compare
        report = tasks[names.index("Report a stale playbook-watcher environment")]
        assert "ansible.builtin.debug" in report
        result = tasks[names.index("Determine overall result")]["ansible.builtin.set_fact"]["_precheck_pass"]
        assert "_watcher_env" not in result, "the prepare step redeploys the watcher, so precheck must not fail"
        assert names.index(compare["name"]) < names.index("Precheck summary")
