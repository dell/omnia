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
Image Build Manager — dual-stack non-functional tests (ER-IMG-001, Story 1925).

ER test cases TC-NFT-001, 002, 003 and 005.

  IMGBM_NFT_015 — TC-NFT-001: image upload and download over IPv6 within 10% of IPv4
  IMGBM_NFT_016 — TC-NFT-001: a budget breach is reported with the measured value and baseline
  IMGBM_NFT_017 — TC-NFT-002: dual-stack build duration within 5% of the IPv4-only build
  IMGBM_NFT_018 — TC-NFT-002: a build-duration breach is reported with the measured value
  IMGBM_NFT_019 — TC-NFT-003: boot image fetch for 500 and 2,000 simulated nodes
  IMGBM_NFT_020 — TC-NFT-005: IPv6 exposure and authentication mirror IPv4 (Req-SEC-I-1)
  IMGBM_NFT_021 — TC-NFT-005: S3 endpoint inputs never reach a shell (Req-SEC-I-2)
  IMGBM_NFT_022 — TC-NFT-005: MinIO credentials appear in no output or artifact (Req-SEC-I-3)
  IMGBM_NFT_023 — TC-NFT-005: no host-level proxy serves the ports (Req-SEC-I-4)
  IMGBM_NFT_024 — TC-NFT-005: IPv6 rules mirror IPv4 for ports 9000 and 5000 (Req-SEC-C-1)

