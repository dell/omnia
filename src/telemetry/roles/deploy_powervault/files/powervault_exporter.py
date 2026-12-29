#!/usr/bin/env python3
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

"""Prometheus exporter for the Dell PowerVault ME REST API (standard library only).

On every scrape the exporter logs in to the array (HTTP basic authentication,
session key read from .status[0].response), sends each configured request as a
GET with the "datatype: json" and "sessionKey" headers, and converts the JSON
responses to Prometheus text format.

The exporter always connects over HTTPS and always verifies the array
certificate (chain and host name) against POWERVAULT_CA_FILE; there is no
insecure mode. Credentials are only sent after the TLS handshake succeeds.

The metrics endpoint listens on 0.0.0.0:METRICS_PORT because it runs in a pod
and must be reachable from vmagent through the ClusterIP Service. It serves
plain HTTP inside the cluster and has no authentication, so it must not be
exposed outside the cluster.

Configuration (environment variables):
  POWERVAULT_ENDPOINT, POWERVAULT_PORT, POWERVAULT_LOGIN_PATH,
  POWERVAULT_REQUESTS (JSON list of {name, path, label_keys}),
  POWERVAULT_CA_FILE (required), POWERVAULT_AUTH_USERNAME,
  POWERVAULT_AUTH_PASSWORD, POWERVAULT_TIMEOUT, METRICS_PORT
"""

import base64
import json
import os
import re
import ssl
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

NUMBER_RE = re.compile(r"^-?\d+(\.\d+)?([eE][-+]?\d+)?$")
SKIP_KEYS = {"meta", "oid", "basetype"}
PRIMARY_KEYS = ("durable-id", "primary-key", "component-id")
DISPLAY_NAME_KEYS = ("name", "volume-name", "sensor-name", "nickname")
LEADING_ZERO_RE = re.compile(r"^0\d+$")
PERCENT_RE = re.compile(r"^-?\d+(\.\d+)?\s*%$")
FORMATTED_RE = re.compile(r"^(-?\d[\d,]*(?:\.\d+)?)\s*([A-Za-z°/]{1,12})$")
IDENTITY_TOKENS = {"id", "name", "serial", "wwn", "wwnn", "slot", "index", "port", "key"}
NON_IDENTITY_TOKENS = {
    "vendor", "product", "scsi", "platform", "brand", "model", "version", "revision",
    "sku", "part", "pci", "position", "type", "contact", "information", "location",
}
NOISY_TOKENS = {"time", "date", "timestamp", "stamp"}
MAX_LABEL_LENGTH = 128


def sanitize(name):
    """Return a valid Prometheus metric/label name fragment."""
    name = re.sub(r"[^a-zA-Z0-9_]", "_", str(name))
    return ("_" + name) if name[:1].isdigit() else name


def escape_label(value):
    """Escape a label value for the Prometheus text format."""
    return str(value).replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def tokens(key):
    """Split a response key into lowercase tokens."""
    return set(re.split(r"[-_ ]+", str(key).lower()))


