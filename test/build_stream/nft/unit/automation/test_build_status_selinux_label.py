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

"""Contract: the build_status.yml files of Image Build Manager are readable by the API container.

The Build Stream API container (``container_t``) reads the composite-id ``build_status.yml`` of a
build to register its images (result poller). Ansible writes a template through a temporary file
and moves it into place, so the file keeps ``default_t`` instead of the ``container_file_t`` of
its directory and SELinux denies the read ("build_status.yml could not be read",
``BUILD_STATUS_MISSING``). Every task that writes a build_status file must set the type.
"""

from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.unit

TASKS = (Path(__file__).parents[5] / "src" / "image_build_manager" / "roles" / "build_os_images"
         / "tasks" / "write_build_status.yml")


def _status_writers():
    tasks = yaml.safe_load(TASKS.read_text(encoding="utf-8"))
    return [(task["name"], task["ansible.builtin.template"]) for task in tasks
            if "ansible.builtin.template" in task
            and "build_status" in str(task["ansible.builtin.template"].get("dest", ""))]


def test_every_build_status_file_is_written_with_the_container_file_type():
    """GIVEN the tasks that write build_status files THEN each sets setype container_file_t."""
    writers = _status_writers()
    assert len(writers) == 3
    missing = [name for name, spec in writers if spec.get("setype") != "container_file_t"]
    assert not missing, f"unreadable by the Build Stream API container (SELinux): {missing}"


def test_the_files_stay_world_readable_but_not_writable():
    """GIVEN the same tasks THEN the file mode is unchanged (0644)."""
    assert {spec["mode"] for _, spec in _status_writers()} == {"0644"}
