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
# Applicable rules used: CG-DOCKER-001.4, CG-DOCKER-001.2
# ****
"""TC-NFT-005: a 10 GiB image pushes within timeout_seconds; a short timeout is retried, then reported.

Two disposable registries run on local ports. The source holds two synthetic
images, each with one layer of the configured size. The real push module runs
the real regctl. Only the two containers and the data directory created by the
test are used, and they are removed afterwards.
"""

import hashlib
import http.client
import importlib.util
import json
import os
import shutil
import subprocess
import time
import urllib.parse

import ansible.module_utils
import pytest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
MODULE_UTILS_DIR = os.path.join(REPO_ROOT, "src", "image_build_manager", "plugins", "module_utils")
if MODULE_UTILS_DIR not in ansible.module_utils.__path__:
    ansible.module_utils.__path__.append(MODULE_UTILS_DIR)
MODULE_PATH = os.path.join(REPO_ROOT, "src", "image_build_manager", "plugins", "modules", "oci_registry_push.py")
_SPEC = importlib.util.spec_from_file_location("oci_registry_push", MODULE_PATH)
PUSH = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(PUSH)

REGCTL = shutil.which("regctl") or "/usr/local/bin/regctl"
PODMAN = shutil.which("podman")
REGISTRY_IMAGE = os.environ.get("BSM_NFT_REGISTRY_IMAGE", "docker.io/library/registry:3.1.2")
SRC = {"name": "omnia-nft-large-src", "port": int(os.environ.get("BSM_NFT_LARGE_SRC_PORT", "5059"))}
DST = {"name": "omnia-nft-large-dst", "port": int(os.environ.get("BSM_NFT_LARGE_DST_PORT", "5060"))}
DATA_DIR = os.environ.get("BSM_NFT_LARGE_DIR", "/root/workdir/omnia-nft-large")
LAYER_GIB = int(os.environ.get("BSM_NFT_LARGE_GIB", "10"))
REPO = "nft/large"
MANIFEST_TYPE = "application/vnd.oci.image.manifest.v1+json"
EVIDENCE = os.environ.get("BSM_NFT_EVIDENCE_DIR", "")


def _podman(*args):
    return subprocess.run([PODMAN, *args], capture_output=True, text=True, timeout=300, check=False)


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(16 * 1024 * 1024), b""):
            digest.update(chunk)
    return "sha256:" + digest.hexdigest()


def _put_blob(port, path, digest, size):
    """Upload a file as one blob, streamed so the layer is never held in memory."""
    start = http.client.HTTPConnection("127.0.0.1", port, timeout=120)
    start.request("POST", f"/v2/{REPO}/blobs/uploads/")
    response = start.getresponse()
    response.read()
    location = response.getheader("Location")
    start.close()
    separator = "&" if "?" in location else "?"
    target = f"{location}{separator}digest={urllib.parse.quote(digest, safe=':')}"
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3600)
    with open(path, "rb") as body:
        conn.request("PUT", target, body=body, headers={
            "Content-Type": "application/octet-stream", "Content-Length": str(size)})
        reply = conn.getresponse()
        reply.read()
    conn.close()
    assert reply.status in (201, 202), f"blob upload returned HTTP {reply.status}"


def _push_image(port, tag, layer_path):
    """Upload a config and the large layer, then the manifest that names them."""
    layer_digest = _sha256_file(layer_path)
    layer_size = os.path.getsize(layer_path)
    _put_blob(port, layer_path, layer_digest, layer_size)
    config_path = layer_path + ".config.json"
    with open(config_path, "w", encoding="utf-8") as handle:
        json.dump({"architecture": "amd64", "os": "linux",
                   "rootfs": {"type": "layers", "diff_ids": [layer_digest]}}, handle)
    config_digest = _sha256_file(config_path)
    _put_blob(port, config_path, config_digest, os.path.getsize(config_path))
    manifest = json.dumps({
        "schemaVersion": 2, "mediaType": MANIFEST_TYPE,
        "config": {"mediaType": "application/vnd.oci.image.config.v1+json",
                   "digest": config_digest, "size": os.path.getsize(config_path)},
        "layers": [{"mediaType": "application/vnd.oci.image.layer.v1.tar",
                    "digest": layer_digest, "size": layer_size}],
    }).encode()
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=120)
    conn.request("PUT", f"/v2/{REPO}/manifests/{tag}", body=manifest,
                 headers={"Content-Type": MANIFEST_TYPE})
    reply = conn.getresponse()
    reply.read()
    conn.close()
    assert reply.status in (201, 202), f"manifest upload returned HTTP {reply.status}"
    return "sha256:" + hashlib.sha256(manifest).hexdigest()


def _make_layer(name, first_byte):
    """Create a sparse file of LAYER_GIB GiB whose content differs by first byte."""
    path = os.path.join(DATA_DIR, name)
    with open(path, "wb") as handle:
        handle.truncate(LAYER_GIB * 1024 ** 3)
        handle.seek(0)
        handle.write(bytes([first_byte]))
    return path


class _Module:
    """Stand-in for AnsibleModule that keeps the real parameters and records the outcome."""

    def __init__(self, **params):
        self.params = params
        self.result = None
        self.failure = None

    def exit_json(self, **kwargs):
        self.result = kwargs
        raise SystemExit(0)

    def fail_json(self, **kwargs):
        self.failure = kwargs
        raise SystemExit(1)


