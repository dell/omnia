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

"""
Discovery — NFT helpers.

Fault-injection harness that runs the real discovery task files on localhost,
directory snapshots used to prove that nothing changed after a failure, a
secret scanner, and the collector of the compatibility surface.
"""

import hashlib
import os
import re
import shutil
import subprocess
import uuid
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[4]
SRC_DIR = REPO_ROOT / "src" / "discovery"
ROLES = SRC_DIR / "roles"
MODULES = SRC_DIR / "plugins" / "modules"
OME_DISCOVERY_TASKS = ROLES / "ome_discovery" / "tasks"
VENV_BIN = Path("/opt/omnia/venv/bin")


def new_sentinel(label: str) -> str:
    """Return a random value that stands in for a credential, so no secret-like literal is stored."""
    return f"sentinel-{label}-{uuid.uuid4().hex}"


SECRET = new_sentinel("console")
OME_NAME = re.compile(r"(^|[_.\-])ome([_.\-]|$)", re.IGNORECASE)


CONSOLES = [
    pytest.param("ome", "OME", "OMRS", "ome_ip", id="ome"),
    pytest.param("omrs", "OMRS", "OME", "omrs_ip", id="omrs"),
]

GUARD_TASK = [
    {
        "ansible.builtin.include_role": {
            "name": "discovery_common",
            "tasks_from": "check_ome_connectivity.yml",
        }
    }
]


def main_block() -> Dict[str, Any]:
    """Return the real block/rescue of the ome_discovery pipeline."""
    return yaml.safe_load((OME_DISCOVERY_TASKS / "main.yml").read_text("utf-8"))[0]


def absolute_includes(tasks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Make the include_tasks paths of pipeline tasks absolute."""
    for task in tasks:
        if "ansible.builtin.include_tasks" in task:
            task["ansible.builtin.include_tasks"] = str(
                OME_DISCOVERY_TASKS / task["ansible.builtin.include_tasks"]
            )
    return tasks


def pipeline_tail(from_task: str) -> List[Dict[str, Any]]:
    """Return the real pipeline tasks from the named task on, with absolute includes."""
    block = main_block()["block"]
    names = [task["name"] for task in block]
    return absolute_includes(block[names.index(from_task) :])


def pipeline_vars(outputs: Dict[str, Any], mechanism: str, label: str) -> Dict[str, Any]:
    """Play vars of a pipeline run over the given output directory."""
    return {
        "pxe_mapping_output_file": str(outputs["current"]),
        "pxe_mapping_latest_file": str(outputs["link"]),
        "output_project_dir": str(outputs["out"]),
        "discovery_mechanism": mechanism,
        "discovery_console_label": label,
        "discovered_servers": [],
    }


def guarded(tasks, outputs, mechanism: str, label: str):
    """Wrap tasks in the real rescue of the pipeline; return the play and its vars."""
    play = [{"block": tasks, "rescue": absolute_includes(main_block()["rescue"])}]
    return play, pipeline_vars(outputs, mechanism, label)


def status_of(outputs: Dict[str, Any]) -> Dict[str, Any]:
    """Read discovery_status.yml of an output directory."""
    return yaml.safe_load((outputs["out"] / "discovery_status.yml").read_text("utf-8"))


def tool(name: str) -> str:
    """Return the path of a command line tool, or skip the test when absent."""
    found = shutil.which(name) or (str(VENV_BIN / name) if (VENV_BIN / name).exists() else None)
    if not found:
        pytest.skip(f"{name} is not installed")
    return found


def run_tasks(
    workdir: Path,
    play_vars: Dict[str, Any],
    tasks: List[Dict[str, Any]],
    path_prefix: Optional[str] = None,
    verbosity: int = 0,
) -> subprocess.CompletedProcess:
    """Run tasks of the discovery roles on localhost with the given play vars."""
    playbook = workdir / "play.yml"
    playbook.write_text(
        yaml.safe_dump(
            [{"hosts": "localhost", "gather_facts": False, "vars": play_vars, "tasks": tasks}]
        ),
        encoding="utf-8",
    )
    env = dict(os.environ)
    env.update(
        ANSIBLE_ROLES_PATH=str(ROLES),
        ANSIBLE_LIBRARY=str(MODULES),
        ANSIBLE_LOCALHOST_WARNING="False",
        ANSIBLE_NOCOLOR="1",
        ANSIBLE_HOME=str(workdir / ".ansible"),
    )
    if path_prefix:
        env["PATH"] = f"{path_prefix}{os.pathsep}{env['PATH']}"
    return subprocess.run(
        [tool("ansible-playbook"), str(playbook)] + (["-" + "v" * verbosity] if verbosity else []),
        capture_output=True,
        text=True,
        env=env,
        cwd=str(workdir),
        check=False,
    )


def output_of(result: subprocess.CompletedProcess) -> str:
    """Return stdout and stderr of a finished process as one string."""
    return (result.stdout or "") + (result.stderr or "")


def verify(logger, condition: bool, passed: str, failed: str) -> None:
    """Record the outcome in the test log, then assert it so pytest reports the failure."""
    if condition:
        logger.passed(passed)
    else:
        logger.failed(failed)
    assert condition, failed


def snapshot(directory: Path) -> Dict[str, Any]:
    """Return name, content hash, mode and link target of every entry, hidden ones included."""
    state: Dict[str, Any] = {}
    for path in sorted(Path(directory).rglob("*")):
        relative = str(path.relative_to(directory))
        if path.is_symlink():
            state[relative] = ("link", os.readlink(path))
        elif path.is_file():
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            state[relative] = ("file", digest, path.stat().st_mode & 0o7777)
        else:
            state[relative] = ("dir",)
    return state


def files_containing(secret: str, roots: Iterable[Path], extra_text: str = "") -> List[str]:
    """Return every file under the roots, and the extra text, that contains the secret."""
    found = ["<captured output>"] if secret in extra_text else []
    for root in roots:
        for path in Path(root).rglob("*"):
            if path.is_file() and not path.is_symlink() and secret.encode() in path.read_bytes():
                found.append(str(path))
    return found


def _tags_of(node: Any, found: set) -> None:
    """Collect every value of a tags key in a parsed YAML structure."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "tags":
                found.update(value if isinstance(value, list) else [value])
            else:
                _tags_of(value, found)
    elif isinstance(node, list):
        for item in node:
            _tags_of(item, found)


def collect_surface(src_discovery: Path) -> Dict[str, List[str]]:
    """Collect the OME-era surface that an OME-only deployment depends on."""
    root = Path(src_discovery)
    roles = sorted(p.name for p in (root / "roles").iterdir() if p.is_dir())
    playbooks = sorted(str(p.relative_to(root)) for p in (root / "playbooks").rglob("*.yml"))
    tags: set = set()
    for relative in playbooks:
        _tags_of(yaml.safe_load((root / relative).read_text("utf-8")), tags)
    ome_files = sorted(
        str(p.relative_to(root))
        for p in root.rglob("*")
        if p.is_file() and OME_NAME.search(p.name) and "__pycache__" not in p.parts
    )
    input_files = sorted(
        str(p.relative_to(root)) for p in (root / "input").iterdir() if p.is_file()
    )
    return {
        "roles": roles,
        "playbooks": playbooks,
        "tags": sorted(str(tag) for tag in tags),
        "ome_files": ome_files,
        "input_files": input_files,
    }
