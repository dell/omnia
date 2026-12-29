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

"""Rendered-template checks for the OpenCHAMI Code Guardian findings (issue 1012).

Rows 537 (HAProxy plain HTTP), 374/493/494/531 (SMD URLs and issuer) and
541-543 (Tokensmith URLs, OIDC provider).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml
from jinja2 import Environment, FileSystemLoader

pytestmark = pytest.mark.unit

_ROLE = Path(__file__).resolve().parents[3] / "src" / "orchestrator" / "roles" / "deploy_openchami"
_ENV = Environment(loader=FileSystemLoader(str(_ROLE / "templates")), keep_trailing_newline=True)

_ENV.filters["bool"] = bool

URL_KEYS = ("SMD_JWKS_URL", "SMD_AUTH_ISSUER", "SMD_URL", "HSM_URL", "TOKENSMITH_ISSUER",
            "TOKENSMITH_OIDC_PROVIDER", "TOKENSMITH_URL")


def _vars(tls):
    cfg = yaml.safe_load((_ROLE / "vars" / "main.yml").read_text(encoding="utf-8"))
    gw = "https://c.d.local"
    ctx = {"cluster_name": "c", "cluster_domain": "d.local", "boot_port": 8082,
           "boot_tls_ciphers": "X", "haproxy_boot_cert_ctr_dir": "/b",
           "openchami_internal_tls_enabled": tls}
    ctx["smd_url"] = gw if tls else "http://smd:27779"
    ctx["tokensmith_url"] = gw + "/tokensmith" if tls else "http://tokensmith:8080"
    ctx["openchami_oidc_provider_default"] = ("https" if tls else "http") + "://hydra:4444"
    ctx["tokensmith_jwks_url"] = ctx["tokensmith_url"] + "/.well-known/jwks.json"
    ctx["tokensmith_issuer"] = ctx["tokensmith_url"]
    for k in ("smd_dbhost", "smd_dbport", "smd_dbname", "smd_dbuser", "smd_dbopts"):
        ctx[k] = cfg[k]
    return ctx


def _render(name, tls):
    return _ENV.get_template(name).render(**_vars(tls))


def _env(tls):
    out = {}
    for line in _render("openchami.env.j2", tls).splitlines():
        if "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            out[k] = v
    return out


def test_vars_default_derive_urls_from_one_scheme_switch():
    """The role defines one switch and derives every internal URL and the issuer from it."""
    cfg = yaml.safe_load((_ROLE / "vars" / "main.yml").read_text(encoding="utf-8"))
    assert cfg["openchami_internal_tls_enabled"] is True
    assert cfg["openchami_gateway_url"].startswith("https://") and ":8443" not in cfg["openchami_gateway_url"]
    for key in ("smd_url", "tokensmith_url"):
        assert "openchami_gateway_url" in cfg[key]
    assert "{{ openchami_internal_scheme }}://" in cfg["openchami_oidc_provider_default"]
    assert cfg["tokensmith_issuer"] == "{{ tokensmith_url }}"


def test_env_urls_are_https_when_internal_tls_enabled():
    """No http:// in the SMD/Tokensmith/OIDC variables once internal TLS is on."""
    env = _env(True)
    for key in URL_KEYS:
        assert env[key].startswith("https://"), key
    assert env["SMD_JWKS_URL"].endswith("/tokensmith/.well-known/jwks.json")


def test_issuer_values_always_match():
    """SMD_AUTH_ISSUER and TOKENSMITH_ISSUER must change together."""
    for tls in (False, True):
        env = _env(tls)
        assert env["SMD_AUTH_ISSUER"] == env["TOKENSMITH_ISSUER"]


def test_oidc_provider_remains_overridable():
    """The tokensmith_oidc_provider override is still honoured."""
    ctx = _vars(True)
    ctx["tokensmith_oidc_provider"] = "https://idp.example:4444"
    assert "TOKENSMITH_OIDC_PROVIDER=https://idp.example:4444" in _ENV.get_template("openchami.env.j2").render(**ctx)