def _run_module(monkeypatch, params, record):
    """Run the real module main; record every regctl call without changing its behaviour."""
    module = _Module(**params)
    monkeypatch.setattr(PUSH, "AnsibleModule", lambda **_kwargs: module)
    real_run = PUSH.subprocess.run

    def recording_run(*args, **kwargs):
        if args and "copy" in args[0]:
            record.append(time.monotonic())
        return real_run(*args, **kwargs)

    monkeypatch.setattr(PUSH.subprocess, "run", recording_run)
    try:
        PUSH.main()
    except SystemExit:
        pass
    return module


def _digest(port, tag):
    result = subprocess.run([REGCTL, "image", "digest", f"127.0.0.1:{port}/{REPO}:{tag}"],
                            env=os.environ, capture_output=True, text=True, timeout=600, check=False)
    return result.stdout.strip()


def _wait_for_registry(port, seconds=120):
    """Return once the registry answers /v2/, or fail after seconds."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            conn.request("GET", "/v2/")
            if conn.getresponse().status in (200, 401):
                conn.close()
                return
        except OSError:
            time.sleep(2)
    raise AssertionError(f"registry on port {port} did not start")


@pytest.fixture(scope="module")
def large_registries():
    """Start the source and destination registries and the synthetic layers; remove all afterwards."""
    if not PODMAN or not os.path.exists(REGCTL):
        pytest.skip("podman or regctl is not installed")
    os.makedirs(DATA_DIR, exist_ok=True)
    for registry in (SRC, DST):
        _podman("rm", "-f", registry["name"])
        started = _podman("run", "-d", "--name", registry["name"], "-p",
                          f"127.0.0.1:{registry['port']}:5000", REGISTRY_IMAGE)
        assert started.returncode == 0, started.stderr
    config = os.path.join(DATA_DIR, "regctl.json")
    for registry in (SRC, DST):
        _wait_for_registry(registry["port"])
        for _ in range(10):
            setup = subprocess.run([REGCTL, "registry", "set", "--tls", "disabled",
                                    f"127.0.0.1:{registry['port']}"],
                                   env={**os.environ, "REGCTL_CONFIG": config},
                                   capture_output=True, text=True, timeout=60, check=False)
            if setup.returncode == 0:
                break
            time.sleep(3)
        assert setup.returncode == 0, setup.stderr
    os.environ["REGCTL_CONFIG"] = config
    try:
        yield {"config": config}
    finally:
        os.environ.pop("REGCTL_CONFIG", None)
        for registry in (SRC, DST):
            _podman("rm", "-f", registry["name"])
        shutil.rmtree(DATA_DIR, ignore_errors=True)


@pytest.mark.nft
@pytest.mark.skipif(not PODMAN, reason="podman is not installed")
def test_large_image_pushes_within_timeout(large_registries, monkeypatch):
    """A 10 GiB image pushes within timeout_seconds, and the destination digest matches the source."""
    layer = _make_layer("layer-a.bin", 0x41)
    source_digest = _push_image(SRC["port"], "large", layer)
    started = time.monotonic()
    module = _run_module(monkeypatch, {
        "regctl_bin": REGCTL,
        "source_ref": f"127.0.0.1:{SRC['port']}/{REPO}:large",
        "target_ref": f"127.0.0.1:{DST['port']}/{REPO}:large",
        "timeout_seconds": 3600, "retry_count": 2, "backoff_seconds": 1,
        "tag_policy": "overwrite", "os_version_tag": False,
    }, [])
    elapsed = time.monotonic() - started
    assert module.failure is None, module.failure
    assert module.result and module.result.get("changed") is not None
    assert _digest(DST["port"], "large") == source_digest, "destination digest differs from source"
    if EVIDENCE:
        with open(os.path.join(EVIDENCE, "tc-nft-005-large-push.json"), "w", encoding="utf-8") as handle:
            json.dump({"layer_gib": LAYER_GIB, "push_seconds": round(elapsed, 1),
                       "timeout_seconds": 3600, "digest": source_digest}, handle, indent=2)


@pytest.mark.nft
@pytest.mark.skipif(not PODMAN, reason="podman is not installed")
def test_short_timeout_is_retried_then_reported_as_timeout(large_registries, monkeypatch):
    """A timeout shorter than the push is retried retry_count times, then fails with the timeout class."""
    layer = _make_layer("layer-b.bin", 0x42)
    _push_image(SRC["port"], "large2", layer)
    attempts = []
    module = _run_module(monkeypatch, {
        "regctl_bin": REGCTL,
        "source_ref": f"127.0.0.1:{SRC['port']}/{REPO}:large2",
        "target_ref": f"127.0.0.1:{DST['port']}/{REPO}:large2",
        "timeout_seconds": 5, "retry_count": 2, "backoff_seconds": 1,
        "tag_policy": "overwrite", "os_version_tag": False,
    }, attempts)
    assert module.failure is not None, "a 5 second timeout should not complete a 10 GiB push"
    assert len(attempts) == 3, f"expected 1 attempt and 2 retries, got {len(attempts)} regctl calls"
    assert "timeout" in json.dumps(module.failure), module.failure
    if EVIDENCE:
        with open(os.path.join(EVIDENCE, "tc-nft-005-timeout.json"), "w", encoding="utf-8") as handle:
            json.dump({"attempts": len(attempts), "failure": module.failure}, handle, indent=2)
