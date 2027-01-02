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

"""sssd.conf rendered for the LDAP connection types must be usable by sssd.

The omnia_auth proxy rejects anonymous searches and the certificate directory has
no hash links, so both connection types need the CA file and a bind DN, and sssd
needs an [sssd] section that loads the domain.
"""

from __future__ import annotations

import configparser
import textwrap
from pathlib import Path

import jinja2
import pytest

pytestmark = pytest.mark.unit

TEMPLATE_DIR = (
    Path(__file__).resolve().parents[3]
    / "src/orchestrator/roles/provision_common/templates/openldap"
)


def _render(connection_type):
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(TEMPLATE_DIR)), trim_blocks=True)
    text = env.get_template("sssd.conf.j2").render(
        connection_type=connection_type,
        ldap_server_ip="10.45.2.150",
        ldap_search_base="dc=omnia,dc=test",
        ldap_default_bind_dn="cn=admin,dc=omnia,dc=test",
        password="secret",
    )
    parser = configparser.ConfigParser(interpolation=None)
    parser.read_string(textwrap.dedent(text))
    return parser


@pytest.mark.parametrize("connection_type", ["tls", "ssl"])
def test_sssd_loads_the_domain(connection_type):
    conf = _render(connection_type)
    assert conf["sssd"]["domains"] == "default"
    assert "nss" in conf["sssd"]["services"] and "pam" in conf["sssd"]["services"]


@pytest.mark.parametrize("connection_type", ["tls", "ssl"])
def test_sssd_binds_and_trusts_the_server_certificate(connection_type):
    domain = _render(connection_type)["domain/default"]
    assert domain["ldap_default_bind_dn"] == "cn=admin,dc=omnia,dc=test"
    assert domain["ldap_default_authtok"] == "secret"
    assert domain["ldap_tls_cacert"] == "/etc/openldap/certs/ldapserver.crt"


def test_ssl_uses_ldaps_on_636():
    domain = _render("ssl")["domain/default"]
    assert domain["ldap_uri"] == "ldaps://10.45.2.150:636"
    assert domain["ldap_id_use_start_tls"] == "False"
