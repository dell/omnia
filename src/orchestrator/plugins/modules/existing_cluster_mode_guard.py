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

"""Stop the run when an existing cluster was created in a different mode."""

from ansible.module_utils.basic import AnsibleModule

from ansible.module_utils import existing_cluster_guard as guard

DOCUMENTATION = r'''
---
module: existing_cluster_mode_guard
short_description: Fail closed when an existing cluster was initialized in a different mode
description:
  - Reads the C(cluster_state/cluster_initialized_<node_ip>) marker of each mapped Kubernetes node from the shared Kubernetes mount.
  - Compares the recorded advertisement mode and node-name layout with the values derived for this run.
  - Fails before any change is made when an initialized node differs.
  - A node with neither a marker nor cluster state is new and never conflicts.
  - A node that already holds cluster state (a persisted C(kubelet.conf)) but has no marker is inconclusive and stops the run.
  - An empty legacy marker is read as a flat cluster (IPv4 node names, layer-2).
options:
  mount_path:
    description: Directory where the shared Kubernetes NFS export is mounted on the OIM.
    required: true
    type: path
  node_ips:
    description: Admin IP addresses of the mapped Kubernetes nodes.
    required: true
    type: list
    elements: str
  api_endpoint_mode:
    description: Derived API endpoint mode, C(vip) for one subnet or C(haproxy) for several.
    required: true
    type: str
    choices: [vip, haproxy]
  derived_layout:
    description: Node-name layout of this run.
    required: false
    type: str
    default: ipv4
    choices: [ipv4, hostname]
'''

EXAMPLES = r'''
- name: Refuse to change the mode of an existing cluster
  existing_cluster_mode_guard:
    mount_path: "{{ k8s_client_mount_path }}"
    node_ips: "{{ kubernetes_node_ips }}"
    api_endpoint_mode: "{{ k8s_api_endpoint_mode }}"
'''

RETURN = r'''
derived_mode:
  description: Advertisement mode derived for this run.
  type: str
initialized_nodes:
  description: Nodes that already carry a marker.
  type: list
'''


def main():
    """Run the guard."""
    module = AnsibleModule(
        argument_spec={
            "mount_path": {"type": "path", "required": True},
            "node_ips": {"type": "list", "elements": "str", "required": True},
            "api_endpoint_mode": {"type": "str", "required": True, "choices": ["vip", "haproxy"]},
            "derived_layout": {"type": "str", "default": "ipv4", "choices": ["ipv4", "hostname"]},
        },
        supports_check_mode=True,
    )
    params = module.params
    derived_mode = guard.derive_advertisement_mode(params["api_endpoint_mode"])
    try:
        markers = guard.read_markers(params["mount_path"], params["node_ips"])
    except OSError as exc:
        module.fail_json(msg=f"Cannot read the cluster markers under {params['mount_path']}: {exc}")
    initialized = sorted(ip for ip, content in markers.items() if content is not None)
    joined = guard.read_joined(params["mount_path"], params["node_ips"])
    conflicts = guard.find_conflicts(
        markers, params["derived_layout"], derived_mode, joined
    )
    if conflicts:
        if any("is derived" in conflict for conflict in conflicts):
            reason = (
                "The existing Kubernetes cluster does not match this run. "
                + guard.CONVERSION_UNSUPPORTED_MSG
                + " If this cluster was already removed, its per-node state is still "
                "on the shared Kubernetes storage: run the cleanup with "
                "cleanup_nfs_server enabled, or remove the per-node directories on "
                "the NFS server, and run again."
            )
        else:
            reason = (
                "The state of the existing Kubernetes cluster is inconclusive. A node "
                "that has joined must record its mode in the .cluster_initialized marker."
            )
        module.fail_json(
            msg=reason + " Nodes: " + " | ".join(conflicts),
            derived_mode=derived_mode,
            initialized_nodes=initialized,
            conflicts=conflicts,
        )
    module.exit_json(
        changed=False,
        derived_mode=derived_mode,
        initialized_nodes=initialized,
        msg="No existing cluster, or the existing cluster matches the derived mode.",
    )


if __name__ == "__main__":
    main()
