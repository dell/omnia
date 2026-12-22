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

# ****
# Secure code generated utilizing Code Guardian.
# Applicable rules used: CG-INPUT-001.3, CG-INPUT-001.6, CG-OUTPUT-001.1,
# CG-OUTPUT-001.2, CG-OUTPUT-001.3
# ****

# pylint: disable=import-error,no-name-in-module
"""Ansible module: verify the rootless Runner namespace address plan (ER-BSM-005 HLD D12).

Read-only and fail-closed: the namespace must be a private IPv4 range that overlaps no OIM
interface network and holds neither the GitLab nor the BSM address.
"""

import ipaddress
import json
import socket

from ansible.module_utils.basic import AnsibleModule

DOCUMENTATION = r'''
---
module: oim_runner_netns_check
short_description: Reject a rootless Runner namespace range that overlaps a real network
options:
  address: {description: Namespace IPv4 address., type: str, required: true}
  prefix: {description: Namespace prefix length., type: int, required: true}
  gateway: {description: Namespace gateway IPv4 address., type: str, required: true}
  destinations: {description: GitLab and BSM hosts., type: list, elements: str, default: []}
author:
  - Dell Omnia Team
'''

EXAMPLES = r'''
- oim_runner_netns_check: {address: 10.255.255.2, prefix: 24, gateway: 10.255.255.1}
'''

RETURN = r'''
network: {description: The verified namespace network., returned: success, type: str}
'''

HINT = (
    "Set oim_runner_netns_address, oim_runner_netns_prefix and oim_runner_netns_gateway "
    "to a private range that is free on this OIM."
)


def plan(address, prefix, gateway):
    """Return the namespace network; raise ValueError for an unusable address plan."""
    addr, gate = ipaddress.IPv4Address(address), ipaddress.IPv4Address(gateway)
    net = ipaddress.IPv4Network(f"{addr}/{prefix}", strict=False)
    if addr == gate or gate not in net or not 8 <= net.prefixlen <= 29 or not net.is_private:
        raise ValueError(address)
    return net


def resolve(host):
    """Return the IPv4 addresses of host; raise ValueError when it does not resolve."""
    try:
        infos = socket.getaddrinfo(host, None, socket.AF_INET)
        return {ipaddress.IPv4Address(info[4][0]) for info in infos}
    except OSError as exc:
        raise ValueError(host) from exc


def oim_networks(module):
    """Return the IPv4 networks configured on the OIM interfaces."""
    ip_bin = module.get_bin_path("ip", True)
    code, out, _ = module.run_command([ip_bin, "-j", "-4", "address", "show"])
    if code:
        raise ValueError("ip")
    return [
        ipaddress.IPv4Network(f"{a['local']}/{a['prefixlen']}", strict=False)
        for link in json.JSONDecoder().decode(out)
        for a in link.get("addr_info", [])
    ]


def run_module():
    """Module entry point."""
    module = AnsibleModule(
        argument_spec={
            "address": {"type": "str", "required": True},
            "prefix": {"type": "int", "required": True},
            "gateway": {"type": "str", "required": True},
            "destinations": {"type": "list", "elements": "str", "default": []},
        },
        supports_check_mode=True,
    )
    params = module.params
    try:
        net = plan(params["address"], params["prefix"], params["gateway"])
    except ValueError:
        module.fail_json(
            msg="ERR_NETNS_PLAN: the rootless namespace needs a private IPv4 address and a "
            "different gateway inside one /8 to /29 network. " + HINT
        )
    try:
        found = []
        if any(n.overlaps(net) for n in oim_networks(module)):
            found.append("an OIM interface network")
        if any(a in net for host in params["destinations"] for a in resolve(host)):
            found.append("a GitLab or BSM address")
    except (ValueError, KeyError, TypeError, AttributeError):
        module.fail_json(
            msg="ERR_NETNS_UNVERIFIED: the OIM networks or a Runner destination could not "
            "be determined, so the rootless namespace range cannot be verified."
        )
    if found:
        what = " and ".join(found)
        module.fail_json(
            msg=f"ERR_NETNS_OVERLAP: the rootless namespace {net} overlaps {what}. {HINT}"
        )
    module.exit_json(changed=False, network=str(net))


def main():
    """Main entry point."""
    run_module()


if __name__ == "__main__":
    main()
