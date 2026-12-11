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

"""Verify that user-facing errors do not echo exception-controlled text.

Telemetry and repo_manager both define ansible.module_utils.input_validation,
so run this file in its own pytest process.
"""

import builtins
import json
import logging
import subprocess
from contextlib import nullcontext

import pytest
import yaml

import source_loader  # noqa: F401  # pylint: disable=unused-import

# pylint: disable=wrong-import-position,import-error
from ansible.module_utils.input_validation.core import file_utils, validation_engine  # noqa: E402
from ansible.module_utils.repo_manager import parse_and_download  # noqa: E402
from plugins.modules import validate_input, vault_handler  # noqa: E402

SECRET = "S3cr3tValue"


class Failed(Exception):
    """Raised by FakeModule.fail_json."""


class FakeModule:
    """Minimal AnsibleModule stand-in."""

    def __init__(self, params=None, no_log=True):
        self.params = params or {}
        self.check_mode = False
        self.no_log = no_log

    @staticmethod
    def fail_json(**kwargs):
        """Mimic AnsibleModule.fail_json."""
        raise Failed(kwargs.get("msg"))

    @staticmethod
    def exit_json(**kwargs):
        """Mimic AnsibleModule.exit_json."""
        raise SystemExit(kwargs)


def test_schema_yaml_error_does_not_return_file_content(tmp_path, monkeypatch):
    """A YAML error reaching schema() must not echo its text in returned errors."""
    schema_file = tmp_path / "s.json"
    schema_file.write_text(json.dumps({"type": "object"}), encoding="utf-8")
    input_file = tmp_path / "in.yml"
    input_file.write_text("a: 1\n", encoding="utf-8")

    def boom(*_args, **_kwargs):
        raise yaml.scanner.ScannerError(problem=f'password: "{SECRET}')
    monkeypatch.setattr(validation_engine.file_utils, "input_data", boom)
    errors = validation_engine.schema({
        "input_file_path": str(input_file), "schema_file_path": str(schema_file),
        "passwords_set": set(), "omnia_base_dir": str(tmp_path) + "/",
        "project_name": "proj", "logger": logging.getLogger("t"),
        "module": FakeModule(),
    })
    assert errors == [f"Unable to read or parse {input_file}: ScannerError"]


def _run_vault_write(tmp_path, monkeypatch, error):
    credential_file = tmp_path / "creds.yml"
    credential_file.write_text("x: y\n", encoding="utf-8")
    vault_key = tmp_path / ".key"
    vault_key.write_text("k", encoding="utf-8")
    params = {"file_path": str(credential_file), "vault_key": str(vault_key),
              "mode": "write", "data": {"x": "z"}}
    monkeypatch.setattr(vault_handler, "AnsibleModule", lambda **_: FakeModule(params))

    def boom(*_args, **_kwargs):
        raise error
    monkeypatch.setattr(vault_handler, "load_vault_yaml", boom)
    with pytest.raises(Failed) as failure:
        vault_handler.main()
    return str(failure.value)


@pytest.mark.parametrize("error, expected", [
    (yaml.scanner.ScannerError(problem=f"bad {SECRET}"), "ScannerError"),  # problem_mark is None in this case
    (subprocess.CalledProcessError(1, ["ansible-vault", SECRET]), "CalledProcessError"),
    (PermissionError(f"denied {SECRET}"), "PermissionError"),
    (UnicodeDecodeError("utf-8", SECRET.encode(), 0, 1, "bad"), "UnicodeDecodeError"),
])
def test_vault_write_read_failure_reports_type_only(tmp_path, monkeypatch, error, expected):
    """Known read failures keep fail_json and report only the exception type."""
    message = _run_vault_write(tmp_path, monkeypatch, error)
    # For YAML errors, the message now includes line/column info
    if isinstance(error, yaml.YAMLError):
        assert message.startswith(f"Failed to read existing credential file: {expected}")
        # Line/column info is only added if problem_mark is not None
        # The test case uses a ScannerError without problem_mark, so it won't have line info
    else:
        assert message == f"Failed to read existing credential file: {expected}"
    assert SECRET not in message



