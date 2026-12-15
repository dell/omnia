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
Image Build Manager Prepare — the running MinIO over IPv4 and IPv6 (ER-IMG-001 FR-1.1, FR-1.2).

ER test cases TC-FVT-001, 016 and 017 against the MinIO that prepare deployed.

IMGBM_FVT_PREPARE_V009: MinIO lists boot-images by hostname, IPv4 and bracketed IPv6 (TC-FVT-001)
IMGBM_FVT_PREPARE_V010: The ports reachable over IPv6 equal those over IPv4 (TC-FVT-001)
IMGBM_FVT_PREPARE_V011: s3cmd keeps the brackets and lists a bucket over IPv6 (TC-FVT-017)
IMGBM_FVT_PREPARE_V012: The per-family health tasks pass against the running MinIO (TC-FVT-016)

All tests are read-only: they list buckets and probe ports of the MinIO and registry containers
that are already running, with the MinIO root credentials read from its quadlet (never printed).
They skip when MinIO is not running, has no IPv6 on the OIM, or its credentials are unreadable.
"""

import subprocess
import tempfile
from pathlib import Path

import pytest

from library.functions import TestLogger
from library.functions import dual_stack_func as ds
from library.vars import TEST_CASES as TC

pytestmark = [pytest.mark.sanity, pytest.mark.functional]


@pytest.fixture(scope="module", name="lab")
def _lab():
    """Return the OIM identity and MinIO credentials, or skip the module."""
    lab, reason = ds.live_lab()
    if lab is None:
        pytest.skip(reason)
    return lab


def finish(tl, ok, passed, failed, fields):
    """Log a passed or failed result with its evidence fields."""
    if ok:
        tl.passed_fields(passed, fields)
    else:
        tl.failed_fields(failed, fields)


def authorities(lab):
    """Return the three ways a client reaches MinIO's data port."""
    return {
        "hostname": f"{lab['name']}:{ds.MINIO_PORT}",
        "ipv4": f"{lab['ipv4']}:{ds.MINIO_PORT}",
        "ipv6": f"[{lab['ipv6']}]:{ds.MINIO_PORT}",
    }


@pytest.mark.order(1)
def test_minio_lists_boot_images_by_hostname_ipv4_and_bracketed_ipv6(lab):
    """TC-FVT-001: a client of every address form lists the boot-images bucket."""
    tc = TC["ds_minio_lists_bucket_by_every_address"]
    tl = TestLogger(tc["title"], tc["id"])
    listed = {}
    for label, authority in authorities(lab).items():
        with ds.s3cfg_file(authority, lab["credentials"]) as config:
            proc = ds.s3cmd(config, "ls")
        listed[label] = (proc.returncode, "s3://boot-images" in proc.stdout)
    ok = all(code == 0 and found for code, found in listed.values())
    finish(
        tl,
        ok,
        "boot-images is listed over the hostname, IPv4 and bracketed IPv6",
        "A client could not list boot-images",
        {"Result per form": listed},
    )
    assert ok, listed


def published_ports():
    """Return the host ports that the MinIO and registry containers publish."""
    ports = set()
    for name in ("minio-server", "registry"):
        proc = subprocess.run(["podman", "port", name], capture_output=True, text=True, check=False)
        for line in proc.stdout.splitlines():
            ports.add(int(line.rsplit(":", 1)[1]))
    return ports


@pytest.mark.order(2)
def test_ipv6_ports_mirror_the_ipv4_ports(lab):
    """TC-FVT-001: the set of reachable ports is the same over IPv6 as over IPv4."""
    tc = TC["ds_ipv6_ports_mirror_ipv4"]
    tl = TestLogger(tc["title"], tc["id"])
    published = published_ports()
    candidates = sorted(published | set(range(9000, 9011)) | set(range(5000, 5011)))
    over_ipv4 = ds.open_ports(lab["ipv4"], candidates)
    over_ipv6 = ds.open_ports(lab["ipv6"], candidates)
    ok = over_ipv4 == over_ipv6 and published <= set(over_ipv6) and bool(published)
    finish(
        tl,
        ok,
        f"IPv4 and IPv6 expose the same ports: {over_ipv6}",
        "The reachable ports differ between IPv4 and IPv6",
        {"IPv4": over_ipv4, "IPv6": over_ipv6, "Published": sorted(published)},
    )
    assert published, "no published port found for the MinIO and registry containers"
    assert over_ipv4 == over_ipv6, f"IPv4 {over_ipv4} != IPv6 {over_ipv6}"
    assert published <= set(over_ipv6), f"published {sorted(published)} not all reachable"


