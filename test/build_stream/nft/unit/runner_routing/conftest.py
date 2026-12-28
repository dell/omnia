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

"""Fixtures for the ER-BSM-005 Runner routing and OIM Runner unit tests.

The collection's ``module_utils`` are exposed under their Ansible import names
(``ansible.module_utils.external_gitlab`` and ``...input_validation``) for the
duration of one test, so production code is imported exactly as Ansible does.
"""

import importlib
import importlib.util
import sys
import types
from pathlib import Path

import pytest
import yaml

SRC = Path(__file__).resolve().parents[5] / "src" / "build_stream"
PLUGINS = SRC / "plugins"
ROLES = SRC / "roles"
CI_DIR = ROLES / "hosted_gitlab" / "files"
PACKAGES = {
    "ansible.module_utils.external_gitlab": PLUGINS / "module_utils" / "external_gitlab",
    "ansible.module_utils.input_validation": PLUGINS / "module_utils" / "input_validation",
}


class _Loader:
    """Import production module_utils and Ansible modules from the source tree."""

    @staticmethod
    def util(name):
        """Return ansible.module_utils.external_gitlab.<name>."""
        return importlib.import_module(f"ansible.module_utils.external_gitlab.{name}")

    @staticmethod
    def module(name):
        """Load plugins/modules/<name>.py under a private name."""
        spec = importlib.util.spec_from_file_location(
            f"bsm005_{name}", PLUGINS / "modules" / f"{name}.py"
        )
        loaded = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(loaded)
        return loaded


@pytest.fixture(name="bs")
def fixture_bs(monkeypatch):
    """Expose the collection packages and remove every imported submodule afterwards."""
    for name, path in PACKAGES.items():
        package = types.ModuleType(name)
        package.__path__ = [str(path)]
        monkeypatch.setitem(sys.modules, name, package)
    yield _Loader()
    for key in [k for k in sys.modules if k.startswith(tuple(PACKAGES))]:
        sys.modules.pop(key, None)


def load_tasks(role, name):
    """Return the parsed task list of roles/<role>/tasks/<name>."""
    return yaml.safe_load((ROLES / role / "tasks" / name).read_text(encoding="utf-8"))


def task_names(tasks):
    """Flatten task names, including tasks nested in blocks."""
    names = []
    for task in tasks or []:
        names.append(task.get("name", ""))
        for key in ("block", "rescue", "always"):
            names.extend(task_names(task.get(key)))
    return names