def test_vault_write_yaml_error_includes_line_column(tmp_path, monkeypatch):
    """YAML errors with problem_mark include line and column in the message."""
    from types import SimpleNamespace
    
    # Create a ScannerError with a mock problem_mark
    error = yaml.scanner.ScannerError(problem="bad indentation")
    error.problem_mark = SimpleNamespace(line=4, column=12)
    
    message = _run_vault_write(tmp_path, monkeypatch, error)
    assert message.startswith("Failed to read existing credential file: ScannerError")
    assert "at line 5" in message  # line is 0-indexed, so 4+1=5
    assert "column" in message
    assert SECRET not in message


def test_vault_write_unexpected_failure_still_fails_cleanly(tmp_path, monkeypatch):
    """Any other exception still ends in fail_json without its text."""
    message = _run_vault_write(tmp_path, monkeypatch, RuntimeError(SECRET))
    assert message == "Failed to read existing credential file: unexpected error"


def _setup_vault_view(tmp_path, monkeypatch, no_log):
    credential_file = tmp_path / "creds.yml"
    credential_file.write_text("x: y\n", encoding="utf-8")
    vault_key = tmp_path / ".key"
    vault_key.write_text("k", encoding="utf-8")
    params = {"file_path": str(credential_file), "vault_key": str(vault_key),
              "mode": "view", "data": None}
    monkeypatch.setattr(vault_handler, "AnsibleModule",
                        lambda **_: FakeModule(params, no_log=no_log))
    monkeypatch.setattr(vault_handler, "is_encrypted", lambda _path: True)
    monkeypatch.setattr(vault_handler, "load_vault_yaml",
                        lambda *_args: {"pulp_password": SECRET})


def test_vault_view_requires_no_log(tmp_path, monkeypatch):
    """view mode refuses to return decrypted content when the task lacks no_log."""
    _setup_vault_view(tmp_path, monkeypatch, no_log=False)
    with pytest.raises(Failed) as failure:
        vault_handler.main()
    assert "no_log" in str(failure.value)
    assert SECRET not in str(failure.value)


def test_vault_view_returns_data_when_no_log_set(tmp_path, monkeypatch):
    """view mode still returns the decrypted data when the task sets no_log."""
    _setup_vault_view(tmp_path, monkeypatch, no_log=True)
    with pytest.raises(SystemExit) as result:
        vault_handler.main()
    assert result.value.code["data"] == {"pulp_password": SECRET}


@pytest.mark.parametrize("name, valid", [
    ("input", True),
    ("project_1.v2", True),
    ("..", False),
    (".", False),
    ("", False),
    (None, False),
    ("../outside", False),
    ("a/b", False),
    (".hidden", False),
    ("a b", False),
])
def test_is_valid_project_name(name, valid):
    """Only a single safe path segment is accepted as a project name."""
    assert validate_input.is_valid_project_name(name) is valid


@pytest.mark.parametrize("project_name, tag_name", [
    ("../outside", None),
    ("a/b", None),
    ("..", None),
    ("ok", "../x"),
    ("ok", "a/b"),
])
def test_createlogger_rejects_unsafe_names(tmp_path, project_name, tag_name):
    """createlogger refuses traversal in project_name or tag_name before touching disk."""
    with pytest.raises(ValueError):
        validate_input.createlogger(project_name, str(tmp_path), tag_name)
    assert not list(tmp_path.iterdir())


def test_createlogger_rejects_symlink_escape(tmp_path):
    """A symlinked project directory that leaves the log directory is rejected."""
    outside = tmp_path / "outside"
    outside.mkdir()
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    try:
        (log_dir / "proj").symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are not available")
    with pytest.raises(ValueError, match="escapes the log directory"):
        validate_input.createlogger("proj", str(log_dir))
    assert not list(outside.iterdir())


def test_createlogger_uses_log_dir_for_valid_name(tmp_path, monkeypatch):
    """A valid project name keeps the log file inside the log directory."""
    seen = []
    monkeypatch.setattr(validate_input, "secure_log_file", seen.append)
    root = logging.getLogger()
    handler = logging.NullHandler()
    root.addHandler(handler)
    try:
        logger = validate_input.createlogger("proj", str(tmp_path))
    finally:
        root.removeHandler(handler)
    assert logger.name == "proj"
    assert (tmp_path / "proj").is_dir()
    assert seen and seen[0].startswith(str((tmp_path / "proj").resolve()))


