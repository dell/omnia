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

"""Resolve the Kubernetes API hosts that cleanup can try, in order."""

from ansible.module_utils.basic import AnsibleModule

from ansible.module_utils import cleanup_api_host as resolver

DOCUMENTATION = r'''
---
module: resolve_cleanup_api_hosts
short_description: Order the Kubernetes API hosts that cleanup can try
description:
  - Derives the API endpoint mode (C(vip) or C(haproxy)) from the persisted cluster markers when they
    are conclusive, otherwise from the PXE mapping and C(network_spec.yml); only the control-plane subnets decide.
  - Returns the control-plane nodes as candidates, primary control plane first.
  - Puts the configured floating address first only in C(vip) mode, last when the mode is unknown, and leaves it out in C(haproxy) mode.
  - Reads files only; it never contacts a node.
options:
  mapping_path:
    description: PXE mapping CSV.
    required: true
    type: path
  network_spec_path:
    description: C(network_spec.yml) of the project.
    required: true
    type: path
  state_dir:
    description: Directory holding the C(cluster_initialized_<node_ip>) markers on the shared Kubernetes mount.
    required: false
    type: path
    default: ""
  configured_vip:
    description: C(virtual_ip_address) from C(omnia_config.yml); may be empty.
    required: false
    type: str
    default: ""
  control_plane_prefixes:
    description: Functional group name prefixes of the control-plane nodes.
    required: false
    type: list
    elements: str
    default: [service_kube_control_plane]
'''

RETURN = r'''
mode:
  description: C(vip), C(haproxy) or C(unknown).
  returned: always
  type: str
mode_source:
  description: C(markers), C(inputs) or C(none).
  returned: always
  type: str
markers_found:
  description: Whether any cluster marker exists.
  returned: always
  type: bool
candidates:
  description: Ordered list of C(host) and C(kind) (C(vip) or C(control_plane)).
  returned: always
  type: list
warnings:
  description: Disagreements between the markers and the inputs.
  returned: always
  type: list
'''


def main():
    """Resolve and return the ordered API host candidates."""
    module = AnsibleModule(
        argument_spec={
            "mapping_path": {"type": "path", "required": True},
            "network_spec_path": {"type": "path", "required": True},
            "state_dir": {"type": "path", "required": False, "default": ""},
            "configured_vip": {"type": "str", "required": False, "default": ""},
            "control_plane_prefixes": {
                "type": "list",
                "elements": "str",
                "required": False,
                "default": list(resolver.DEFAULT_CONTROL_PLANE_PREFIXES),
            },
        },
        supports_check_mode=True,
    )
    result = resolver.resolve_candidates(
        mapping_path=module.params["mapping_path"],
        network_spec_path=module.params["network_spec_path"],
        state_dir=module.params["state_dir"] or "",
        configured_vip=module.params["configured_vip"] or "",
        prefixes=module.params["control_plane_prefixes"],
    )
    module.exit_json(changed=False, **result)


if __name__ == "__main__":
    main()
