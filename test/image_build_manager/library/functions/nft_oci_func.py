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
"""Helpers for the ER-BSM-004 NFT checks: disposable registries, real faults, large push, budgets.

Only the helpers run commands and touch the network, so the test modules stay free of
inline commands. Every registry is a disposable container on a loopback port, removed
by the caller. The production registry is never addressed.
"""

import datetime as dt
import glob
import hashlib
import http.client
import importlib.util
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import urllib.parse

import ansible.module_utils

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
MODULE_UTILS_DIR = os.path.join(REPO_ROOT, "src", "image_build_manager", "plugins", "module_utils")
if MODULE_UTILS_DIR not in ansible.module_utils.__path__:
    ansible.module_utils.__path__.append(MODULE_UTILS_DIR)
MODULE_PATH = os.path.join(REPO_ROOT, "src", "image_build_manager", "plugins", "modules", "oci_registry_push.py")
_SPEC = importlib.util.spec_from_file_location("oci_registry_push", MODULE_PATH)
PUSH = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(PUSH)

# pylint: disable=wrong-import-position
from ansible.module_utils.oci_push import REMEDIATIONS, classify_error, is_transient  # noqa: E402

REGCTL = shutil.which("regctl") or "/usr/local/bin/regctl"
PODMAN = shutil.which("podman")
REGISTRY_IMAGE = os.environ.get("BSM_NFT_REGISTRY_IMAGE", "docker.io/library/registry:3.1.2")
REPO = "nft/synthetic"
MANIFEST_TYPE = "application/vnd.oci.image.manifest.v1+json"
DEFAULT_LOG_DIR = "/opt/omnia/build_stream/log"
BUDGET_SECONDS = {"tag_and_annotate": 30.0, "dual_output": 60.0, "precheck": 30.0, "deletion": 30.0}
FAULT_TEXT = {
    "auth": "unauthorized: authentication required (HTTP 401)",
    "forbidden": "denied: requested access to the resource is denied (HTTP 403)",
    "quota": "insufficient storage: quota exceeded (HTTP 507)",
    "immutable_tag": "tag is immutable: cannot overwrite (HTTP 412)",
    "timeout": "Get https://registry.example.com/v2/: context deadline exceeded (Client.Timeout exceeded)",
}
UNMATCHED_TEXT = "something unexpected happened"


def regctl_available():
    """Return whether podman and regctl are installed."""
    return bool(PODMAN) and os.path.exists(REGCTL)


def classify(text):
    """Return the error class of a registry failure text."""
    return classify_error(text)


def remediation(error_class):
    """Return the remediation text of an error class."""
    return REMEDIATIONS[error_class]


def transient(error_class):
    """Return whether an error class is retried."""
    return is_transient(error_class)


def real_fault(args):
    """Run regctl read-only against a faulty endpoint; return (returncode, combined output)."""
    result = subprocess.run([REGCTL, *args], capture_output=True, text=True, timeout=60, check=False)
    return result.returncode, result.stderr + result.stdout


def _podman(*args):
    return subprocess.run([PODMAN, *args], capture_output=True, text=True, timeout=300, check=False)


def start_registry(name, port):
    """Start a disposable registry on a loopback port, replacing any leftover container."""
    _podman("rm", "-f", name)
    started = _podman("run", "-d", "--name", name, "-p", f"127.0.0.1:{port}:5000", REGISTRY_IMAGE)
    if started.returncode != 0:
        raise RuntimeError(started.stderr.strip()[-300:])


def stop_registry(name, stop_only=False):
    """Stop (and by default remove) a disposable registry container."""
    if stop_only:
        return _podman("stop", name).returncode == 0
    _podman("rm", "-f", name)
    return True


def start_stopped(name):
    """Start a stopped disposable registry again."""
    return _podman("start", name).returncode == 0


