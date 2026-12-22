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

"""Shared helpers for the node-service dual-stack tests (ER-ORCH-013 FR-6.1 to FR-6.4).

Templates and expressions are rendered with plain Jinja2 (``trim_blocks`` as
Ansible does); task files are run with ``ansible-playbook`` against localhost
with only the tasks under test, so nothing on the host is changed.
"""

import json
import os
import shutil
import subprocess
from pathlib import Path

import jinja2
import yaml

ORCHESTRATOR = Path(__file__).resolve().parents[3] / "src" / "orchestrator"
ROLES = ORCHESTRATOR / "roles"
HAS_ANSIBLE = shutil.which("ansible-playbook") is not None
HAS_OPENSSL = shutil.which("openssl") is not None


def _to_bool(value):
    """Mimic Ansible's bool filter for the values the templates use."""
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("1", "true", "yes", "on")


def _env():
    env = jinja2.Environment(trim_blocks=True)  # nosec B701 - text templates, not HTML
    env.filters["bool"] = _to_bool
    env.filters["to_json"] = json.dumps
    return env


def load_yaml(path):
    """Load a YAML file."""
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def find_task(tasks, name):
    """Return the task called ``name``, searching blocks and rescues."""
    for task in tasks:
        if task.get("name") == name:
            return task
        for key in ("block", "rescue", "always"):
            if key in task:
                found = find_task(task[key], name)
                if found:
                    return found
    return None


def find_values(obj, key):
    """Return every value stored under ``key`` anywhere in a loaded YAML structure."""
    found = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == key:
                found.append(v)
            found.extend(find_values(v, key))
    elif isinstance(obj, list):
        for item in obj:
            found.extend(find_values(item, key))
    return found


def render_text(text, **context):
    """Render Jinja2 text."""
    return _env().from_string(text).render(**context)


def render_file(path, **context):
    """Render a template file."""
    return render_text(Path(path).read_text(encoding="utf-8"), **context)


def evaluate(expression, **context):
    """Evaluate a ``{{ ... }}`` expression taken from a task and return the string."""
    return render_text(expression, **context).strip()


def run_tasks(tmp_path, tasks, variables, outputs=(), env=None, role_vars=None):
    """Run ``tasks`` on localhost and return (result, values of ``outputs``)."""
    out_file = tmp_path / "out.json"
    play_tasks = list(tasks)
    if outputs:
        content = (
            "{{ {" + ", ".join(f"'{o}': {o} | default(None)" for o in outputs) + "} | to_json }}"
        )
        play_tasks.append({"ansible.builtin.copy": {"content": content, "dest": str(out_file)}})
    play = {"hosts": "localhost", "gather_facts": False, "tasks": play_tasks}
    if role_vars:
        play["vars_files"] = [str(role_vars)]
    playbook = tmp_path / "play.yml"
    playbook.write_text(yaml.safe_dump([play]), encoding="utf-8")
    extra = tmp_path / "extra.json"
    extra.write_text(json.dumps(variables), encoding="utf-8")
    result = subprocess.run(
        ["ansible-playbook", "-i", "localhost,", "-c", "local", str(playbook), "-e", f"@{extra}"],
        capture_output=True,
        text=True,
        timeout=240,
        check=False,
        env={**os.environ, **(env or {})},
    )
    values = json.loads(out_file.read_text(encoding="utf-8")) if out_file.exists() else {}
    return result, values
