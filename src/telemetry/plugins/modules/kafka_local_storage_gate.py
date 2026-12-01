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
"""Ansible module: Kafka local-storage gate run before any KafkaNodePool is applied."""

from __future__ import annotations

import os

from ansible.module_utils.basic import AnsibleModule
from ansible.module_utils.kafka_local_storage import (
    KAFKA_STORAGE_CLASS,
    KAFKA_VOLUME_GROUP,
    MAP_FILE_NAME,
    GateInput,
    collect_statuses,
    evaluate_gate,
    load_map,
)

DOCUMENTATION = r'''
---
module: kafka_local_storage_gate
short_description: Check Kafka local-storage prerequisites, placement and capacity
version_added: "2.3.0"
description:
  - Runs only when C(telemetry_sinks.kafka.kafka_on_local_disk) is true.
  - Fails, listing every failing check, when the Kafka StorageClass is missing,
    the approved disk map is missing or has a bad checksum, a Kafka-labelled
    node has no enabled kafka row or its status is not C(ok), the
    Kafka-labelled node count is unsupported, or the TopoLVM free space of the
    Kafka volume group is below N x persistence_size on any labelled node.
  - Returns the Kafka topology (replicas, replication values, anti-affinity
    mode) used to render the KafkaNodePools.
  - Reads files only; it changes nothing.
options:
  persistence_size:
    description: Per-PVC Kafka size, for example C(8Gi).
    type: str
    required: true
  two_node_opt_in:
    description: Value of C(telemetry_sinks.kafka.two_node_opt_in).
    type: bool
    default: false
  map_dir:
    description: Folder holding C(disk-map.approved.json) and the per-node status files.
    type: path
    required: true
  storage_class:
    description: Kafka StorageClass name (Orchestrator contract).
    type: str
    default: omnia-kafka-local
  storage_class_exists:
    description: Whether the Kafka StorageClass exists in the cluster.
    type: bool
    required: true
  volume_group:
    description: Kafka volume group and TopoLVM device class name.
    type: str
    default: omnia-kafka-vg
  nodes:
    description: Node objects (C(kubectl get nodes -o json) items) that carry the Kafka label.
    type: list
    elements: dict
    required: true
author:
  - Dell Technologies (@dell)
'''

EXAMPLES = r'''
- name: Check Kafka local-storage prerequisites
  kafka_local_storage_gate:
    persistence_size: "8Gi"
    two_node_opt_in: false
    map_dir: /opt/omnia/k8s_mount/kafka_disk_mapping
    storage_class_exists: true
    nodes: "{{ (labelled_nodes.stdout | from_json)['items'] }}"
  register: kafka_local_storage_gate
'''

RETURN = r'''
topology:
  description: Kafka topology; empty when the gate fails.
  type: dict
  returned: always
warnings_list:
  description: Non-blocking warnings, for example the two-node opt-in warning.
  type: list
  returned: always
errors:
  description: Every failing check.
  type: list
  returned: always
nodes:
  description: Per-node free and required bytes.
  type: list
  returned: always
'''


def main() -> None:
    """Run the Kafka local-storage gate."""
    module = AnsibleModule(
        argument_spec={
            "persistence_size": {"type": "str", "required": True},
            "two_node_opt_in": {"type": "bool", "default": False},
            "map_dir": {"type": "path", "required": True},
            "storage_class": {"type": "str", "default": KAFKA_STORAGE_CLASS},
            "storage_class_exists": {"type": "bool", "required": True},
            "volume_group": {"type": "str", "default": KAFKA_VOLUME_GROUP},
            "nodes": {"type": "list", "elements": "dict", "required": True},
        },
        supports_check_mode=True,
    )
    params = module.params
    map_path = os.path.join(params["map_dir"], MAP_FILE_NAME)
    rows, map_error = load_map(map_path)
    result = evaluate_gate(GateInput(
        persistence_size=params["persistence_size"],
        two_node_opt_in=params["two_node_opt_in"],
        storage_class_exists=params["storage_class_exists"],
        labelled_nodes=params["nodes"],
        map_rows=rows,
        map_error=map_error,
        statuses=collect_statuses(params["map_dir"], rows),
        map_path=map_path,
        storage_class=params["storage_class"],
        volume_group=params["volume_group"],
    ))
    output = {
        "changed": False,
        "topology": result.topology.as_dict() if result.topology else {},
        "warnings_list": result.warnings,
        "errors": result.errors,
        "nodes": result.nodes,
    }
    if not result.passed:
        module.fail_json(
            msg="Kafka local-storage check failed before any KafkaNodePool was "
                "applied:\n- " + "\n- ".join(result.errors),
            **output,
        )
    module.exit_json(**output)


if __name__ == "__main__":
    main()
