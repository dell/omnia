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

# pylint: disable=unused-import,line-too-long
#!/usr/bin/python

"""Resolve the MetalLB external address pools from the Kubernetes cluster input."""

from ansible.module_utils.basic import AnsibleModule
from ansible.module_utils import metallb_bgp as bgp

DOCUMENTATION = r'''
---
module: resolve_metallb_pools
short_description: Resolve the MetalLB external address pools
description:
  - Normalizes C(pod_external_ip_ranges), a list of named pools, into C(name), C(addresses) and C(auto_assign).
  - C(auto_assign) defaults to true for the first pool and false for the others.
  - The legacy C(pod_external_ip_range) string is accepted as the single pool C(first-pool); the list wins when both are set.
options:
  ranges:
    description: The C(pod_external_ip_ranges) list of C(name), C(auto_assign) and C(addresses).
    required: false
    type: list
    elements: dict
  legacy_range:
    description: The legacy C(pod_external_ip_range) string.
    required: false
    type: str
'''

EXAMPLES = r'''
- name: Resolve the external pools
  resolve_metallb_pools:
    ranges: "{{ deployed_service_k8s_cluster.pod_external_ip_ranges | default(omit) }}"
    legacy_range: "{{ deployed_service_k8s_cluster.pod_external_ip_range | default(omit) }}"
  register: metallb_pools_result
'''

RETURN = r'''
pools:
  description: The pools as C(name), C(addresses) and C(auto_assign).
  type: list
'''


def main():
    """Normalize the pools."""
    module = AnsibleModule(
        argument_spec={
            "ranges": {"type": "list", "elements": "dict", "default": None},
            "legacy_range": {"type": "str", "default": ""},
        },
        supports_check_mode=True,
    )
    try:
        pools = bgp.normalize_pools(module.params["ranges"], module.params["legacy_range"])
    except ValueError as exc:
        module.fail_json(msg=f"The MetalLB external pools are invalid: {exc}")
    module.exit_json(changed=False, pools=pools)


if __name__ == "__main__":
    main()
