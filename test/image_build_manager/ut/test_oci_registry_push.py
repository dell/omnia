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
# Applicable rules used: CG-CONFIG-001.5, CG-INPUT-001.5
# ****
"""Unit tests for the Harbor push: retry, backoff, timeout and tag_policy.

Covers TC-UT-011 to TC-UT-013 (FR-2.2, FR-4.2).

regctl and the AnsibleModule runtime are replaced by in-process fakes, so no
registry, network or Ansible run is required.
"""

# Pytest injects fixtures by reusing fixture function names as test arguments,
# and descriptive test names make per-test docstrings redundant.
# pylint: disable=missing-function-docstring,redefined-outer-name,too-few-public-methods
# pylint: disable=protected-access,unused-argument,duplicate-code
# protected-access: the tests drive the module helpers directly with fakes.
# unused-argument: fakes mirror the subprocess and AnsibleModule signatures.
# duplicate-code: the loader mirrors test_oci_boot_ready_check.py by design.

import importlib.util
import subprocess
from pathlib import Path

import ansible.module_utils
import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
MODULE_UTILS_DIR = REPO_ROOT / "src/image_build_manager/plugins/module_utils"
MODULE_PATH = REPO_ROOT / "src/image_build_manager/plugins/modules/oci_registry_push.py"
if str(MODULE_UTILS_DIR) not in ansible.module_utils.__path__:
    ansible.module_utils.__path__.append(str(MODULE_UTILS_DIR))

# The module imports its helpers from ansible.module_utils, which resolves to the path added above.
# pylint: disable=wrong-import-position
from ansible.module_utils import oci_push  # noqa: E402


def _load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


PUSH = _load_module("oci_registry_push_under_test", MODULE_PATH)
LOCAL_DIGEST = "sha256:aaa"
OTHER_DIGEST = "sha256:bbb"
SOURCE = "registry:5000/node/rhel-slurm:2.3.0.0"
TARGET = "harbor.example.com/omnia/node/rhel-slurm:2.3.0.0"


class ModuleFailure(Exception):
    """Raised by the fake module where AnsibleModule would call fail_json."""

    def __init__(self, kwargs):
        super().__init__(kwargs["msg"])
        self.kwargs = kwargs


class FakeModule:
    """Stand-in for AnsibleModule that records exit_json and raises on fail_json."""

    def __init__(self, **params):
        self.params = {
            "regctl_bin": "/usr/local/bin/regctl",
            "source_ref": SOURCE,
            "target_ref": TARGET,
            "tag_policy": "overwrite",
            "os_version_tag": False,
            "retry_count": 2,
            "timeout_seconds": 30,
            "backoff_seconds": 2,
            **params,
        }
        self.result = None

    def fail_json(self, **kwargs):
        raise ModuleFailure(kwargs)

    def exit_json(self, **kwargs):
        self.result = kwargs
        raise SystemExit(0)


class FakeRegctl:
    """Scripted regctl: digest replies per reference and a queue of copy outcomes."""

    def __init__(self, local=LOCAL_DIGEST, remote=None, copies=(), remote_after=None):
        self.local, self.remote, self.remote_after = local, remote, remote_after
        self.copies = list(copies)
        self.copy_calls = 0

    def __call__(self, args, **_kwargs):
        if args[1:3] == ["image", "digest"]:
            if args[3] == SOURCE:
                return subprocess.CompletedProcess(args, 0, stdout=self.local + "\n", stderr="")
            digest = self.remote_after if self.copy_calls and self.remote_after else self.remote
            if digest is None:
                return subprocess.CompletedProcess(args, 1, stdout="", stderr="manifest unknown")
            return subprocess.CompletedProcess(args, 0, stdout=digest + "\n", stderr="")
        self.copy_calls += 1
        stderr = self.copies.pop(0) if self.copies else ""
        return subprocess.CompletedProcess(args, 1 if stderr else 0, stdout="", stderr=stderr)


@pytest.fixture
def sleeps(monkeypatch):
    recorded = []
    monkeypatch.setattr(PUSH.time, "sleep", recorded.append)
    return recorded


def _run(monkeypatch, fake, **params):
    module = FakeModule(**params)
    monkeypatch.setattr(PUSH, "AnsibleModule", lambda **_kwargs: module)
    monkeypatch.setattr(PUSH.subprocess, "run", fake)
    with pytest.raises(SystemExit):
        PUSH.main()
    return module.result


def _run_failing(monkeypatch, fake, **params):
    module = FakeModule(**params)
    monkeypatch.setattr(PUSH, "AnsibleModule", lambda **_kwargs: module)
    monkeypatch.setattr(PUSH.subprocess, "run", fake)
    with pytest.raises(ModuleFailure) as failure:
        PUSH.main()
    return failure.value.kwargs


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Error: 429 Too Many Requests", "unavailable"),
        ("received unexpected HTTP status: 503 Service Unavailable", "unavailable"),
        ("502 Bad Gateway", "unavailable"),
        ("context deadline exceeded", "timeout"),
        ("x509: certificate signed by unknown authority", "tls"),
        ("dial tcp: lookup harbor.example.com: no such host", "dns"),
        ("dial tcp 192.0.2.10:443: connection refused", "connect"),
        ("401 Unauthorized", "auth"),
        ("403 Forbidden", "forbidden"),
        ("404 not found", "not_found"),
        ("failed to send blob post: empty challenge header", "not_found"),
        ("507 Insufficient Storage", "quota"),
        ("412 tag is immutable", "immutable_tag"),
        ("something else", "unknown"),
        ("", "unknown"),
    ],
)
def test_imgbm_ut_194_error_classification(text, expected):
    assert oci_push.classify_error(text) == expected


