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
"""Unit tests for storage_config mount source existence checks."""

# pylint: disable=protected-access,unused-argument

import importlib
import pathlib
import sys

import pytest

pytestmark = pytest.mark.unit

ROOT = pathlib.Path(__file__).resolve().parents[3]
MODULE_UTILS = ROOT / "src" / "orchestrator" / "plugins" / "module_utils"
sys.path.insert(0, str(MODULE_UTILS))

validator = importlib.import_module(
    "orchestrator_validation.validators.storage_config_validator"
)


@pytest.fixture(name="mounted")
def fixture_mounted(monkeypatch):
    """Treat every mount point as an already mounted filesystem."""
    monkeypatch.setattr(validator.os.path, "ismount", lambda _path: True)


def _errors(mounts):
    """Return the validation errors for a list of mount entries."""
    errors = []
    validator._validate_mount_sources({"mounts": mounts}, errors, None)
    return errors


def test_oim_nfs_export_missing(tmp_path):
    """A missing export on this OIM is reported with the entry name and path."""
    missing = tmp_path / "slurm_scratch"
    errors = _errors([{"name": "scratch", "source": f"127.0.0.1:{missing}"}])
    assert len(errors) == 1
    assert "scratch" in errors[0] and str(missing) in errors[0]


def test_oim_nfs_export_present(tmp_path):
    """An export that exists on this OIM passes."""
    assert not _errors([{"name": "ok", "source": f"127.0.0.1:{tmp_path}"}])


def test_remote_nfs_server_is_not_checked():
    """A remote NFS server cannot be checked from the OIM and is skipped."""
    assert not _errors([{"name": "remote", "source": "192.0.2.10:/does/not/exist"}])


def test_bind_source_under_oim_mount_missing(tmp_path, mounted):
    """A missing path under a mount_on_oim mount point is reported."""
    mounts = [
        {
            "name": "share",
            "source": "192.0.2.10:/x",
            "mount_point": str(tmp_path),
            "mount_on_oim": True,
        },
        {
            "name": "iso",
            "source": f"{tmp_path}/node_scratch",
            "mount_point": "/mounted/scratch",
        },
    ]
    errors = _errors(mounts)
    assert len(errors) == 1 and "node_scratch" in errors[0]


def test_bind_source_under_oim_mount_present(tmp_path, mounted):
    """An existing path under a mount_on_oim mount point passes."""
    (tmp_path / "node_scratch").mkdir()
    mounts = [
        {
            "name": "share",
            "source": "192.0.2.10:/x",
            "mount_point": str(tmp_path),
            "mount_on_oim": True,
        },
        {
            "name": "iso",
            "source": f"{tmp_path}/node_scratch",
            "mount_point": "/mounted/scratch",
        },
    ]
    assert not _errors(mounts)


def test_bind_source_is_not_checked_before_the_oim_mount_exists(tmp_path):
    """On a fresh OIM the mount_on_oim filesystem is not mounted at precheck time."""
    mounts = [
        {
            "name": "share",
            "source": "192.0.2.10:/x",
            "mount_point": str(tmp_path),
            "mount_on_oim": True,
        },
        {
            "name": "iso",
            "source": f"{tmp_path}/node_scratch",
            "mount_point": "/mounted/scratch",
        },
    ]
    assert not validator.os.path.ismount(tmp_path)
    assert not _errors(mounts)


def test_local_host_names_are_looked_up_once(monkeypatch):
    """The reverse DNS lookup of the OIM names does not repeat for every NFS entry."""
    calls = []
    monkeypatch.setattr(
        validator, "_local_host_names", lambda: calls.append(1) or ("localhost",)
    )
    mounts = [
        {"name": f"nfs{i}", "source": f"192.0.2.{i}:/export"} for i in range(1, 4)
    ]
    assert not _errors(mounts)
    assert len(calls) == 1


def test_local_host_names_not_looked_up_without_nfs_entries(monkeypatch):
    """Entries that are not NFS sources never trigger the lookup."""
    monkeypatch.setattr(
        validator, "_local_host_names", lambda: pytest.fail("looked up the host names")
    )
    assert not _errors([{"name": "dev", "source": "/dev/sdc", "mount_point": "/mnt/x"}])


@pytest.mark.parametrize(
    "source",
    [
        "/dev/sdc",
        "UUID=1234-abcd",
        "LABEL=data",
        "//server/share",
        "powervault:powervault2",
        "/mnt/node-local",
    ],
)
def test_unverifiable_sources_are_skipped(source):
    """Devices, selectors, CIFS shares and node-local paths are skipped."""
    assert not _errors([{"name": "other", "source": source, "mount_point": "/mnt/x"}])
