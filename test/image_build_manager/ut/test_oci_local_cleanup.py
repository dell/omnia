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
# ****
# Secure code generated utilizing Code Guardian.
# Applicable rules used: CG-CONFIG-001.5
# ****
"""Unit tests for the end-of-run deletion of local OCI images (FR-2.3, AC-008, AC-010).

Covers TC-UT-014 and TC-UT-015 (behavior matrix and deletion commands) and the
active-run guard. regctl is replaced by a scripted fake, so no registry is needed.
"""

# Pytest injects fixtures by reusing fixture function names as test arguments,
# and descriptive test names make per-test docstrings redundant.
# pylint: disable=missing-function-docstring,redefined-outer-name,too-few-public-methods
# pylint: disable=duplicate-code,wrong-import-position

import importlib.util
import json
import subprocess
import sys
import threading
from pathlib import Path

import ansible.module_utils
import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
IBM_DIR = REPO_ROOT / "src/image_build_manager"
ROLE_DIR = IBM_DIR / "roles/build_os_images"
if str(IBM_DIR / "plugins/module_utils") not in ansible.module_utils.__path__:
    ansible.module_utils.__path__.append(str(IBM_DIR / "plugins/module_utils"))

from ansible.module_utils import oci_cleanup  # noqa: E402


def _load(name):
    path = IBM_DIR / "plugins/modules" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"{name}_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


CLEAN = _load("oci_local_cleanup")
DIGEST = "sha256:aaa"
REPO = "registry:5000/node/rhel-slurm"
PUSHED = {"registry_mode": "external", "digest": DIGEST, "reference": REPO + ":2.3.0.0",
          "external_reference": "harbor.example.com/omnia/x:2.3.0.0", "tags": ["10.0", "2.3.0.0"]}
PUSH_FAILED = {"registry_mode": "local", "digest": DIGEST, "reference": REPO + ":2.3.0.0",
               "error": "OCI push failed (class: unavailable)"}
LOCAL = {"registry_mode": "local", "digest": DIGEST, "reference": REPO + ":2.3.0.0"}
PACKAGING_FAILED = {"error": "boot set incomplete"}


@pytest.mark.parametrize(
    "flag,ext,result,action,retained",
    [
        (False, True, PUSHED, "keep", True),
        (False, False, LOCAL, "keep", True),
        (True, True, PUSHED, "delete", True),
        (True, True, PUSH_FAILED, "keep", True),
        (True, False, LOCAL, "delete", False),
        (True, True, PACKAGING_FAILED, "keep", None),
        (True, False, PACKAGING_FAILED, "keep", None),
    ],
)
def test_imgbm_ut_222_behavior_matrix(flag, ext, result, action, retained):
    decision = oci_cleanup.decide_group(flag, ext, result)
    assert (decision["action"], decision["retained"]) == (action, retained)


def test_imgbm_ut_223_warnings_name_the_retained_and_unretained_images():
    assert "not retained" in oci_cleanup.decide_group(True, False, LOCAL)["warning"]
    assert "retained" in oci_cleanup.decide_group(True, True, PUSH_FAILED)["warning"]
    assert oci_cleanup.decide_group(True, True, PUSHED)["warning"] == ""
    assert oci_cleanup.decide_group(False, False, LOCAL)["warning"] == ""


def test_imgbm_ut_224_deleted_image_loses_its_local_reference():
    decision = oci_cleanup.decide_group(True, True, PUSHED)
    updated = oci_cleanup.apply_outcome(PUSHED, decision, removed=True)
    assert "reference" not in updated and updated["retained"] is True
    assert updated["external_reference"] == PUSHED["external_reference"]


def test_imgbm_ut_225_local_only_deletion_records_retained_false_without_reference():
    decision = oci_cleanup.decide_group(True, False, LOCAL)
    updated = oci_cleanup.apply_outcome(LOCAL, decision, removed=True)
    assert updated["retained"] is False and "reference" not in updated


