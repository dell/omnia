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

"""One OIM canonical name for node configuration and the OpenLDAP certificate (ER-ORCH-013).

``SYSTEM_OIM_HOSTNAME`` (derived by ``omnia.sh`` and ``omnia-cli``) is the source,
with ``SYSTEM_HOSTNAME.SYSTEM_DOMAIN_NAME`` when it is not exported. Provisioning
fails before any change when the name nodes would use is not the name CoreDNS serves.
"""

# Test methods are named for what they check; class docstrings state the rule.
# pylint: disable=missing-function-docstring,too-few-public-methods

import pytest

from ut import dual_stack_node_support as support

pytestmark = pytest.mark.unit

SETUP_TASKS = support.load_yaml(support.ROLES / "orchestrator_setup" / "tasks" / "main.yml")
PROVISION_TASKS = support.load_yaml(support.ROLES / "provision_common" / "tasks" / "main.yml")
PROVISION_VARS = support.ROLES / "provision_common" / "vars" / "main.yml"
OPENLDAP_TASKS = support.load_yaml(support.ROLES / "deploy_openldap" / "tasks" / "main.yml")
SETUP_STEP = (
    "Resolve the OIM canonical name (SYSTEM_OIM_HOSTNAME, else SYSTEM_HOSTNAME.SYSTEM_DOMAIN_NAME)"
)
DNS_STEP = "Check that the OIM name nodes use is the name CoreDNS serves"
needs_ansible = pytest.mark.skipif(not support.HAS_ANSIBLE, reason="ansible-playbook not installed")


@needs_ansible
class TestCanonicalNameSource:
    """SYSTEM_OIM_HOSTNAME wins; otherwise the name is built from the host and domain."""

    @staticmethod
    def _resolve(tmp_path, oim_hostname):
        task = support.find_task(SETUP_TASKS, SETUP_STEP)
        variables = {"host_name": "omniacp", "domain_name": "omnia.test"}
        result, values = support.run_tasks(
            tmp_path,
            [task],
            variables,
            outputs=("oim_canonical_name",),
            env={"SYSTEM_OIM_HOSTNAME": oim_hostname},
        )
        assert result.returncode == 0, result.stdout + result.stderr
        return values["oim_canonical_name"]

    def test_exported_name_is_used(self, tmp_path):
        assert self._resolve(tmp_path, "oim.site.example") == "oim.site.example"

    def test_surrounding_blanks_are_trimmed(self, tmp_path):
        assert self._resolve(tmp_path, "  oim.site.example ") == "oim.site.example"

    @pytest.mark.parametrize("value", ["", "   "])
    def test_empty_name_falls_back_to_host_and_domain(self, tmp_path, value):
        assert self._resolve(tmp_path, value) == "omniacp.omnia.test"


class TestEveryConsumerUsesTheSameFact:
    """Node templates and the certificate read the localhost fact, not their own derivation."""

    def test_node_templates_read_the_localhost_fact(self):
        task = support.find_task(
            PROVISION_TASKS,
            "Set OIM canonical name and dual-stack facts for metadata-service templates",
        )
        assert (
            task["ansible.builtin.set_fact"]["oim_canonical_name"]
            == "{{ hostvars['localhost']['oim_canonical_name'] }}"
        )

    def test_certificate_name_reads_the_localhost_fact(self):
        task = support.find_task(OPENLDAP_TASKS, "Set OpenLDAP certificate identity facts")
        assert (
            task["ansible.builtin.set_fact"]["ldap_server_name"]
            == "{{ hostvars['localhost']['oim_canonical_name'] }}"
        )


@needs_ansible
class TestNameMatchesCoreDns:
    """CoreDNS serves cluster_name.cluster_domain; dual-stack nodes must be given that name."""

    @staticmethod
    def _check(tmp_path, name, dns_enabled, dual_stack=True, cluster=("omniacp", "omnia.test")):
        task = support.find_task(PROVISION_TASKS, DNS_STEP)
        variables = {
            "oim_canonical_name": name,
            "cluster_name": cluster[0],
            "cluster_domain": cluster[1],
            "dns_enabled": dns_enabled,
            "admin_dual_stack": dual_stack,
        }
        return support.run_tasks(tmp_path, [task], variables, role_vars=PROVISION_VARS)[0]

    def test_matching_name_passes(self, tmp_path):
        assert self._check(tmp_path, "omniacp.omnia.test", True).returncode == 0

    def test_different_name_stops_provisioning_and_names_both(self, tmp_path):
        result = self._check(tmp_path, "oim.site.example", True)
        assert result.returncode != 0
        assert "oim.site.example" in result.stdout and "omniacp.omnia.test" in result.stdout
        assert "SYSTEM_OIM_HOSTNAME" in result.stdout

    def test_without_dns_the_node_hosts_entry_makes_any_name_work(self, tmp_path):
        assert self._check(tmp_path, "oim.site.example", False).returncode == 0

    def test_ipv4_only_is_never_stopped_by_the_name(self, tmp_path):
        result = self._check(tmp_path, "oim.site.example", True, dual_stack=False)
        assert result.returncode == 0, result.stdout + result.stderr

    HOST_PREFIXED = ("oim", "omnia.cluster")  # host oim, SYSTEM_DOMAIN_NAME oim.omnia.cluster

    def test_domain_that_starts_with_the_host_name_does_not_stop_ipv4_only(self, tmp_path):
        """omnia.sh derives oim.oim.omnia.cluster while CoreDNS serves oim.omnia.cluster."""
        result = self._check(
            tmp_path, "oim.oim.omnia.cluster", True, dual_stack=False, cluster=self.HOST_PREFIXED
        )
        assert result.returncode == 0, result.stdout + result.stderr

    def test_domain_that_starts_with_the_host_name_stops_dual_stack_where_the_name_is_used(
        self, tmp_path
    ):
        result = self._check(
            tmp_path, "oim.oim.omnia.cluster", True, dual_stack=True, cluster=self.HOST_PREFIXED
        )
        assert result.returncode != 0
        assert "oim.oim.omnia.cluster" in result.stdout and "oim.omnia.cluster" in result.stdout

    def test_the_check_runs_before_any_template_is_rendered(self):
        names = [
            t.get("name")
            for t in support.find_task(
                PROVISION_TASKS, "Provision nodes for category '{{ target_category }}'"
            )["block"]
        ]
        assert names.index(DNS_STEP) < names.index("Configure metadata-service common group")
