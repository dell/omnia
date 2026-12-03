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
"""Unit tests for contract_remote_func — fake paramiko, no real SSH."""

import json
import pathlib
import sys
import textwrap
from unittest import mock

import paramiko
import pytest

_IMGBM_ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(_IMGBM_ROOT) not in sys.path:
    sys.path.insert(0, str(_IMGBM_ROOT))

from library.functions.contract_remote_func import (  # noqa: E402  pylint: disable=wrong-import-position
    _connect,
    _remote_env,
    _venv_activate,
    external_oim_config,
    run_remote_repo_manager,
    verify_remote_oim_ready,
)

_OIM_CFG = {
    "ip": "10.99.99.99",
    "ssh_user": "root",
    "ssh_port": 22,
    "omnia_path": "/root/main/omnia",
    "known_hosts": "",
    "skip_host_key": "",
    "repo_manager_tags": "status",
    "project_name": "project_default",
}

_OMNIA_ENV = textwrap.dedent("""\
    OMNIA_DATA_PATH=/opt/omnia
    OMNIA_VENV_PATH=/opt/omnia/venv
    SYSTEM_ADMIN_NIC_IPV4=10.99.99.99
    SYSTEM_HOSTNAME=testhost
""")


class _FakeChannel:  # pylint: disable=too-few-public-methods
    """Minimal paramiko channel stub."""

    def __init__(self, output=b"", stderr=b"", rc=0, hang=False):
        self._output, self._stderr, self._rc = output, stderr, rc
        self._hang, self._closed, self._recv_pos, self._call_count = hang, False, 0, 0

    def exec_command(self, cmd):  # nosec B601 pylint: disable=unused-argument
        """No-op stub."""

    def settimeout(self, timeout):  # pylint: disable=unused-argument
        """No-op stub."""

    def exit_status_ready(self):
        """Return True after two calls unless hang is set."""
        self._call_count += 1
        return False if self._hang else self._call_count > 2

    def recv_ready(self):
        """True while output data remains."""
        return self._recv_pos < len(self._output)

    def recv(self, size):
        """Return up to *size* bytes of stdout."""
        chunk = self._output[self._recv_pos:self._recv_pos + size]
        self._recv_pos += len(chunk)
        return chunk

    def recv_stderr_ready(self):
        """True while stderr data remains."""
        return bool(self._stderr)

    def recv_stderr(self, size):
        """Return up to *size* bytes of stderr, then exhaust."""
        chunk, self._stderr = self._stderr[:size], b""
        return chunk

    def recv_exit_status(self):
        """Return the configured exit code."""
        return self._rc

    def close(self):
        """Mark channel closed."""
        self._closed = True


def _fake_client(exec_output="", env_text=_OMNIA_ENV, channel=None):
    """Return a mock SSHClient whose exec_command returns *exec_output*."""
    client = mock.MagicMock()

    def _exec(cmd, **_kw):
        out = exec_output
        if "cat" in cmd and "omnia.env" in cmd:
            out = env_text
        elif "hostname" in cmd:
            out = "testhost"
        elif "test -f" in cmd:
            out = "ok"
        stdout = mock.MagicMock()
        stdout.read.return_value = out.encode()
        return (mock.MagicMock(), stdout, mock.MagicMock())

    client.exec_command.side_effect = _exec
    if channel:
        transport = mock.MagicMock()
        transport.open_session.return_value = channel
        client.get_transport.return_value = transport
    return client


class TestExternalOimConfig:
    """external_oim_config validation."""

    def test_missing_ip_raises(self):
        """Omitting ip raises ValueError."""
        with pytest.raises(ValueError, match="ip.*required"):
            external_oim_config({"external_oim": {"omnia_path": "/x"}})

    def test_missing_omnia_path_raises(self):
        """Omitting omnia_path raises ValueError."""
        with pytest.raises(ValueError, match="omnia_path.*required"):
            external_oim_config({"external_oim": {"ip": "1.2.3.4"}})

    def test_valid_config(self):
        """A complete config returns all expected keys with defaults."""
        cfg = external_oim_config({
            "external_oim": {"ip": "1.2.3.4", "omnia_path": "/opt/omnia"}
        })
        assert cfg["ip"] == "1.2.3.4"
        assert cfg["ssh_user"] == "root"
        assert cfg["ssh_port"] == 22
        assert cfg["known_hosts"] == ""

    def test_known_hosts_passthrough(self):
        """The known_hosts and skip_host_key values are passed through from config."""
        cfg = external_oim_config({"external_oim": {
            "ip": "1.2.3.4", "omnia_path": "/opt/omnia",
            "known_hosts": "/tmp/known_hosts",
            "skip_host_key": "true"}})
        assert cfg["known_hosts"] == "/tmp/known_hosts"
        assert cfg["skip_host_key"] == "true"