def test_csv_own_messages_are_unchanged(tmp_path):
    """Messages raised by the validator itself keep their existing text."""
    csv_file = tmp_path / "map.csv"
    csv_file.write_text("", encoding="utf-8")
    with pytest.raises(ValueError) as failure:
        validate_input.validate_csv_structure(str(csv_file))
    assert str(failure.value) == (
        f"CSV validation error: CSV ERROR: Empty file - {csv_file}"
    )


def test_csv_decode_error_reports_type_only(tmp_path):
    """Data-derived decode errors are reported by type, still as ValueError."""
    csv_file = tmp_path / "map.csv"
    csv_file.write_bytes(b"a,b\n\xff\xfe,x\n")
    with pytest.raises(ValueError) as failure:
        validate_input.validate_csv_structure(str(csv_file))
    assert str(failure.value) == "CSV validation error: UnicodeDecodeError"


@pytest.mark.parametrize("error, expected", [
    (PermissionError(f"denied {SECRET}"), "CSV validation error: PermissionError"),
    (RuntimeError(SECRET), "CSV validation error: unexpected error"),
])
def test_csv_read_failures_do_not_echo_exception_text(tmp_path, monkeypatch, error, expected):
    """Read failures and unexpected errors still raise ValueError, without text."""
    csv_file = tmp_path / "map.csv"
    csv_file.write_text("a,b\n", encoding="utf-8")
    real_open = builtins.open

    def failing_open(path, *args, **kwargs):
        if str(path) == str(csv_file):
            raise error
        return real_open(path, *args, **kwargs)
    monkeypatch.setattr(builtins, "open", failing_open)
    with pytest.raises(ValueError) as failure:
        validate_input.validate_csv_structure(str(csv_file))
    assert str(failure.value) == expected
    assert SECRET not in str(failure.value)


def test_input_data_unexpected_error_logs_type_only(tmp_path, monkeypatch, caplog):
    """Unexpected JSON-read failures still return None without logging text."""
    json_file = tmp_path / "input.json"
    json_file.write_text("{}", encoding="utf-8")

    def boom(*_args, **_kwargs):
        raise RuntimeError(SECRET)

    monkeypatch.setattr(file_utils.json, "load", boom)
    logger = logging.getLogger("t")
    with caplog.at_level(logging.ERROR, logger="t"):
        result, extension = file_utils.input_data(
            str(json_file), str(tmp_path) + "/", "proj", logger, FakeModule()
        )
    assert result is None
    assert extension == ".json"
    assert any(
        record.message == f"Unexpected error reading {json_file}: RuntimeError"
        for record in caplog.records
    )
    assert SECRET not in caplog.text


def test_write_status_to_file_keeps_running_when_mirror_index_update_fails(
        tmp_path, monkeypatch, caplog):
    """Mirror-index update failures stay warnings and do not fail status writes."""
    status_file = tmp_path / "rhel" / "10.0" / "x86_64" / "software" / "status.csv"
    mirror_index = tmp_path / "rhel" / "10.0" / "mirror_status" / "pulp_mirror_index.json"
    mirror_index.parent.mkdir(parents=True)
    mirror_index.write_text("{}", encoding="utf-8")

    monkeypatch.setattr(
        parse_and_download,
        "load_mirror_index",
        lambda *_args, **_kwargs: {"MirrorIndex": {"packages": {}}},
    )
    monkeypatch.setattr(
        parse_and_download,
        "find_mirror_entry",
        lambda *_args, **_kwargs: (
            "identity",
            {
                "package_name": "pkg",
                "type": "rpm",
                "version": "",
                "arch": "x86_64",
                "source": "",
                "catalogs": [],
                "repo_name": "repo",
            },
        ),
    )
    monkeypatch.setattr(parse_and_download, "update_mirror_index_entry", lambda *_args, **_kwargs: None)

    def fail_save(*_args, **_kwargs):
        raise OSError(SECRET)

    monkeypatch.setattr(parse_and_download, "save_mirror_index", fail_save)
    logger = logging.getLogger("t")
    with caplog.at_level(logging.WARNING, logger="t"):
        parse_and_download.write_status_to_file(
            str(status_file), "pkg", "rpm", "Success", logger, nullcontext(), "repo"
        )
    assert status_file.exists()
    assert any(
        record.message == "Failed to update mirror index for package 'pkg': OSError"
        for record in caplog.records
    )
    assert SECRET not in caplog.text