def test_imgbm_ut_226_failed_delete_keeps_the_reference_and_retained_true():
    decision = oci_cleanup.decide_group(True, False, LOCAL)
    updated = oci_cleanup.apply_outcome(LOCAL, decision, removed=False)
    assert updated["retained"] is True and updated["reference"] == LOCAL["reference"]


def test_imgbm_ut_227_base_image_goes_only_when_every_group_is_deleted():
    both = oci_cleanup.plan(True, True, {"a": PUSHED, "b": PUSHED})
    mixed = oci_cleanup.plan(True, True, {"a": PUSHED, "b": PUSH_FAILED})
    assert both["delete_base"] is True and mixed["delete_base"] is False
    assert oci_cleanup.plan(True, True, {})["delete_base"] is False
    assert oci_cleanup.plan(False, True, {"a": PUSHED})["delete_base"] is False


def test_imgbm_ut_228_plan_collects_warnings_per_group():
    planned = oci_cleanup.plan(True, True, {"a": PUSHED, "b": PUSH_FAILED})
    assert len(planned["retention_warnings"]) == 1 and "b" in planned["retention_warnings"][0]


class FakeRegistry:
    """Scripted regctl: a repository of tag to digest, with command recording."""

    def __init__(self, tags, fail=(), blobs=None, unreadable=()):
        self.tags, self.fail, self.calls, self.manifests = dict(tags), set(fail), [], []
        self.blobs, self.unreadable, self.blob_deletes = dict(blobs or {}), set(unreadable), []

    def manifest_blobs(self, digest):
        """Config and layer digests of a manifest; derived from the digest unless given."""
        return self.blobs.get(digest, {f"{digest}.config", f"{digest}.layer"})

    def __call__(self, args, **_kwargs):  # pylint: disable=too-many-return-statements
        self.calls.append(args[1:])
        verb, ref = args[1:3], args[-1]
        if verb == ["manifest", "get"]:
            digest = args[3].split("@")[-1]
            if digest in self.unreadable:
                return subprocess.CompletedProcess(args, 1, stdout="", stderr="unavailable")
            config, *layers = sorted(self.manifest_blobs(digest))
            doc = {"config": {"digest": config}, "layers": [{"digest": layer} for layer in layers]}
            return subprocess.CompletedProcess(args, 0, stdout=json.dumps(doc), stderr="")
        if verb == ["blob", "delete"]:
            self.blob_deletes.append(args[-1])
            return subprocess.CompletedProcess(args, 0, stdout="", stderr="")
        if verb == ["image", "digest"]:
            digest = self.tags.get(ref.rsplit(":", 1)[-1])
            code = 0 if digest else 1
            return subprocess.CompletedProcess(args, code, stdout=(digest or "") + "\n", stderr="")
        if verb == ["tag", "ls"]:
            listing = "\n".join(self.tags) + "\n"
            return subprocess.CompletedProcess(args, 0, stdout=listing, stderr="")
        if verb == ["tag", "rm"]:
            tag = ref.rsplit(":", 1)[-1]
            if tag in self.fail:
                return subprocess.CompletedProcess(args, 1, stdout="", stderr="denied")
            self.tags.pop(tag, None)
            return subprocess.CompletedProcess(args, 0, stdout="", stderr="")
        if verb == ["manifest", "rm"]:
            self.manifests.append(ref.split("@")[-1])
            return subprocess.CompletedProcess(args, 0, stdout="", stderr="")
        raise AssertionError(args)


def _params(**extra):
    return {"regctl_bin": "regctl", "repo": REPO, "tags": ["10.0", "2.3.0.0"], "digest": DIGEST,
            "all_tags": False, "timeout_seconds": 5, **extra}


def _run(monkeypatch, fake, **extra):
    monkeypatch.setattr(CLEAN.subprocess, "run", fake)
    return CLEAN.run_cleanup(_params(**extra))