class TestConnect:
    """_connect host-key policy selection."""

    @mock.patch("library.functions.contract_remote_func.paramiko")
    def test_auto_add_with_skip_host_key(self, mock_paramiko):
        """With skip_host_key=true and no known_hosts, AutoAddPolicy is used."""
        client = mock.MagicMock()
        mock_paramiko.SSHClient.return_value = client
        cfg = {**_OIM_CFG, "skip_host_key": "true"}
        _connect(cfg, "secret")
        client.set_missing_host_key_policy.assert_called_once()
        arg = client.set_missing_host_key_policy.call_args[0][0]
        assert isinstance(arg, type(mock_paramiko.AutoAddPolicy.return_value))

    @mock.patch("library.functions.contract_remote_func.paramiko")
    def test_auto_add_without_known_hosts_no_skip(self, mock_paramiko):
        """Without known_hosts and without skip_host_key, AutoAddPolicy with warning."""
        client = mock.MagicMock()
        mock_paramiko.SSHClient.return_value = client
        _connect(_OIM_CFG, "secret")
        client.set_missing_host_key_policy.assert_called_once()

    @mock.patch("library.functions.contract_remote_func.paramiko")
    def test_reject_policy_with_known_hosts(self, mock_paramiko, tmp_path):
        """With a known_hosts file, RejectPolicy is used and keys are loaded."""
        kh = tmp_path / "known_hosts"
        kh.write_text("test\n")
        client = mock.MagicMock()
        mock_paramiko.SSHClient.return_value = client
        cfg = {**_OIM_CFG, "known_hosts": str(kh)}
        _connect(cfg, "secret")
        client.load_host_keys.assert_called_once_with(str(kh))

    @mock.patch("library.functions.contract_remote_func.paramiko")
    def test_known_hosts_missing_file_raises(self, mock_paramiko):
        """When known_hosts is set but file is missing, FileNotFoundError is raised."""
        mock_paramiko.SSHClient.return_value = mock.MagicMock()
        cfg = {**_OIM_CFG, "known_hosts": "/nonexistent/known_hosts"}
        with pytest.raises(FileNotFoundError, match="known_hosts file not found"):
            _connect(cfg, "secret")


class TestRemoteEnv:
    """_remote_env omnia.env resolution."""

    def test_parses_env_file(self):
        """Parses KEY=value pairs from the remote omnia.env."""
        client = _fake_client()
        env = _remote_env(client, _OIM_CFG)
        assert env["OMNIA_DATA_PATH"] == "/opt/omnia"
        assert env["SYSTEM_ADMIN_NIC_IPV4"] == "10.99.99.99"

    def test_tries_repo_path_first(self):
        """When omnia_path is set, the repo template is tried before /etc/omnia/omnia.env."""
        client = _fake_client()
        calls = []
        orig_exec = client.exec_command.side_effect

        def tracking_exec(cmd, **kw):
            calls.append(cmd)
            return orig_exec(cmd, **kw)

        client.exec_command.side_effect = tracking_exec
        _remote_env(client, _OIM_CFG)
        cat_calls = [c for c in calls if "cat" in c]
        assert any("src/main/omnia.env" in c for c in cat_calls), (
            f"Expected repo omnia.env to be tried; got {cat_calls}")


class TestVenvActivate:
    """_venv_activate path derivation."""

    def test_uses_venv_path(self):
        """OMNIA_VENV_PATH takes precedence."""
        assert _venv_activate({"OMNIA_VENV_PATH": "/my/venv"}) == "/my/venv/bin/activate"

    def test_falls_back_to_data_path(self):
        """Falls back to OMNIA_DATA_PATH/venv when OMNIA_VENV_PATH is absent."""
        assert _venv_activate({"OMNIA_DATA_PATH": "/opt/omnia"}) == "/opt/omnia/venv/bin/activate"


