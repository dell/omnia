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

"""Normalize the MetalLB external pools and publish them with the BGP session plan."""

import os

from ansible.module_utils.basic import AnsibleModule
from ansible.module_utils import metallb_pools as pools_lib

DOCUMENTATION = r"""
---
module: publish_metallb_pools
short_description: Resolve the MetalLB external address pools and apply them to the BGP resources
description:
  - Normalizes C(pod_external_ip_ranges) and the legacy C(pod_external_ip_range) string into a list of pools.
  - When C(dest_dir) is set (multi-subnet mode), writes one C(IPAddressPool) per pool into C(bgp-resources.yaml),
    lists every pool in the C(BGPAdvertisement), and writes C(bgp-sessions.txt) with one line per speaker
    (speaker IP, rack subnet, ToR address) for the cloud-init BGP session check.
  - Writes files only when their content changes.
options:
  ranges:
    description: The C(pod_external_ip_ranges) list of C(name), C(auto_assign) and C(addresses).
    required: false
    type: list
    elements: dict
  legacy_range:
    description: The legacy C(pod_external_ip_range) string, used when C(ranges) is empty.
    required: false
    type: str
  dest_dir:
    description: Directory that already holds C(bgp-resources.yaml) and C(node-labels.txt); omit in flat mode.
    required: false
    type: path
  mode:
    description: Octal file mode.
    required: false
    type: str
    default: "0644"
"""

EXAMPLES = r"""
- name: Resolve the external pools
  publish_metallb_pools:
    ranges: "{{ deployed_service_k8s_cluster.pod_external_ip_ranges | default(omit) }}"
    legacy_range: "{{ deployed_service_k8s_cluster.pod_external_ip_range | default(omit) }}"
    dest_dir: "{{ k8s_client_mount_path }}/metallb"
"""

RETURN = r"""
pools:
  description: The normalized pools (C(name), C(addresses), C(auto_assign)).
  type: list
"""


def _read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _write_if_changed(path, content, mode):
    """Write ``content`` atomically unless the file already holds it."""
    if os.path.isfile(path) and _read(path) == content:
        return False
    temporary = f"{path}.new"
    with open(temporary, "w", encoding="utf-8") as handle:
        handle.write(content)
    os.chmod(temporary, mode)
    os.replace(temporary, path)
    return True


def main():
    """Normalize the pools and, in multi-subnet mode, publish them."""
    module = AnsibleModule(
        argument_spec={
            "ranges": {"type": "list", "elements": "dict", "default": None},
            "legacy_range": {"type": "str", "default": ""},
            "dest_dir": {"type": "path", "default": None},
            "mode": {"type": "str", "default": "0644"},
        },
        supports_check_mode=True,
    )
    params = module.params
    outputs = {}
    try:
        pools = pools_lib.normalize_pools(params["ranges"], params["legacy_range"])
        if params["dest_dir"]:
            resources_path = os.path.join(params["dest_dir"], "bgp-resources.yaml")
            resources = _read(resources_path)
            outputs[resources_path] = pools_lib.patch_bgp_resources(resources, pools)
            outputs[os.path.join(params["dest_dir"], "bgp-sessions.txt")] = pools_lib.session_plan(
                _read(os.path.join(params["dest_dir"], "node-labels.txt")), resources
            )
    except (ValueError, KeyError, OSError) as exc:
        module.fail_json(msg=f"The MetalLB pools cannot be published: {exc}")
    mode = int(params["mode"], 8)
    changed = False
    for path, content in outputs.items():
        if module.check_mode:
            changed = changed or not (os.path.isfile(path) and _read(path) == content)
        else:
            changed = _write_if_changed(path, content, mode) or changed
    module.exit_json(changed=changed, pools=pools)


if __name__ == "__main__":
    main()