def test_imgbm_ut_229_deletes_own_tags_by_name_and_then_the_unused_manifest(monkeypatch):
    fake = FakeRegistry({"10.0": DIGEST, "2.3.0.0": DIGEST})
    result = _run(monkeypatch, fake)
    assert result["removed_tags"] == ["10.0", "2.3.0.0"] and result["all_removed"] is True
    assert fake.manifests == [DIGEST] and not fake.tags
    assert all(call[:2] != ["image", "delete"] for call in fake.calls)


def test_imgbm_ut_230_tag_repointed_by_another_run_survives(monkeypatch):
    fake = FakeRegistry({"10.0": DIGEST, "2.3.0.0": "sha256:other"})
    result = _run(monkeypatch, fake)
    assert result["removed_tags"] == ["10.0"] and result["kept_tags"] == ["2.3.0.0"]
    assert result["all_removed"] is False and fake.tags == {"2.3.0.0": "sha256:other"}


def test_imgbm_ut_231_manifest_stays_while_another_tag_resolves_to_it(monkeypatch):
    fake = FakeRegistry({"10.0": DIGEST, "2.3.0.0": DIGEST, "other-run": DIGEST})
    result = _run(monkeypatch, fake)
    assert not result["manifests_removed"] and not fake.manifests
    assert fake.tags == {"other-run": DIGEST}


def test_imgbm_ut_232_delete_error_is_reported_and_does_not_raise(monkeypatch):
    fake = FakeRegistry({"10.0": DIGEST, "2.3.0.0": DIGEST}, fail={"10.0"})
    result = _run(monkeypatch, fake)
    assert result["all_removed"] is False and result["errors"] == ["tag rm 10.0: rc=1"]
    assert result["removed_tags"] == ["2.3.0.0"] and not fake.manifests


def test_imgbm_ut_233_absent_tags_are_skipped(monkeypatch):
    result = _run(monkeypatch, FakeRegistry({}))
    assert result["removed_tags"] == [] and result["all_removed"] is True


def test_imgbm_ut_234_all_tags_removes_the_shared_base_repository(monkeypatch):
    fake = FakeRegistry({"10.0": "sha256:base", "10.1": "sha256:base2"})
    result = _run(monkeypatch, fake, all_tags=True, tags=[], digest="")
    assert sorted(result["removed_tags"]) == ["10.0", "10.1"]
    assert sorted(fake.manifests) == ["sha256:base", "sha256:base2"]


def test_imgbm_ut_235_owner_files_mark_other_runs_active(tmp_path):
    owners = str(tmp_path / "runs")
    oci_cleanup.register_run(owners, "run-a")
    oci_cleanup.register_run(owners, "run-b")
    assert oci_cleanup.other_active_runs(owners, "run-a", 7800) == ["run-b"]
    assert (tmp_path / "runs" / "run-a.json").stat().st_mode & 0o777 == 0o600
    assert oci_cleanup.unregister_run(owners, "run-b") is True
    assert oci_cleanup.other_active_runs(owners, "run-a", 7800) == []
    assert oci_cleanup.unregister_run(owners, "run-b") is False


def test_imgbm_ut_236_stale_owner_files_are_ignored_and_malformed_ones_block(tmp_path):
    owners = tmp_path / "runs"
    owners.mkdir()
    (owners / "old.json").write_text(json.dumps({"run_id": "old", "started": 100.0}))
    (owners / "broken.json").write_text("not json")
    assert oci_cleanup.other_active_runs(str(owners), "me", 7800, now=100.0 + 7801) == ["broken"]
    assert oci_cleanup.other_active_runs(str(tmp_path / "missing"), "me", 7800) == []


@pytest.mark.parametrize("bad", ["../x", "a/b", "", "x" * 65, "a b"])
def test_imgbm_ut_237_run_id_must_be_a_safe_file_name(tmp_path, bad):
    with pytest.raises(ValueError):
        oci_cleanup.register_run(str(tmp_path), bad)
    with pytest.raises(ValueError):
        oci_cleanup.unregister_run(str(tmp_path), bad)


