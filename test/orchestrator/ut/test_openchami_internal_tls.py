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

needs_ansible = pytest.mark.skipif(not shutil.which("ansible-playbook"), reason="ansible-playbook required")

URL_KEYS = ("SMD_JWKS_URL", "SMD_AUTH_ISSUER", "SMD_URL", "HSM_URL", "TOKENSMITH_ISSUER",
            "TOKENSMITH_OIDC_PROVIDER", "TOKENSMITH_URL")
CLIENTS = ("smd", "tokensmith", "boot-service", "metadata-service")


def _load(path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _run_role(tmp_path, switch=None, scope="play", extra=None):
    """Run internal_tls.yml and render the service templates with the real role vars."""
    work = tmp_path / f"run-{switch}-{scope}"
    quadlet, share, out = work / "quadlet", work / "openchami", work / "out"
    for d in (quadlet, share, out):
        d.mkdir(parents=True)
    bundle, helper = work / "host-bundle.pem", work / "openchami.sh"
    bundle.write_text("CA\n", encoding="utf-8")
    helper.write_text("helper\n", encoding="utf-8")
    overrides = {
        "openchami_quadlet_override_dir": str(quadlet), "openchami_dir": str(share),
        "openchami_internal_ca_host_file": str(bundle), "openchami_profile_override": str(work / "zz.sh"),
        "openchami_helper_script": str(helper),
        "openchami_helper_sha256": hashlib.sha256(helper.read_bytes()).hexdigest(),
        "cluster_name": "c", "cluster_domain": "d.local", "cluster_boot_ip": "10.0.0.1",
        "file_perm_rw": "0644", "file_perm_rwx": "0755", **(extra or {})}
    play_vars = {} if switch is None or scope != "play" else {"openchami_internal_tls_enabled": switch}
    if switch is not None and scope == "extra":
        overrides["openchami_internal_tls_enabled"] = switch
    tasks = [
        {"ansible.builtin.include_role": {"name": "deploy_openchami", "tasks_from": "configs/internal_tls.yml", "public": True}},
        *({"ansible.builtin.template": {"src": str(_TEMPLATES / name), "dest": str(out / name[:-3])}}
          for name in ("openchami.env.j2", "boot-service.yaml.j2", "metadata-service.yaml.j2")),
        {"ansible.builtin.copy": {"dest": str(out / "tls.flag"), "content": "{{ openchami_internal_tls_enabled | bool }}"}}]
    (work / "play.yml").write_text(yaml.safe_dump([{"hosts": "localhost", "connection": "local", "gather_facts": False,
                                                    "vars": play_vars, "tasks": tasks}]), encoding="utf-8")
    (work / "ansible.cfg").write_text(f"[defaults]\nroles_path = {_ROLES}\nlocalhost_warning = False\n", encoding="utf-8")
    cmd = ["ansible-playbook", "-i", "localhost,", str(work / "play.yml")]
    for k, v in overrides.items():
        cmd += ["-e", f"{k}={v}"]
    result = subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=240,
                            cwd=work, env={"PATH": __import__("os").environ["PATH"], "ANSIBLE_CONFIG": str(work / "ansible.cfg"),
                                           "HOME": str(work), "ANSIBLE_LOG_PATH": str(work / "a.log")})
    return work, result


def _env_file(work):
    out = {}
    for line in (work / "out" / "openchami.env").read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            out[k] = v
    return out


def _dropin(work, name):
    return work / "quadlet" / f"{name}.container.d" / "98-omnia-internal-tls.conf"


