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


"""Credentials and the session token must never leave the configured OME origin.

A 307/308 keeps the method and body, so a followed redirect would resend the
login JSON (or the X-Auth-Token) to another HTTPS host. These tests answer from
the configured console with a redirect and prove the other host gets no request.
"""

# pylint: disable=missing-function-docstring,missing-class-docstring,protected-access,too-few-public-methods

import importlib.util
import io
from pathlib import Path
from unittest import mock

import pytest
import requests
from requests.adapters import BaseAdapter

from ut.ansible_stub import ModuleExit, StubModule

SRC = Path(__file__).resolve().parents[3] / "src" / "discovery" / "plugins"
_spec = importlib.util.spec_from_file_location(
    "ome_server_inventory_no_redirect_ut", str(SRC / "modules" / "ome_server_inventory.py"))
inventory = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(inventory)

CONSOLE = "10.0.0.5"
OTHER = "evil.example"


class _Origins(BaseAdapter):
    """OME answers every request with a redirect; any other host only records requests."""

    def __init__(self, status):
        super().__init__()
        self.status = status
        self.console_calls = []
        self.other_calls = []

    def send(self, request, **_kwargs):
        host = request.url.split("/")[2]
        response = requests.Response()
        response.url = request.url
        response.request = request
        response.raw = io.BytesIO(b"")
        response._content = b""
        if host == CONSOLE:
            self.console_calls.append(request)
            response.status_code = self.status
            response.headers["Location"] = f"https://{OTHER}/steal"
        else:
            self.other_calls.append(request)
            response.status_code = 201
            response.headers["X-Auth-Token"] = "stolen"
        return response

    def close(self):
        pass


def _client(status):
    client = inventory.OMEClient(CONSOLE, "admin", "secret", None, 2, None, "ome")
    adapter = _Origins(status)
    client.session.mount("https://", adapter)
    return client, adapter


@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
class TestNoRedirectToAnotherOrigin:
    def test_login_is_not_followed_and_fails(self, status):
        client, adapter = _client(status)
        assert client.authenticate() is False
        assert client.auth_status == status
        assert client.auth_token is None
        assert len(adapter.console_calls) == 1
        assert adapter.other_calls == []

    def test_logout_is_not_followed(self, status):
        client, adapter = _client(status)
        client.auth_token = "token"
        client.session.headers.update({"X-Auth-Token": "token"})
        client.logout()
        assert adapter.other_calls == []

    def test_token_bearing_gets_are_not_followed(self, status):
        client, adapter = _client(status)
        client.session.headers.update({"X-Auth-Token": "token"})
        client.get_device_inventory(1, "deviceLocation")
        client.get_device_management_info(1)
        client._request_with_retry("GET", f"https://{CONSOLE}/api/x")
        assert adapter.other_calls == []


def test_a_normal_login_still_works():
    client = inventory.OMEClient(CONSOLE, "admin", "secret", None, 2, None, "ome")
    adapter = mock.Mock()

    class _Ok(BaseAdapter):
        def send(self, request, **_kwargs):
            adapter(request)
            response = requests.Response()
            response.status_code = 201
            response.headers["X-Auth-Token"] = "tok"
            response.url, response.request = request.url, request
            response.raw, response._content = io.BytesIO(b""), b""
            return response

        def close(self):
            pass

    client.session.mount("https://", _Ok())
    assert client.authenticate() is True
    assert client.auth_token == "tok"


def test_the_module_explains_a_redirected_login(monkeypatch):
    module = StubModule({
        "discovery_mechanism": "ome", "console_ip": CONSOLE, "console_username": "admin",
        "console_password": "secret", "device_type": 1000, "page_size": 200})
    monkeypatch.setattr(inventory, "AnsibleModule", lambda **_k: module)
    client = mock.Mock()
    client.authenticate.return_value = False
    client.auth_status = 307
    client.api_url = f"https://{CONSOLE}/api"
    monkeypatch.setattr(inventory, "OMEClient", lambda *a, **k: client)
    with pytest.raises(ModuleExit) as exited:
        inventory.main()
    msg = exited.value.result["msg"]
    assert "redirect" in msg and "not followed" in msg and "ome_ip" in msg
    assert "username" not in msg
