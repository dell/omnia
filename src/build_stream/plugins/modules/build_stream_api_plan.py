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

# pylint: disable=import-error,no-name-in-module
"""Ansible module: plan the Build Stream API address set and certificate (ER-BSM-006).

Runs before any change. It resolves ``build_stream_host`` once on the OIM,
checks that every address it names is assigned on the OIM, derives the bind
set (FR-1.1) and the certificate identities (FR-1.2), checks that the API
hostname resolves to a bound address, and classifies the installed API
certificate. It never changes the system.
"""

from ansible.module_utils.basic import AnsibleModule
from ansible.module_utils.build_stream_api import cert_identity
from ansible.module_utils.input_validation.validators import host_rule

DOCUMENTATION = r'''
---
module: build_stream_api_plan
short_description: Resolve build_stream_host and classify the Build Stream API certificate
description:
  - Resolves build_stream_host once and validates it against the OIM addresses.
  - Returns the API bind set, the API hostname and the certificate identities.
  - Fails with the cleanup message when an installed certificate cannot be used.
options:
  build_stream_host:
    description: Value of build_stream_host from build_stream_config.yml.
    type: str
    required: true
  removed_host_value:
    description: Value of the removed build_stream_host_ip field, if the input still sets it.
    type: str
    default: ""
  oim_hostname:
    description: SYSTEM_OIM_HOSTNAME from omnia.env.
    type: str
    default: ""
  short_hostname:
    description:
      - Short host name of the OIM, used only as the certificate subject and an extra DNS entry.
      - It is never the API hostname.
    type: str
    default: ""
  oim_ipv4:
    description: SYSTEM_ADMIN_NIC_IPV4 from omnia.env.
    type: str
    default: ""
  oim_ipv6:
    description: SYSTEM_ADMIN_NIC_IPV6 from omnia.env (empty on an IPv4-only OIM).
    type: str
    default: ""
  local_addresses:
    description: Addresses assigned to the interfaces of the OIM.
    type: list
    elements: str
    default: []
  cert_path:
    description: Path of the installed API certificate.
    type: str
    required: true
  key_path:
    description: Path of the installed API private key.
    type: str
    required: true
'''

EXAMPLES = r'''
- name: Plan the Build Stream API addresses and certificate before any change
  build_stream_api_plan:
    build_stream_host: "bsm.lab"
    removed_host_value: ""
    oim_hostname: "oim.omnia.test"
    short_hostname: "oim"
    oim_ipv4: "192.10.0.250"
    oim_ipv6: "fd00:40:7::249"
    local_addresses:
      - "192.10.0.250"
      - "203.0.113.79"
      - "fd00:40:8::249"
    cert_path: "<OMNIA_DATA_PATH>/build_stream/ssl/bs_cert.pem"
    key_path: "<OMNIA_DATA_PATH>/build_stream/ssl/bs_key.pem"
'''

RETURN = r'''
kind:
  description: hostname, ipv4 or ipv6.
  type: str
  returned: always
bind_addresses:
  description: Addresses the API binds.
  type: list
  returned: success
advertised_name:
  description: >-
    API hostname used by consumers: build_stream_host when it is a hostname,
    else SYSTEM_OIM_HOSTNAME. An address without SYSTEM_OIM_HOSTNAME fails.
  type: str
  returned: success
san_dns:
  description: DNS entries written into a newly generated certificate.
  type: list
  returned: success
san_ips:
  description: IP entries written into a newly generated certificate.
  type: list
  returned: success
subject:
  description: Subject name of a newly generated certificate.
  type: str
  returned: success
network_ipv6:
  description: True when an IPv6 address is bound (the API network needs IPv6).
  type: bool
  returned: success
cert_state:
  description: absent (generate), ok (keep) or invalid (stop).
  type: str
  returned: success
cert_fingerprint:
  description: SHA-256 fingerprint of the installed certificate.
  type: str
  returned: success
'''


def run_module():
    """Entry point."""
    module = AnsibleModule(
        argument_spec={
            "build_stream_host": {"type": "str", "required": True},
            "removed_host_value": {"type": "str", "default": ""},
            "oim_hostname": {"type": "str", "default": ""},
            "short_hostname": {"type": "str", "default": ""},
            "oim_ipv4": {"type": "str", "default": ""},
            "oim_ipv6": {"type": "str", "default": ""},
            "local_addresses": {"type": "list", "elements": "str", "default": []},
            "cert_path": {"type": "str", "required": True},
            "key_path": {"type": "str", "required": True},
        },
        supports_check_mode=True,
    )
    params = module.params
    removed = (params["removed_host_value"] or "").strip()
    if removed:
        module.fail_json(msg=host_rule.removed_host_field_message(
            removed, params["build_stream_host"]))

    plan = host_rule.plan_build_stream_host(
        params["build_stream_host"],
        oim_hostname=params["oim_hostname"],
        short_hostname=params["short_hostname"],
        oim_ipv4=params["oim_ipv4"],
        oim_ipv6=params["oim_ipv6"],
        local_addresses=params["local_addresses"],
    )
    if plan["errors"]:
        module.fail_json(msg=" ".join(plan["errors"]), **plan)

    state = cert_identity.certificate_state(
        params["cert_path"], params["key_path"], plan["required_dns"], plan["required_ips"]
    )
    if state["state"] == cert_identity.STATE_INVALID:
        module.fail_json(
            msg=cert_identity.cleanup_message(state, params["cert_path"], params["key_path"]),
            cert_state=state["state"], cert_missing=state["missing"],
            cert_fingerprint=state["fingerprint"], **plan,
        )
    for warning in state["warnings"]:
        module.warn(warning)
    module.exit_json(
        changed=False,
        cert_state=state["state"],
        cert_fingerprint=state["fingerprint"],
        **plan,
    )


def main():
    """Module main."""
    run_module()


if __name__ == "__main__":
    main()