@needs_ansible
def test_default_renders_https_gateway_urls_from_the_real_vars(tmp_path):
    """Default (TLS on): every URL and the issuer derive from the real vars as https via the gateway."""
    work, result = _run_role(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    env = _env_file(work)
    assert env["SMD_URL"] == env["HSM_URL"] == "https://c.d.local"
    assert env["TOKENSMITH_URL"] == "https://c.d.local/tokensmith"
    assert env["SMD_JWKS_URL"] == "https://c.d.local/tokensmith/.well-known/jwks.json"
    assert env["TOKENSMITH_ISSUER"] == env["SMD_AUTH_ISSUER"] == env["TOKENSMITH_URL"]
    assert env["TOKENSMITH_OIDC_PROVIDER"] == "https://hydra:4444"
    assert not [k for k in URL_KEYS if env[k].startswith("http://")]
    for name in ("boot-service.yaml", "metadata-service.yaml"):
        cfg = _load(work / "out" / name)
        urls = [v for k, v in cfg.items() if k.endswith("_url")]
        assert urls and all(u.startswith("https://c.d.local") for u in urls)
    assert cfg["tokensmith_url"] == env["TOKENSMITH_URL"] and cfg["smd_url"] == env["SMD_URL"]


@needs_ansible
def test_default_installs_dropins_ca_copy_and_issuer_override(tmp_path):
    """Default: client drop-ins (CA copy :z, hosts-file=image), HAProxy alias and the gen_access_token override."""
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
    assert "--issuer 'https://c.d.local/tokensmith'" in override and "gen_access_token()" in override


@needs_ansible
@pytest.mark.parametrize("scope", ["play", "extra"])
def test_switch_false_is_honoured_from_play_vars_and_extra_vars(tmp_path, scope):
    """Rollback: false (play/inventory-level or -e) renders http URLs and removes drop-ins and override."""
    on, _ = _run_role(tmp_path, switch=None)
    on_files = [_dropin(on, n) for n in (*CLIENTS, "haproxy")] + [on / "zz.sh"]
    assert all(f.exists() for f in on_files)
    work, result = _run_role(tmp_path, switch=False, scope=scope)
    assert result.returncode == 0, result.stdout + result.stderr
    assert (work / "out" / "tls.flag").read_text(encoding="utf-8") == "False"
    env = _env_file(work)
    assert env["SMD_URL"] == "http://smd:27779" and env["TOKENSMITH_URL"] == "http://tokensmith:8080"
    assert env["TOKENSMITH_ISSUER"] == env["SMD_AUTH_ISSUER"] == "http://tokensmith:8080"
    assert env["TOKENSMITH_OIDC_PROVIDER"] == "http://hydra:4444"
    assert not any(_dropin(work, n).exists() for n in (*CLIENTS, "haproxy"))
    assert not (work / "zz.sh").exists()


@needs_ansible
def test_switch_false_removes_files_left_by_an_earlier_tls_run(tmp_path):
    """Rollback on an existing OIM: drop-ins and override created while enabled are deleted when disabled."""
    work, result = _run_role(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert (work / "zz.sh").exists() and _dropin(work, "smd").exists()
    play = yaml.safe_load((work / "play.yml").read_text(encoding="utf-8"))
    play[0]["vars"] = {"openchami_internal_tls_enabled": False}
    (work / "play.yml").write_text(yaml.safe_dump(play), encoding="utf-8")
    cmd = ["ansible-playbook", "-i", "localhost,", str(work / "play.yml")]
    for k, v in (("openchami_quadlet_override_dir", work / "quadlet"), ("openchami_dir", work / "openchami"),
                 ("openchami_profile_override", work / "zz.sh"), ("cluster_name", "c"), ("cluster_domain", "d.local"),
                 ("file_perm_rw", "0644"), ("file_perm_rwx", "0755")):
        cmd += ["-e", f"{k}={v}"]
    again = subprocess.run(cmd, check=False, capture_output=True, text=True, cwd=work, timeout=240,
                           env={"PATH": __import__("os").environ["PATH"], "ANSIBLE_CONFIG": str(work / "ansible.cfg"),
                                "HOME": str(work)})
    assert again.returncode == 0, again.stdout + again.stderr
    assert not (work / "zz.sh").exists()
    assert not any(_dropin(work, n).exists() for n in (*CLIENTS, "haproxy"))


@needs_ansible
def test_deploy_fails_when_the_rpm_helper_changes(tmp_path):
    """The hand-copied gen_access_token override is guarded by the RPM helper checksum."""
    work, result = _run_role(tmp_path, extra={"openchami_helper_sha256": "0" * 64})
    assert result.returncode != 0
    assert "no longer matches OpenCHAMI RPM" in result.stdout + result.stderr


def test_defaults_hold_the_switch_and_vars_do_not_shadow_it():
    """The switch is in defaults/main.yml (overridable); vars/main.yml must not redefine it."""
    assert _load(_ROLE / "defaults" / "main.yml")["openchami_internal_tls_enabled"] is True
    assert "openchami_internal_tls_enabled" not in _load(_ROLE / "vars" / "main.yml")
    assert re.search(r"openchami_helper_sha256: [0-9a-f]{64}", (_ROLE / "vars" / "main.yml").read_text(encoding="utf-8"))


def test_oidc_provider_remains_overridable():
    """tokensmith_oidc_provider still overrides the scheme-driven default."""
    ctx = {"cluster_domain": "d", "cluster_name": "c", "smd_dbhost": "", "smd_dbport": "", "smd_dbname": "",
           "smd_dbuser": "", "smd_dbopts": "", "tokensmith_jwks_url": "", "tokensmith_issuer": "", "smd_url": "",
           "tokensmith_url": "", "openchami_oidc_provider_default": "https://hydra:4444",
           "tokensmith_oidc_provider": "https://idp.example:4444"}
    assert "TOKENSMITH_OIDC_PROVIDER=https://idp.example:4444" in _ENV.get_template("openchami.env.j2").render(**ctx)


def test_haproxy_has_no_plain_http_bind_for_any_acl():
    """Row 537: every bind (except the stats page) is TLS; SMD/tokensmith ACLs are not on the boot frontend."""
    text = _ENV.get_template("haproxy.cfg.j2").render(boot_port=8082, boot_tls_ciphers="X",
                                                      haproxy_boot_cert_ctr_dir="/b")
    binds = [ln.strip() for ln in text.splitlines() if ln.strip().startswith("bind ")]
    assert binds and all(" ssl " in b for b in binds if ":8404" not in b)
    assert not any(re.match(r"bind (\*|:)?:?80\b", b) for b in binds)
    frontends = re.split(r"^frontend ", text, flags=re.M)[1:]
    assert {"openchami", "openchami_boot"} <= {f.split()[0] for f in frontends}
    assert all(" ssl " in f for f in frontends if f.split()[0] != "stats")
    boot = next(f for f in frontends if f.startswith("openchami_boot"))
    assert "PATH_smd" not in boot and "PATH_tokensmith" not in boot
    assert "regsub(^/tokensmith/,/)" in text and "path_beg -i /hsm/v2" in text
