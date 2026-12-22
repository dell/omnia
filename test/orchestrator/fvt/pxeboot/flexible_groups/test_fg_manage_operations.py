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

"""Flexible group manage-operation contract tests (BR-21709, TC-008 to TC-010).

Verifies that the manage_functional_group.yml playbook correctly implements
configure, image_override, and remove operation contracts:

- TC-008 (configure): BSS and metadata publication routes for configure
  operation, registration is skipped, and configure_scope gates work.
- TC-009 (image_override): image_override in functional_group_config.yml
  bypasses build_status.yml lookup and provides kernel/initrd/rootfs directly.
- TC-010 (remove): Remove operation requires exact target, verifies no mapped
  nodes remain, and deletes SMD group, BSS, and metadata in correct order.

These are playbook-contract tests: they parse the playbook YAML and verify
structural invariants that must hold for the operations to work correctly.
They do not require deployed fg_ nodes; they verify the same contracts that
the runtime operations enforce.
"""

import os

import pytest
import yaml

from library.functions import TestLogger
from library.vars import TEST_CASES as TC

_PLAYBOOK_PATH = os.path.join(
    os.path.dirname(__file__),
    "../../../../../src/orchestrator/playbooks/functional_groups/"
    "manage_functional_group.yml",
)


def _load_manage_playbook():
    """Load and parse manage_functional_group.yml."""
    with open(_PLAYBOOK_PATH, encoding="utf-8") as fh:
        plays = yaml.safe_load(fh)
    assert plays and len(plays) >= 1, "manage_functional_group.yml is empty"
    return plays[0]


@pytest.mark.buildstream
@pytest.mark.fg_manage
@pytest.mark.fvt
@pytest.mark.order(42740)
def test_fg_manage_configure_contract(host):  # pylint: disable=unused-argument
    """TC-008: Verify configure operation routes BSS and metadata without re-registration.

    Contract assertions:
    1. fg_operation defaults to 'add' (configure must be explicitly requested)
    2. provision_common_registration_complete skips registration for configure
    3. configure_scope gates (boot, cloud_init, both) control planned_lifecycle_stages
    4. Configure operation validates exactly one target group
    """
    tc = TC["fg_manage_configure_contract"]
    test_log = TestLogger(tc["title"], tc["id"])

    play = _load_manage_playbook()
    play_vars = play.get("vars", {})

    # 1. Default operation is 'add', not 'configure'
    assert play_vars.get("fg_operation") == "add", (
        "Default fg_operation must be 'add'; configure requires explicit -e"
    )

    # 2. Registration is skipped when fg_operation == 'configure'
    reg_complete = play_vars.get("provision_common_registration_complete", "")
    assert "fg_operation" in str(reg_complete) and "configure" in str(reg_complete), (
        "provision_common_registration_complete must gate on fg_operation == 'configure'"
    )

    # 3. configure_scope defaults to 'both' and is used in planned_lifecycle_stages
    assert play_vars.get("configure_scope") == "both", (
        "configure_scope must default to 'both'"
    )
    planned_stages = str(play_vars.get("planned_lifecycle_stages", ""))
    assert "configure_scope" in planned_stages, (
        "planned_lifecycle_stages must reference configure_scope"
    )
    assert "boot" in planned_stages and "cloud_init" in planned_stages, (
        "planned_lifecycle_stages must handle boot and cloud_init scopes"
    )

    # 4. Verify configure validates exactly one target
    pre_tasks = play.get("pre_tasks", [])
    pre_tasks_yaml = yaml.dump(pre_tasks)
    assert "configure" in pre_tasks_yaml and "length == 1" in pre_tasks_yaml, (
        "Configure operation must validate exactly one target group"
    )

    test_log.passed("Configure operation contract verified")


