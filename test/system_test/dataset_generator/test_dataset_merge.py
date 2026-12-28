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

"""What an empty value of user_inputs.yml does to the shipped file, per kind of key."""

import pytest

from dataset_generator.dataset_edit import EditError, dump_yaml, load_yaml
from dataset_generator.dataset_merge import merge_yaml

FILE = """---
discovery_mechanism: "ome"
ome_ip: "10.0.0.1"
gitlab_runner_tags: []
build_timeout: 7200
force_rebuild: false
mounts:
  - name: "nfs_slurm"
    source: "10.0.0.2:/share"
    mnt_opts: "nosuid,rw"
  - name: "nfs_k8s"
    source: "10.0.0.3:/share"
    mount_params: "powerscale_nfs"
"""


def _merged(wanted):
    """Return the file after merging ``wanted`` into it, and the changes."""
    document = load_yaml(FILE)
    changes = []
    merge_yaml(document, wanted, changes, "file.yml")
    return load_yaml(dump_yaml(document)), changes


def test_empty_keeps_a_choice():
    """A choice the product rejects empty keeps the shipped value (KEEP_WHEN_EMPTY)."""
    document, changes = _merged({"discovery_mechanism": ""})
    assert document["discovery_mechanism"] == "ome" and not changes


def test_a_choice_is_still_written_when_given():
    """The user changes the choice by filling it."""
    document, _ = _merged({"discovery_mechanism": "magellan"})
    assert document["discovery_mechanism"] == "magellan"


def test_empty_clears_a_plain_value():
    """An ordinary text key is cleared, so a value removed from user_inputs.yml is removed."""
    document, _ = _merged({"ome_ip": ""})
    assert document["ome_ip"] == ""


@pytest.mark.parametrize("key,value", [("build_timeout", 7200), ("force_rebuild", False),
                                       ("gitlab_runner_tags", [])])
def test_empty_leaves_a_number_a_boolean_and_an_empty_list(key, value):
    """An empty value never changes a number, a boolean or an already empty list."""
    document, changes = _merged({key: ""})
    assert document[key] == value and not changes


def test_a_mount_option_is_added_to_an_entry_that_has_none():
    """mnt_opts and mount_params are written whether the entry has the key or not."""
    document, _ = _merged({"mounts": [{"name": "nfs_k8s", "mnt_opts": "nosuid,rw,hard"}]})
    assert document["mounts"][1]["mnt_opts"] == "nosuid,rw,hard"


def test_an_empty_mount_option_removes_it():
    """An empty mnt_opts / mount_params removes the key, so the other setting applies."""
    document, _ = _merged({"mounts": [{"name": "nfs_slurm", "mnt_opts": ""},
                                      {"name": "nfs_k8s", "mount_params": ""}]})
    assert "mnt_opts" not in document["mounts"][0]
    assert "mount_params" not in document["mounts"][1]


def test_an_empty_mount_option_the_entry_does_not_have_is_no_error():
    """A dataset that leaves both empty is merged into either shipped entry."""
    document, changes = _merged({"mounts": [{"name": "nfs_slurm", "mount_params": ""},
                                            {"name": "nfs_k8s", "mnt_opts": ""}]})
    assert "mount_params" not in document["mounts"][0] and not changes


def test_a_removed_key_says_what_replaces_it():
    """A key Omnia removed is named with its replacement, not only "not a key of this file"."""
    with pytest.raises(EditError) as error:
        _merged({"etcd_on_local_disk": True})
    assert "local_storage" in str(error.value) and "purpose: etcd" in str(error.value)


def test_an_unknown_key_is_still_an_error():
    """A typo is caught (the model mirrors the shipped file)."""
    with pytest.raises(EditError) as error:
        _merged({"ome_ipp": "10.0.0.1"})
    assert "'ome_ipp' is not a key of this file" in str(error.value)