The transfer and scale cases use the running MinIO with a disposable bucket that is always
removed. The build-duration case compares two timed builds and needs their durations: set
IBM_NFT_BUILD_TIMINGS to a JSON file {"ipv4_only": [s, s, s], "dual_stack": [s, s, s]}; without it
the case skips, because a full build is outside the time of this suite (the breach case
always runs).
Tunables: IBM_NFT_TRANSFER_MIB (default 128) and IBM_NFT_NODES (comma list, default 500,2000).
"""

import json
import os
import re
import tempfile
import time
from pathlib import Path

import pytest

from library.functions import TestLogger
from library.functions import dual_stack_func as ds
from library.vars import TEST_CASES as TC

TRANSFER_MIB = int(os.environ.get("IBM_NFT_TRANSFER_MIB", "128"))
NODE_COUNTS = [int(value) for value in os.environ.get("IBM_NFT_NODES", "500,2000").split(",")]
REPETITIONS = 3
PROXY_PROGRAMS = {
    "socat",
    "haproxy",
    "nginx",
    "stunnel",
    "stunnel4",
    "xinetd",
    "ncat",
    "nc",
    "httpd",
    "squid",
    "envoy",
    "traefik",
}
ALLOWED_LISTENERS = {"conmon", "podman", "rootlessport"}
SHELL_FREE_INPUTS = ["endpoint_url", "boot_endpoint_url", "s3_endpoint", "s3_boot_endpoint_url"]
HOST_INPUTS = ["registry_host", "aarch64_inventory_host", "oim_hostname"]


@pytest.fixture(scope="module", name="lab")
def _lab():
    """Return the OIM identity and the MinIO credentials, or skip the module."""
    lab, reason = ds.live_lab()
    if lab is None:
        pytest.skip(reason)
    return {**lab, "v4": f"{lab['ipv4']}:{ds.MINIO_PORT}", "v6": f"[{lab['ipv6']}]:{ds.MINIO_PORT}"}


def finish(tl, ok, passed, failed, fields):
    """Log a passed or failed result with its evidence fields."""
    if ok:
        tl.passed_fields(passed, fields)
    else:
        tl.failed_fields(failed, fields)


def transfer_once(config, source, key, target):
    """Upload *source* to *key* and download it to *target*; return the two durations."""
    put_seconds, put = timed(lambda: ds.s3cmd(config, "put", str(source), key))
    assert put.returncode == 0, put.stderr[-200:]
    get_seconds, get = timed(lambda: ds.s3cmd(config, "get", "--force", key, str(target)))
    assert get.returncode == 0, get.stderr[-200:]
    assert target.stat().st_size == source.stat().st_size
    target.unlink()
    return put_seconds, get_seconds


def timed(command_runner):
    """Return the seconds a callable takes and its result."""
    started = time.perf_counter()
    result = command_runner()
    return time.perf_counter() - started, result


# --------------------------------------------------------------------------- TC-NFT-001
@pytest.mark.nft
@pytest.mark.order(20)
def test_ipv6_transfer_within_ten_percent_of_ipv4(lab):  # pylint: disable=too-many-locals
    """TC-NFT-001: median upload and download over IPv6 are within 10% of IPv4 (3 repetitions)."""
    tc = TC["ds_ipv6_transfer_within_budget"]
    tl = TestLogger(tc["title"], tc["id"])
    samples = {"ipv4": {"put": [], "get": []}, "ipv6": {"put": [], "get": []}}
    with tempfile.TemporaryDirectory(prefix="ibm-nft-") as directory:
        source = Path(directory) / "image.bin"
        with open(source, "wb") as handle:
            for _ in range(TRANSFER_MIB):
                handle.write(os.urandom(1 << 20))
        with ds.temp_bucket(lab["v4"], lab["credentials"]) as bucket:
            for repetition in range(REPETITIONS):
                for family, authority in (("ipv4", lab["v4"]), ("ipv6", lab["v6"])):
                    key = f"s3://{bucket}/{family}-{repetition}"
                    target = Path(directory) / f"{family}-{repetition}.out"
                    with ds.s3cfg_file(authority, lab["credentials"]) as config:
                        put, get = transfer_once(config, source, key, target)
                    samples[family]["put"].append(put)
                    samples[family]["get"].append(get)
    verdicts = {}
    for operation in ("put", "get"):
        baseline = ds.median_seconds(samples["ipv4"][operation])
        measured = ds.median_seconds(samples["ipv6"][operation])
        verdicts[operation] = ds.budget_verdict(
            f"{operation} {TRANSFER_MIB} MiB", measured, baseline, 10
        )
    ok = all(verdict[0] for verdict in verdicts.values())
    finish(
        tl,
        ok,
        "Upload and download over IPv6 are within 10% of IPv4",
        "A transfer over IPv6 exceeded the 10% budget",
        {name: verdict[1] for name, verdict in verdicts.items()},
    )
    for operation, (within, detail) in verdicts.items():
        assert within, detail


@pytest.mark.nft
@pytest.mark.order(21)
def test_a_budget_breach_is_reported_with_the_measured_value_and_baseline():
    """TC-NFT-001 scenario 2: a breach fails and records the measured value and baseline."""
    tc = TC["ds_transfer_budget_breach_reported"]
    tl = TestLogger(tc["title"], tc["id"])
    within, detail = ds.budget_verdict("put 128 MiB", measured=11.2, baseline=10.0, percent=10)
    inside, _ = ds.budget_verdict("put 128 MiB", measured=10.9, baseline=10.0, percent=10)
    ok = (not within) and inside and "measured 11.20s" in detail and "baseline 10.00s" in detail
    finish(
        tl,
        ok,
        "A breach is reported as BREACH with both numbers",
        "The breach was not reported correctly",
        {"Detail": detail},
    )
    assert not within and "BREACH" in detail, detail
    assert "measured 11.20s" in detail and "baseline 10.00s" in detail, detail
    assert inside, "a value inside the budget must pass"


# --------------------------------------------------------------------------- TC-NFT-002
def timings():
    """Return the recorded build durations from IBM_NFT_BUILD_TIMINGS, or None."""
    path = os.environ.get("IBM_NFT_BUILD_TIMINGS", "")
    if not path or not Path(path).is_file():
        return None
    return json.loads(Path(path).read_text(encoding="utf-8"))


@pytest.mark.nft
@pytest.mark.order(22)
def test_dual_stack_build_duration_within_five_percent_of_ipv4_only():
    """TC-NFT-002: the median dual-stack build is within 5% of the IPv4-only build."""
    tc = TC["ds_build_duration_within_budget"]
    tl = TestLogger(tc["title"], tc["id"])
    recorded = timings()
    if recorded is None:
        message = (
            "needs two timed build series: set IBM_NFT_BUILD_TIMINGS (see the module docstring)"
        )
        tl.skipped(message)
        pytest.skip(message)
    baseline = ds.median_seconds(recorded["ipv4_only"])
    measured = ds.median_seconds(recorded["dual_stack"])
    within, detail = ds.budget_verdict("build duration", measured, baseline, 5)
    finish(
        tl,
        within,
        "The dual-stack build is within 5% of the IPv4-only build",
        "The dual-stack build duration exceeds the 5% budget",
        {"Detail": detail},
    )
    assert within, detail


@pytest.mark.nft
@pytest.mark.order(23)
def test_a_build_duration_breach_is_reported_with_the_measured_value():
    """TC-NFT-002 scenario 2: 5% is the limit; a build 6% slower fails and names both durations."""
    tc = TC["ds_build_duration_breach_reported"]
    tl = TestLogger(tc["title"], tc["id"])
    slow, detail = ds.budget_verdict("build duration", measured=1060.0, baseline=1000.0, percent=5)
    fast, _ = ds.budget_verdict("build duration", measured=1049.0, baseline=1000.0, percent=5)
    ok = (not slow) and fast and "measured 1060.00s" in detail and "baseline 1000.00s" in detail
    finish(
        tl,
        ok,
        "A 6% slower build is a BREACH naming both durations; 4.9% passes",
        "The breach was not reported correctly",
        {"Detail": detail},
    )
    assert not slow and "BREACH" in detail, detail
    assert fast, "a build inside the budget must pass"


# --------------------------------------------------------------------------- TC-NFT-003
@pytest.mark.nft
@pytest.mark.order(24)
@pytest.mark.parametrize("nodes", NODE_COUNTS)
def test_boot_image_fetch_at_scale_over_ipv4_and_ipv6(
    lab, nodes
):  # pylint: disable=too-many-locals
    """TC-NFT-003: N simulated nodes fetch a boot object; none fails; IPv6 needs no extra setup."""
    tc = TC["ds_boot_fetch_at_scale"]
    tl = TestLogger(f"{tc['title']} ({nodes} nodes)", tc["id"])
    size = 1 << 20
    with ds.temp_bucket(lab["v4"], lab["credentials"], public_read=True) as bucket:
        with tempfile.NamedTemporaryFile(suffix=".bin") as handle:
            handle.write(os.urandom(size))
            handle.flush()
            with ds.s3cfg_file(lab["v4"], lab["credentials"]) as config:
                put = ds.s3cmd(config, "put", handle.name, f"s3://{bucket}/rootfs")
            assert put.returncode == 0, put.stderr[-200:]
        for authority in (lab["v4"], lab["v6"]):
            ds.fetch_load(authority, bucket, "rootfs", 50, size)
        results = {
            family: ds.fetch_load(authority, bucket, "rootfs", nodes, size)
            for family, authority in (("ipv4", lab["v4"]), ("ipv6", lab["v6"]))
        }
    slack = max(results["ipv4"]["p95"] * 0.10, 0.25)
    ok = (
        all(r["failed"] == 0 and r["ok"] == nodes for r in results.values())
        and results["ipv6"]["p95"] <= results["ipv4"]["p95"] + slack
    )
    fields = {
        family: (
            f"{r['ok']}/{nodes} ok, {r['seconds']:.2f}s, "
            f"p50 {r['p50']:.3f}s, p95 {r['p95']:.3f}s"
        )
        for family, r in results.items()
    }
    finish(
        tl,
        ok,
        f"{nodes} nodes fetched over both families without a failure",
        "A fetch failed or IPv6 is slower than IPv4 beyond the allowance",
        fields,
    )
    for family, result in results.items():
        assert result["failed"] == 0, f"{family}: {result['failed']} of {nodes} fetches failed"
    assert results["ipv6"]["p95"] <= results["ipv4"]["p95"] + slack, fields


# --------------------------------------------------------------------------- TC-NFT-005
@pytest.mark.nft
@pytest.mark.security
@pytest.mark.order(30)
def test_ipv6_exposure_and_authentication_mirror_ipv4(lab):
    """Req-SEC-I-1: the same ports answer on both families with the same login rules."""
    tc = TC["ds_security_exposure_and_auth_parity"]
    tl = TestLogger(tc["title"], tc["id"])
    candidates = sorted({9000, 9001, 5000} | set(range(9000, 9011)) | set(range(5000, 5011)))
    v4_ports, v6_ports = ds.open_ports(lab["ipv4"], candidates), ds.open_ports(
        lab["ipv6"], candidates
    )
    anonymous = {
        family: ds.curl_status(f"http://{authority}/", flag)
        for family, authority, flag in (("ipv4", lab["v4"], "-4"), ("ipv6", lab["v6"], "-6"))
    }
    authenticated = {}
    for family, authority in (("ipv4", lab["v4"]), ("ipv6", lab["v6"])):
        with ds.s3cfg_file(authority, lab["credentials"]) as config:
            authenticated[family] = ds.s3cmd(config, "ls").returncode
    registry = {
        family: ds.curl_status(f"http://{address}:{ds.REGISTRY_PORT}/v2/", flag)
        for family, address, flag in (
            ("ipv4", lab["ipv4"], "-4"),
            ("ipv6", f"[{lab['ipv6']}]", "-6"),
        )
    }
    ok = (
        v4_ports == v6_ports
        and anonymous["ipv4"] == anonymous["ipv6"] != "200"
        and authenticated == {"ipv4": 0, "ipv6": 0}
        and registry["ipv4"] == registry["ipv6"]
    )
    finish(
        tl,
        ok,
        "Ports, anonymous result and authenticated result are identical per family",
        "IPv6 differs from IPv4 in exposure or authentication",
        {
            "IPv4 ports": v4_ports,
            "IPv6 ports": v6_ports,
            "Anonymous": anonymous,
            "Authenticated rc": authenticated,
            "Registry": registry,
        },
    )
    assert v4_ports == v6_ports, f"IPv4 {v4_ports} != IPv6 {v6_ports}"
    assert anonymous["ipv4"] == anonymous["ipv6"] and anonymous["ipv6"] != "200", anonymous
    assert authenticated == {"ipv4": 0, "ipv6": 0}, authenticated
    assert registry["ipv4"] == registry["ipv6"], registry


@pytest.mark.nft
@pytest.mark.security
@pytest.mark.order(31)
def test_s3_endpoint_inputs_never_reach_a_shell():  # pylint: disable=too-many-locals
    """Req-SEC-I-2: no role passes an S3 endpoint through a shell; injected values do nothing."""
    tc = TC["ds_security_inputs_never_reach_a_shell"]
    tl = TestLogger(tc["title"], tc["id"])
    interpolated = ds.shell_interpolations(SHELL_FREE_INPUTS)
    other = ds.shell_interpolations(HOST_INPUTS)
    with tempfile.TemporaryDirectory(prefix="ibm-inject-") as directory:
        canary = Path(directory) / "pwned"
        attempts = [
            f"https://s3.example/$(touch {canary})",
            f"http://127.0.0.1:9; touch {canary}",
            f"http://[fd00::150]:9000/`touch {canary}`",
        ]
        for attempt in attempts:
            check = {
                "name": "Run the S3 endpoint checks",
                "ansible.builtin.include_tasks": str(
                    ds.ROLES / "validate_build_runtime" / "tasks" / "powerscale_check.yml"
                ),
            }
            ds.run_tasks(
                [check],
                {
                    **ds.role_vars("validate_build_runtime"),
                    "s3_configurations": {
                        "provider": "powerscale",
                        "endpoint_url": attempt,
                        "boot_endpoint_url": "",
                    },
                    "s3_access_id": "id",
                    "s3_secret_key": "secret",
                },
            )
        executed = canary.exists()
    ok = not interpolated and not executed
    finish(
        tl,
        ok,
        "No S3 endpoint input is interpolated through a shell and injections do nothing",
        "An S3 endpoint input reaches a shell or an injected command ran",
        {
            "S3 input interpolations": interpolated or "none",
            "Injection executed": executed,
            "Host-input interpolations (FR-2.x stories, informational)": len(other),
        },
    )
    assert not interpolated, f"S3 endpoint inputs reach a shell in: {interpolated}"
    assert not executed, "an injected command was executed"


def scan_for_secret(secret, paths):
    """Return the files among *paths* whose content contains *secret*."""
    hits = []
    for path in paths:
        try:
            if secret in path.read_text(encoding="utf-8", errors="ignore"):
                hits.append(str(path))
        except OSError:
            continue
    return hits


@pytest.mark.nft
@pytest.mark.security
@pytest.mark.order(32)
def test_minio_credentials_appear_in_no_output_or_artifact(lab):
    """Req-SEC-I-3: the MinIO secret is absent from build_status.yml, the logs and error text."""
    tc = TC["ds_security_credentials_not_exposed"]
    tl = TestLogger(tc["title"], tc["id"])
    secret = lab["credentials"][1]
    root = Path(
        os.environ.get("IMAGE_BUILD_MANAGER_DATA_PATH")
        or (ds.env_value("OMNIA_DATA_PATH") or "/opt/omnia") + "/image_build_manager"
    )
    project = (
        os.environ.get("OMNIA_PROJECT_NAME")
        or ds.env_value("OMNIA_PROJECT_NAME")
        or "project_default"
    )
    artifacts = [
        path
        for sub in ("output", "log")
        for path in (root / sub / project).rglob("*")
        if path.is_file() and path.stat().st_size < 50_000_000
    ]
    failing = ds.run_tasks(
        [
            {
                "name": "Run the S3 endpoint checks",
                "ansible.builtin.include_tasks": str(
                    ds.ROLES / "validate_build_runtime" / "tasks" / "powerscale_check.yml"
                ),
            }
        ],
        {
            **ds.role_vars("validate_build_runtime"),
            "s3_configurations": {
                "provider": "powerscale",
                "endpoint_url": "http://fd00::150:9000",
                "boot_endpoint_url": "",
            },
            "s3_access_id": lab["credentials"][0],
            "s3_secret_key": secret,
        },
    )
    errors_and_output = failing["output"] + ds.message_of(failing)
    hits = scan_for_secret(secret, artifacts)
    ok = not hits and secret not in errors_and_output and failing["rc"] != 0
    finish(
        tl,
        ok,
        f"The secret is in none of {len(artifacts)} artifacts nor in the error text",
        "The MinIO secret was found in an output or artifact",
        {
            "Artifacts scanned": len(artifacts),
            "Files with the secret": hits or "none",
            "In error output": secret in errors_and_output,
        },
    )
    assert failing["rc"] != 0, "the failure scenario must fail to produce error text"
    assert secret not in errors_and_output, "the secret appears in the failure output"
    assert not hits, f"the secret appears in: {hits}"


@pytest.mark.nft
@pytest.mark.security
@pytest.mark.order(33)
def test_no_host_level_proxy_serves_the_minio_and_registry_ports():
    """Req-SEC-I-4: only the container runtime listens on 9000, 9001 and 5000."""
    tc = TC["ds_security_no_host_level_proxy"]
    tl = TestLogger(tc["title"], tc["id"])
    owners = {
        port: ds.listeners(port)
        for port in (ds.MINIO_PORT, ds.MINIO_CONSOLE_PORT, ds.REGISTRY_PORT)
    }
    proxies = {port: sorted(set(names) & PROXY_PROGRAMS) for port, names in owners.items()}
    unexpected = {
        port: sorted(set(names) - ALLOWED_LISTENERS)
        for port, names in owners.items()
        if set(names) - ALLOWED_LISTENERS
    }
    ok = not any(proxies.values()) and not unexpected and all(owners.values())
    finish(
        tl,
        ok,
        "Only the container runtime listens on the three ports",
        "A host-level process other than the container runtime listens on a port",
        {"Listeners": owners, "Proxies": proxies},
    )
    assert all(owners.values()), f"nothing listens on some port: {owners}"
    assert not any(proxies.values()), f"host-level proxy found: {proxies}"
    assert not unexpected, f"unexpected listener: {unexpected}"


@pytest.mark.nft
@pytest.mark.security
@pytest.mark.order(34)
def test_ipv6_firewall_rules_mirror_ipv4_for_ports_9000_and_5000():
    """Req-SEC-C-1: the DNAT rule count per family is equal and no rich rule favours one family."""
    tc = TC["ds_security_firewall_rules_mirror"]
    tl = TestLogger(tc["title"], tc["id"])
    counts = {port: ds.dnat_rule_counts(port) for port in (ds.MINIO_PORT, ds.REGISTRY_PORT)}
    rich = [rule for rule in ds.firewalld_rich_rules() if re.search(r"port=\"(9000|5000)\"", rule)]
    v4_rich = [rule for rule in rich if 'family="ipv4"' in rule]
    v6_rich = [rule for rule in rich if 'family="ipv6"' in rule]
    ok = (
        all(c["ip"] >= 1 and c["ip"] == c["ip6"] for c in counts.values())
        and len(v4_rich) == len(v6_rich)
        and len(rich) == len(v4_rich) + len(v6_rich)
    )
    finish(
        tl,
        ok,
        "Every IPv4 rule for the two ports has an IPv6 counterpart",
        "IPv6 rules do not mirror IPv4 rules",
        {"DNAT rules per port": counts, "Rich rules (IPv4/IPv6)": [len(v4_rich), len(v6_rich)]},
    )
    for port, count in counts.items():
        assert count["ip"] >= 1, f"no IPv4 DNAT rule for {port}"
        assert (
            count["ip"] == count["ip6"]
        ), f"port {port}: IPv4 {count['ip']} != IPv6 {count['ip6']} rules"
    assert len(v4_rich) == len(v6_rich), f"rich rules differ: {v4_rich} vs {v6_rich}"
    assert len(rich) == len(v4_rich) + len(v6_rich), f"a rich rule is not family specific: {rich}"