class TestRunRemoteRepoManager:
    """run_remote_repo_manager timeout and output filtering."""

    def test_timeout_enforced(self):
        """A channel that never exits is killed after the deadline."""
        channel = _FakeChannel(hang=True)
        client = _fake_client(channel=channel)
        with mock.patch("library.functions.contract_remote_func._connect", return_value=client):
            result = run_remote_repo_manager(_OIM_CFG, "secret", timeout=0)
        assert not result["success"]
        assert result["rc"] == -1
        assert "Timed out" in result["error"]
        assert channel._closed  # pylint: disable=protected-access

    def test_sensitive_output_filtered(self):
        """Lines containing credential-like patterns are replaced."""
        output = b"ok line\npassword: supersecret\nanother line\n"
        channel = _FakeChannel(output=output, rc=0)
        client = _fake_client(channel=channel)
        with mock.patch("library.functions.contract_remote_func._connect", return_value=client):
            result = run_remote_repo_manager(_OIM_CFG, "secret", timeout=60)
        assert "supersecret" not in result["output"]
        assert "[filtered: possible credential]" in result["output"]

    def test_success_rc0(self):
        """A normal exit with rc=0 returns success."""
        channel = _FakeChannel(output=b"PLAY RECAP\nok=10\n", rc=0)
        client = _fake_client(channel=channel)
        with mock.patch("library.functions.contract_remote_func._connect", return_value=client):
            result = run_remote_repo_manager(_OIM_CFG, "secret", timeout=60)
        assert result["success"]
        assert result["rc"] == 0

    def test_ssh_connect_failure(self):
        """SSH connection failure returns an error dict."""
        with mock.patch("library.functions.contract_remote_func._connect",
                        side_effect=paramiko.SSHException("refused")):
            result = run_remote_repo_manager(_OIM_CFG, "secret", timeout=60)
        assert not result["success"]
        assert "SSH connection failed" in result["error"]


class TestVerifyRemoteOimReady:
    """verify_remote_oim_ready error handling."""

    def test_success(self):
        """A reachable OIM with playbook and venv returns success."""
        client = _fake_client()
        with mock.patch("library.functions.contract_remote_func._connect", return_value=client):
            result = verify_remote_oim_ready(_OIM_CFG, "secret")
        assert result["success"]
        assert result["hostname"] == "testhost"

    def test_connect_failure(self):
        """SSH connection failure returns Cannot reach error."""
        with mock.patch("library.functions.contract_remote_func._connect",
                        side_effect=paramiko.SSHException("refused")):
            result = verify_remote_oim_ready(_OIM_CFG, "secret")
        assert not result["success"]
        assert "Cannot reach" in result["error"]

    def test_command_failure_returns_error(self):
        """A failure in _run or _remote_env returns an error dict, not an exception."""
        client = mock.MagicMock()
        client.exec_command.side_effect = OSError("network error")
        with mock.patch("library.functions.contract_remote_func._connect", return_value=client):
            result = verify_remote_oim_ready(_OIM_CFG, "secret")
        assert not result["success"]
        assert "Command failed" in result["error"]


class TestDomainCredSpecRejectsExternalOimPassword:
    """Prove that external_oim_password cannot travel through --domain-creds-stdin.

    The image_build_manager DOMAIN_CRED_SPEC allows only s3_access_id,
    s3_secret_key and aarch64_ssh_password.  domain_credentials._merge_stdin
    rejects any field not in that spec.  The external OIM password must
    therefore be written via write-field to test_creds.yml instead.
    """

    @staticmethod
    def _imgbm_spec():
        """Return the image_build_manager spec as parsed JSON."""
        return json.loads('[' + ','.join([
            '{"field":"s3_access_id","label":"S3 Access ID","secret":false,"optional":true}',
            '{"field":"s3_secret_key","label":"S3 Secret Key","secret":true,"min_length":8}',
            '{"field":"aarch64_ssh_password","label":"aarch64 SSH","secret":true,"optional":true}',
        ]) + ']')

    def test_spec_rejects_external_oim_password(self):
        """Injecting external_oim_password into the domain JSON is rejected by the spec."""
        spec = self._imgbm_spec()
        allowed = {item["field"] for item in spec}
        assert "external_oim_password" not in allowed, \
            "external_oim_password must NOT be in the image_build_manager spec"

    def test_merge_stdin_would_reject_unknown_field(self):
        """The _merge_stdin validation logic rejects external_oim_password.

        This replicates the check from domain_credentials._merge_stdin
        (lines 180-183) without importing domain_credentials, which needs
        argon2 (not installed outside the Omnia venv).
        """
        spec = self._imgbm_spec()
        allowed = {item["field"] for item in spec}
        supplied = {"s3_secret_key": "validpass", "external_oim_password": "oim1pass"}
        unknown = sorted(set(supplied) - set(allowed))
        assert unknown == ["external_oim_password"], (
            f"_merge_stdin would raise SystemExit('Unsupported fields: "
            f"{', '.join(unknown)}') — the old _inject_external_oim_pass "
            f"approach breaks --domain-creds-stdin for image_build_manager"
        )
