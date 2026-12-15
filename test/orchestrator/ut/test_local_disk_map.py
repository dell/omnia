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

"""Approved disk map and status-file contracts (ER-ORCH-011 TC-UT-003)."""

import json
import sys
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SOURCE_PLUGIN_ROOT = REPO_ROOT / "src" / "orchestrator" / "plugins"
if str(SOURCE_PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(SOURCE_PLUGIN_ROOT))

from module_utils.orchestrator_validation.validators import (  # noqa: E402
    local_disk_map,
    storage_config_validator,
)

KUBE_NODE_GROUP = "service_kube_node_x86_64"
CONTROL_PLANE_GROUP = "service_kube_control_plane_x86_64"
NODE_GROUPS = {
    "10.60.0.2": CONTROL_PLANE_GROUP,
    "10.60.0.11": KUBE_NODE_GROUP,
    "10.60.0.13": KUBE_NODE_GROUP,
}
KNOWN_GROUPS = {KUBE_NODE_GROUP, CONTROL_PLANE_GROUP}
LOCAL_STORAGE: list[dict[str, Any]] = [
    {
        "name": "etcd_disk",
        "purpose": "etcd",
        "disk_type": "boss",
        "disk_identity": "serial",
        "functional_group_prefix": ["service_kube_control_plane"],
    },
    {
        "name": "kafka_disk",
        "purpose": "kafka",
        "disk_type": "nvme",
        "disk_identity": "serial",
        "functional_group_prefix": ["service_kube_node"],
        "node_overrides": [{"node": "10.60.0.13", "disk_id": "S4EVNX0R901234"}],
    },
]


def _rows() -> list[dict[str, Any]]:
    return local_disk_map.build_map_rows(LOCAL_STORAGE, NODE_GROUPS, KNOWN_GROUPS)


def _by_node(rows: list[dict[str, Any]]) -> dict[tuple[str, str], dict[str, Any]]:
    return {(row["node"], row["entry"]): row for row in rows}


def test_rows_are_built_from_the_declaration_without_row_state():
    """ORCH_UT_402: One row per node and entry, with the override disk_id and no status."""
    rows = _by_node(_rows())

    assert set(rows) == {
        ("10.60.0.2", "etcd_disk"),
        ("10.60.0.11", "kafka_disk"),
        ("10.60.0.13", "kafka_disk"),
    }
    assert rows[("10.60.0.13", "kafka_disk")]["disk_id"] == "S4EVNX0R901234"
    assert rows[("10.60.0.11", "kafka_disk")]["disk_id"] == ""
    assert rows[("10.60.0.2", "etcd_disk")]["disk_type"] == "boss"
    assert all("status" not in row for row in rows.values())


def test_written_map_returns_the_row_for_a_node(tmp_path):
    """ORCH_UT_403: A valid map returns the rows of the requested node."""
    path = local_disk_map.write_approved_map(
        str(tmp_path / "local_disk_mapping"), LOCAL_STORAGE, NODE_GROUPS, KNOWN_GROUPS
    )

    rows = local_disk_map.load_node_rows(path, "10.60.0.13")

    assert [row["entry"] for row in rows] == ["kafka_disk"]
    assert rows[0]["disk_id"] == "S4EVNX0R901234"
    assert "rows" in json.loads(Path(path).read_text(encoding="utf-8"))


def test_edited_rows_are_accepted_after_disk_replacement(tmp_path):
    """ORCH_UT_404: A map with edited rows is accepted (disk replacement support)."""
    path = local_disk_map.write_approved_map(
        str(tmp_path), LOCAL_STORAGE, NODE_GROUPS, KNOWN_GROUPS
    )
    document = json.loads(Path(path).read_text(encoding="utf-8"))
    document["rows"][-1]["disk_id"] = "REPLACEMENT_DISK"
    Path(path).write_text(json.dumps(document), encoding="utf-8")

    rows = local_disk_map.load_node_rows(path, "10.60.0.13")
    assert rows[0]["disk_id"] == "REPLACEMENT_DISK"


def test_node_missing_from_the_map_is_reported_by_name(tmp_path):
    """ORCH_UT_405: A node with no row fails and the message names the node."""
    path = local_disk_map.write_approved_map(
        str(tmp_path), LOCAL_STORAGE, NODE_GROUPS, KNOWN_GROUPS
    )

    with pytest.raises(ValueError, match="10.60.0.99"):
        local_disk_map.load_node_rows(path, "10.60.0.99")


def test_map_directory_follows_the_nfs_k8s_mount_point():
    """ORCH_UT_406: The map folder is local_disk_mapping under the nfs_k8s mount point."""
    storage = {"mounts": [{"name": "nfs_k8s", "mount_point": "/srv/k8s_share"}]}

    assert local_disk_map.resolve_map_dir(storage) == "/srv/k8s_share/local_disk_mapping"
    with pytest.raises(ValueError):
        local_disk_map.resolve_map_dir({"mounts": []})


