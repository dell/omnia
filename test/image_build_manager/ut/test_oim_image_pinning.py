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

"""MinIO, registry and Image Thrillhouse images are pulled by tag+digest.

The real tasks run under ansible-playbook with a fake ``podman`` that records
its arguments, so the check -> pull -> re-tag order is verified as executed.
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

_REPO = Path(__file__).resolve().parents[3]
_ROLES = _REPO / "src" / "image_build_manager" / "roles"
_CATALOGS = sorted([_REPO / "src" / "main" / "samples" / "catalog_rhel.json"]
                   + list((_REPO / "src" / "main" / "samples" / "catalogs").rglob("*.json")))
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
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "ANSIBLE_NOCOLOR": "1"}
    result = subprocess.run(["ansible-playbook", "-i", "localhost,", "-c", "local", str(playbook)],
                            env=env, capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
    return log.read_text(encoding="utf-8").splitlines() if log.exists() else []


@pytest.mark.parametrize("role, image_var, tag_var, digest_var, template", [
    ("deploy_minio", "minio_image", "minio_release_tag", "minio_image_digest",
     "minio/minio.service.j2"),
    ("deploy_registry", "registry_image", "registry_tag", "registry_digest",
     "registry/registry.service.j2"),
], ids=["minio", "registry"])
def test_quadlet_image_is_tag_and_digest(role, image_var, tag_var, digest_var, template):
    """IMGBM_UT_174: MinIO/registry Image= is tag+digest, or the old tag without a digest."""
    role_vars = _load(_ROLES / role / "vars" / "main.yml")
    assert DIGEST_RE.match(role_vars[digest_var])
    (line,) = [l for l in (_ROLES / role / "templates" / template).read_text().splitlines()
               if l.startswith("Image=")]
    base = {image_var: role_vars[image_var], tag_var: role_vars[tag_var]}
    pinned = jinja2.Template(line).render(**base, **{digest_var: role_vars[digest_var]})
    assert pinned == f"Image={role_vars[image_var]}:{role_vars[tag_var]}@{role_vars[digest_var]}"
    assert jinja2.Template(line).render(**base, **{digest_var: ""}) == (
        f"Image={role_vars[image_var]}:{role_vars[tag_var]}")


def _registry_tasks():
    tasks = _load(_ROLES / "deploy_registry" / "tasks" / "main.yml")
    return [_find(tasks, "Pre-pull registry image to avoid quadlet pull timeout"),
            _find(tasks, "Pre-pull pinned registry image (tag and digest)")]


@pytest.mark.parametrize("present, expected_pull", [(False, True), (True, False)],
                         ids=["missing", "present"])
def test_registry_pinned_pull_check_pull_retag(tmp_path, present, expected_pull):
    """IMGBM_UT_175: The registry digest is pulled only when missing, then the tag is re-pointed."""
    digest = "sha256:" + "d" * 64
    variables = {"registry_image": "docker.io/library/registry", "registry_tag": "3.1.2",
                 "registry_digest": digest, "image_pull_retries": 1, "image_pull_delay": 0}
    ref = "docker.io/library/registry"
    calls = _run(tmp_path, _registry_tasks(), variables, [f"{ref}@{digest}"] if present else [])
    expected = [f"image exists {ref}@{digest}"]
    if expected_pull:
        expected.append(f"pull {ref}:3.1.2@{digest}")
    expected.append(f"tag {ref}@{digest} {ref}:3.1.2")
    assert calls == expected


def test_registry_restart_rule_counts_pinned_pull():
    """IMGBM_UT_176: The registry restarts on a quadlet change or any pull, as before."""
    task = _find(_load(_ROLES / "deploy_registry" / "tasks" / "main.yml"),
                 "Reconcile registry service with the configured image")
    expression = task["ansible.builtin.systemd_service"]["state"]
    env = jinja2.Environment(undefined=jinja2.StrictUndefined)
    env.filters["ternary"] = lambda value, yes, no: yes if value else no

    def state(quadlet, tag_pull, pinned_pull):
        context = {"registry_quadlet": {"changed": quadlet},
                   "registry_image_pull": {"changed": tag_pull}}
        if pinned_pull is not None:
            context["registry_pinned_pull"] = {"changed": pinned_pull}
        return env.from_string(expression).render(**context).strip()

    assert state(False, False, None) == "started"
    assert state(True, False, None) == "restarted"
    assert state(False, False, True) == "restarted"
    assert state(False, False, False) == "started"
    assert state(False, True, None) == "restarted"


def test_thrillhouse_digest_matches_every_catalog():
    """IMGBM_UT_177: x86_64 and aarch64 Thrillhouse digests match every bundled catalog entry."""
    digests = {_load(_ROLES / role / "vars" / "main.yml")["_thrillhouse_digest"]
               for role in ("build_os_images", "prepare_aarch64_node")}
    assert len(digests) == 1 and DIGEST_RE.match(next(iter(digests)))
    seen = 0
    for catalog in _CATALOGS:
        for package in json.loads(catalog.read_text())["catalog"]["packages"].values():
            if package.get("packagetype") == "image" and "image-thrillhouse" in package["name"]:
                assert package.get("digest") in digests, catalog.name
                seen += 1
    assert seen


@pytest.mark.parametrize("role, tasks_file", [
    ("build_os_images", "prepare_repo_builder_image.yml"),
    ("prepare_aarch64_node", "main.yml"),
], ids=["x86_64", "aarch64"])
def test_thrillhouse_local_image_needs_pinned_digest_and_tags_from_digest(role, tasks_file):
    """IMGBM_UT_178: A local builder image needs the pinned digest; tags use name@digest."""
    tasks = _load(_ROLES / role / "tasks" / tasks_file)
    gate = _find(tasks, "Require the pinned digest for a local builder image")
    expression = gate["ansible.builtin.set_fact"]["_builder_image_found"]
    digest = "sha256:" + "e" * 64
    env = jinja2.Environment(undefined=jinja2.ChainableUndefined)
    env.filters["flatten"] = lambda items: [x for item in items for x in (
        item if isinstance(item, list) else [item])]
    env.tests["search"] = lambda value, pattern: re.search(pattern, value) is not None

    def found(repo_digests):
        return env.from_string(expression).render(
            _thrillhouse_digest=digest,
            _local_tag_info={"images": [{"RepoDigests": repo_digests}]}).strip()

    assert found([f"ghcr.io/openchami/image-thrillhouse@{digest}"]) == "True"
    assert found(["ghcr.io/openchami/image-thrillhouse@sha256:" + "f" * 64]) == "False"
    tag_tasks = [t for t in json.dumps(tasks).split('"name": ') if "podman_tag" in t]
    source = env.from_string(
        "{{ (builder_image_path | regex_replace(':[^:/]+$', '') ~ '@' ~ _thrillhouse_digest)"
        " if _thrillhouse_digest | default('') | length > 0 else builder_image_path }}")
    env.filters["regex_replace"] = lambda value, pattern, repl: re.sub(pattern, repl, value)
    assert source.render(builder_image_path="10.0.0.1:2225/openchami/image-thrillhouse:v0.0.26",
                         _thrillhouse_digest=digest) == (
        f"10.0.0.1:2225/openchami/image-thrillhouse@{digest}")
    assert any("_thrillhouse_digest" in t for t in tag_tasks)


def _minio_block():
    tasks = _load(_ROLES / "deploy_minio" / "tasks" / "main.yml")
    return _find(tasks, "Deploy MinIO S3 storage backend")


def _minio_upgrade_tasks(quadlet, state_file):
    """The real MinIO render, pull and reconcile tasks, pointed at tmp_path."""
    block = _minio_block()["block"]
    names = ["Render MinIO Quadlet service file",
             "Pre-pull MinIO image to avoid quadlet pull timeout",
             "Check pinned MinIO image is present",
             "Pre-pull MinIO image by tag and digest",
             "Point the MinIO tag at the pinned image",
             "Reconcile MinIO service with the configured image"]
    tasks = [dict(_find(block, name)) for name in names]
    render = {key: value for key, value in tasks[0]["ansible.builtin.template"].items()
              if key not in ("owner", "group")}
    render.update(src=str(_ROLES / "deploy_minio" / "templates" / render["src"]), dest=str(quadlet))
    tasks[0] = {**{k: v for k, v in tasks[0].items() if k != "notify"},
                "ansible.builtin.template": render}
    reconcile = tasks[-1].pop("ansible.builtin.systemd_service")
    tasks[-1]["ansible.builtin.copy"] = {"content": reconcile["state"], "dest": str(state_file)}
    return tasks


def test_active_minio_with_tag_only_quadlet_is_pinned_and_restarted_once(tmp_path):
    """IMGBM_UT_179: An already running MinIO with a tag-only quadlet gets the tag+digest
    quadlet and pinned pull, restarts once, and is not restarted on the next run."""
    block = _minio_block()
    assert "ActiveState" not in json.dumps(block)
    assert _find(block["block"], "Skip MinIO deploy if already running") is None
    role_vars = _load(_ROLES / "deploy_minio" / "vars" / "main.yml")
    image, tag = role_vars["minio_image"], role_vars["minio_release_tag"]
    digest = "sha256:" + "d" * 64
    quadlet = tmp_path / "minio.container"
    template = (_ROLES / "deploy_minio" / "templates" / "minio" / "minio.service.j2").read_text()
    common = {"minio_image": image, "minio_release_tag": tag, "data_s3_dir": "/data/s3",
              "s3_access_id": "admin", "s3_secret_key": "secret-key",
              "minio_quadlet_permissions": "0600", "image_pull_retries": 1, "image_pull_delay": 0,
              "minio_host_certs_dir": "/data/s3/certs"}
    quadlet.write_text(jinja2.Template(template).render(**common, minio_image_digest=""))
    variables = {**common, "minio_image_digest": digest}

    def run(name, present):
        state_file = tmp_path / f"{name}.state"
        run_dir = tmp_path / name
        run_dir.mkdir()
        calls = _run(run_dir, _minio_upgrade_tasks(quadlet, state_file), variables, present)
        return calls, state_file.read_text().strip()

    calls, state = run("upgrade", [])
    assert f"Image={image}:{tag}@{digest}" in quadlet.read_text().splitlines()
    assert calls == [f"image exists {image}@{digest}", f"pull {image}:{tag}@{digest}",
                     f"tag {image}@{digest} {image}:{tag}"]
    assert state == "restarted"
    calls, state = run("rerun", [f"{image}@{digest}"])
    assert calls == [f"image exists {image}@{digest}", f"tag {image}@{digest} {image}:{tag}"]
    assert state == "started"


def test_minio_restart_rule_matches_registry():
    """IMGBM_UT_180: MinIO restarts on a quadlet change or any pull, like the registry."""
    task = _find(_minio_block()["block"], "Reconcile MinIO service with the configured image")
    expression = task["ansible.builtin.systemd_service"]["state"]
    env = jinja2.Environment(undefined=jinja2.StrictUndefined)
    env.filters["ternary"] = lambda value, yes, no: yes if value else no

    def state(quadlet, tag_pull, pinned_pull):
        context = {"minio_quadlet": {"changed": quadlet}, "minio_image_pull": {"changed": tag_pull}}
        if pinned_pull is not None:
            context["_minio_pinned_pull"] = {"changed": pinned_pull}
        return env.from_string(expression).render(**context).strip()

    assert state(False, False, None) == "started"
    assert state(True, False, None) == "restarted"
    assert state(False, True, None) == "restarted"
    assert state(False, False, True) == "restarted"
    assert state(False, False, False) == "started"
    assert task["ansible.builtin.systemd_service"]["enabled"] is True


_SOURCE_KEYS = ("_thrillhouse_source_repo", "_thrillhouse_source_commit",
                "_thrillhouse_source_version")


def test_thrillhouse_source_pin_is_a_full_commit_and_equal_on_both_architectures():
    """IMGBM_UT_276: The source-build pin is a full commit id, the same for x86_64 and aarch64."""
    pins = [{key: _load(_ROLES / role / "vars" / "main.yml")[key] for key in _SOURCE_KEYS}
            for role in ("build_os_images", "prepare_aarch64_node")]
    assert pins[0] == pins[1]
    pin = pins[0]
    if pin["_thrillhouse_source_commit"]:
        assert re.fullmatch(r"[0-9a-f]{40}", pin["_thrillhouse_source_commit"])
        assert pin["_thrillhouse_source_repo"] == "https://github.com/OpenCHAMI/image-thrillhouse.git"
        # git describe of the commit: v<release>-<n>-g<abbrev>
        match = re.fullmatch(r"v\d+\.\d+\.\d+-\d+-g([0-9a-f]{7,})", pin["_thrillhouse_source_version"])
        assert match and pin["_thrillhouse_source_commit"].startswith(match.group(1))


@pytest.mark.parametrize("role, tasks_file", [
    ("build_os_images", "prepare_repo_builder_image.yml"),
    ("prepare_aarch64_node", "main.yml"),
], ids=["x86_64", "aarch64"])
def test_released_pull_and_source_build_are_mutually_exclusive(role, tasks_file):
    """IMGBM_UT_277: The tag+digest pull runs only without a source pin; the source build only with one."""
    tasks = _load(_ROLES / role / "tasks" / tasks_file)
    pull = _find(tasks, "Pull the released Image Thrillhouse builder image")
    build = _find(tasks, "Build the Image Thrillhouse builder from the pinned upstream commit")
    assert pull["when"] == "not (_thrillhouse_build_from_source | bool)"
    assert build["when"] == "_thrillhouse_build_from_source | bool"
    assert build["ansible.builtin.include_tasks"].endswith("build_thrillhouse_from_source.yml")
    assert _find(pull["block"], "Require the pinned digest for a local builder image")


@pytest.mark.parametrize("role", ["build_os_images", "prepare_aarch64_node"])
def test_source_build_is_limited_to_the_powerscale_provider(role):
    """IMGBM_UT_309: MinIO keeps the digest-pinned mirrored builder; only PowerScale builds from source."""
    variables = yaml.safe_load((_ROLES / role / "vars" / "main.yml").read_text(encoding="utf-8"))
    expression = variables["_thrillhouse_build_from_source"]
    assert "_thrillhouse_source_commit" in expression
    assert "s3_configurations" in expression and "'powerscale'" in expression


def test_source_build_verifies_commit_and_revision_label():
    """IMGBM_UT_278: The clone must be the pinned commit and the image must carry it as its revision."""
    tasks = _load(_ROLES / "build_os_images" / "tasks" / "build_thrillhouse_from_source.yml")
    head = _find(tasks, "Verify the checked-out commit is the pinned one")
    assert head["failed_when"] == "(_th_src_head.stdout | trim) != _thrillhouse_source_commit"
    build = _find(tasks, "Build the builder image with the upstream Dockerfile")
    argv = build["ansible.builtin.command"]["argv"]
    assert "org.opencontainers.image.revision={{ _thrillhouse_source_commit }}" in argv
    assert "VERSION={{ _thrillhouse_source_version }}" in argv
    label = _find(tasks, "Verify the built image carries the pinned revision")
    assert label["failed_when"] == "(_th_src_built.stdout | trim) != _thrillhouse_source_commit"
    decide = _find(tasks, "Decide whether the builder image must be built from source")
    expression = decide["ansible.builtin.set_fact"]["_th_src_need_build"]
    env = jinja2.Environment()
    commit = "a" * 40

    def need(rc, stdout):
        return env.from_string(expression).render(
            _th_src_existing={"rc": rc, "stdout": stdout}, _thrillhouse_source_commit=commit).strip()

    assert need(0, commit + "\n") == "False"
    assert need(0, "b" * 40) == "True"
    assert need(125, "") == "True"
