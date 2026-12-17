#!/usr/bin/python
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

"""Ansible module: plan the hosted GitLab identities and listen families (ER-BSM-006 FR-3.1).

Runs before any change on the GitLab host. It applies the shared gitlab_host
rule, checks that a literal gitlab_host is assigned on the GitLab host, and
returns the certificate identities (IP entry for a literal, DNS entry for a
hostname, OIM identities only when GitLab runs on the OIM), whether the host
has IPv6 (nginx then listens on [::]) and the addresses to probe after
GitLab starts.
"""

from ansible.module_utils.basic import AnsibleModule
from ansible.module_utils.input_validation.validators import host_rule

DOCUMENTATION = r'''
---
module: hosted_gitlab_plan
short_description: Plan hosted GitLab certificate identities and listen families
options:
  gitlab_host:
    description: gitlab_host from build_stream_config.yml (hostname, IPv4 or unbracketed IPv6).
    type: str
    required: true
  host_addresses:
    description: Every address of the GitLab host (IPv4 and IPv6 facts).
    type: list
    elements: str
    default: []
  host_label:
    description: Name of the GitLab host used in messages.
    type: str
    default: the GitLab host
  oim_hostname:
    description: OIM canonical name (SYSTEM_OIM_HOSTNAME).
    type: str
    default: ""
  oim_ipv4:
    description: OIM admin IPv4 (SYSTEM_ADMIN_NIC_IPV4).
    type: str
    default: ""
  oim_ipv6:
    description: OIM admin IPv6 (SYSTEM_ADMIN_NIC_IPV6, empty on an IPv4-only OIM).
    type: str
    default: ""
  additional_dns_sans:
    description: Extra DNS entries for the GitLab certificate.
    type: list
    elements: str
    default: []
  additional_ip_sans:
    description: Extra IP entries for the GitLab certificate.
    type: list
    elements: str
    default: []
'''

EXAMPLES = r'''
- name: Plan the hosted GitLab identities
  hosted_gitlab_plan:
    gitlab_host: "{{ gitlab_host }}"
    host_addresses: "{{ ansible_all_ipv4_addresses + ansible_all_ipv6_addresses }}"
    host_label: "{{ inventory_hostname }}"
    oim_hostname: "{{ lookup('env', 'SYSTEM_OIM_HOSTNAME') }}"
    oim_ipv4: "{{ lookup('env', 'SYSTEM_ADMIN_NIC_IPV4') }}"
    oim_ipv6: "{{ lookup('env', 'SYSTEM_ADMIN_NIC_IPV6') }}"
  delegate_to: localhost
'''

RETURN = r'''
kind:
  description: hostname, ipv4 or ipv6.
  type: str
  returned: always
address:
  description: Canonical address of a literal gitlab_host (empty for a hostname).
  type: str
  returned: always
on_oim:
  description: True when the GitLab host carries a declared OIM admin address.
  type: bool
  returned: always
host_ipv6:
  description: True when the GitLab host has a usable IPv6 address.
  type: bool
  returned: always
resolved_addresses:
  description: Addresses gitlab_host names, resolved once from the OIM.
  type: list
  returned: always
probe_addresses:
  description: Addresses of gitlab_host assigned on the GitLab host, probed after GitLab starts.
  type: list
  returned: always
san_dns:
  description: DNS entries of the GitLab server certificate.
  type: list
  returned: always
san_ips:
  description: IP entries of the GitLab server certificate.
  type: list
  returned: always
subject:
  description: Certificate subject common name.
  type: str
  returned: always
identity_checks:
  description: One entry per identity with the openssl flag (-checkhost or -checkip) and the value.
  type: list
  returned: always
warnings_text:
  description: Conditions reported to the operator that do not stop the run.
  type: list
  returned: always
'''


def run_module():
    """Entry point."""
    module = AnsibleModule(
        argument_spec={
            "gitlab_host": {"type": "str", "required": True},
            "host_addresses": {"type": "list", "elements": "str", "default": []},
            "host_label": {"type": "str", "default": "the GitLab host"},
            "oim_hostname": {"type": "str", "default": ""},
            "oim_ipv4": {"type": "str", "default": ""},
            "oim_ipv6": {"type": "str", "default": ""},
            "additional_dns_sans": {"type": "list", "elements": "str", "default": []},
            "additional_ip_sans": {"type": "list", "elements": "str", "default": []},
        },
        supports_check_mode=True,
    )
    params = module.params
    plan = host_rule.plan_hosted_gitlab(
        params["gitlab_host"],
        params["host_addresses"],
        host_label=params["host_label"],
        oim_hostname=params["oim_hostname"],
        oim_ipv4=params["oim_ipv4"],
        oim_ipv6=params["oim_ipv6"],
        additional_dns=params["additional_dns_sans"],
        additional_ips=params["additional_ip_sans"],
    )
    errors = plan.pop("errors")
    plan["warnings_text"] = plan.pop("warnings")
    if errors:
        module.fail_json(msg=" ".join(errors), **plan)
    module.exit_json(changed=False, **plan)


def main():
    """Module main."""
    run_module()


if __name__ == "__main__":
    main()