def test_status_files_are_written_per_node_and_listed(tmp_path):
    """ORCH_UT_407: Each node owns one status file and the view lists every file."""
    local_disk_map.write_node_status(str(tmp_path), "10.60.0.11", "kafka_disk", "kafka", "ok", "", "")
    local_disk_map.write_node_status(
        str(tmp_path), "10.60.0.13", "kafka_disk", "kafka", "failed", "disk not found", "fix the disk"
    )

    view = {record["node"]: record for record in local_disk_map.read_status_view(str(tmp_path))}

    assert sorted(path.name for path in tmp_path.glob("status-*.json")) == [
        "status-10.60.0.11.json",
        "status-10.60.0.13.json",
    ]
    assert view["10.60.0.11"]["result"] == "ok"
    assert view["10.60.0.13"]["result"] == "failed"
    assert view["10.60.0.13"]["reason"] == "disk not found"
    assert view["10.60.0.13"]["action"] == "fix the disk"


def test_disabled_overrides_expand_ranges_into_disabled_rows():
    """ORCH_UT_479: enabled false (one IP or a range) gives rows with enabled false; others are unchanged."""
    node_groups = {f"10.60.0.{last}": KUBE_NODE_GROUP for last in (11, 13, 20, 21, 30)}
    local_storage = [{
        "name": "kafka_disk", "purpose": "kafka", "disk_type": "nvme", "disk_identity": "serial",
        "functional_group_prefix": ["service_kube_node"],
        "node_overrides": [
            {"node": "10.60.0.13", "disk_id": "S4EVNX0R901234"},
            {"node": "10.60.0.20-10.60.0.25", "enabled": False},
            {"node": "10.60.0.30", "enabled": False},
        ],
    }]

    rows = {row["node"]: row for row in local_disk_map.build_map_rows(local_storage, node_groups, KNOWN_GROUPS)}

    assert {node for node, row in rows.items() if row.get("enabled") is False} == {
        "10.60.0.20", "10.60.0.21", "10.60.0.30",
    }
    assert "enabled" not in rows["10.60.0.11"]
    assert rows["10.60.0.13"]["disk_id"] == "S4EVNX0R901234"
    assert "enabled" not in rows["10.60.0.13"]


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("10.60.0.5", None),
        ("10.60.0.5-10.60.0.5", (0x0A3C0005, 0x0A3C0005)),
        ("10.60.0.250-10.60.1.10", (0x0A3C00FA, 0x0A3C010A)),
    ],
)
def test_node_range_parsing(value, expected):
    """ORCH_UT_480: One IP is not a range; start-end ranges parse, including across a /24."""
    assert local_disk_map.parse_node_range(value) == expected


@pytest.mark.parametrize(
    "value", ["10.60.0.9-10.60.0.1", "10.60.0.1-10.60.1.1", "10.60.0.x-10.60.0.9", "a-b"],
    ids=["reversed", "too-large", "not-ip", "names"],
)
def test_bad_node_range_is_rejected(value):
    """ORCH_UT_481: Reversed, oversized (>256) and non-IP ranges are refused."""
    with pytest.raises(ValueError):
        local_disk_map.parse_node_range(value)


def test_build_map_rows_includes_slot_and_target_id():
    """ORCH_UT_521: Map rows include slot and target_id from node_overrides."""
    local_storage = [
        {
            "name": "kafka_disk",
            "purpose": "kafka",
            "disk_type": "ssd",
            "volume_group": "omnia-kafka-vg",
            "functional_group_prefix": ["service_kube_node"],
            "node_overrides": [
                {"node": "10.60.0.11", "slot": 8, "target_id": 0},
                {"node": "10.60.0.13", "slot": 2, "target_id": 0},
            ],
        }
    ]
    rows = local_disk_map.build_map_rows(local_storage, NODE_GROUPS, KNOWN_GROUPS)
    by_node = {(r["node"], r["entry"]): r for r in rows}

    row_11 = by_node[("10.60.0.11", "kafka_disk")]
    assert row_11["slot"] == 8
    assert row_11["target_id"] == 0

    row_13 = by_node[("10.60.0.13", "kafka_disk")]
    assert row_13["slot"] == 2
    assert row_13["target_id"] == 0


def test_build_map_rows_defaults_target_id_to_zero_when_omitted():
    """ORCH_UT_522: When slot is specified without target_id, target_id defaults to 0."""
    local_storage = [
        {
            "name": "kafka_disk",
            "purpose": "kafka",
            "disk_type": "ssd",
            "volume_group": "omnia-kafka-vg",
            "functional_group_prefix": ["service_kube_node"],
            "node_overrides": [
                {"node": "10.60.0.11", "slot": 8}
            ],
        }
    ]
    rows = local_disk_map.build_map_rows(local_storage, NODE_GROUPS, KNOWN_GROUPS)
    row_11 = next(r for r in rows if r["node"] == "10.60.0.11")
    assert row_11["slot"] == 8
    assert row_11["target_id"] == 0


