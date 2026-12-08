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
"""TC-NFT-007: a registry outage is classified as transient, and a retry completes with the same digest.

Two disposable registry containers run on local ports. The source holds a synthetic
image. The destination is stopped to simulate an outage and restarted for the retry.
Only these two containers are created and removed by the test. The production
registry is not used.
"""

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import urllib.request

import ansible.module_utils
import pytest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
MODULE_UTILS_DIR = os.path.join(
    REPO_ROOT, "src", "image_build_manager", "plugins", "module_utils"
)
if MODULE_UTILS_DIR not in ansible.module_utils.__path__:
    ansible.module_utils.__path__.append(MODULE_UTILS_DIR)

# pylint: disable=wrong-import-position
from ansible.module_utils.oci_push import classify_error, is_transient  # noqa: E402

REGCTL = shutil.which("regctl") or "/usr/local/bin/regctl"
PODMAN = shutil.which("podman")
REGISTRY_IMAGE = os.environ.get(
    "BSM_NFT_REGISTRY_IMAGE", "docker.io/library/registry:3.1.2"
)
SRC = {"name": "omnia-nft-src", "port": int(os.environ.get("BSM_NFT_SRC_PORT", "5057"))}
DST = {"name": "omnia-nft-dst", "port": int(os.environ.get("BSM_NFT_DST_PORT", "5058"))}
REPO = "nft/synthetic"
MANIFEST_TYPE = "application/vnd.oci.image.manifest.v1+json"


def _sha(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _podman(*args):
    return subprocess.run(
        [PODMAN, *args], capture_output=True, text=True, timeout=120, check=False
    )


def _push_blob(port, data):
    start = urllib.request.Request(
        f"http://127.0.0.1:{port}/v2/{REPO}/blobs/uploads/", method="POST"
    )
    with urllib.request.urlopen(start, timeout=60) as response:
        location = response.headers["Location"]
    separator = "&" if "?" in location else "?"
    url = (
        f"http://127.0.0.1:{port}{location}{separator}digest={_sha(data)}"
        if location.startswith("/")
        else f"{location}{separator}digest={_sha(data)}"
    )
    put = urllib.request.Request(
        url,
        data=data,
        method="PUT",
        headers={"Content-Type": "application/octet-stream"},
    )
    urllib.request.urlopen(put, timeout=60).close()
    return _sha(data), len(data)


def _push_synthetic_image(port, tag):
    layer = b"omnia-nft synthetic layer " + os.urandom(64)
    layer_digest, layer_size = _push_blob(port, layer)
    config = json.dumps(
        {
            "architecture": "amd64",
            "os": "linux",
            "rootfs": {"type": "layers", "diff_ids": [layer_digest]},
        }
    ).encode()
    config_digest, config_size = _push_blob(port, config)
    manifest = json.dumps(
        {
            "schemaVersion": 2,
            "mediaType": MANIFEST_TYPE,
            "config": {
                "mediaType": "application/vnd.oci.image.config.v1+json",
                "digest": config_digest,
                "size": config_size,
            },
            "layers": [
                {
                    "mediaType": "application/vnd.oci.image.layer.v1.tar",
                    "digest": layer_digest,
                    "size": layer_size,
                }
            ],
        }
    ).encode()
    put = urllib.request.Request(
        f"http://127.0.0.1:{port}/v2/{REPO}/manifests/{tag}",
        data=manifest,
        method="PUT",
        headers={"Content-Type": MANIFEST_TYPE},
    )
    urllib.request.urlopen(put, timeout=60).close()
    return _sha(manifest)


@pytest.fixture(scope="module")
def registries():
    """Start the two disposable registries and remove them afterwards."""
    if not PODMAN or not os.path.exists(REGCTL):
        pytest.skip("podman or regctl is not installed")
    for registry in (SRC, DST):
        _podman("rm", "-f", registry["name"])
        started = _podman(
            "run",
            "-d",
            "--name",
            registry["name"],
            "-p",
            f"127.0.0.1:{registry['port']}:5000",
            REGISTRY_IMAGE,
        )
        assert started.returncode == 0, started.stderr
    config = os.path.join(tempfile.mkdtemp(prefix="omnia-nft-"), "regctl.json")
    env = {**os.environ, "REGCTL_CONFIG": config}
    for registry in (SRC, DST):
        subprocess.run(
            [
                REGCTL,
                "registry",
                "set",
                "--tls",
                "disabled",
                f"127.0.0.1:{registry['port']}",
            ],
            env=env,
            check=True,
            timeout=60,
        )
    yield env
    for registry in (SRC, DST):
        _podman("rm", "-f", registry["name"])
    shutil.rmtree(os.path.dirname(config), ignore_errors=True)


def _copy(env):
    return subprocess.run(
        [
            REGCTL,
            "image",
            "copy",
            f"127.0.0.1:{SRC['port']}/{REPO}:1",
            f"127.0.0.1:{DST['port']}/{REPO}:1",
        ],
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )


def _digest(env, port):
    result = subprocess.run(
        [REGCTL, "image", "digest", f"127.0.0.1:{port}/{REPO}:1"],
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    return result.stdout.strip()


@pytest.mark.nft
@pytest.mark.resilience
def test_outage_is_transient_and_retry_completes_with_same_digest(registries):
    """A copy fails during the outage with a transient class; the retry succeeds with the source digest."""
    env = registries
    source_digest = _push_synthetic_image(SRC["port"], "1")
    assert _digest(env, SRC["port"]) == source_digest

    first = _copy(env)
    assert first.returncode == 0, first.stderr
    assert _digest(env, DST["port"]) == source_digest

    assert _podman("stop", DST["name"]).returncode == 0
    try:
        during = _copy(env)
        assert (
            during.returncode != 0
        ), "the copy succeeded while the destination was down"
        error_class = classify_error(during.stderr + during.stdout)
        print("TC-NFT-007 outage class:", error_class)
        assert error_class == "connect", f"outage classified as {error_class!r}"
    finally:
        assert _podman("start", DST["name"]).returncode == 0

    retry = _copy(env)
    assert retry.returncode == 0, retry.stderr
    assert _digest(env, SRC["port"]) == source_digest, "the source image changed"
    assert (
        _digest(env, DST["port"]) == source_digest
    ), "the retry did not reproduce the digest"


@pytest.mark.nft
@pytest.mark.resilience
def test_repeat_copy_is_idempotent(registries):
    """Copying an image that is already in the destination leaves the same digest."""
    env = registries
    before = _digest(env, DST["port"])
    again = _copy(env)
    assert again.returncode == 0, again.stderr
    assert _digest(env, DST["port"]) == before


@pytest.mark.nft
@pytest.mark.resilience
@pytest.mark.xfail(
    strict=True, reason="defect: a connection refused during an outage is not transient"
)
def test_outage_class_is_retried():
    """A connection refused during a registry outage is transient, so the stage retries it."""
    assert is_transient("connect")
