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

"""
Prepare BuildStream — Postgres, BuildStream API and playbook-watcher.

Validates what build_stream.yml --tags prepare deploys: enable flag,
containers, services, API health, database tables, venv, TLS
certificate, playbook queue and build_stream_status.yml, plus the
container hardening: non-root API user, no host networking, digest-pinned
images, database by container name and least-privilege shared paths.
"""

import pytest

from library.functions import (
    TestLogger,
    check_bsm_tls_certificate,
    check_api_least_privilege,
    check_api_runs_non_root,
    check_build_stream_enabled,
    check_build_stream_health,
    check_buildstream_directories_present,
    check_database_by_container_name,
    check_images_pinned_by_digest,
    check_no_host_networking,
    check_nfs_queue_directory,
    check_omnia_venv,
    check_playbook_watcher,
    check_postgres_tables,
    check_prepare_containers,
    check_prepare_services,
    check_prepare_status_file,
    check_shared_path_permissions,
    report_check,
)
from library.vars import TEST_CASES as TC
from library.vars.common_vars import (
    POSTGRES_DB_NAME,
)
from library.messages import TEST_ASSERT_MSGS as ASSERT


@pytest.mark.sanity
@pytest.mark.order(30101)
def test_build_stream_enabled(host):
    """Verify build_stream is enabled in build_stream_config.yml."""
    tc = TC["build_stream_enabled"]
    tl = TestLogger(tc["title"], tc["id"])
    result = check_build_stream_enabled(host)
    report_check(tl, result)
    assert result["success"], (
        ASSERT["bsm_disabled"]
        + (f"\nRoot cause: {result['error']}" if result.get("error") else "")
    )


@pytest.mark.sanity
@pytest.mark.order(30102)
def test_prepare_containers(host):
    """Verify the BuildStream and Postgres containers run with their quadlets."""
    tc = TC["prepare_containers"]
    tl = TestLogger(tc["title"], tc["id"])
    result = check_prepare_containers(host)
    report_check(tl, result)
    assert result["success"], ASSERT["prepare_check_failed"].format(
        component="containers", error=result["error"],
    )


@pytest.mark.sanity
@pytest.mark.order(30103)
def test_prepare_services(host):
    """Verify the Postgres, BuildStream and playbook-watcher services are active."""
    tc = TC["prepare_services"]
    tl = TestLogger(tc["title"], tc["id"])
    result = check_prepare_services(host)
    report_check(tl, result)
    assert result["success"], ASSERT["prepare_check_failed"].format(
        component="services", error=result["error"],
    )


@pytest.mark.sanity
@pytest.mark.order(30104)
def test_build_stream_health(host):
    """Verify BSM API /health endpoint returns healthy."""
    tc = TC["build_stream_health"]
    tl = TestLogger(tc["title"], tc["id"])
    result = check_build_stream_health(host)
    report_check(tl, result)
    assert result["success"], (
        ASSERT["bsm_health_fail"].format(url=result.get("url", "unknown"))
        + (f"\nRoot cause: {result['error']}" if result.get("error") else "")
    )


@pytest.mark.sanity
@pytest.mark.order(30105)
def test_postgres_tables(host):
    """Verify all expected tables exist in build_stream_db."""
    tc = TC["postgres_tables"]
    tl = TestLogger(tc["title"], tc["id"])
    result = check_postgres_tables(host)
    report_check(tl, result)
    assert result["success"], (
        ASSERT["postgres_tables_missing"].format(
            db=POSTGRES_DB_NAME,
            missing=", ".join(result.get("missing", [])),
        )
        + (f"\nRoot cause: {result['error']}" if result.get("error") else "")
    )


@pytest.mark.sanity
@pytest.mark.order(30106)
def test_playbook_watcher_running(host):
    """Verify playbook watcher service is running (2.3)."""
    tc = TC["playbook_watcher_running"]
    tl = TestLogger(tc["title"], tc["id"])
    result = check_playbook_watcher(host)
    report_check(tl, result)
    assert result["success"], (
        ASSERT["watcher_fail"]
        + (f"\nRoot cause: {result['error']}" if result.get("error") else "")
    )


@pytest.mark.sanity
@pytest.mark.order(30107)
def test_omnia_venv_exists(host):
    """Verify shared Python venv with ansible-playbook (2.3)."""
    tc = TC["omnia_venv_exists"]
    tl = TestLogger(tc["title"], tc["id"])
    result = check_omnia_venv(host)
    report_check(tl, result)
    assert result["success"], (
        ASSERT["venv_missing"]
        + (f"\nRoot cause: {result['error']}" if result.get("error") else "")
    )