def test_disabled_node_override_rejects_slot_and_target_id():
    """ORCH_UT_523: A node_overrides entry with enabled: false rejects slot and target_id."""
    invalid_storage = {
        "local_storage": [
            {
                "name": "kafka_disk",
                "purpose": "kafka",
                "disk_type": "ssd",
                "volume_group": "omnia-kafka-vg",
                "functional_group_prefix": ["service_kube_node"],
                "node_overrides": [
                    {"node": "10.60.0.11", "enabled": False, "slot": 8}
                ],
            }
        ],
        "mounts": [{"name": "nfs_k8s", "mount_point": "/opt/omnia/k8s_mount"}],
    }
    errors = storage_config_validator.validate(invalid_storage, {}, {}, "/tmp")
    assert any("specifies slot or target_id with enabled: false" in err for err in errors)


def test_build_map_rows_computes_equal_percentage_split_for_extra_mounts():
    """ORCH_UT_524: Multiple extra mounts without percentages are split equally with etcd."""
    local_storage = [
        {
            "name": "etcd_disk",
            "purpose": "etcd",
            "disk_type": "boss",
            "fs_type": "ext4",
            "functional_group_prefix": ["service_kube_control_plane"],
            "extra_mounts": [
                {"mount_point": "/mnt/extra1"},
                {"mount_point": "/mnt/extra2"},
            ],
        }
    ]
    rows = local_disk_map.build_map_rows(local_storage, NODE_GROUPS, KNOWN_GROUPS)
    row = next(r for r in rows if r["node"] == "10.60.0.2")
    assert row["etcd_percentage"] == 34
    assert len(row["extra_mounts"]) == 2
    assert row["extra_mounts"][0]["percentage"] == 33
    assert row["extra_mounts"][1]["percentage"] == 33
    assert row["extra_mounts"][0]["fs_type"] == "ext4"


def test_build_map_rows_honors_explicit_percentages_for_extra_mounts():
    """ORCH_UT_525: Explicit percentages on extra mounts subtract from etcd 100% share."""
    local_storage = [
        {
            "name": "etcd_disk",
            "purpose": "etcd",
            "disk_type": "boss",
            "fs_type": "xfs",
            "functional_group_prefix": ["service_kube_control_plane"],
            "extra_mounts": [
                {
                    "name": "extra_lv1",
                    "mount_point": "/mnt/extra1",
                    "percentage": 20,
                },
                {
                    "name": "extra_lv2",
                    "mount_point": "/mnt/extra2",
                    "percentage": 30,
                    "fs_type": "ext4",
                },
            ],
        }
    ]
    rows = local_disk_map.build_map_rows(local_storage, NODE_GROUPS, KNOWN_GROUPS)
    row = next(r for r in rows if r["node"] == "10.60.0.2")
    assert row["etcd_percentage"] == 50
    assert row["extra_mounts"][0]["percentage"] == 20
    assert row["extra_mounts"][0]["fs_type"] == "xfs"
    assert row["extra_mounts"][1]["percentage"] == 30
    assert row["extra_mounts"][1]["fs_type"] == "ext4"


def test_storage_validator_rejects_mixed_percentages_and_duplicate_names():
    """ORCH_UT_526: Validator enforces all-or-nothing percentages and unique extra mount names."""
    mixed_config = {
        "local_storage": [
            {
                "name": "etcd_disk",
                "purpose": "etcd",
                "functional_group_prefix": ["service_kube_control_plane"],
                "disk_type": "boss",
                "fs_type": "ext4",
                "mount_options": "noatime",
                "extra_mounts": [
                    {"name": "extra_lv1", "mount_point": "/mnt/scratch", "percentage": 30},
                    {"name": "extra_lv2", "mount_point": "/opt/logs"},
                ],
            }
        ],
        "mounts": [{"name": "nfs_k8s", "mount_point": "/opt/omnia/k8s_mount"}],
    }
    errors = storage_config_validator.validate(mixed_config, {}, {}, "/tmp")
    assert any("either all extra_mounts must specify a percentage" in err for err in errors)

    dup_name_config = {
        "local_storage": [
            {
                "name": "etcd_disk",
                "purpose": "etcd",
                "functional_group_prefix": ["service_kube_control_plane"],
                "disk_type": "boss",
                "fs_type": "ext4",
                "mount_options": "noatime",
                "extra_mounts": [
                    {"name": "extra_lv1", "mount_point": "/mnt/scratch", "percentage": 30},
                    {"name": "extra_lv1", "mount_point": "/opt/logs", "percentage": 30},
                ],
            }
        ],
        "mounts": [{"name": "nfs_k8s", "mount_point": "/opt/omnia/k8s_mount"}],
    }
    dup_errors = storage_config_validator.validate(dup_name_config, {}, {}, "/tmp")
    assert any("Duplicate name 'extra_lv1'" in err for err in dup_errors)

