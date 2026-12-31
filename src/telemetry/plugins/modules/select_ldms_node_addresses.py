# Copyright 2026 Dell Inc. or its subsidiaries. All Rights Reserved.
#
#  Licensed under the Apache License, Version 2.0 (the "License");
#  you may not use this file except in compliance with the License.
#  You may obtain a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
#  Unless required by applicable law or agreed to in writing, software
#  distributed under the License is distributed on an "AS IS" BASIS,
#  WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
#  See the License for the specific language governing permissions and
#  limitations under the License.

#!/usr/bin/python
"""Ansible module to select the LDMS producer address (IPv6 first, IPv4 fallback) per Slurm node."""

DOCUMENTATION = r'''
---
module: select_ldms_node_addresses
short_description: Select the admin address the LDMS aggregator uses for each Slurm node
version_added: "2.3.0"
description:
  - Each node has its inventory C(ansible_host) (the admin IPv4 address, or a
    hostname) and, optionally, an admin IPv6 address in C(admin_ipv6). An
    IPv6 literal in C(ansible_host) is treated as the admin IPv6 address.
  - IPv6 is selected for a node only when the service cluster has IPv6 pod
    networking (C(cluster_ipv6_capable)) and the address is listed in
    C(ipv6_reachable), which must have been proved from the pod network.
    Otherwise the IPv4 address is used.
  - The selected value is a literal address. LDMS resolves C(host=) to a
    single address with no fallback, so host names are never substituted for
    a node that has an IPv6 address. IPv6 is returned without brackets because
    ldmsd passes the value to C(getaddrinfo()).
  - A node with no IPv6 address is not touched, so IPv4-only inventories keep
    exactly the addresses they had before.
  - The InfiniBand IPv6 address is never used. The LDMS aggregator runs on
    service cluster nodes that have no InfiniBand interface.
options:
  nodes:
    description:
      - Slurm nodes as dictionaries with C(name), C(ansible_host) and optional
        C(admin_ipv6) and C(bindv6only).
      - C(bindv6only) is true when C(net.ipv6.bindv6only) is 1 on the node, so
        its C([::]) listener rejects IPv4 connections.
    type: list
    elements: dict
    required: true
  cluster_ipv6_capable:
    description: Whether a service cluster node has an IPv6 pod CIDR.
    type: bool
    default: false
  ipv6_reachable:
    description: IPv6 node addresses proved reachable from the pod network.
    type: list
    elements: str
    default: []
author:
  - Dell Technologies (@dell)
'''

EXAMPLES = r'''
- name: Find the admin IPv6 candidates to probe
  select_ldms_node_addresses:
    nodes: "{{ ldms_address_nodes }}"
  register: ldms_address_candidates
  delegate_to: localhost

- name: Select IPv6 first with IPv4 fallback
  select_ldms_node_addresses:
    nodes: "{{ ldms_address_nodes }}"
    cluster_ipv6_capable: "{{ ldms_cluster_ipv6_capable }}"
    ipv6_reachable: "{{ ldms_ipv6_reachable }}"
  register: ldms_address_selection_result
  delegate_to: localhost
'''

RETURN = r'''
ipv6_candidates:
  description: Valid admin IPv6 addresses found, in node order, without duplicates.
  type: list
  elements: str
  returned: always
addresses:
  description: Selected address per node name, only for nodes that have an IPv6 address.
  type: dict
  returned: always
selection:
  description: Per node with an IPv6 address - node, ipv4, ipv6, selected, family and reason.
  type: list
  elements: dict
  returned: always
unusable:
  description: Nodes with no usable address, as node, ip, reason and detail.
  type: list
  elements: dict
  returned: always
invalid:
  description: Address values that failed validation, as node, field and value.
  type: list
  elements: dict
  returned: always
'''

import ipaddress

from ansible.module_utils.basic import AnsibleModule

FAMILY_IPV4 = "ipv4"
FAMILY_IPV6 = "ipv6"
REASON_IPV6_INVALID = "ipv6_invalid"
REASON_CLUSTER_NOT_IPV6 = "cluster_not_ipv6"
REASON_IPV6_UNREACHABLE = "ipv6_unreachable_from_pods"
REASON_BINDV6ONLY = "bindv6only_ipv4_rejected"
REASON_INVALID_ADDRESS = "invalid_address"
_SKIP_REASONS = {
    REASON_BINDV6ONLY: REASON_BINDV6ONLY,
    REASON_IPV6_INVALID: REASON_INVALID_ADDRESS,
}
_MAX_REPORTED_VALUE_LEN = 64


def canonical_ipv6(value):
    """Return the compressed text of a usable admin IPv6 address, else None.

    Optional surrounding brackets are accepted. Zone IDs, link-local,
    loopback, multicast, unspecified and IPv4-mapped addresses are rejected,
    because ldmsd needs a stable, routable literal for C(prdcr_add host=).
    """
    text = str(value or "").strip()
    if text.startswith("[") and text.endswith("]"):
        text = text[1:-1]
    if not text or "%" in text:
        return None
    try:
        address = ipaddress.IPv6Address(text)
    except ValueError:
        return None
    if (address.is_link_local or address.is_loopback or address.is_multicast
            or address.is_unspecified or address.ipv4_mapped is not None):
        return None
    return address.compressed