def wait_for_registry(port, seconds=120):
    """Return once the registry answers /v2/, or raise after seconds."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            conn.request("GET", "/v2/")
            status = conn.getresponse().status
            conn.close()
            if status in (200, 401):
                return
        except OSError:
            time.sleep(2)
    raise RuntimeError(f"registry on port {port} did not start")


def set_insecure(port, config):
    """Disable TLS for one disposable registry in the given regctl config file."""
    for _ in range(10):
        setup = subprocess.run([REGCTL, "registry", "set", "--tls", "disabled", f"127.0.0.1:{port}"],
                               env={**os.environ, "REGCTL_CONFIG": config},
                               capture_output=True, text=True, timeout=60, check=False)
        if setup.returncode == 0:
            return
        time.sleep(3)
    raise RuntimeError(setup.stderr.strip()[-300:])


def sha256_file(path):
    """Return the sha256 digest of a file, read in chunks."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(16 * 1024 * 1024), b""):
            digest.update(chunk)
    return "sha256:" + digest.hexdigest()


def put_blob(port, path, digest, size):
    """Upload a file as one blob, streamed so a large layer is never held in memory."""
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
    if reply.status not in (201, 202):
        raise RuntimeError(f"blob upload returned HTTP {reply.status}")


def push_image(port, tag, layer_path):
    """Upload a config and a layer file, then the manifest naming them; return the manifest digest."""
    layer_digest = sha256_file(layer_path)
    put_blob(port, layer_path, layer_digest, os.path.getsize(layer_path))
    config_path = layer_path + ".config.json"
    with open(config_path, "w", encoding="utf-8") as handle:
        json.dump({"architecture": "amd64", "os": "linux",
                   "rootfs": {"type": "layers", "diff_ids": [layer_digest]}}, handle)
    config_digest = sha256_file(config_path)
    put_blob(port, config_path, config_digest, os.path.getsize(config_path))
    manifest = json.dumps({
        "schemaVersion": 2, "mediaType": MANIFEST_TYPE,
        "config": {"mediaType": "application/vnd.oci.image.config.v1+json",
                   "digest": config_digest, "size": os.path.getsize(config_path)},
        "layers": [{"mediaType": "application/vnd.oci.image.layer.v1.tar",
                    "digest": layer_digest, "size": os.path.getsize(layer_path)}],
    }).encode()
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=120)
    conn.request("PUT", f"/v2/{REPO}/manifests/{tag}", body=manifest,
                 headers={"Content-Type": MANIFEST_TYPE})
    reply = conn.getresponse()
    reply.read()
    conn.close()
    if reply.status not in (201, 202):
        raise RuntimeError(f"manifest upload returned HTTP {reply.status}")
    return "sha256:" + hashlib.sha256(manifest).hexdigest()


def make_layer(directory, name, gib, first_byte):
    """Create a sparse file of gib GiB whose content differs by first_byte."""
    path = os.path.join(directory, name)
    with open(path, "wb") as handle:
        handle.truncate(gib * 1024 ** 3)
        handle.seek(0)
        handle.write(bytes([first_byte]))
    return path


def image_digest(port, tag, env):
    """Return the digest regctl reports for a tag on a disposable registry."""
    result = subprocess.run([REGCTL, "image", "digest", f"127.0.0.1:{port}/{REPO}:{tag}"],
                            env=env, capture_output=True, text=True, timeout=600, check=False)
    return result.stdout.strip()


class _Module:
    """Stand-in for AnsibleModule that keeps the real parameters and records the outcome."""

    def __init__(self, **params):
        self.params = params
        self.result = None
        self.failure = None

    def exit_json(self, **kwargs):
        """Record a successful result."""
        self.result = kwargs
        raise SystemExit(0)

    def fail_json(self, **kwargs):
        """Record a failure."""
        self.failure = kwargs
        raise SystemExit(1)


def run_push_module(params, copy_calls):
    """Run the real push module with real regctl; record each image copy call in copy_calls."""
    module = _Module(**params)
    real_module = PUSH.AnsibleModule
    real_run = PUSH.subprocess.run

    def recording_run(args, **kwargs):
        if args and "copy" in args:
            copy_calls.append(time.monotonic())
        return real_run(args, **kwargs)

    PUSH.AnsibleModule = lambda **_kwargs: module
    PUSH.subprocess.run = recording_run
    try:
        PUSH.main()
    except SystemExit:
        pass
    finally:
        PUSH.AnsibleModule = real_module
        PUSH.subprocess.run = real_run
    return module