@pytest.mark.parametrize("name", ["boot-service.yaml.j2", "metadata-service.yaml.j2"])
def test_service_configs_use_shared_urls(name):
    """boot/metadata service configs follow the shared smd_url and tokensmith_url."""
    assert "http://" not in (_ROLE / "templates" / name).read_text(encoding="utf-8")
    for tls, scheme in ((False, "http"), (True, "https")):
        cfg = yaml.safe_load(_render(name, tls))
        urls = [v for k, v in cfg.items() if k.endswith("_url")]
        assert urls and all(u.startswith(f"{scheme}://") for u in urls)


def test_haproxy_has_no_plain_http_bind_for_any_acl():
    """Row 537: every bind (except the stats page) is TLS; SMD/tokensmith ACLs are not on a plain bind."""
    text = _render("haproxy.cfg.j2", False)
    binds = [ln.strip() for ln in text.splitlines() if ln.strip().startswith("bind ")]
    assert binds and all(" ssl " in b for b in binds if ":8404" not in b)
    assert not any(re.match(r"bind (\*|:)?:?80\b", b) for b in binds)
    frontends = re.split(r"^frontend ", text, flags=re.M)[1:]
    names = {f.split()[0] for f in frontends}
    assert {"openchami", "openchami_boot"} <= names
    for f in frontends:
        if f.split()[0] == "stats":
            continue
        assert " ssl " in f
    boot = next(f for f in frontends if f.startswith("openchami_boot"))
    assert "PATH_smd" not in boot and "PATH_tokensmith" not in boot


def test_haproxy_routes_gateway_paths_used_by_internal_urls():
    """The gateway strips /tokensmith/ and serves /hsm/v2, so the https URLs resolve to the right backends."""
    text = _render("haproxy.cfg.j2", True)
    assert "regsub(^/tokensmith/,/)" in text
    assert "path_beg -i /hsm/v2" in text


def test_internal_tls_dropins_give_clients_ca_and_gateway_host():
    """Every client container gets the CA bundle and SSL_CERT_FILE; HAProxy is aliased to the gateway FQDN; they are removed when disabled."""
    tasks = yaml.safe_load((_ROLE / "tasks" / "configs" / "internal_tls.yml").read_text(encoding="utf-8"))
    install = next(t for t in tasks if t["name"].startswith("Install internal TLS"))
    body = install["ansible.builtin.copy"]["content"]
    assert "--add-host" not in body
    assert ":Z" not in body and "ca_host_file" not in body
    assert "PodmanArgs=--hosts-file=image" in body
    alias = next(t for t in tasks if t["name"].startswith("Install the HAProxy gateway network alias"))
    assert "NetworkAlias={{ openchami_gateway_fqdn }}" in alias["ansible.builtin.copy"]["content"]
    for needle in ("{{ openchami_internal_ca_copy }}:{{ openchami_internal_ca_file }}:ro,z",
                   "SSL_CERT_FILE={{ openchami_internal_ca_file }}"):
        assert needle in body
    cfg = yaml.safe_load((_ROLE / "vars" / "main.yml").read_text(encoding="utf-8"))
    assert {"smd", "tokensmith", "boot-service", "metadata-service"} <= set(cfg["openchami_internal_tls_clients"])
    remove = next(t for t in tasks if t["name"].startswith("Remove internal TLS"))
    assert remove["ansible.builtin.file"]["state"] == "absent"


def test_gen_access_token_override_signs_with_the_configured_issuer():
    """The RPM helper omits --issuer; the override passes tokensmith_issuer so SMD accepts locally minted tokens."""
    tasks = yaml.safe_load((_ROLE / "tasks" / "configs" / "internal_tls.yml").read_text(encoding="utf-8"))
    task = next(t for t in tasks if t["name"].startswith("Install gen_access_token override"))
    body = task["ansible.builtin.copy"]["content"]
    assert "gen_access_token()" in body and "--issuer '{{ tokensmith_issuer }}'" in body
    cfg = yaml.safe_load((_ROLE / "vars" / "main.yml").read_text(encoding="utf-8"))
    assert cfg["openchami_profile_override"] > "/etc/profile.d/openchami.sh"