@pytest.mark.sanity
@pytest.mark.order(30108)
def test_bsm_tls_certificate_valid(host):
    """Verify BSM API TLS certificate is valid X.509 PEM (2.3)."""
    tc = TC["bsm_tls_certificate_valid"]
    tl = TestLogger(tc["title"], tc["id"])
    result = check_bsm_tls_certificate(host)
    report_check(tl, result)
    assert result["success"], (
        ASSERT["tls_cert_invalid"]
        + (f"\nRoot cause: {result['error']}" if result.get("error") else "")
    )


@pytest.mark.sanity
@pytest.mark.order(30109)
def test_nfs_queue_directory_accessible(host):
    """Verify NFS queue directory accessible and writable (2.3)."""
    tc = TC["nfs_queue_directory_accessible"]
    tl = TestLogger(tc["title"], tc["id"])
    result = check_nfs_queue_directory(host)
    report_check(tl, result)
    assert result["success"], (
        ASSERT["nfs_queue_fail"].format(path=result.get("path", "unknown"))
        + (f"\nRoot cause: {result['error']}" if result.get("error") else "")
    )


@pytest.mark.sanity
@pytest.mark.order(30110)
def test_prepare_status_file(host):
    """Verify build_stream_status.yml reports prepared with every endpoint key."""
    tc = TC["prepare_status_file"]
    tl = TestLogger(tc["title"], tc["id"])
    result = check_prepare_status_file(host)
    report_check(tl, result)
    assert result["success"], ASSERT["prepare_check_failed"].format(
        component="build_stream_status.yml", error=result["error"],
    )


@pytest.mark.sanity
@pytest.mark.order(30111)
def test_buildstream_directories_present(host):
    """Verify every runtime directory that prepare creates exists."""
    tc = TC["buildstream_directories_present"]
    tl = TestLogger(tc["title"], tc["id"])
    result = check_buildstream_directories_present(host)
    report_check(tl, result)
    assert result["success"], ASSERT["prepare_check_failed"].format(
        component="runtime directories", error=result["error"],
    )


@pytest.mark.sanity
@pytest.mark.order(30112)
def test_api_runs_non_root(host):
    """Verify the API container runs as an unprivileged user, never root."""
    tc = TC["api_runs_non_root"]
    tl = TestLogger(tc["title"], tc["id"])
    result = check_api_runs_non_root(host)
    report_check(tl, result)
    assert result["success"], ASSERT["prepare_check_failed"].format(
        component="API container user", error=result["error"],
    )


@pytest.mark.sanity
@pytest.mark.order(30113)
def test_no_host_networking(host):
    """Verify no host networking and that only the API port is published."""
    tc = TC["no_host_networking"]
    tl = TestLogger(tc["title"], tc["id"])
    result = check_no_host_networking(host)
    report_check(tl, result)
    assert result["success"], ASSERT["prepare_check_failed"].format(
        component="container networking", error=result["error"],
    )


@pytest.mark.sanity
@pytest.mark.order(30114)
def test_images_pinned_by_digest(host):
    """Verify both images are pinned by digest and the running images match."""
    tc = TC["images_pinned_by_digest"]
    tl = TestLogger(tc["title"], tc["id"])
    result = check_images_pinned_by_digest(host)
    report_check(tl, result)
    assert result["success"], ASSERT["prepare_check_failed"].format(
        component="image digests", error=result["error"],
    )


@pytest.mark.sanity
@pytest.mark.order(30115)
def test_database_reached_by_container_name(host):
    """Verify the API reaches Postgres by container name on the shared network."""
    tc = TC["database_by_container_name"]
    tl = TestLogger(tc["title"], tc["id"])
    result = check_database_by_container_name(host)
    report_check(tl, result)
    assert result["success"], ASSERT["prepare_check_failed"].format(
        component="database connectivity", error=result["error"],
    )


@pytest.mark.sanity
@pytest.mark.order(30116)
def test_api_least_privilege_access(host):
    """Verify the non-root API user can use its shared paths and nothing more."""
    tc = TC["api_least_privilege"]
    tl = TestLogger(tc["title"], tc["id"])
    result = check_api_least_privilege(host)
    report_check(tl, result)
    assert result["success"], ASSERT["prepare_check_failed"].format(
        component="API least-privilege access", error=result["error"],
    )


@pytest.mark.sanity
@pytest.mark.order(30117)
def test_shared_path_permissions_on_host(host):
    """Verify host modes and owners of the paths shared with the API container."""
    tc = TC["shared_path_permissions"]
    tl = TestLogger(tc["title"], tc["id"])
    result = check_shared_path_permissions(host)
    report_check(tl, result)
    assert result["success"], ASSERT["prepare_check_failed"].format(
        component="shared path permissions", error=result["error"],
    )
