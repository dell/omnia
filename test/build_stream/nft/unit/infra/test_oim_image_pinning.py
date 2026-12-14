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

"""BuildStream OIM images (omnia_build_stream, postgres, GitLab runner) use tag+digest.

The real tasks run under ansible-playbook with a fake ``podman`` that records
its arguments, so the check -> pull -> re-tag order is verified as executed.
"""

from __future__ import annotations

import os
import re
import stat
import subprocess
from pathlib import Path

import jinja2
import pytest
import yaml

_ROLES = Path(__file__).resolve().parents[5] / "src" / "build_stream" / "roles"
DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
D1 = "sha256:" + "1" * 64


def _load(path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _find(tasks, name):
    for task in tasks:
        if task.get("name") == name:
            return task
        for key in ("block", "rescue", "always"):
            found = _find(task.get(key, []), name) if task.get(key) else None
            if found:
                return found
    return None


def _run(tmp_path, tasks, variables, present=()):
    """Run tasks with a fake podman; return (podman calls, ansible stdout)."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "podman.log"
    present_file = tmp_path / "present"
    present_file.write_text("\n".join(present) + "\n", encoding="utf-8")
    fake = bin_dir / "podman"
    fake.write_text(
        "#!/bin/bash\n"
        f"echo \"$*\" >> {log}\n"
        "if [ \"$1 $2\" = \"image exists\" ]; then\n"
        f"  grep -qxF \"$3\" {present_file} && exit 0 || exit 1\n"
        "fi\nexit 0\n", encoding="utf-8")
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    playbook = tmp_path / "play.yml"
    playbook.write_text(yaml.safe_dump([{
        "hosts": "localhost", "gather_facts": False, "vars": variables, "tasks": tasks}]),
        encoding="utf-8")
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "ANSIBLE_NOCOLOR": "1"}
    result = subprocess.run(["ansible-playbook", "-i", "localhost,", "-c", "local", str(playbook)],
                            env=env, capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
    calls = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    return calls, result.stdout


@pytest.mark.parametrize("role, image_var, tag_var, digest_var, ref_var, template", [
    ("deploy_bsm", "build_stream_image_name", "build_stream_image_tag",
     "build_stream_image_digest", "build_stream_image_ref", "build_stream.j2"),
    ("postgres", "postgres_image", "postgres_image_tag", "postgres_image_digest",
     "postgres_image_ref", "postgres.j2"),
], ids=["build_stream", "postgres"])
def test_quadlet_image_is_tag_and_digest(role, image_var, tag_var, digest_var, ref_var, template):
    """build_stream/postgres Image= renders as name:tag@digest from the role vars."""
    role_vars = _load(_ROLES / role / "vars" / "main.yml")
    assert DIGEST_RE.match(role_vars[digest_var])
    (line,) = [l for l in (_ROLES / role / "templates" / template).read_text().splitlines()
               if l.startswith("Image=")]
    base = {image_var: "docker.io/a/b", tag_var: role_vars[tag_var], digest_var: D1}
    base[ref_var] = jinja2.Template(role_vars[ref_var]).render(**base)
    assert jinja2.Template(line).render(**base) == f"Image=docker.io/a/b:{role_vars[tag_var]}@{D1}"


@pytest.mark.parametrize("present, pulled", [(False, True), (True, False)],
                         ids=["missing", "present"])
def test_build_stream_pinned_pull_check_pull_retag(tmp_path, present, pulled):
    """omnia_build_stream is pulled by tag+digest only when missing; the tag is re-pointed."""
    tasks = _load(_ROLES / "deploy_bsm" / "tasks" / "deploy_build_stream.yml")
    run = [_find(tasks, "Check if omnia_build_stream image is already present locally"),
           _find(tasks, "Pull omnia_build_stream image from Docker Hub"),
           _find(tasks, "Pull pinned omnia_build_stream image (tag and digest)")]
    ref = "docker.io/dellhpcomniaaisolution/omnia_build_stream"
    tag = _load(_ROLES / "deploy_bsm" / "vars" / "main.yml")["build_stream_image_tag"]
    calls, _ = _run(tmp_path, run, {"build_stream_image_name": ref, "build_stream_image_tag": tag,
                                    "build_stream_image_digest": D1,
                                    "build_stream_image_pull_retries": 1,
                                    "build_stream_image_pull_delay": 0},
                    [f"{ref}:{tag}"] + ([f"{ref}@{D1}"] if present else []))
    assert calls == [f"image exists {ref}:{tag}", f"image exists {ref}@{D1}"] + (
        [f"pull {ref}:{tag}@{D1}"] if pulled else []) + [f"tag {ref}@{D1} {ref}:{tag}"]