def test_imgbm_ut_195_only_rate_limit_server_and_timeout_are_transient():
    transient = {name for name in oci_push.REMEDIATIONS if oci_push.is_transient(name)}
    assert transient == {"timeout", "unavailable"}


def test_imgbm_ut_196_backoff_doubles_and_is_capped():
    assert [oci_push.backoff_delay(n, 2) for n in range(4)] == [2, 4, 8, 16]
    assert oci_push.backoff_delay(10, 2) == oci_push.BACKOFF_CAP_SECONDS


def test_imgbm_ut_197_every_error_class_has_one_remediation_without_credentials():
    for name, text in oci_push.REMEDIATIONS.items():
        assert text and "password" not in text.lower().replace("oci_registry_password", ""), name


@pytest.mark.parametrize(
    "policy,is_os,remote,expected",
    [
        ("overwrite", False, OTHER_DIGEST, "push"),
        ("fail_if_exists", True, OTHER_DIGEST, "push"),
        ("fail_if_exists", False, "", "push"),
        ("fail_if_exists", False, LOCAL_DIGEST, "skip"),
        ("fail_if_exists", False, OTHER_DIGEST, "fail"),
    ],
)
def test_imgbm_ut_198_tag_policy_decisions(policy, is_os, remote, expected):
    assert oci_push.tag_action(policy, is_os, remote, LOCAL_DIGEST) == expected


def test_imgbm_ut_199_push_succeeds_and_verifies_remote_digest(monkeypatch, sleeps):
    result = _run(monkeypatch, FakeRegctl(remote=LOCAL_DIGEST))
    assert result["action"] == "pushed" and result["attempts"] == 1
    assert result["digest"] == LOCAL_DIGEST
    assert sleeps == []


def test_imgbm_ut_200_transient_failures_are_retried_with_backoff(monkeypatch, sleeps):
    fake = FakeRegctl(
        remote=LOCAL_DIGEST, copies=["429 Too Many Requests", "503 Service Unavailable"]
    )
    result = _run(monkeypatch, fake)
    assert result["attempts"] == 3 and fake.copy_calls == 3
    assert sleeps == [2, 4]


def test_imgbm_ut_201_retries_stop_after_retry_count(monkeypatch, sleeps):
    fake = FakeRegctl(copies=["503 Service Unavailable"] * 5)
    failure = _run_failing(monkeypatch, fake, retry_count=1)
    assert failure["error_class"] == "unavailable" and fake.copy_calls == 2
    assert TARGET in failure["msg"] and "503" not in failure["msg"]


def test_imgbm_ut_202_permanent_failure_is_not_retried(monkeypatch, sleeps):
    fake = FakeRegctl(copies=["401 Unauthorized"])
    failure = _run_failing(monkeypatch, fake)
    assert failure["error_class"] == "auth" and fake.copy_calls == 1 and sleeps == []


def test_imgbm_ut_203_timeout_is_classified_and_retried(monkeypatch, sleeps):
    def run(args, **_kwargs):
        if args[1:3] == ["image", "digest"]:
            return subprocess.CompletedProcess(args, 0, stdout=LOCAL_DIGEST, stderr="")
        raise subprocess.TimeoutExpired(args, 30)

    failure = _run_failing(monkeypatch, run, retry_count=1)
    assert failure["error_class"] == "timeout" and sleeps == [2]


def test_imgbm_ut_204_fail_if_exists_keeps_a_tag_with_the_same_digest(monkeypatch, sleeps):
    fake = FakeRegctl(remote=LOCAL_DIGEST)
    result = _run(monkeypatch, fake, tag_policy="fail_if_exists")
    assert result["action"] == "skipped" and fake.copy_calls == 0


def test_imgbm_ut_205_fail_if_exists_refuses_a_tag_with_another_digest(monkeypatch, sleeps):
    fake = FakeRegctl(remote=OTHER_DIGEST)
    failure = _run_failing(monkeypatch, fake, tag_policy="fail_if_exists")
    assert failure["error_class"] == "tag_exists" and fake.copy_calls == 0


def test_imgbm_ut_206_os_version_tag_is_never_blocked(monkeypatch, sleeps):
    fake = FakeRegctl(remote=OTHER_DIGEST, remote_after=LOCAL_DIGEST)
    result = _run(monkeypatch, fake, tag_policy="fail_if_exists", os_version_tag=True)
    assert result["action"] == "pushed" and fake.copy_calls == 1


def test_imgbm_ut_207_immutable_tag_failure_names_the_target(monkeypatch, sleeps):
    fake = FakeRegctl(remote=OTHER_DIGEST, copies=["412 tag is immutable"])
    failure = _run_failing(monkeypatch, fake)
    assert failure["error_class"] == "immutable_tag" and TARGET in failure["msg"]


def test_imgbm_ut_208_remote_digest_mismatch_fails_the_push(monkeypatch, sleeps):
    failure = _run_failing(monkeypatch, FakeRegctl(remote=OTHER_DIGEST))
    assert failure["error_class"] == "digest_mismatch"


def test_imgbm_ut_209_missing_local_image_fails_before_any_copy(monkeypatch, sleeps):
    def run(args, **_kwargs):
        return subprocess.CompletedProcess(args, 1, stdout="", stderr="404 not found")

    failure = _run_failing(monkeypatch, run)
    assert failure["error_class"] == "not_found"


def test_imgbm_ut_221_os_version_tag_is_pushed_last():
    text = (REPO_ROOT / "src/image_build_manager/roles/build_os_images/tasks/publish_oci_image.yml").read_text()
    push = text.split("oci_registry_push:", 1)[1].split("- name:", 1)[0]
    assert 'loop: "{{ _fg_tags | reverse | list }}"' in push
