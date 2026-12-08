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

"""Contracts for SELinux/AppArmor kernel boot defaults on provisioned nodes (#1707)."""

from pathlib import Path

import pytest
import yaml
from jinja2 import Environment, StrictUndefined

REPO_ROOT = Path(__file__).resolve().parents[3]
ROLE = REPO_ROOT / "src" / "orchestrator" / "roles" / "provision_common"
BOOT_TEMPLATE = ROLE / "templates" / "boot_svc" / "boot-svc.yaml.j2"
METADATA_TEMPLATES = ROLE / "templates" / "metadata_svc"
ROLE_VARS = yaml.safe_load((ROLE / "vars" / "main.yml").read_text(encoding="utf-8"))
ENV = Environment(undefined=StrictUndefined)


def _security_params(os_type=None):
    localhost = {} if os_type is None else {"cluster_os_type": os_type}
    return ENV.from_string(ROLE_VARS["boot_svc_params_security"]).render(
        hostvars={"localhost": localhost}
    )


def _boot_params(boot_kernel_params="", os_type=None, endpoint="http://s3:9000"):
    rendered = ENV.from_string(BOOT_TEMPLATE.read_text(encoding="utf-8")).render(
        s3_configurations={"endpoint_url": endpoint},
        functional_group_name="slurm_node_x86_64",
        kernel="k",
        initrd="i",
        image="img",
        boot_kernel_params=boot_kernel_params,
        boot_svc_params_metadata_svc="cloud-init=enabled ds=nocloud;s=http://10.0.0.1:8081/metadata-service/",
        boot_svc_params_security=_security_params(os_type),
        boot_svc_nodes=[{"group": "slurm_node_x86_64", "interfaces": [{"mac_addr": "aa:bb"}]}],
    )
    return yaml.safe_load(rendered)["spec"]["params"]


def _effective(params, key):
    """Kernel __setup handlers run per occurrence, so the last value wins."""
    values = [t.split("=", 1)[1] for t in params.split() if t.startswith(key + "=")]
    return values[-1] if values else None


@pytest.mark.parametrize("endpoint", ["http://s3:9000", "https://s3:9000"])
def test_default_boot_enables_selinux_permissive(endpoint):
    params = _boot_params(endpoint=endpoint)
    tokens = params.split()
    assert "selinux=1" in tokens and "enforcing=0" in tokens
    assert "selinux=0" not in tokens and "apparmor=0" not in tokens


def test_rhel_does_not_request_apparmor():
    assert "apparmor" not in _boot_params(os_type="rhel")
    assert "apparmor" not in _boot_params()


def test_ubuntu_uses_apparmor_instead_of_selinux():
    tokens = _boot_params(os_type="ubuntu").split()
    assert "apparmor=1" in tokens and "security=apparmor" in tokens
    assert not any(t.startswith(("selinux=", "enforcing=")) for t in tokens)


@pytest.mark.parametrize(
    ("override", "selinux", "enforcing"),
    [("selinux=0", "0", "0"), ("enforcing=1", "1", "1"), ("crashkernel=auto", "1", "0")],
)
def test_boot_kernel_params_override_defaults(override, selinux, enforcing):
    params = _boot_params(boot_kernel_params=override)
    assert params.endswith(" " + override)
    assert _effective(params, "selinux") == selinux
    assert _effective(params, "enforcing") == enforcing


def test_boot_template_and_role_vars_share_one_security_source():
    assert "selinux=" not in BOOT_TEMPLATE.read_text(encoding="utf-8")
    assert "{{ boot_svc_params_security }}" in BOOT_TEMPLATE.read_text(encoding="utf-8")
    assert "selinux=" not in ROLE_VARS["boot_svc_params_opts"]
    assert "{{ boot_svc_params_security }}" in ROLE_VARS["boot_svc_params_opts"]


def test_cloud_init_does_not_weaken_selinux():
    for template in sorted(METADATA_TEMPLATES.glob("ms-group-*.yaml.j2")):
        text = template.read_text(encoding="utf-8")
        assert "setenforce" not in text, template.name
        assert "SELINUX=permissive" not in text, template.name
        assert "SELINUX=disabled" not in text, template.name
        assert "selinux=0" not in text, template.name