def _tasks(name):
    return yaml.safe_load((ROLE_DIR / "tasks" / name).read_text(encoding="utf-8"))


def test_imgbm_ut_238_cleanup_runs_after_publish_and_releases_the_run():
    names = [task["name"] for task in _tasks("main.yml")]
    register = names.index("Register this run so other runs defer garbage collection")
    assert register < names.index("Check the free space of the local registry volume")
    publish = names.index("Package the OCI images and publish them when an external registry is set")
    assert names[publish + 1:] == ["Delete the local OCI images of this run when requested",
                                   "Release this run"]


def test_imgbm_ut_239_cleanup_is_flag_gated_and_skips_gc_while_another_run_is_active():
    block = _tasks("cleanup_local_oci_images.yml")[0]
    assert "delete_local_registry_images_after_build" in block["when"]
    inner = {task["name"]: task for task in block["block"]}
    guarded = inner["Delete the shared base image and reclaim blob space"]
    assert "not (_oci_other_runs.active | bool)" in guarded["when"]
    deleting = inner["Delete the tags of each functional group from the local registry"]
    assert deleting["when"] == "_registry_delete_enabled | bool"
    text = (ROLE_DIR / "tasks/cleanup_local_oci_images.yml").read_text(encoding="utf-8")
    assert "ansible.builtin.shell" not in text and "image delete" not in text


def test_imgbm_ut_240_oci_results_record_retained_push_status_and_local_repo():
    text = (ROLE_DIR / "tasks/publish_oci_image.yml").read_text(encoding="utf-8")
    for needle in ("'retained': true", "'push_status': 'pushed'", "'push_status': 'not_configured'",
                   "'push_status': 'failed'", "'pushed_at'", "'local_repo'"):
        assert needle in text, needle
    template = (ROLE_DIR / "templates/build_status.yml.j2").read_text(encoding="utf-8")
    assert "retained: {{ _oci.retained | to_json }}" in template and "'push_status'" in template


def test_imgbm_ut_241_unreadable_tag_list_keeps_every_manifest(monkeypatch):
    fake = FakeRegistry({"10.0": DIGEST, "2.3.0.0": DIGEST, "other-run": DIGEST})
    inner = fake.__call__

    def failing(args, **kwargs):
        if args[1:3] == ["tag", "ls"]:
            return subprocess.CompletedProcess(args, 1, stdout="", stderr="unavailable")
        return inner(args, **kwargs)

    result = _run(monkeypatch, failing)
    assert not fake.manifests and not result["manifests_removed"]
    assert result["errors"] and result["removed_tags"] == ["10.0", "2.3.0.0"]
    assert fake.tags == {"other-run": DIGEST}


def test_imgbm_ut_242_retention_warnings_avoid_the_ansible_reserved_key():
    planned = oci_cleanup.plan(True, True, {"a": PUSHED, "b": PUSH_FAILED})
    assert "warnings" not in planned and len(planned["retention_warnings"]) == 1
    text = (ROLE_DIR / "tasks/cleanup_local_oci_images.yml").read_text(encoding="utf-8")
    assert "_oci_cleanup_plan.retention_warnings" in text
    assert "_oci_cleanup_plan.warnings" not in text


def test_imgbm_ut_243_only_links_no_remaining_manifest_uses_are_removed(monkeypatch):
    fake = FakeRegistry({"10.0": DIGEST, "2.3.0.0": DIGEST, "other-run": "sha256:other"},
                        blobs={DIGEST: {"shared", "own"}, "sha256:other": {"shared", "kept"}})
    result = _run(monkeypatch, fake)
    assert result["manifests_removed"] == [DIGEST]
    assert fake.blob_deletes == ["own"] and result["links_removed"] == ["own"]
    assert result["all_removed"] is True


