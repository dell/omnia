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

"""Run build_os_images task files on the OIM against a disposable fixture (FVT helper).

The helper builds a one-task playbook that loads the role variables and includes a role
task file, so the real packaging and cleanup tasks run against the local registry. Each
run uses a unique repository under ``zz-fvt-lab/`` that the caller removes afterwards.
"""

import json
import os
import secrets
import subprocess
import tempfile
from pathlib import Path
from typing import Dict, List, Union

import yaml

REPO_ROOT = Path(__file__).resolve().parents[4]
IBM = REPO_ROOT / "src/image_build_manager"
ROLE = IBM / "roles/build_os_images"
REGCTL = "/usr/local/bin/regctl"
LOCAL = os.environ.get("OMNIA_LOCAL_REGISTRY", "localhost:5000")
SOURCE = os.environ.get("OMNIA_PROVENANCE_SOURCE", "oim/rhel-x86_64-base-imgth")
GROUP = "login_fvt"


def regctl(*args: str, check: bool = True) -> str:
    """Run regctl against the local registry and return stdout."""
    result = subprocess.run([REGCTL, *args], capture_output=True, text=True, check=False)
    if check and result.returncode != 0:
        raise RuntimeError(f"regctl {' '.join(args[:2])} failed: {result.stderr.strip()[:200]}")
    return result.stdout.strip()


def lab_skip_reason() -> str:
    """Return why the registry lab tests cannot run, or an empty string.

    They copy a source image inside the local registry with regctl, so regctl
    must reach the registry and the source image must be in it.
    """
    try:
        result = subprocess.run(
            [REGCTL, "image", "digest", f"{LOCAL}/{SOURCE}:10.2"],
            capture_output=True, text=True, check=False,
        )
    except OSError:
        result = None
    if result is not None and result.returncode == 0:
        return ""
    return (
        f"local registry {LOCAL} is not reachable through regctl, or source image "
        f"{SOURCE}:10.2 is not in it"
    )


def new_run() -> Dict[str, str]:
    """Create the fixture image of one functional group and return its names."""
    host_name = f"zz-fvt-lab/{secrets.token_hex(4)}"
    repo = f"{host_name}/rhel-{GROUP}-imgth"
    regctl("image", "copy", f"{LOCAL}/{SOURCE}:10.2", f"{LOCAL}/{repo}:10.2")
    return {"host_name": host_name, "repo": repo, "ref": f"{LOCAL}/{repo}"}


def tags(repo: str) -> List[str]:
    """Return the tags of a local repository."""
    return regctl("tag", "ls", f"{LOCAL}/{repo}", check=False).split()


def remove_run(repo: str) -> None:
    """Delete every manifest of the disposable repository by digest."""
    seen = set()
    for tag in tags(repo):
        value = regctl("image", "digest", f"{LOCAL}/{repo}:{tag}", check=False)
        if value and value not in seen:
            seen.add(value)
            regctl("manifest", "delete", f"{LOCAL}/{repo}@{value}", check=False)


def run_tasks(task_files: Union[str, List[str]], run: Dict[str, str], extra: Dict[str, object], workdir: Path) -> Dict[str, object]:
    """Run a role task file and return the return code, output and recorded results."""
    results = workdir / "results.json"
    variables = {
        "build_arch": "x86_64", "host_name": run["host_name"], "registry_host": LOCAL.split(":")[0],
        "compute_images_dict": {GROUP: {"os_version": "10.2"}}, "omnia_suffix": "", "compute_image_suffix": "",
        "rhel_tag": "10.2", "_pkg_source": "config", "_catalog_image_group_id": "",
        "_job_id": "fvt-lab", "omnia_version": "2.3.0.0", "input_project_dir": str(workdir),
        "shared_path": str(workdir), "_ibm_run_id": "fvt" + secrets.token_hex(4), **extra,
    }
    playbook = [{
        "hosts": "localhost", "connection": "local", "gather_facts": False,
        "vars_files": [str(ROLE / "vars/main.yml")],
        "tasks": [
            *[{"ansible.builtin.include_tasks": str(ROLE / "tasks" / name)}
              for name in ([task_files] if isinstance(task_files, str) else task_files)],
            {"ansible.builtin.copy": {"content": "{{ oci_publish_results | default({}) | to_json }}", "dest": str(results)}},
        ],
    }]
    path = workdir / "play.yml"
    (workdir / "vars.json").write_text(json.dumps(variables), encoding="utf-8")
    path.write_text(yaml.safe_dump(playbook), encoding="utf-8")
    env = {**os.environ, "ANSIBLE_LIBRARY": str(IBM / "plugins/modules"),
           "ANSIBLE_MODULE_UTILS": str(IBM / "plugins/module_utils"), "ANSIBLE_NOCOLOR": "1",
           "ANSIBLE_LOCALHOST_WARNING": "False", "ANSIBLE_INVENTORY_UNPARSED_WARNING": "False",
           "https_proxy": "http://127.0.0.1:9", "HTTPS_PROXY": "http://127.0.0.1:9"}
    proc = subprocess.run(["ansible-playbook", str(path), "-e", f"@{workdir / 'vars.json'}"], capture_output=True,
                          text=True, check=False, env=env, cwd=str(workdir))
    recorded = json.loads(results.read_text(encoding="utf-8")) if results.exists() else {}
    return {"rc": proc.returncode, "output": proc.stdout + proc.stderr, "results": recorded}


def workdir() -> Path:
    """Return a private working directory."""
    return Path(tempfile.mkdtemp(prefix="fvt_lab_"))