@pytest.mark.order(3)
def test_s3cmd_keeps_the_brackets_and_lists_a_bucket_over_ipv6(lab):
    """TC-FVT-017: the rendered s3cfg has host_base [addr]:port and a listing succeeds."""
    tc = TC["ds_s3cmd_bracketed_ipv6_listing"]
    tl = TestLogger(tc["title"], tc["id"])
    endpoint = f"http://[{lab['ipv6']}]:{ds.MINIO_PORT}"
    with tempfile.TemporaryDirectory(prefix="ibm-s3cfg-") as directory:
        out = Path(directory) / "s3cfg"
        task = {
            "name": "Render s3cfg for an external S3",
            "ansible.builtin.template": {
                "src": str(ds.ROLES / "deploy_minio" / "templates" / "s3" / "s3cfg.j2"),
                "dest": str(out),
                "mode": "0600",
            },
        }
        result = ds.run_tasks(
            [task],
            {
                "storage_backend": "powerscale",
                "s3_configurations": {"endpoint_url": endpoint},
                "oim_hostname": lab["name"],
                "s3_access_id": lab["credentials"][0],
                "s3_secret_key": lab["credentials"][1],
            },
        )
        text = out.read_text("utf-8") if out.exists() else ""
        host_base = next(
            (
                line.split("=", 1)[1].strip()
                for line in text.splitlines()
                if line.startswith("host_base")
            ),
            "",
        )
        proc = ds.s3cmd(str(out), "ls") if out.exists() else None
    expected = f"[{lab['ipv6']}]:{ds.MINIO_PORT}"
    listed = bool(proc) and proc.returncode == 0 and "s3://boot-images" in proc.stdout
    finish(
        tl,
        result["rc"] == 0 and host_base == expected and listed,
        f"host_base is {expected} and the bucket listing succeeds",
        "The s3 client configuration lost the brackets or the listing failed",
        {"host_base": host_base, "Listing ok": listed},
    )
    assert host_base == expected, f"host_base is {host_base!r}"
    assert listed, "the bucket listing over the bracketed IPv6 endpoint failed"


@pytest.mark.order(4)
def test_per_family_health_tasks_pass_against_the_running_minio(lab):
    """TC-FVT-016: the data port and the console answer 200 over IPv4 and over IPv6."""
    tc = TC["ds_health_checks_pass_on_both_families"]
    tl = TestLogger(tc["title"], tc["id"])
    names = [
        "Wait for MinIO health endpoint over IPv4",
        "Fail if MinIO is not reachable over IPv4",
        "Wait for MinIO health endpoint over IPv6",
        "Fail if MinIO is not reachable over IPv6",
        "Wait for MinIO console over IPv4",
        "Fail if the MinIO console is not reachable over IPv4",
        "Wait for MinIO console over IPv6",
        "Fail if the MinIO console is not reachable over IPv6",
    ]
    result = ds.run_tasks(
        ds.role_tasks("deploy_minio", "main.yml", names),
        {
            **ds.role_vars("deploy_minio"),
            "admin_nic_ip": lab["ipv4"],
            "admin_nic_ipv6": lab["ipv6"],
            "minio_port": ds.MINIO_PORT,
            "minio_console_port": ds.MINIO_CONSOLE_PORT,
            "health_check_retries": 3,
            "health_check_delay": 1,
            "s3_configurations": {"provider": "minio"},
        },
    )
    statuses = {
        name: result["results"].get(name, {}).get("status")
        for name in names
        if name.startswith("Wait")
    }
    ok = result["rc"] == 0 and all(status == 200 for status in statuses.values())
    finish(
        tl,
        ok,
        "All four probes answered 200",
        "A per-family probe did not pass",
        {"Statuses": statuses, "Failure": result["failed"]},
    )
    assert result["rc"] == 0, ds.message_of(result)
    assert set(statuses.values()) == {200}, statuses
