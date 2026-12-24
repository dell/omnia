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

"""Publish the MetalLB BGP (FRR-K8s) manifest, resources and node label plan."""

import os

from ansible.module_utils.basic import AnsibleModule
from ansible.module_utils import metallb_bgp as bgp

DOCUMENTATION = r'''
---
module: render_metallb_bgp
short_description: Publish MetalLB BGP resources for a multi-subnet Kubernetes cluster
description:
  - Resolves one BGP peer per speaker from the subnet routers and C(k8s_bgp) (AC-026, FR-7).
  - Validates the C(bgp_id) of every speaker before any change (AC-027).
  - Restricts the upstream FRR-K8s manifest to speaker nodes with memory-backed FRR volumes.
  - Writes the patched manifest, C(bgp-resources.yaml), C(node-labels.txt) and C(bgp-sessions.txt) (speaker, rack subnet, ToR address for the cloud-init session check) only when their content changes.
options:
  admin_network:
    description: The C(admin_network) mapping of network_spec.yml, including C(additional_subnets).
    required: true
    type: dict
  pxe_rows:
    description: Rows of the PXE mapping.
    required: true
    type: list
    elements: dict
  k8s_bgp:
    description: The C(k8s_bgp) block of network_spec.yml.
    required: false
    type: dict
    default: {}
  pools:
    description: The MetalLB external address pools (C(name), C(addresses), C(auto_assign)), see C(resolve_metallb_pools).
    required: true
    type: list
    elements: dict
  manifest_src:
    description: Upstream C(metallb-frr-k8s) manifest downloaded from the Pulp mirror.
    required: true
    type: path
  manifest_dest:
    description: Where the patched manifest is written.
    required: true
    type: path
  dest_dir:
    description: Directory that receives C(bgp-resources.yaml) and C(node-labels.txt).
    required: true
    type: path
  mode:
    description: Octal file mode.
    required: false
    type: str
    default: "0644"
'''

EXAMPLES = r'''
- name: Publish the MetalLB BGP configuration
  render_metallb_bgp:
    admin_network: "{{ network_data.admin_network }}"
    pxe_rows: "{{ pxe_data_for_cidr.list }}"
    k8s_bgp: "{{ k8s_bgp | default({}) }}"
    pools: "{{ metallb_pools }}"
    manifest_src: "{{ k8s_client_mount_path }}/metallb/metallb-frr-k8s.upstream.yml"
    manifest_dest: "{{ k8s_client_mount_path }}/metallb/metallb-frr-k8s.yml"
    dest_dir: "{{ k8s_client_mount_path }}/metallb"
'''

RETURN = r'''
peers:
  description: One entry per BGP peer (subnet-level resolution).
  type: list
speakers:
  description: Speaker admin IPs per subnet.
  type: dict
bgp_id_map:
  description: BGP router ID per speaker admin IP.
  type: dict
'''


def _write_if_changed(path, content, mode):
    """Write ``content`` atomically unless the file already holds it."""
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as handle:
            if handle.read() == content:
                return False
    temporary = f"{path}.new"
    with open(temporary, "w", encoding="utf-8") as handle:
        handle.write(content)
    os.chmod(temporary, mode)
    os.replace(temporary, path)
    return True


def main():
    """Resolve the BGP configuration and publish it."""
    module = AnsibleModule(
        argument_spec={
            "admin_network": {"type": "dict", "required": True},
            "pxe_rows": {"type": "list", "elements": "dict", "required": True},
            "k8s_bgp": {"type": "dict", "default": {}},
            "pools": {"type": "list", "elements": "dict", "required": True},
            "manifest_src": {"type": "path", "required": True},
            "manifest_dest": {"type": "path", "required": True},
            "dest_dir": {"type": "path", "required": True},
            "mode": {"type": "str", "default": "0644"},
        },
        supports_check_mode=True,
    )
    params = module.params
    try:
        declared = bgp.declared_subnets(params["admin_network"])
        rows = params["pxe_rows"]
        active = {bgp.node_subnet(row["ADMIN_IP"], declared) for row in rows
                  if row.get("FUNCTIONAL_GROUP_NAME", "").startswith((bgp.CONTROL_PLANE_PREFIX, bgp.WORKER_PREFIX))}
        if None in active:
            raise ValueError("A Kubernetes node is in no declared subnet.")
        k8s_bgp = params["k8s_bgp"] or {}
        bgp.check_supported_input(k8s_bgp)
        bfd_config = bgp.resolve_bfd(k8s_bgp)
        peers = bgp.resolve_peers(declared, active, k8s_bgp)
        speakers, bgp_id_map, warnings = bgp.resolve_speakers(
            rows, declared, k8s_bgp.get("speakers")
        )
        warnings += bgp.peer_warnings(active, peers, k8s_bgp)
        plan = bgp.node_label_plan(rows, declared, speakers)
        with open(params["manifest_src"], encoding="utf-8") as handle:
            manifest = bgp.patch_frr_manifest(handle.read())
        bgp_resources = bgp.render_bgp_resources(
            params["pools"], peers, speakers, bgp_id_map, bfd_config
        )
        outputs = {
            params["manifest_dest"]: manifest,
            os.path.join(params["dest_dir"], "bgp-resources.yaml"): bgp_resources,
            os.path.join(params["dest_dir"], "node-labels.txt"): bgp.render_label_plan(plan),
            os.path.join(params["dest_dir"], "bgp-sessions.txt"): bgp.render_session_plan(peers, speakers),
        }
    except (ValueError, KeyError, OSError) as exc:
        module.fail_json(msg=f"MetalLB BGP configuration cannot be built: {exc}")
    for warning in warnings:
        module.warn(warning)
    changed = False
    mode = int(params["mode"], 8)
    for path, content in outputs.items():
        if module.check_mode:
            changed = changed or not (os.path.isfile(path) and open(path, encoding="utf-8").read() == content)  # noqa: SIM115
        else:
            changed = _write_if_changed(path, content, mode) or changed
    module.exit_json(
        changed=changed,
        peers=[{"name": p["name"], "address": p["address"], "my_asn": p["my_asn"], "peer_asn": p["peer_asn"],
                "subnet": str(p["subnet"])} for p in peers],
        speakers={str(network): ips for network, ips in speakers.items()},
        bgp_id_map=bgp_id_map,
    )


if __name__ == "__main__":
    main()
