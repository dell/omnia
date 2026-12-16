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

"""OIM service images (omnia_auth, OpenCHAMI) are pulled by tag+digest.

The real tasks run under ansible-playbook with a fake ``podman`` that records
its arguments, so the check -> pull -> re-tag order is verified as executed.
haproxy is deliberately not pinned (upstream only publishes ``latest``).
"""

from __future__ import annotations

import json
import os
import re
import stat
import subprocess
from pathlib import Path

import jinja2
import pytest
import yaml

pytestmark = pytest.mark.unit

_ROLES = Path(__file__).resolve().parents[3] / "src" / "orchestrator" / "roles"
_LDAP = _ROLES / "deploy_openldap"
_OCHAMI = _ROLES / "deploy_openchami"
DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")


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
    """Run tasks with a fake podman; return the podman calls made."""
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
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}",
           "ANSIBLE_NOCOLOR": "1", "ANSIBLE_RETRY_FILES_ENABLED": "0"}
    result = subprocess.run(["ansible-playbook", "-i", "localhost,", "-c", "local", str(playbook)],
                            env=env, capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
    return log.read_text(encoding="utf-8").splitlines() if log.exists() else []


def _ldap_vars(digest):
    role_vars = _load(_LDAP / "vars" / "main.yml")
    return {"omnia_auth_image": role_vars["omnia_auth_image"],
            "omnia_auth_tag": role_vars["omnia_auth_tag"],
            "omnia_auth_digest": digest, "pull_retries": 1, "pull_delay": 0}


def _ldap_pull_tasks():
    tasks = _load(_LDAP / "tasks" / "main.yml")
    names = ["Pull omnia_auth container image",
             "Check pinned omnia_auth container image is present",
             "Pull omnia_auth container image by tag and digest",
             "Point the omnia_auth tag at the pinned image"]
    return [_find(tasks, name) for name in names]


def test_omnia_auth_digest_and_quadlet_tag_and_digest():
    """ORCH_UT_411: omnia_auth has a valid digest; Image= is tag+digest, or the tag without one."""
    role_vars = _load(_LDAP / "vars" / "main.yml")
    assert DIGEST_RE.match(role_vars["omnia_auth_digest"])
    template = jinja2.Template((_LDAP / "templates" / "omnia_auth.container.j2").read_text())
    image = "docker.io/dellhpcomniaaisolution/omnia_auth"
    pinned = role_vars["omnia_auth_digest"]
    for digest, expected in ((pinned, f"{image}:1.3@{pinned}"), ("", f"{image}:1.3")):
        rendered = template.render(omnia_auth_image=image, omnia_auth_tag="1.3",
                                   omnia_auth_digest=digest, **{k: "x" for k in (
                                       "omnia_auth_container_name",)})
        assert f"Image={expected}\n" in rendered


@pytest.mark.parametrize("image_name, redeploy", [
    ("docker.io/dellhpcomniaaisolution/omnia_auth:1.3", False),
    ("docker.io/dellhpcomniaaisolution/omnia_auth@sha256:" + "a" * 64, False),
    ("docker.io/dellhpcomniaaisolution/omnia_auth:1.3@sha256:" + "a" * 64, False),
    ("docker.io/dellhpcomniaaisolution/omnia_auth:1.2", True),
], ids=["tag-form", "digest-form", "tag-and-digest-form", "other-image"])
def test_omnia_auth_redeploy_check_accepts_tag_and_digest_forms(image_name, redeploy):
    """ORCH_UT_412: omnia_auth is kept for name:tag, name@digest or both; others redeploy."""
    task = _find(_load(_LDAP / "tasks" / "main.yml"),
                 "Decide whether omnia_auth must be deployed or redeployed")
    expression = task["ansible.builtin.set_fact"]["omnia_auth_needs_deploy"]
    rendered = jinja2.Template(expression).render(
        auth_container_check={"containers": [
            {"State": {"Status": "running"}, "ImageName": image_name}]},
        omnia_auth_image="docker.io/dellhpcomniaaisolution/omnia_auth", omnia_auth_tag="1.3",
        omnia_auth_digest="sha256:" + "a" * 64)
    assert rendered.strip() == str(redeploy)


def test_omnia_auth_pull_runs_check_pull_and_retag(tmp_path):
    """ORCH_UT_413: Missing digest is pulled as name:tag@digest, then the tag is pointed at it."""
    variables = _ldap_vars("sha256:" + "b" * 64)
    calls = _run(tmp_path, _ldap_pull_tasks(), variables)
    ref = f"{variables['omnia_auth_image']}"
    assert calls == [f"image exists {ref}@sha256:{'b' * 64}",
                     f"pull {ref}:1.3@sha256:{'b' * 64}",
                     f"tag {ref}@sha256:{'b' * 64} {ref}:1.3"]


def test_omnia_auth_present_digest_skips_pull_and_no_digest_keeps_tag_pull(tmp_path):
    """ORCH_UT_414: A present digest is not pulled again; no digest keeps the tag pull."""
    variables = _ldap_vars("sha256:" + "b" * 64)
    ref = variables["omnia_auth_image"]
    present = [f"{ref}@sha256:{'b' * 64}"]
    first = tmp_path / "present_case"
    first.mkdir()
    assert _run(first, _ldap_pull_tasks(), variables, present) == [
        f"image exists {ref}@sha256:{'b' * 64}", f"tag {ref}@sha256:{'b' * 64} {ref}:1.3"]
    second = tmp_path / "no_digest"
    second.mkdir()
    assert _run(second, _ldap_pull_tasks(), _ldap_vars("")) == [f"pull {ref}:1.3"]


def test_openchami_images_pinned_except_haproxy():
    """ORCH_UT_415: OpenCHAMI images except haproxy are name:tag@sha256; haproxy stays."""
    role_vars = _load(_OCHAMI / "vars" / "main.yml")
    template = jinja2.Template(json.dumps(role_vars["openchami_images"]))
    rendered = yaml.safe_load(template.render(**role_vars))
    haproxy = [image for image in rendered if "haproxy" in image]
    assert haproxy == ["cgr.dev/chainguard/haproxy:latest"]
    for image in rendered:
        if "haproxy" not in image:
            assert re.match(r"^[^@]+:[^:/@]+@sha256:[0-9a-f]{64}$", image), image


def test_openchami_prereq_checks_by_digest_pulls_missing_and_retags(tmp_path):
    """ORCH_UT_416: Present digests skip the pull, missing ones pull tag+digest, tags re-pointed."""
    tasks = _load(_OCHAMI / "tasks" / "deployment_prereq.yml")
    digest = "sha256:" + "c" * 64
    images = [f"ghcr.io/openchami/smd:v2.20.5@{digest}",
              f"ghcr.io/openchami/coresmd:v0.7.0@{digest}",
              "cgr.dev/chainguard/haproxy:latest"]
    calls = _run(tmp_path, tasks, {"openchami_images": images, "pull_image_retries": 1,
                                   "pull_image_delay": 0, "image_pull_fail_msg": "fail"},
                 present=[f"ghcr.io/openchami/smd@{digest}", "cgr.dev/chainguard/haproxy:latest"])
    assert calls == [
        f"image exists ghcr.io/openchami/smd@{digest}",
        f"image exists ghcr.io/openchami/coresmd@{digest}",
        "image exists cgr.dev/chainguard/haproxy:latest",
        f"pull ghcr.io/openchami/coresmd:v0.7.0@{digest}",
        f"tag ghcr.io/openchami/smd@{digest} ghcr.io/openchami/smd:v2.20.5",
        f"tag ghcr.io/openchami/coresmd@{digest} ghcr.io/openchami/coresmd:v0.7.0",
    ]
