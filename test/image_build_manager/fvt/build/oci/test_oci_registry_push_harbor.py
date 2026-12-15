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

# pylint: disable=line-too-long

"""FVT TC-FVT-008 to TC-FVT-011 against a real Harbor project (FR-2.2, FR-4.2, AC-011).

Runs the real oci_registry_push module and regctl against the Harbor project named by
OMNIA_OCI_HARBOR_HOST, OMNIA_OCI_HARBOR_PORT, OMNIA_OCI_HARBOR_NAMESPACE and
OMNIA_OCI_HARBOR_CA_FILE, with the account in OMNIA_OCI_TEST_USERNAME and
OMNIA_OCI_TEST_PASSWORD. It skips without them. It writes only to a disposable repository
in that namespace and deletes it by digest afterwards, together with the local fixture.
  V-harbor-push:    every tag is copied, the remote digest equals the local digest, a repeat is stable
  V-harbor-policy:  fail_if_exists keeps a tag with the same digest, refuses another digest, and
                    never blocks the OS-version tag
  V-harbor-auth:    a wrong password is classified as auth and is not retried
  V-harbor-project: a missing project is classified and is not retried
"""

import importlib.util
import os
import time
from pathlib import Path

import pytest

from library.functions.oci_provenance_func import (
    LOCAL_REGISTRY,
    _remote_config,
    annotate,
    config_created,
    copy_fixture,
    copy_tag,
    digest,
    new_fixture_repo,
    publish_annotations,
    remote_delete,
    remote_digest,
    remote_env,
    remove_fixture,
)

REPO_ROOT = Path(__file__).resolve().parents[5]
PLUGINS = REPO_ROOT / "src/image_build_manager/plugins"
HOST = os.environ.get("OMNIA_OCI_HARBOR_HOST", "")
PORT = int(os.environ.get("OMNIA_OCI_HARBOR_PORT", "443") or 443)
NAMESPACE = os.environ.get("OMNIA_OCI_HARBOR_NAMESPACE", "")
CA_FILE = os.environ.get("OMNIA_OCI_HARBOR_CA_FILE", "")
ACCOUNT = os.environ.get("OMNIA_OCI_TEST_USERNAME", "")
SECRET = os.environ.get("OMNIA_OCI_TEST_PASSWORD", "")
pytestmark = [
    pytest.mark.x86_64,
    pytest.mark.sanity,
    pytest.mark.skipif(not (HOST and NAMESPACE and CA_FILE and ACCOUNT and SECRET),
                       reason="Harbor test project and account are not set in the environment"),
]


