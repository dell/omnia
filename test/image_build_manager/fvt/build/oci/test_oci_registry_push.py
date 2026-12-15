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

"""FVT TC-FVT-008 to TC-FVT-011: Harbor push, tag_policy and retry (FR-2.2, FR-4.2).

Runs the real oci_registry_push module and regctl against a disposable registry:3.1.2
that stands in for the external registry. A small proxy in front of it answers HTTP 503
for a short window, to exercise the retry with backoff. It skips without podman and regctl.
  V-push:    every tag is copied and the remote digest equals the local digest
  V-keep:    fail_if_exists keeps a tag that already holds the digest, and repeats are stable
  V-refuse:  fail_if_exists refuses a tag that holds another digest and leaves it unchanged
  V-os-tag:  the OS-version tag is repointed even under fail_if_exists
  V-retry:   transient 5xx answers are retried with backoff and the push then succeeds
  V-fatal:   a permanent failure is classified and is not retried
"""

import http.client
import importlib.util
import json
import shutil
import socket
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[5]
IBM = REPO_ROOT / "src/image_build_manager/plugins"
IMAGE = "docker.io/library/registry:3.1.2"
pytestmark = [pytest.mark.x86_64, pytest.mark.sanity]


def _run(*args, **kwargs):
    return subprocess.run(args, capture_output=True, text=True, check=False, **kwargs)


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _push_module():
    import ansible.module_utils  # pylint: disable=import-outside-toplevel
    utils = str(IBM / "module_utils")
    if utils not in ansible.module_utils.__path__:
        ansible.module_utils.__path__.append(utils)
    return _load(IBM / "modules/oci_registry_push.py", "oci_registry_push_fvt")