def test_imgbm_ut_244_empty_repository_loses_the_links_of_every_removed_blob(monkeypatch):
    fake = FakeRegistry({"10.0": DIGEST, "2.3.0.0": DIGEST},
                        blobs={DIGEST: {"cfg", "layer1", "layer2"}})
    result = _run(monkeypatch, fake)
    assert result["manifests_removed"] == [DIGEST]
    assert sorted(fake.blob_deletes) == ["cfg", "layer1", "layer2"]
    assert result["all_removed"] is True


def test_imgbm_ut_245_unreadable_remaining_manifest_removes_nothing(monkeypatch):
    fake = FakeRegistry({"10.0": DIGEST, "2.3.0.0": DIGEST, "other-run": "sha256:other"},
                        unreadable={"sha256:other"})
    result = _run(monkeypatch, fake)
    assert not fake.manifests and not fake.blob_deletes and not result["links_removed"]
    assert result["errors"] and result["all_removed"] is False


class RejectingManifestRm(FakeRegistry):
    """A registry that refuses manifest deletion."""

    def __call__(self, args, **kwargs):
        if args[1:3] == ["manifest", "rm"]:
            return subprocess.CompletedProcess(args, 1, stdout="", stderr="denied")
        return super().__call__(args, **kwargs)


def test_imgbm_ut_246_manifest_that_stays_keeps_its_links(monkeypatch):
    fake = RejectingManifestRm({"10.0": DIGEST, "2.3.0.0": DIGEST},
                               blobs={DIGEST: {"cfg", "layer1"}})
    result = _run(monkeypatch, fake)
    assert not fake.blob_deletes and not result["links_removed"]
    assert result["errors"] and result["all_removed"] is False


class RejectingBlobDelete(FakeRegistry):
    """A registry that refuses to remove repository links."""

    def __call__(self, args, **kwargs):
        if args[1:3] == ["blob", "delete"]:
            return subprocess.CompletedProcess(args, 1, stdout="", stderr="denied")
        return super().__call__(args, **kwargs)


def test_imgbm_ut_247_failed_link_removal_is_reported_without_keeping_the_images(monkeypatch):
    fake = RejectingBlobDelete({"10.0": DIGEST, "2.3.0.0": DIGEST}, blobs={DIGEST: {"cfg", "layer1"}})
    result = _run(monkeypatch, fake)
    assert result["manifests_removed"] == [DIGEST] and result["links_removed"] == []
    assert result["all_removed"] is True
    assert result["errors"] and all(error.startswith("blob delete") for error in result["errors"])


def test_imgbm_ut_248_registration_waits_while_a_collection_holds_the_lock(tmp_path):
    owner_dir = str(tmp_path / "runs")
    holding, release, done = threading.Event(), threading.Event(), threading.Event()

    def hold():
        with oci_cleanup.owner_lock(owner_dir):
            holding.set()
            release.wait(5)

    def register():
        oci_cleanup.register_run(owner_dir, "runc")
        done.set()

    holder = threading.Thread(target=hold)
    holder.start()
    holding.wait(5)
    waiter = threading.Thread(target=register)
    waiter.start()
    assert not done.wait(0.3)
    release.set()
    holder.join(5)
    waiter.join(5)
    assert done.is_set() and (tmp_path / "runs" / "runc.json").exists()


def test_imgbm_ut_249_collection_is_skipped_while_another_run_is_active(tmp_path):
    oci_cleanup.register_run(str(tmp_path), "other")
    ran, rc, _ = oci_cleanup.collect_when_idle(str(tmp_path), "me", 7800,
                                               [sys.executable, "-c", "raise SystemExit(3)"])
    assert ran is False and rc is None


def test_imgbm_ut_250_collection_runs_when_idle_and_releases_the_lock(tmp_path):
    ran, rc, _ = oci_cleanup.collect_when_idle(str(tmp_path), "me", 7800,
                                               [sys.executable, "-c", "raise SystemExit(3)"])
    assert ran is True and rc == 3
    oci_cleanup.register_run(str(tmp_path), "next")
    assert (tmp_path / "next.json").exists()