def _push_module():
    import ansible.module_utils  # pylint: disable=import-outside-toplevel
    utils = str(PLUGINS / "module_utils")
    if utils not in ansible.module_utils.__path__:
        ansible.module_utils.__path__.append(utils)
    spec = importlib.util.spec_from_file_location("oci_registry_push_harbor", PLUGINS / "modules/oci_registry_push.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _Module:
    def __init__(self, params):
        self.params, self.result, self.failure = params, None, None

    def exit_json(self, **kwargs):
        self.result = kwargs
        raise SystemExit(0)

    def fail_json(self, **kwargs):
        self.failure = kwargs
        raise RuntimeError(kwargs["msg"])


def _push(module, source, target, **extra):
    params = {"regctl_bin": "/usr/local/bin/regctl", "source_ref": source, "target_ref": target,
              "tag_policy": "overwrite", "os_version_tag": False, "retry_count": 2,
              "timeout_seconds": 120, "backoff_seconds": 1, **extra}
    fake = _Module(params)
    module.AnsibleModule = lambda **_kw: fake
    try:
        module.main()
    except (SystemExit, RuntimeError):
        pass
    return fake


@pytest.fixture
def harbor(monkeypatch):
    """A disposable Harbor repository with two local images of different digests."""
    repo = new_fixture_repo()
    config = _remote_config(HOST, PORT, ACCOUNT, SECRET, CA_FILE)
    env = remote_env(config)
    monkeypatch.setenv("REGCTL_CONFIG", config)
    copy_fixture(repo, "a")
    created = config_created(f"{LOCAL_REGISTRY}/{repo}:a")
    annotate(f"{LOCAL_REGISTRY}/{repo}:a", publish_annotations("fvt_group", "fvt-harbor-push", created))
    copy_tag(repo, "a", "b")
    annotate(f"{LOCAL_REGISTRY}/{repo}:b", publish_annotations("fvt_group", "fvt-harbor-push-other", created))
    remote = f"{HOST}:{PORT}/{NAMESPACE}/{repo}"
    pushed = set()
    yield {"repo": repo, "local": f"{LOCAL_REGISTRY}/{repo}", "remote": remote, "env": env, "pushed": pushed}
    try:
        for tag in list(pushed):
            try:
                remote_delete(remote, remote_digest(f"{remote}:{tag}", env), env)
            except RuntimeError:
                pass
    finally:
        os.remove(config)
        remove_fixture(repo, ["a", "b"])


def test_push_copies_every_tag_and_remote_digest_equals_local(harbor):
    module = _push_module()
    local = digest(f"{harbor['local']}:a")
    for tag in ("10.2", "2.3.0.0"):
        done = _push(module, f"{harbor['local']}:a", f"{harbor['remote']}:{tag}")
        harbor["pushed"].add(tag)
        assert done.result and done.result["action"] == "pushed" and done.result["digest"] == local, done.failure
        assert remote_digest(f"{harbor['remote']}:{tag}", harbor["env"]) == local
    again = _push(module, f"{harbor['local']}:a", f"{harbor['remote']}:10.2")
    assert again.result["digest"] == local


def test_fail_if_exists_policy_against_harbor(harbor):
    module = _push_module()
    first, second = digest(f"{harbor['local']}:a"), digest(f"{harbor['local']}:b")
    assert first != second
    kept = _push(module, f"{harbor['local']}:a", f"{harbor['remote']}:rel", tag_policy="fail_if_exists")
    harbor["pushed"].add("rel")
    assert kept.result["action"] == "pushed"
    same = _push(module, f"{harbor['local']}:a", f"{harbor['remote']}:rel", tag_policy="fail_if_exists")
    assert same.result["action"] == "skipped" and same.result["attempts"] == 0
    refused = _push(module, f"{harbor['local']}:b", f"{harbor['remote']}:rel", tag_policy="fail_if_exists")
    assert refused.failure["error_class"] == "tag_exists"
    assert remote_digest(f"{harbor['remote']}:rel", harbor["env"]) == first
    os_tag = _push(module, f"{harbor['local']}:b", f"{harbor['remote']}:rel", tag_policy="fail_if_exists", os_version_tag=True)
    assert os_tag.result["action"] == "pushed"
    assert remote_digest(f"{harbor['remote']}:rel", harbor["env"]) == second


def test_wrong_password_is_classified_as_auth_and_not_retried(harbor, monkeypatch):
    bad = _remote_config(HOST, PORT, ACCOUNT, SECRET + "-wrong", CA_FILE)
    monkeypatch.setenv("REGCTL_CONFIG", bad)
    started = time.monotonic()
    try:
        done = _push(_push_module(), f"{harbor['local']}:a", f"{harbor['remote']}:auth", retry_count=4, backoff_seconds=10)
    finally:
        os.remove(bad)
    assert done.failure["error_class"] in {"auth", "forbidden"}
    assert time.monotonic() - started < 60


def test_missing_project_is_classified_and_not_retried(harbor):
    started = time.monotonic()
    target = f"{HOST}:{PORT}/zz-no-such-project-{int(started)}/app:1"
    done = _push(_push_module(), f"{harbor['local']}:a", target, retry_count=4, backoff_seconds=10)
    assert done.failure["error_class"] == "not_found"
    assert time.monotonic() - started < 60