class _Proxy:
    """Forwards to the registry and answers 503 until the failure window ends."""

    def __init__(self, upstream_port, fail_seconds):
        self.until = time.monotonic() + fail_seconds
        self.rejected = 0
        outer, port = self, upstream_port

        class Handler(BaseHTTPRequestHandler):
            def _forward(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                if time.monotonic() < outer.until:
                    outer.rejected += 1
                    self.send_response(503)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
                conn.putrequest(self.command, self.path, skip_host=True, skip_accept_encoding=True)
                conn.putheader("Host", f"127.0.0.1:{port}")
                for key, value in self.headers.items():
                    if key.lower() not in ("host", "content-length"):
                        conn.putheader(key, value)
                conn.putheader("Content-Length", str(len(body)))
                conn.endheaders(body)
                resp = conn.getresponse()
                data = resp.read()
                self.send_response(resp.status)
                for key, value in resp.getheaders():
                    if key.lower() not in ("transfer-encoding", "connection"):
                        self.send_header(key, value)
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(data)

            do_GET = do_HEAD = do_PUT = do_POST = do_PATCH = do_DELETE = _forward

            def log_message(self, *_args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()


@pytest.fixture(scope="module")
def registry(tmp_path_factory):
    if not (shutil.which("podman") and shutil.which("regctl")):
        pytest.skip("podman and regctl are required")
    if _run("podman", "image", "exists", IMAGE).returncode != 0:
        pytest.skip(f"{IMAGE} is not available locally")
    root = tmp_path_factory.mktemp("harbor")
    port, name = _free_port(), f"fvt-push-{int(time.time())}"
    if _run("podman", "run", "-d", "--rm", "--name", name, "-p", f"127.0.0.1:{port}:5000",
            "-e", "REGISTRY_STORAGE_DELETE_ENABLED=true", "-v", f"{root}:/var/lib/registry:Z", IMAGE).returncode != 0:
        pytest.skip("registry did not start")
    host = f"127.0.0.1:{port}"
    config = root / "regctl.json"
    config.write_text(json.dumps({"hosts": {host: {"hostname": host, "tls": "disabled"}}}), encoding="utf-8")
    time.sleep(2)
    yield {"host": host, "port": port, "config": config, "tmp": root}
    _run("podman", "rm", "-f", name)


def _env(registry, monkeypatch, extra_hosts=()):
    hosts = {registry["host"]: {"hostname": registry["host"], "tls": "disabled"}}
    for host in extra_hosts:
        hosts[host] = {"hostname": host, "tls": "disabled"}
    registry["config"].write_text(json.dumps({"hosts": hosts}), encoding="utf-8")
    monkeypatch.setenv("REGCTL_CONFIG", str(registry["config"]))


def _image(registry, tmp_path, marker, ref):
    ctx = tmp_path / marker
    ctx.mkdir()
    (ctx / "data").write_bytes(marker.encode() * 2048)
    (ctx / "Containerfile").write_text("FROM scratch\nCOPY data /data\n", encoding="utf-8")
    local = f"localhost/fvt-{marker}:1"
    assert _run("podman", "build", "-q", "-t", local, str(ctx)).returncode == 0
    assert _run("podman", "push", "--tls-verify=false", local, f"{registry['host']}/{ref}").returncode == 0
    return _digest(f"{registry['host']}/{ref}")


def _digest(ref):
    out = _run("regctl", "image", "digest", ref)
    return out.stdout.strip() if out.returncode == 0 else ""


def _params(source, target, **extra):
    return {"regctl_bin": "/usr/local/bin/regctl", "source_ref": source, "target_ref": target,
            "tag_policy": "overwrite", "os_version_tag": False, "retry_count": 2, "timeout_seconds": 60,
            "backoff_seconds": 1, **extra}


class _Module:
    def __init__(self, params):
        self.params, self.result, self.failure = params, None, None

    def exit_json(self, **kwargs):
        self.result = kwargs
        raise SystemExit(0)

    def fail_json(self, **kwargs):
        self.failure = kwargs
        raise RuntimeError(kwargs["msg"])


def _push(module, params):
    fake = _Module(params)
    module.AnsibleModule = lambda **_kw: fake
    try:
        module.main()
    except SystemExit:
        pass
    except RuntimeError:
        pass
    return fake


def test_push_copies_every_tag_and_remote_digest_equals_local(registry, tmp_path, monkeypatch):
    _env(registry, monkeypatch)
    module = _push_module()
    src = _image(registry, tmp_path, "push", "local/app:2.3.0.0")
    for tag in ("10.2", "2.3.0.0"):
        done = _push(module, _params(f"{registry['host']}/local/app:2.3.0.0", f"{registry['host']}/omnia/app:{tag}"))
        assert done.result["action"] == "pushed" and done.result["digest"] == src
        assert _digest(f"{registry['host']}/omnia/app:{tag}") == src


def test_fail_if_exists_keeps_same_digest_refuses_other_digest_and_never_blocks_os_tag(registry, tmp_path, monkeypatch):
    _env(registry, monkeypatch)
    module = _push_module()
    host = registry["host"]
    first = _image(registry, tmp_path, "first", "local/a:1")
    second = _image(registry, tmp_path, "second", "local/b:1")
    assert _push(module, _params(f"{host}/local/a:1", f"{host}/omnia/p:rel", tag_policy="fail_if_exists")).result["action"] == "pushed"
    again = _push(module, _params(f"{host}/local/a:1", f"{host}/omnia/p:rel", tag_policy="fail_if_exists"))
    assert again.result["action"] == "skipped" and again.result["attempts"] == 0
    refused = _push(module, _params(f"{host}/local/b:1", f"{host}/omnia/p:rel", tag_policy="fail_if_exists"))
    assert refused.failure["error_class"] == "tag_exists" and _digest(f"{host}/omnia/p:rel") == first
    os_tag = _push(module, _params(f"{host}/local/b:1", f"{host}/omnia/p:rel", tag_policy="fail_if_exists", os_version_tag=True))
    assert os_tag.result["action"] == "pushed" and _digest(f"{host}/omnia/p:rel") == second


def test_transient_failures_are_retried_with_backoff_and_then_succeed(registry, tmp_path, monkeypatch):
    proxy = _Proxy(registry["port"], fail_seconds=6)
    try:
        host = registry["host"]
        _env(registry, monkeypatch, extra_hosts=[f"127.0.0.1:{proxy.port}"])
        module = _push_module()
        _image(registry, tmp_path, "retry", "local/r:1")
        done = _push(module, _params(f"{host}/local/r:1", f"127.0.0.1:{proxy.port}/omnia/r:1", retry_count=5, backoff_seconds=2))
        assert done.result is not None, done.failure
        assert done.result["attempts"] > 1 and proxy.rejected > 0
        assert _digest(f"{host}/omnia/r:1") == done.result["digest"]
    finally:
        proxy.close()


def test_permanent_failure_is_classified_and_not_retried(registry, tmp_path, monkeypatch):
    _env(registry, monkeypatch)
    module = _push_module()
    started = time.monotonic()
    done = _push(module, _params(f"{registry['host']}/local/does-not-exist:1", f"{registry['host']}/omnia/x:1", retry_count=4, backoff_seconds=5))
    assert done.failure["error_class"] in {"not_found", "unknown"}
    assert time.monotonic() - started < 10
