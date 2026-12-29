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

"""Real-role checks for the OpenCHAMI Code Guardian findings (issue 1012).

Rows 537 (HAProxy plain HTTP), 374/493/494/531 (SMD URLs and issuer) and
541-543 (Tokensmith URLs, OIDC provider). The role's own defaults/vars are
loaded by ansible-playbook (include_role), so the URL expressions, the switch
precedence and the rollback path are exercised, not re-implemented here.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml
from jinja2 import Environment, FileSystemLoader

pytestmark = pytest.mark.unit

_ROLES = Path(__file__).resolve().parents[3] / "src" / "orchestrator" / "roles"
_ROLE = _ROLES / "deploy_openchami"
_TEMPLATES = _ROLE / "templates"
_ENV = Environment(loader=FileSystemLoader(str(_TEMPLATES)), keep_trailing_newline=True)
_ENV.filters["bool"] = bool

needs_ansible = pytest.mark.skipif(
    not shutil.which("ansible-playbook"), reason="ansible-playbook required")

URL_KEYS = ("SMD_JWKS_URL", "SMD_AUTH_ISSUER", "SMD_URL", "HSM_URL", "TOKENSMITH_ISSUER",
            "TOKENSMITH_OIDC_PROVIDER", "TOKENSMITH_URL")
CLIENTS = ("smd", "tokensmith", "boot-service", "metadata-service")
RENDERED = ("openchami.env.j2", "boot-service.yaml.j2", "metadata-service.yaml.j2")


def _load(path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _paths(work):
    """Temporary replacements for the host paths the role writes to."""
    bundle, helper = work / "host-bundle.pem", work / "openchami.sh"
    bundle.write_text("CA\n", encoding="utf-8")
    helper.write_text("helper\n", encoding="utf-8")
    return {
        "openchami_quadlet_override_dir": work / "quadlet", "openchami_dir": work / "openchami",
        "openchami_internal_ca_host_file": bundle, "openchami_profile_override": work / "zz.sh",
        "openchami_helper_script": helper,
        "openchami_helper_sha256": hashlib.sha256(helper.read_bytes()).hexdigest(),
        "cluster_name": "c", "cluster_domain": "d.local", "cluster_boot_ip": "10.0.0.1",
        "file_perm_rw": "0644", "file_perm_rwx": "0755"}


def _ansible(work, extra_vars):
    """Run work/play.yml with the real roles path and the given extra vars."""
    (work / "ansible.cfg").write_text(
        f"[defaults]\nroles_path = {_ROLES}\nlocalhost_warning = False\n", encoding="utf-8")
    cmd = ["ansible-playbook", "-i", "localhost,", str(work / "play.yml")]
    for key, value in extra_vars.items():
        cmd += ["-e", f"{key}={value}"]
    env = {"PATH": os.environ["PATH"], "HOME": str(work),
           "ANSIBLE_CONFIG": str(work / "ansible.cfg")}
    return subprocess.run(cmd, check=False, capture_output=True, text=True, cwd=work,
                          timeout=240, env=env)


def _write_play(work, play_vars):
    out = work / "out"
    include = {"name": "deploy_openchami", "tasks_from": "configs/internal_tls.yml",
               "public": True}
    tasks = [{"ansible.builtin.include_role": include}]
    tasks += [{"ansible.builtin.template": {"src": str(_TEMPLATES / name),
                                            "dest": str(out / name[:-3])}} for name in RENDERED]
    tasks.append({"ansible.builtin.copy": {
        "dest": str(out / "tls.flag"), "content": "{{ openchami_internal_tls_enabled | bool }}"}})
    play = [{"hosts": "localhost", "connection": "local", "gather_facts": False,
             "vars": play_vars, "tasks": tasks}]
    (work / "play.yml").write_text(yaml.safe_dump(play), encoding="utf-8")


def _run_role(tmp_path, name="run", play_vars=None, extra=None):
    """Run internal_tls.yml and render the service templates with the real role vars."""
    work = tmp_path / name
    for sub in ("quadlet", "openchami", "out"):
        (work / sub).mkdir(parents=True)
    _write_play(work, play_vars or {})
    return work, _ansible(work, {**_paths(work), **(extra or {})})


def _env_file(work):
    out = {}
    for line in (work / "out" / "openchami.env").read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.startswith("#"):
            key, value = line.split("=", 1)
            out[key] = value
    return out


def _dropin(work, name):
    return work / "quadlet" / f"{name}.container.d" / "98-omnia-internal-tls.conf"


def _all_dropins(work):
    return [_dropin(work, name) for name in (*CLIENTS, "haproxy")]


@needs_ansible
def test_default_renders_https_gateway_urls_from_the_real_vars(tmp_path):
    """Default (TLS on): every URL and the issuer derive from the real vars as https."""
    work, result = _run_role(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    env = _env_file(work)
    assert env["SMD_URL"] == env["HSM_URL"] == "https://c.d.local"
    assert env["TOKENSMITH_URL"] == "https://c.d.local/tokensmith"
    assert env["SMD_JWKS_URL"] == "https://c.d.local/tokensmith/.well-known/jwks.json"
    assert env["TOKENSMITH_ISSUER"] == env["SMD_AUTH_ISSUER"] == env["TOKENSMITH_URL"]
    assert env["TOKENSMITH_OIDC_PROVIDER"] == "https://hydra:4444"
    assert not [key for key in URL_KEYS if env[key].startswith("http://")]
    for name in ("boot-service.yaml", "metadata-service.yaml"):
        cfg = _load(work / "out" / name)
        urls = [value for key, value in cfg.items() if key.endswith("_url")]
        assert urls and all(url.startswith("https://c.d.local") for url in urls)
        assert cfg["tokensmith_url"] == env["TOKENSMITH_URL"]


@needs_ansible
def test_default_installs_dropins_ca_copy_and_issuer_override(tmp_path):
    """Default: client drop-ins (CA copy :z), HAProxy alias and the gen_access_token override."""
    work, result = _run_role(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    ca_copy = work / "openchami" / "internal-ca" / "ca-bundle.pem"
    assert ca_copy.read_text(encoding="utf-8") == "CA\n"
    for name in CLIENTS:
        text = _dropin(work, name).read_text(encoding="utf-8")
        assert "PodmanArgs=--hosts-file=image" in text and "--add-host" not in text
        assert f"Volume={ca_copy}:/root_ca/root_ca.crt:ro,z" in text and ":Z" not in text
        assert "SSL_CERT_FILE=/root_ca/root_ca.crt" in text
    assert "NetworkAlias=c.d.local" in _dropin(work, "haproxy").read_text(encoding="utf-8")
    override = (work / "zz.sh").read_text(encoding="utf-8")
    assert "--issuer 'https://c.d.local/tokensmith'" in override
    assert "gen_access_token()" in override


@needs_ansible
@pytest.mark.parametrize("via_extra_vars", [False, True])
def test_switch_false_is_honoured_from_play_vars_and_extra_vars(tmp_path, via_extra_vars):
    """Rollback: false (play/inventory-level or -e) renders http URLs and removes the files."""
    switch = {"openchami_internal_tls_enabled": False}
    work, result = _run_role(tmp_path, play_vars=None if via_extra_vars else switch,
                             extra=switch if via_extra_vars else None)
    assert result.returncode == 0, result.stdout + result.stderr
    assert (work / "out" / "tls.flag").read_text(encoding="utf-8") == "False"
    env = _env_file(work)
    assert env["SMD_URL"] == "http://smd:27779"
    assert env["TOKENSMITH_URL"] == "http://tokensmith:8080"
    assert env["TOKENSMITH_ISSUER"] == env["SMD_AUTH_ISSUER"] == "http://tokensmith:8080"
    assert env["TOKENSMITH_OIDC_PROVIDER"] == "http://hydra:4444"
    assert not any(path.exists() for path in _all_dropins(work))
    assert not (work / "zz.sh").exists()


@needs_ansible
def test_switch_false_removes_files_left_by_an_earlier_tls_run(tmp_path):
    """Rollback on an existing OIM: files created while enabled are deleted when disabled."""
    work, result = _run_role(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert (work / "zz.sh").exists() and all(path.exists() for path in _all_dropins(work))
    _write_play(work, {"openchami_internal_tls_enabled": False})
    again = _ansible(work, _paths(work))
    assert again.returncode == 0, again.stdout + again.stderr
    assert not (work / "zz.sh").exists()
    assert not any(path.exists() for path in _all_dropins(work))


@needs_ansible
def test_deploy_fails_when_the_rpm_helper_changes(tmp_path):
    """The hand-copied gen_access_token override is guarded by the RPM helper checksum."""
    _, result = _run_role(tmp_path, extra={"openchami_helper_sha256": "0" * 64})
    assert result.returncode != 0
    assert "no longer matches OpenCHAMI RPM" in result.stdout + result.stderr


def test_defaults_hold_the_switch_and_vars_do_not_shadow_it():
    """The switch is in defaults/main.yml (overridable); vars/main.yml must not redefine it."""
    assert _load(_ROLE / "defaults" / "main.yml")["openchami_internal_tls_enabled"] is True
    role_vars = _ROLE / "vars" / "main.yml"
    assert "openchami_internal_tls_enabled" not in _load(role_vars)
    text = role_vars.read_text(encoding="utf-8")
    assert re.search(r"openchami_helper_sha256: [0-9a-f]{64}", text)


def test_oidc_provider_remains_overridable():
    """tokensmith_oidc_provider still overrides the scheme-driven default."""
    blank = ("cluster_domain", "cluster_name", "smd_dbhost", "smd_dbport", "smd_dbname",
             "smd_dbuser", "smd_dbopts", "tokensmith_jwks_url", "tokensmith_issuer", "smd_url",
             "tokensmith_url")
    ctx = dict.fromkeys(blank, "")
    ctx.update({"openchami_oidc_provider_default": "https://hydra:4444",
                "tokensmith_oidc_provider": "https://idp.example:4444"})
    rendered = _ENV.get_template("openchami.env.j2").render(**ctx)
    assert "TOKENSMITH_OIDC_PROVIDER=https://idp.example:4444" in rendered


def test_haproxy_has_no_plain_http_bind_for_any_acl():
    """Row 537: every bind (except stats) is TLS; SMD/tokensmith ACLs not on the boot frontend."""
    text = _ENV.get_template("haproxy.cfg.j2").render(
        boot_port=8082, boot_tls_ciphers="X", haproxy_boot_cert_ctr_dir="/b")
    binds = [ln.strip() for ln in text.splitlines() if ln.strip().startswith("bind ")]
    assert binds and all(" ssl " in bind for bind in binds if ":8404" not in bind)
    assert not any(re.match(r"bind (\*|:)?:?80\b", bind) for bind in binds)
    frontends = re.split(r"^frontend ", text, flags=re.M)[1:]
    assert {"openchami", "openchami_boot"} <= {front.split()[0] for front in frontends}
    assert all(" ssl " in front for front in frontends if front.split()[0] != "stats")
    boot = next(front for front in frontends if front.startswith("openchami_boot"))
    assert "PATH_smd" not in boot and "PATH_tokensmith" not in boot
    assert "regsub(^/tokensmith/,/)" in text and "path_beg -i /hsm/v2" in text
