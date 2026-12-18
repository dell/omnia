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

"""Unit tests: the OME module verifies the certificate before authenticating."""

# pylint: disable=missing-function-docstring,missing-class-docstring,redefined-outer-name,protected-access,too-few-public-methods,unused-import

import importlib.util
from pathlib import Path
from unittest import mock

import pytest

from ut.ansible_stub import ModuleExit, StubModule
from ut.test_tls_trust import HOST, _make_ca, pki  # noqa: F401

SRC = Path(__file__).resolve().parents[3] / "src" / "discovery" / "plugins"
_spec = importlib.util.spec_from_file_location(
    "ome_server_inventory_tls_order_ut", str(SRC / "modules" / "ome_server_inventory.py"))
inventory = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(inventory)
tls = inventory._tls_mod


PARAMS = {
    "discovery_mechanism": "ome",
    "console_ip": HOST,
    "console_username": "admin",
    "console_password": "secret",
    "device_type": 1000,
    "page_size": 200,
}


class TestModuleOrdering:
    def test_authentication_is_not_attempted_when_verification_fails(self, pki, monkeypatch):
        tmp, _, leaf, serve = pki
        wrong = _make_ca(tmp, "wrong2", "Wrong CA 2")
        module = StubModule(dict(PARAMS, ca_path=str(wrong[1])))
        monkeypatch.setattr(inventory, "AnsibleModule", lambda **_k: module)
        client = mock.Mock()
        monkeypatch.setattr(inventory, "OMEClient", lambda *a, **k: client)
        monkeypatch.setattr(inventory, "verify_server",
                            lambda host, material, label: tls.verify_server(
                                host, material, label, port=serve(leaf).port))
        with pytest.raises(ModuleExit) as exited:
            inventory.main()
        assert exited.value.failed
        assert "OME" in exited.value.result["msg"]
        client.authenticate.assert_not_called()
        client.apply_trust.assert_not_called()

    @pytest.mark.parametrize("which", ["ca", "leaf"])
    def test_verified_trust_is_applied_before_authentication(self, pki, monkeypatch, which):
        _, ca, leaf, serve = pki
        path = (ca if which == "ca" else leaf)[1]
        module = StubModule(dict(PARAMS, ca_path=str(path)))
        monkeypatch.setattr(inventory, "AnsibleModule", lambda **_k: module)
        calls = []
        client = mock.Mock()
        client.apply_trust.side_effect = lambda m: calls.append("trust")
        client.authenticate.side_effect = lambda: calls.append("auth") or False
        monkeypatch.setattr(inventory, "OMEClient", lambda *a, **k: client)
        server = serve(leaf)
        monkeypatch.setattr(inventory, "verify_server",
                            lambda host, material, label: tls.verify_server(
                                host, material, label, port=server.port))
        with pytest.raises(ModuleExit):
            inventory.main()
        assert calls == ["trust", "auth"]


def test_skipped_expired_ca_members_are_reported_as_warnings(monkeypatch):
    module = StubModule(dict(PARAMS, ca_path="/x/bundle.pem"))
    monkeypatch.setattr(inventory, "AnsibleModule", lambda **_k: module)
    trust = mock.Mock(skipped=["expired 2016-01-01 00:00:00 UTC"])
    monkeypatch.setattr(inventory, "load_trust_material", lambda *_a: trust)
    monkeypatch.setattr(inventory, "verify_server", lambda *_a: None)
    client = mock.Mock()
    client.authenticate.return_value = False
    monkeypatch.setattr(inventory, "OMEClient", lambda *a, **k: client)
    with pytest.raises(ModuleExit):
        inventory.main()
    assert any("expired 2016-01-01" in w for w in module.warnings)
    client.apply_trust.assert_called_once_with(trust)
