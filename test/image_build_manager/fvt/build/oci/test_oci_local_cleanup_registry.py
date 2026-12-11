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

"""FVT TC-FVT-016, TC-FVT-017 and the garbage-collection check of Story local-image-cleanup (FR-2.3).

Runs the real oci_local_cleanup module and the registry garbage collector against a
disposable registry:3.1.2 container with deletion enabled. It checks that a run deletes
only its own tags, that a tag written by another run survives, that a manifest still
referenced by a tag is kept, and that garbage collection reclaims the blobs of the deleted
image while the untouched image stays pullable. It skips without podman and regctl.
"""

import hashlib
import importlib.util
import json
import shutil
import socket
import subprocess
import time
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[5]
MODULE = REPO_ROOT / "src/image_build_manager/plugins/modules/oci_local_cleanup.py"
IMAGE = "docker.io/library/registry:3.1.2"
pytestmark = [pytest.mark.x86_64, pytest.mark.sanity]


def _run(*args, **kwargs):
    return subprocess.run(args, capture_output=True, text=True, check=False, **kwargs)


def _cleanup_module():
    spec = importlib.util.spec_from_file_location("oci_local_cleanup_fvt", MODULE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture(scope="module")
def registry(tmp_path_factory):
    if not (shutil.which("podman") and shutil.which("regctl")):
        pytest.skip("podman and regctl are required")
    if _run("podman", "image", "exists", IMAGE).returncode != 0:
        pytest.skip(f"{IMAGE} is not available locally")
    root = tmp_path_factory.mktemp("registry")
    port, name = _free_port(), f"fvt-cleanup-{int(time.time())}"
    started = _run("podman", "run", "-d", "--rm", "--name", name, "-p", f"127.0.0.1:{port}:5000",
                   "-e", "REGISTRY_STORAGE_DELETE_ENABLED=true", "-v", f"{root}:/var/lib/registry:Z", IMAGE)
    if started.returncode != 0:
        pytest.skip(f"registry did not start: {started.stderr.strip()[:120]}")
    config = root / "regctl.json"
    host = f"127.0.0.1:{port}"
    config.write_text(json.dumps({"hosts": {host: {"hostname": host, "tls": "disabled"}}}), encoding="utf-8")
    for _ in range(30):
        if _run("regctl", "tag", "ls", f"{host}/probe", env={"REGCTL_CONFIG": str(config), "PATH": "/usr/local/bin:/usr/bin"}).returncode in (0, 1):
            break
        time.sleep(1)
    yield {"host": host, "root": root, "name": name, "config": str(config)}
    _run("podman", "rm", "-f", name)


def _env(registry):
    return {"REGCTL_CONFIG": registry["config"], "PATH": "/usr/local/bin:/usr/bin"}


def _build(tmp_path, marker):
    """Build a tiny image with unique content and return its local reference."""
    ctx = tmp_path / marker
    ctx.mkdir()
    (ctx / "data").write_bytes(marker.encode() * 4096)
    (ctx / "Containerfile").write_text("FROM scratch\nCOPY data /data\n", encoding="utf-8")
    ref = f"localhost/fvt-{marker}:1"
    assert _run("podman", "build", "-q", "-t", ref, str(ctx)).returncode == 0
    return ref


def _push(registry, local, target):
    result = _run("podman", "push", "--tls-verify=false", local, f"{registry['host']}/{target}")
    assert result.returncode == 0, result.stderr


def _digest(registry, ref):
    out = _run("regctl", "image", "digest", ref, env=_env(registry))
    return out.stdout.strip() if out.returncode == 0 else ""


def _blobs(registry):
    return len(list((registry["root"] / "docker/registry/v2/blobs").rglob("data")))


def test_run_deletes_only_its_own_tags_and_gc_reclaims_blobs(registry, tmp_path, monkeypatch):
    for key, value in _env(registry).items():
        monkeypatch.setenv(key, value)
    mine, other = _build(tmp_path, "mine"), _build(tmp_path, "other")
    repo = f"{registry['host']}/node/rhel-slurm"
    for tag in ("10.0", "2.3.0.0"):
        _push(registry, mine, f"node/rhel-slurm:{tag}")
    _push(registry, other, "node/rhel-slurm:other-run")
    own, foreign = _digest(registry, f"{repo}:10.0"), _digest(registry, f"{repo}:other-run")
    assert own and foreign and own != foreign
    before = _blobs(registry)

    module = _cleanup_module()
    result = module.run_cleanup({"regctl_bin": "/usr/local/bin/regctl", "repo": repo, "tags": ["10.0", "2.3.0.0"],
                                 "digest": own, "all_tags": False, "timeout_seconds": 60})

    assert result["removed_tags"] == ["10.0", "2.3.0.0"] and result["all_removed"] and not result["errors"]
    assert result["manifests_removed"] == [own]
    assert _digest(registry, f"{repo}:10.0") == "" and _digest(registry, f"{repo}:other-run") == foreign

    gc = _run("podman", "exec", registry["name"], "registry", "garbage-collect", "--delete-untagged",
              "/etc/distribution/config.yml")
    assert gc.returncode == 0, gc.stderr
    assert _blobs(registry) < before
    assert _run("regctl", "image", "inspect", f"{repo}:other-run", env=_env(registry)).returncode == 0


def test_manifest_shared_with_another_tag_is_kept(registry, tmp_path, monkeypatch):
    for key, value in _env(registry).items():
        monkeypatch.setenv(key, value)
    image = _build(tmp_path, "shared")
    repo = f"{registry['host']}/node/shared"
    _push(registry, image, "node/shared:run-a")
    assert _run("regctl", "image", "copy", f"{repo}:run-a", f"{repo}:run-b", env=_env(registry)).returncode == 0
    digest = _digest(registry, f"{repo}:run-a")

    result = _cleanup_module().run_cleanup({"regctl_bin": "/usr/local/bin/regctl", "repo": repo, "tags": ["run-a"],
                                            "digest": digest, "all_tags": False, "timeout_seconds": 60})

    assert result["removed_tags"] == ["run-a"] and not result["manifests_removed"]
    assert _digest(registry, f"{repo}:run-b") == digest


def _gc(registry):
    result = _run("podman", "exec", registry["name"], "registry", "garbage-collect", "--delete-untagged",
                  "/etc/distribution/config.yml")
    assert result.returncode == 0, result.stderr


def _manifest_blobs(registry, ref):
    doc = json.loads(_run("regctl", "manifest", "get", ref, "--format", "{{json .}}", env=_env(registry)).stdout)
    return [doc["config"]["digest"], *(layer["digest"] for layer in doc["layers"])]


def _blob_readable(registry, repo, digest):
    """True when the registry returns the blob and its bytes hash to the digest it is named after."""
    out = subprocess.run(["regctl", "blob", "get", f"{registry['host']}/{repo}", digest],
                         capture_output=True, env=_env(registry), check=False)
    return out.returncode == 0 and f"sha256:{hashlib.sha256(out.stdout).hexdigest()}" == digest


def _cleanup(registry, repo, tags, digest):
    return _cleanup_module().run_cleanup({"regctl_bin": "/usr/local/bin/regctl", "repo": repo, "tags": tags,
                                          "digest": digest, "all_tags": False, "timeout_seconds": 60})


def test_repository_reused_after_cleanup_and_gc_has_complete_blobs(registry, tmp_path, monkeypatch):
    """A later push into a repository whose image was deleted must write every blob (no stale links)."""
    for key, value in _env(registry).items():
        monkeypatch.setenv(key, value)
    image = _build(tmp_path, "reuse")
    repo = f"{registry['host']}/node/reuse"
    _push(registry, image, "node/reuse:10.0")
    _push(registry, image, "node/reuse:2.3.0.0")
    digest = _digest(registry, f"{repo}:10.0")
    blobs = _manifest_blobs(registry, f"{repo}@{digest}")

    result = _cleanup(registry, repo, ["10.0", "2.3.0.0"], digest)
    assert result["all_removed"] and sorted(result["links_removed"]) == sorted(blobs)
    _gc(registry)
    _push(registry, image, "node/reuse:10.0")

    assert _digest(registry, f"{repo}:10.0") == digest
    assert all(_blob_readable(registry, "node/reuse", blob) for blob in blobs)


def test_other_repository_keeps_shared_blobs_after_cleanup_and_gc(registry, tmp_path, monkeypatch):
    """Removing one repository's link must not remove the data another repository still uses."""
    for key, value in _env(registry).items():
        monkeypatch.setenv(key, value)
    image = _build(tmp_path, "shared-repos")
    _push(registry, image, "node/shared-a:10.0")
    _push(registry, image, "node/shared-b:10.0")
    digest = _digest(registry, f"{registry['host']}/node/shared-a:10.0")
    blobs = _manifest_blobs(registry, f"{registry['host']}/node/shared-b:10.0")

    _cleanup(registry, f"{registry['host']}/node/shared-a", ["10.0"], digest)
    _gc(registry)

    assert all(_blob_readable(registry, "node/shared-b", blob) for blob in blobs)


def test_repository_with_another_image_keeps_its_blobs_and_reuses_the_deleted_image(registry, tmp_path, monkeypatch):
    """Deleting one image of a repository keeps the other image readable and lets the deleted one be pushed again."""
    for key, value in _env(registry).items():
        monkeypatch.setenv(key, value)
    gone, kept = _build(tmp_path, "gone"), _build(tmp_path, "kept")
    repo = f"{registry['host']}/node/mixed"
    _push(registry, gone, "node/mixed:10.0")
    _push(registry, kept, "node/mixed:other-run")
    digest = _digest(registry, f"{repo}:10.0")
    gone_blobs = _manifest_blobs(registry, f"{repo}@{digest}")
    kept_blobs = _manifest_blobs(registry, f"{repo}:other-run")

    result = _cleanup(registry, repo, ["10.0"], digest)
    assert result["manifests_removed"] == [digest] and set(gone_blobs) - set(kept_blobs) == set(result["links_removed"])
    _gc(registry)
    _push(registry, gone, "node/mixed:10.0")

    assert all(_blob_readable(registry, "node/mixed", blob) for blob in gone_blobs)
    assert all(_blob_readable(registry, "node/mixed", blob) for blob in kept_blobs)