def to_number(value):
    """Convert a JSON value to float when it is numeric, otherwise return None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str) and NUMBER_RE.match(value.strip()):
        return float(value.strip())
    return None


def is_identity_key(key, label_keys, has_primary):
    """Return True when a key identifies an object and is stable enough to be a label.

    Objects that have a primary key (durable-id, primary-key, component-id) are
    identified by it plus their display name (name, volume-name, nickname). Other identifier-like keys (slot, serial number,
    WWN, ...) of such objects are descriptive and go to the info metric, which
    keeps the value metrics at a handful of stable labels. Objects without a
    primary key, such as the system itself, use all identifier-like keys.
    """
    if key in label_keys:
        return True
    if has_primary:
        return key in PRIMARY_KEYS or key in DISPLAY_NAME_KEYS
    key_tokens = tokens(key)
    return bool(key_tokens & IDENTITY_TOKENS) and not key_tokens & NON_IDENTITY_TOKENS \
        and not str(key).endswith("-numeric")


def metric_name(request, path, key, strip_prefix=""):
    """Build powervault_<request>_<path>_<key>, dropping a repeated path prefix from the key."""
    key = str(key)
    if strip_prefix and key.startswith(strip_prefix + "-") and len(key) > len(strip_prefix) + 1:
        key = key[len(strip_prefix) + 1:]
    parts = [sanitize(p) for p in path] + [sanitize(key)]
    return ("powervault_" + request + "_" + "_".join(parts)).replace("-", "_")


def flatten(obj, request, labels, samples, label_keys, path=()):
    """Walk a decoded JSON document and append (metric, labels, value) samples.

    Numeric values become gauges that carry only identity labels (names, IDs,
    serial numbers, ...). All other text goes to a separate "<object>_info"
    metric, so changing text such as a health reason never creates new series
    for the value metrics.
    """
    if isinstance(obj, list):
        for item in obj:
            flatten(item, request, labels, samples, label_keys, path)
        return
    if not isinstance(obj, dict):
        return

    identity = dict(labels)
    info = {}
    units = {}
    values = {}
    nested = []
    has_primary = any(k in obj and not isinstance(obj[k], (dict, list)) for k in PRIMARY_KEYS)
    object_name = obj.get("object-name")
    if object_name:
        identity["object"] = str(object_name)
    for key, value in obj.items():
        if key in SKIP_KEYS or key == "object-name":
            continue
        if isinstance(value, (dict, list)):
            nested.append((key, value))
            continue
        text = str(value).lower() if isinstance(value, bool) else str(value)
        if is_identity_key(key, label_keys, has_primary):
            if text and len(text) <= MAX_LABEL_LENGTH:
                identity[sanitize(key)] = text
            continue
        number = to_number(value)
        if isinstance(value, str) and (tokens(key) & (IDENTITY_TOKENS | NON_IDENTITY_TOKENS)
                                       or LEADING_ZERO_RE.match(value.strip())):
            number = None
        elif number is None and isinstance(value, str) and PERCENT_RE.match(value.strip()):
            number = float(value.strip().rstrip("%").strip())
        if number is not None and not (has_primary and tokens(key) & IDENTITY_TOKENS
                                       and not str(key).endswith("-numeric")):
            values[key] = number
        elif not text or len(text) > MAX_LABEL_LENGTH or tokens(key) & NOISY_TOKENS:
            continue
        elif isinstance(value, str) and FORMATTED_RE.match(text.strip()):
            if f"{key}-numeric" in obj:
                continue
            match = FORMATTED_RE.match(text.strip())
            values[key] = float(match.group(1).replace(",", ""))
            units[sanitize(key) + "_unit"] = match.group(2)
        else:
            info[sanitize(key)] = text.strip()

    strip_prefix = path[-1] if path else ""
    for key, number in values.items():
        samples.append((metric_name(request, path, key, strip_prefix), identity, number))
    info.update(units)
    if info:
        info_labels = dict(identity)
        info_labels.update({k: v for k, v in info.items() if k not in identity})
        samples.append((metric_name(request, path, "info"), info_labels, 1.0))
    for key, value in nested:
        flatten(value, request, identity, samples, label_keys, path + (key,))


def format_value(value):
    """Format a float without losing precision."""
    return str(int(value)) if value == int(value) and abs(value) < 1e15 else repr(value)


def render(samples, extra):
    """Render samples as Prometheus text exposition format."""
    lines = []
    seen_types = set()
    unique = {}
    for name, labels, value in samples + extra:
        unique[(name, tuple(sorted(labels.items())))] = value
    for (name, label_items), value in sorted(unique.items()):
        if name not in seen_types:
            seen_types.add(name)
            lines.append(f"# TYPE {name} gauge")
        if label_items:
            label_text = ",".join(f'{sanitize(k)}="{escape_label(v)}"' for k, v in label_items)
            lines.append(f"{name}{{{label_text}}} {format_value(value)}")
        else:
            lines.append(f"{name} {format_value(value)}")
    return "\n".join(lines) + "\n"


class SessionExpired(Exception):
    """Raised when the array rejects the cached session key."""


class PowerVaultClient:
    """Minimal PowerVault ME REST API client."""

    def __init__(self, config):
        host = f"[{config['endpoint']}]" if ":" in config["endpoint"] else config["endpoint"]
        self.base_url = f"https://{host}:{config['port']}"
        self.login_path = config["login_path"]
        self.timeout = config["timeout"]
        self.username = config["username"]
        self.password = config["password"]
        self.session_key = None
        self.context = ssl.create_default_context(cafile=config["ca_file"])
        self.context.check_hostname = True
        self.context.verify_mode = ssl.CERT_REQUIRED

    def _get(self, path, headers):
        request = urllib.request.Request(self.base_url + path, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(request, timeout=self.timeout, context=self.context) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                raise SessionExpired() from exc
            raise

    def login(self):
        """Log in with HTTP basic auth and cache the session key."""
        token = base64.b64encode(f"{self.username}:{self.password}".encode()).decode()
        data = self._get(self.login_path, {"datatype": "json", "Authorization": f"Basic {token}"})
        status = (data.get("status") or [{}])[0]
        if str(status.get("response-type", "")).lower() == "error" or not status.get("response"):
            raise RuntimeError(f"PowerVault login failed: {status.get('response', 'no response')}")
        self.session_key = status["response"]

    def get(self, path):
        """GET a path with the session key, logging in (again) when needed."""
        for attempt in (1, 2):
            if not self.session_key:
                self.login()
            try:
                data = self._get(path, {"datatype": "json", "sessionKey": self.session_key})
            except SessionExpired:
                self.session_key = None
                if attempt == 2:
                    raise
                continue
            status = (data.get("status") or [{}])[0] if isinstance(data, dict) else {}
            if (str(status.get("response-type", "")).lower() == "error"
                    and "session" in str(status.get("response", "")).lower() and attempt == 1):
                self.session_key = None
                continue
            return data
        return None


def collect(client, requests):
    """Run every configured request and return (samples, extra_metrics)."""
    samples, extra = [], []
    all_ok = 1.0
    for request in requests:
        name = sanitize(request["name"])
        started = time.time()
        ok = 1.0
        try:
            data = client.get(request["path"])
            status = (data.get("status") or [{}])[0] if isinstance(data, dict) else {}
            if str(status.get("response-type", "success")).lower() == "error":
                raise RuntimeError(status.get("response", "API error"))
            body = [v for k, v in data.items() if k != "status"] if isinstance(data, dict) else [data]
            flatten(body, name, {}, samples, set(request.get("label_keys") or []))
        except Exception as exc:  # pylint: disable=broad-except
            ok = 0.0
            all_ok = 0.0
            print(f"request '{name}' failed: {type(exc).__name__}: {exc}", flush=True)
        extra.append(("powervault_request_success", {"request": name}, ok))
        extra.append(("powervault_request_duration_seconds", {"request": name}, time.time() - started))
    extra.append(("powervault_up", {}, all_ok))
    return samples, extra


def load_config():
    """Build the exporter configuration from environment variables."""
    return {
        "endpoint": os.environ["POWERVAULT_ENDPOINT"],
        "port": int(os.environ.get("POWERVAULT_PORT", "443")),
        "login_path": os.environ.get("POWERVAULT_LOGIN_PATH", "/api/login"),
        "timeout": int(os.environ.get("POWERVAULT_TIMEOUT", "20")),
        "ca_file": os.environ["POWERVAULT_CA_FILE"],
        "username": os.environ.get("POWERVAULT_AUTH_USERNAME", ""),
        "password": os.environ.get("POWERVAULT_AUTH_PASSWORD", ""),
    }


def make_handler(client, requests):
    """Create the HTTP handler serving /metrics and /healthz."""
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        """Serve exporter endpoints."""

        def do_GET(self):  # noqa: N802
            if self.path.startswith("/healthz"):
                body, code = b"ok\n", 200
            elif self.path.startswith("/metrics"):
                with lock:
                    samples, extra = collect(client, requests)
                body, code = render(samples, extra).encode(), 200
            else:
                body, code = b"not found\n", 404
            self.send_response(code)
            self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, fmt, *args):  # silence per-request logging
            return

    return Handler


def main():
    """Start the exporter."""
    config = load_config()
    requests = json.loads(os.environ.get("POWERVAULT_REQUESTS", "[]"))
    port = int(os.environ.get("METRICS_PORT", "9103"))
    server = ThreadingHTTPServer(("0.0.0.0", port), make_handler(PowerVaultClient(config), requests))
    print(f"PowerVault exporter listening on :{port} for {config['endpoint']}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
