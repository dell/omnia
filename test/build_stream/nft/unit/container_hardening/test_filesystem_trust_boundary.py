# Copyright 2026 Dell Inc. or its subsidiaries. All Rights Reserved.
#
#  Licensed under the Apache License, Version 2.0 (the "License");
#  you may not use this file except in compliance with the License.
#  You may obtain a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
#  Unless required by applicable law or agreed to in writing, software
#  distributed under the License is distributed on an "AS IS" BASIS,
#  WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
#  See the License for the specific language governing permissions and
#  limitations under the License.

"""Regression tests for the root/container filesystem trust boundary (1689)."""

import importlib.util
import json
import os
import stat
from pathlib import Path

import pytest
import yaml

SRC = Path(__file__).parents[5] / "src" / "build_stream"
pytestmark = pytest.mark.unit


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WATCHER = _load(
    "hardening_watcher", SRC / "app" / "playbook-watcher" / "playbook_watcher_service.py"
)
GRANT = _load(
    "hardening_grant", SRC / "roles" / "deploy_bsm" / "files" / "safe_grant_group_access.py"
)


def _mode(path):
    return stat.S_IMODE(os.stat(path).st_mode)


def test_grant_does_not_follow_symlink(tmp_path):
    outside = tmp_path / "outside.txt"
    outside.write_text("secret")
    outside.chmod(0o600)
    root = tmp_path / "tree"
    root.mkdir()
    (root / "link").symlink_to(outside)
    (root / "dirlink").symlink_to(tmp_path)
    (root / "real.txt").write_text("x")
    GRANT.grant(str(root), os.getgid())
    assert _mode(outside) == 0o600
    assert _mode(root / "real.txt") == 0o664


def test_grant_skips_hardlinks(tmp_path):
    outside = tmp_path / "outside.txt"
    outside.write_text("secret")
    outside.chmod(0o600)
    root = tmp_path / "tree"
    root.mkdir()
    os.link(outside, root / "hard")
    _, skipped = GRANT.grant(str(root), os.getgid())
    assert _mode(outside) == 0o600
    assert any("hard-linked" in s for s in skipped)


def test_grant_refuses_symlinked_root(tmp_path):
    target = tmp_path / "target"
    target.mkdir()
    target.chmod(0o700)
    link = tmp_path / "root"
    link.symlink_to(target)
    with pytest.raises(SystemExit):
        GRANT.grant(str(link), os.getgid())
    assert _mode(target) == 0o700


def test_grant_applies_modes_and_recurses(tmp_path):
    root = tmp_path / "tree"
    (root / "sub").mkdir(parents=True)
    root.chmod(0o700)
    (root / "sub" / "f").write_text("x")
    (root / "sub" / "f").chmod(0o600)
    changed, _ = GRANT.grant(str(root), os.getgid())
    assert changed
    assert _mode(root) == 0o775
    assert _mode(root / "sub" / "f") == 0o664


@pytest.fixture
def results_dir(tmp_path, monkeypatch):
    d = tmp_path / "results"
    d.mkdir()
    monkeypatch.setattr(WATCHER, "RESULTS_DIR", d)
    monkeypatch.setattr(WATCHER, "QUEUE_SHARED_GID", None)
    return d


def test_result_write_does_not_follow_symlink(results_dir, tmp_path):
    outside = tmp_path / "outside.txt"
    outside.write_text("keep")
    outside.chmod(0o600)
    (results_dir / "r.json").symlink_to(outside)
    assert WATCHER.write_result_file({"job_id": "j"}, "r.json")
    assert outside.read_text() == "keep"
    assert _mode(outside) == 0o600
    assert not (results_dir / "r.json").is_symlink()
    assert json.loads((results_dir / "r.json").read_text())["job_id"] == "j"
    assert [p.name for p in results_dir.iterdir()] == ["r.json"]


def test_result_write_rejects_traversal_and_directory(results_dir):
    assert not WATCHER.write_result_file({"job_id": "j"}, "../evil.json")
    (results_dir / "d.json").mkdir()
    assert not WATCHER.write_result_file({"job_id": "j"}, "d.json")


def test_result_write_rejects_symlinked_results_dir(tmp_path, monkeypatch):
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "results"
    link.symlink_to(real)
    monkeypatch.setattr(WATCHER, "RESULTS_DIR", link)
    assert not WATCHER.write_result_file({"job_id": "j"}, "r.json")
    assert not list(real.iterdir())


def test_network_quadlet_reloaded_before_start():
    tasks = yaml.safe_load(
        (SRC / "roles" / "postgres" / "tasks" / "deploy_postgres.yml").read_text()
    )
    block = next(t for t in tasks if "block" in t and "Deploy postgres" in t["name"])["block"]
    names = [t["name"] for t in block]
    create = names.index("Create dedicated Podman network Quadlet")
    reload_ = names.index("Reload systemd so the generated network unit exists")
    start = names.index("Ensure the dedicated Podman network exists")
    pg = names.index("Enable and start postgres service")
    assert create < reload_ < start < pg
    assert block[reload_]["ansible.builtin.systemd_service"]["daemon_reload"] is True


def test_postgres_quadlet_reloaded_before_start():
    tasks = yaml.safe_load(
        (SRC / "roles" / "postgres" / "tasks" / "deploy_postgres.yml").read_text()
    )
    block = next(t for t in tasks if "block" in t and "Deploy postgres" in t["name"])["block"]
    names = [t["name"] for t in block]
    create = names.index("Create Quadlet service file")
    reload_ = names.index("Reload systemd so the generated postgres unit exists")
    start = names.index("Enable and start postgres service")
    assert create < reload_ < start
    assert block[reload_]["ansible.builtin.systemd_service"]["daemon_reload"] is True


def test_permissions_task_has_no_recursive_file_module():
    text = (SRC / "roles" / "deploy_bsm" / "tasks" / "set_container_permissions.yml").read_text()
    tasks = yaml.safe_load(text)
    for t in tasks:
        assert not (t.get("ansible.builtin.file") or {}).get("recurse")
