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
"""The S3-provider gate of the live dual-stack checks (library/functions/dual_stack_func.py).

The prepare FVT of the local MinIO applies only when the project's S3 provider is minio: with an
external provider (powerscale) prepare creates no bucket on the local MinIO, so the checks skip with
a reason instead of failing.
"""

import pytest

from library.functions import dual_stack_func as ds

IDENTITY = {"name": "omniacp.omnia.test", "ipv4": "10.41.12.150", "ipv6": "fd00::150"}


@pytest.fixture(name="project")
def _project(tmp_path, monkeypatch):
    """Point the helper at a throw-away project input directory."""
    monkeypatch.setenv("IMAGE_BUILD_MANAGER_DATA_PATH", str(tmp_path))
    monkeypatch.setenv("OMNIA_PROJECT_NAME", "project_x")
    directory = tmp_path / "input" / "project_x"
    directory.mkdir(parents=True)
    return directory / "image_build_config.yml"


@pytest.mark.parametrize(
    "content, expected",
    [
        ('s3_configurations:\n  provider: "minio"\n', "minio"),
        ('s3_configurations:\n  provider: "PowerScale"\n', "powerscale"),
        ("s3_configurations: {}\n", "minio"),
        ("unrelated: true\n", "minio"),
        ("s3_configurations: [unclosed\n", "minio"),
    ],
)
def test_the_configured_provider_is_read_and_defaults_to_minio(project, content, expected):
    """The provider comes from image_build_config.yml; anything unreadable means minio."""
    project.write_text(content, encoding="utf-8")
    assert ds.configured_s3_provider() == expected


def test_a_missing_config_defaults_to_minio(project):
    """No image_build_config.yml: the default provider is minio."""
    assert not project.exists()
    assert ds.configured_s3_provider() == "minio"


def test_the_gate_skips_the_local_minio_checks_for_an_external_provider(project, monkeypatch):
    """With powerscale the gate returns a reason before it looks at the MinIO container."""
    project.write_text('s3_configurations:\n  provider: "powerscale"\n', encoding="utf-8")
    monkeypatch.setattr(ds, "oim_identity", lambda: IDENTITY)
    monkeypatch.setattr(ds, "container_running", lambda _name: pytest.fail("MinIO was inspected"))
    lab, reason = ds.live_lab(require_minio_provider=True)
    assert lab is None and "provider is not minio" in reason


def test_the_gate_is_off_unless_the_caller_asks_for_it(project, monkeypatch):
    """The NFT checks use a disposable bucket, so they only need a running MinIO."""
    project.write_text('s3_configurations:\n  provider: "powerscale"\n', encoding="utf-8")
    monkeypatch.setattr(ds, "oim_identity", lambda: IDENTITY)
    monkeypatch.setattr(ds, "container_running", lambda _name: False)
    lab, reason = ds.live_lab()
    assert lab is None and "not running" in reason


def test_the_gate_passes_for_minio_with_a_running_service(project, monkeypatch):
    """provider minio, MinIO running, credentials readable: the lab is returned."""
    project.write_text('s3_configurations:\n  provider: "minio"\n', encoding="utf-8")
    monkeypatch.setattr(ds, "oim_identity", lambda: IDENTITY)
    monkeypatch.setattr(ds, "container_running", lambda _name: True)
    monkeypatch.setattr(ds, "minio_credentials", lambda: ("user", "secret"))
    lab, reason = ds.live_lab(require_minio_provider=True)
    assert (
        reason == ""
        and lab["credentials"] == ("user", "secret")
        and lab["name"] == IDENTITY["name"]
    )