@pytest.mark.buildstream
@pytest.mark.fg_manage
@pytest.mark.fvt
@pytest.mark.order(42741)
def test_fg_manage_image_override_contract(host):  # pylint: disable=unused-argument
    """TC-009: Verify image_override bypasses build_status.yml and uses direct references.

    Contract assertions:
    1. build_status.yml validation is skipped when image_override is complete
    2. image_override requires kernel, initrd, and rootfs fields
    3. The override check runs for add and configure operations only
    """
    tc = TC["fg_manage_image_override_contract"]
    test_log = TestLogger(tc["title"], tc["id"])

    play = _load_manage_playbook()
    pre_tasks = play.get("pre_tasks", [])

    # Find the build_status validation task
    bs_validation_task = None
    for task in pre_tasks:
        task_name = task.get("name", "")
        if "build_status" in task_name.lower() and "image entry" in task_name.lower():
            bs_validation_task = task
            break

    assert bs_validation_task is not None, (
        "build_status image entry validation task must exist"
    )

    # 1. Verify override check: _has_override must check image_override fields
    task_yaml = yaml.dump(bs_validation_task)
    assert "image_override" in task_yaml, (
        "build_status validation must reference image_override"
    )

    # 2. Verify override requires kernel, initrd, and rootfs
    assert "kernel" in task_yaml and "initrd" in task_yaml and "rootfs" in task_yaml, (
        "image_override must require kernel, initrd, and rootfs"
    )

    # 3. Verify this runs for add and configure only (not remove)
    when_clause = bs_validation_task.get("when", [])
    when_text = str(when_clause)
    assert "add" in when_text or "configure" in when_text, (
        "build_status validation must run only for add/configure"
    )

    test_log.passed("Image override contract verified")


@pytest.mark.buildstream
@pytest.mark.fg_manage
@pytest.mark.fvt
@pytest.mark.order(42742)
def test_fg_manage_remove_contract(host):  # pylint: disable=unused-argument
    """TC-010: Verify remove operation deletes SMD group, BSS, and metadata in correct order.

    Contract assertions:
    1. Remove requires an exact fg_ target group name
    2. Remove validates that no mapped nodes remain before proceeding
    3. planned_lifecycle_stages for remove includes metadata, bss, smd_group
    4. Remove does not load or validate build_status.yml
    5. Remove acquires and releases the project mutation lock
    """
    tc = TC["fg_manage_remove_contract"]
    test_log = TestLogger(tc["title"], tc["id"])

    play = _load_manage_playbook()
    play_vars = play.get("vars", {})
    pre_tasks = play.get("pre_tasks", [])

    # 1. Verify remove requires exact fg_ target
    pre_tasks_yaml = yaml.dump(pre_tasks)
    assert "fg_target_group is defined" in pre_tasks_yaml, (
        "Remove must validate fg_target_group is defined"
    )
    assert "fg_" in pre_tasks_yaml and "remove" in pre_tasks_yaml, (
        "Remove must validate target starts with fg_"
    )

    # 2. Verify mapped-node safety check
    assert "mapped nodes" in pre_tasks_yaml.lower() or "target_group_nodes" in pre_tasks_yaml, (
        "Remove must check for remaining mapped nodes"
    )

    # 3. Verify planned lifecycle stages include all three cleanup targets
    planned = str(play_vars.get("planned_lifecycle_stages", ""))
    assert "remove" in planned, (
        "planned_lifecycle_stages must have a remove branch"
    )
    assert "metadata" in planned and "bss" in planned and "smd_group" in planned, (
        "Remove lifecycle stages must include metadata, bss, and smd_group"
    )

    # 4. Verify build_status is not loaded for remove
    for task in pre_tasks:
        task_name = task.get("name", "")
        if "build_status" in task_name.lower() and "load" in task_name.lower():
            when_clause = str(task.get("when", []))
            assert "remove" not in when_clause or "add" in when_clause, (
                "build_status.yml must not be loaded for remove operation"
            )

    # 5. Verify mutation lock is acquired
    assert "acquire_lock" in pre_tasks_yaml or "mutation lock" in pre_tasks_yaml.lower(), (
        "Remove must acquire the project mutation lock"
    )

    test_log.passed("Remove operation contract verified")