def _short(value):
    text = str(value)
    return text if len(text) <= _MAX_REPORTED_VALUE_LEN else text[:_MAX_REPORTED_VALUE_LEN] + "..."


def _node_addresses(node, invalid):
    """Return (primary, ipv6, ipv6_unusable) for a node.

    primary is ansible_host unchanged when it holds no colon (an IPv4 literal
    or a host name, as before). ipv6 is the canonical admin IPv6, taken from
    admin_ipv6 or from an IPv6 literal in ansible_host, or ''. ipv6_unusable
    is true when an IPv6 value was supplied but none of them is usable;
    rejected values are appended to invalid.
    """
    name = node.get("name", "")
    host = str(node.get("ansible_host") or "").strip()
    admin = str(node.get("admin_ipv6") or "").strip()
    primary, ipv6, rejected = "", "", False

    if ":" in host:
        ipv6 = canonical_ipv6(host) or ""
        if not ipv6:
            rejected = True
            invalid.append({"node": name, "field": "ansible_host", "value": _short(host)})
    else:
        primary = host
    if admin:
        value = canonical_ipv6(admin)
        if value:
            ipv6 = value
        else:
            rejected = True
            invalid.append({"node": name, "field": "admin_ipv6", "value": _short(admin)})
    return primary, ipv6, rejected and not ipv6


def select_node_addresses(nodes, cluster_ipv6_capable=False, ipv6_reachable=None):
    """Select one literal address per node, IPv6 first with IPv4 fallback.

    Returns a dict with ipv6_candidates, addresses, selection, unusable and
    invalid (see RETURN). A node with no IPv6 value is left out of addresses
    and selection, so its address stays exactly as it was.
    """
    reachable = {canonical_ipv6(address) for address in (ipv6_reachable or [])}
    reachable.discard(None)

    invalid, candidates, addresses, selection, unusable = [], [], {}, [], []

    for node in nodes:
        name = node.get("name", "")
        primary, ipv6, ipv6_unusable = _node_addresses(node, invalid)
        if ipv6 and ipv6 not in candidates:
            candidates.append(ipv6)
        if not ipv6 and not ipv6_unusable:
            continue

        selected, family, reason, detail = "", "", "", ""
        if ipv6_unusable:
            reason, detail = REASON_IPV6_INVALID, "no usable global IPv6 address in admin_ipv6 or ansible_host"
        elif not cluster_ipv6_capable:
            reason = REASON_CLUSTER_NOT_IPV6
            detail = f"the service cluster has no IPv6 pod CIDR, so pods cannot reach {ipv6}"
        elif ipv6 not in reachable:
            reason = REASON_IPV6_UNREACHABLE
            detail = f"{ipv6} did not accept a TCP connection on port 22 from the pod network"
        else:
            selected, family = ipv6, FAMILY_IPV6

        if not selected and primary:
            if node.get("bindv6only"):
                reason = REASON_BINDV6ONLY
                detail = ("net.ipv6.bindv6only=1 on the node, so the ldmsd [::] listener rejects IPv4; "
                          "set it to 0 or make the admin IPv6 address reachable from the pods")
            else:
                selected, family = primary, FAMILY_IPV4

        selection.append({
            "node": name, "ipv4": primary, "ipv6": ipv6, "selected": selected,
            "family": family, "reason": "" if family == FAMILY_IPV6 else reason,
        })
        if selected:
            addresses[name] = selected
        else:
            unusable.append({
                "node": name, "ip": ipv6 or primary or str(node.get("ansible_host") or ""),
                "reason": _SKIP_REASONS.get(reason, REASON_IPV6_UNREACHABLE), "detail": detail,
            })

    return {
        "ipv6_candidates": candidates, "addresses": addresses, "selection": selection,
        "unusable": unusable, "invalid": invalid,
    }


def main() -> None:
    """Select the LDMS producer address for each Slurm node."""
    module = AnsibleModule(
        argument_spec={
            "nodes": {"type": "list", "elements": "dict", "required": True},
            "cluster_ipv6_capable": {"type": "bool", "default": False},
            "ipv6_reachable": {"type": "list", "elements": "str", "default": []},
        },
        supports_check_mode=True,
    )
    result = select_node_addresses(
        module.params["nodes"],
        cluster_ipv6_capable=module.params["cluster_ipv6_capable"],
        ipv6_reachable=module.params["ipv6_reachable"],
    )
    for item in result["invalid"]:
        module.warn(f"Ignoring invalid {item['field']} value '{item['value']}' for Slurm node {item['node']}.")
    module.exit_json(changed=False, **result)


if __name__ == "__main__":
    main()