def _tasks(path):
    rows = []
    with open(path, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            match = re.match(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d+) p=\d+ \| TASK \[(.*?)\]", line)
            if match:
                stamp = dt.datetime.strptime(match.group(1), "%Y-%m-%d %H:%M:%S,%f")
                rows.append((stamp, match.group(2).split(" : ", 1)[-1]))
    durations = []
    for index, (stamp, name) in enumerate(rows):
        following = rows[index + 1][0] if index + 1 < len(rows) else stamp
        durations.append((name, (following - stamp).total_seconds()))
    return durations


TAG_AND_ANNOTATE = (
    "Annotate the local OCI image with provenance",
    "Add the release and catalog-digest tags in the local registry",
    "Read the digest of every local tag",
)
DUAL_OUTPUT = (
    "Verify the local OCI image holds a complete boot set",
    "Read the image config created time of the local OCI image",
) + TAG_AND_ANNOTATE
PRECHECK = ("Check registry endpoint and credentials (Registry V2 API)", "Check Harbor project (namespace) access")
DELETION = ("Delete the tags of each functional group from the local registry",)
PUBLISHED_LINE = re.compile(r"OCI image (pushed|packaged locally):")


def _published(path):
    with open(path, encoding="utf-8", errors="replace") as handle:
        return any(PUBLISHED_LINE.search(line) for line in handle)


def measure_run(path):
    """Return the time of each budgeted step in one run, or None when the run did not publish."""
    if not _published(path):
        return None
    blocks, current = [], None
    precheck = deletion = 0.0
    for name, seconds in _tasks(path):
        if name == "Find the OCI image in the local registry":
            current = {"tag_and_annotate": 0.0, "dual_output": 0.0}
            blocks.append(current)
        if current is not None:
            current["tag_and_annotate"] += seconds if name in TAG_AND_ANNOTATE else 0.0
            current["dual_output"] += seconds if name in DUAL_OUTPUT else 0.0
        precheck += seconds if name in PRECHECK else 0.0
        deletion = max(deletion, seconds) if name in DELETION else deletion
    if not blocks:
        return None
    return {
        "tag_and_annotate": max(b["tag_and_annotate"] for b in blocks),
        "dual_output": max(b["dual_output"] for b in blocks),
        "precheck": precheck,
        "deletion": deletion,
    }


def log_dir():
    """Return the Build Stream log directory: BSM_NFT_LOG_DIR, else the lab default when present."""
    configured = os.environ.get("BSM_NFT_LOG_DIR", "")
    if configured:
        return configured
    return DEFAULT_LOG_DIR if os.path.isdir(DEFAULT_LOG_DIR) else ""


def image_build_logs(directory):
    """Return the image-build playbook logs under a Build Stream log directory."""
    pattern = os.path.join(directory, "**", "build-image_image_build_manager.yml_*.log")
    return sorted(glob.glob(pattern, recursive=True))


def all_logs(directory):
    """Return every log file under a directory."""
    return sorted(glob.glob(os.path.join(directory, "**", "*.log"), recursive=True))


def scratch_dir(prefix):
    """Create a scratch directory for synthetic registry data."""
    return tempfile.mkdtemp(prefix=prefix)


def remove_dir(path):
    """Remove a scratch directory, ignoring errors."""
    shutil.rmtree(path, ignore_errors=True)


def copy_image(src_port, dst_port, tag, env):
    """Copy one tag between two disposable registries; return the completed process."""
    return subprocess.run([REGCTL, "image", "copy", f"127.0.0.1:{src_port}/{REPO}:{tag}",
                           f"127.0.0.1:{dst_port}/{REPO}:{tag}"],
                          env=env, capture_output=True, text=True, timeout=300, check=False)


def make_small_layer(directory, name):
    """Create a small random layer file and return its path."""
    path = os.path.join(directory, name)
    with open(path, "wb") as handle:
        handle.write(b"omnia-nft synthetic layer " + os.urandom(64))
    return path
