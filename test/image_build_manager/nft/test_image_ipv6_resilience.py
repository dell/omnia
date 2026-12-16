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
Image Build Manager — resilience, logging and rollback of dual-stack services (ER-IMG-001).

ER test cases TC-NFT-004, 006 and 007.

  IMGBM_NFT_025 — TC-NFT-004 (NFR-2.3): failures stop the run naming the component, no secret leaks
  IMGBM_NFT_026 — TC-NFT-004 (NFR-2.4): no success status after a failed endpoint verification
  IMGBM_NFT_027 — TC-NFT-004 (NFR-2.5): an unchanged rerun keeps containers and images
  IMGBM_NFT_028 — TC-NFT-006 (NFR-4.1): the run output lists the served families and the endpoints
  IMGBM_NFT_029 — TC-NFT-007 (NFR-5.1, 5.2): certificate upgrade and IPv6 rollback

The checks run the real role tasks and modules through ansible-playbook with the inputs as variables
and a canary in the S3 secret, so no failure text can carry a credential. The idempotency case reads
the lab's running containers and runs only the reconcile tasks with unchanged inputs, which change
nothing. Run these cases with: python3 -m pytest nft/test_image_ipv6_resilience.py
"""

import tempfile
from pathlib import Path

import pytest
import yaml

from library.functions import TestLogger
from library.functions import dual_stack_func as ds
from library.functions import image_ipv6_func as img
from library.vars import TEST_CASES as TC

CANARY = "nft-1924-secret-canary"
OIM = "omniacp.omnia.test"
ENV = {
    "SYSTEM_ADMIN_NIC_IPV4": "10.41.12.150",
    "SYSTEM_HOSTNAME": "omniacp",
    "SYSTEM_DOMAIN_NAME": "omnia.test",
    "SYSTEM_OIM_HOSTNAME": OIM,
    "SYSTEM_ADMIN_NIC_IPV6": "fd00::150",
}
PODMAN_BLOCK = "Validate Podman default network has IPv6 subnet"
TOOLING = "Validate the IPv6 network tooling of every image"
MINIO_REPORT = "Report the address families MinIO serves"
REGISTRY_REPORT = "Report the address families the registry serves"
STATUS_REPORT = "Display build status output locations"
STATUS_TEMPLATE = ds.ROLES / "build_os_images" / "templates" / "build_status.yml.j2"
ACTIONABLE = (
    "omnia.sh -s",
    "Set SYSTEM_HOSTNAME",
    "Add one of these packages",
    "Verify that",
    "rerun",
)


def finish(tl, ok, passed, failed, fields):
    """Log a passed or failed result with its evidence fields."""
    if ok:
        tl.passed_fields(passed, fields)
    else:
        tl.failed_fields(failed, fields)


def podman_run(state, ipv6="fd00::150", role="deploy_minio"):
    """Run the real Podman-network precheck of *role* against a stand-in podman in *state*."""
    with tempfile.TemporaryDirectory() as directory:
        stand_in = ds.fake_podman(Path(directory), state)
        return ds.run_tasks(
            ds.role_tasks(role, "main.yml", [PODMAN_BLOCK]),
            {
                **ds.role_vars(role),
                "admin_nic_ipv6": ipv6,
                "s3_configurations": {"provider": "minio"},
                "s3_secret_key": CANARY,
            },
            path_prefix=stand_in,
        )


def tooling_run(base, groups):
    """Run the real tooling task on the given package lists."""
    return ds.run_tasks(
        ds.role_tasks("fetch_build_packages", "main.yml", [TOOLING]),
        {
            **ds.role_vars("fetch_build_packages"),
            "_pkg_source": "config",
            "cluster_os_type": "rhel",
            "base_image_packages": base,
            "compute_images_dict": groups,
            "s3_secret_key": CANARY,
        },
    )


def report_lines(ipv6, boot=""):
    """Return the run-output lines of MinIO, the registry and the status for the given mode."""
    variables = {
        **ds.role_vars("deploy_minio"),
        **ds.role_vars("deploy_registry"),
        "admin_nic_ip": "10.41.12.150",
        "admin_nic_ipv6": ipv6,
        "minio_port": 9000,
        "minio_console_port": 9001,
        "registry_port": 5000,
        "oim_hostname": OIM,
        "_output_base": "/out",
        "_output_domain": "/out/c",
        "_catalog_status_output": False,
        "_versioned_build_status": "/out/v.yml",
        "s3_endpoint": f"http://{OIM}:9000",
        "s3_boot_endpoint_url": boot,
    }
    tasks = (
        ds.role_tasks("deploy_minio", "main.yml", [MINIO_REPORT])
        + ds.role_tasks("deploy_registry", "main.yml", [REGISTRY_REPORT])
        + ds.role_tasks("build_os_images", "write_build_status.yml", [STATUS_REPORT])
    )
    result = ds.run_tasks(tasks, variables)
    text = " | ".join(
        str(item)
        for name in (MINIO_REPORT, REGISTRY_REPORT, STATUS_REPORT)
        for item in result["results"].get(name, {}).get("msg", [])
    )
    return result, text


@pytest.mark.nft
@pytest.mark.order(40)
def test_failures_stop_the_run_naming_the_component_and_leak_no_secret():
    """NFR-2.3: exposure, resolution and tooling failures each name a component and a next step."""
    tc = TC["ds_failures_stop_naming_component"]
    tl = TestLogger(tc["title"], tc["id"])
    cases = {}
    cases["MinIO Podman network"] = (podman_run("none"), ["MinIO"])
    cases["registry Podman network"] = (podman_run("none", role="deploy_registry"), ["registry"])
    with ds.IPv4OnlyHealthServer() as server:
        exposure = ds.run_tasks(
            ds.role_tasks(
                "deploy_minio",
                "main.yml",
                [
                    "Wait for MinIO health endpoint over IPv4",
                    "Fail if MinIO is not reachable over IPv4",
                    "Wait for MinIO health endpoint over IPv6",
                    "Fail if MinIO is not reachable over IPv6",
                ],
            ),
            {
                **ds.role_vars("deploy_minio"),
                "admin_nic_ip": "127.0.0.1",
                "admin_nic_ipv6": "::1",
                "minio_port": server.port,
                "health_check_retries": 1,
                "health_check_delay": 1,
                "s3_configurations": {"provider": "minio"},
                "s3_secret_key": CANARY,
            },
        )
    cases["IPv6 exposure"] = (exposure, ["[::1]:", str(server.port)])
    names = ds.run_tasks(
        [
            {
                "name": "Validate system environment",
                "validate_system_environment": {
                    "required_vars": ["SYSTEM_ADMIN_NIC_IPV4"],
                    "validate_hostname": False,
                    "validate_domain": False,
                    "validate_ip": True,
                    "validate_paths": False,
                    "validate_oim_hostname": True,
                },
            }
        ],
        {},
        env={**ENV, "SYSTEM_HOSTNAME": "", "SYSTEM_DOMAIN_NAME": "", "SYSTEM_OIM_HOSTNAME": ""},
    )
    cases["OIM name"] = (names, ["SYSTEM_HOSTNAME", "SYSTEM_DOMAIN_NAME"])
    cases["image tooling"] = (
        tooling_run(["iproute"], {"login_x86_64": {"packages": ["gcc"]}}),
        ["Image login_x86_64 lacks", "cloud-init NetworkManager integration"],
    )
    rows = {}
    for label, (result, parts) in cases.items():
        message = ds.message_of(result)
        rows[label] = (
            result["rc"] != 0,
            all(part in message for part in parts),
            any(hint in message for hint in ACTIONABLE),
            CANARY not in result["output"] + message,
        )
    ok = all(all(flags) for flags in rows.values())
    finish(
        tl,
        ok,
        "Every failure stopped the run, named its component, gave a next step and leaked no secret",
        "A failure is silent, unnamed, without a next step, or leaks a secret",
        {
            label: dict(zip(("stopped", "named", "next step", "no secret"), flags))
            for label, flags in rows.items()
        },
    )
    for label, flags in rows.items():
        assert all(flags), f"{label}: stopped/named/next step/no secret = {flags}"


@pytest.mark.nft
@pytest.mark.order(41)
def test_no_success_status_is_written_when_the_endpoint_verification_fails():
    """NFR-2.4: the endpoint check fails the run before build_status.yml is rendered."""
    tc = TC["ds_no_success_status_after_failed_endpoint"]
    tl = TestLogger(tc["title"], tc["id"])
    with tempfile.TemporaryDirectory() as directory:
        status = Path(directory) / "build_status.yml"
        check = {
            "name": "Run the S3 endpoint checks",
            "ansible.builtin.include_tasks": str(
                ds.ROLES / "validate_build_runtime" / "tasks" / "powerscale_check.yml"
            ),
        }
        write = {
            "name": "Write build_status.yml",
            "ansible.builtin.template": {"src": str(STATUS_TEMPLATE), "dest": str(status)},
        }
        result = ds.run_tasks(
            [check, write],
            {
                **ds.role_vars("validate_build_runtime"),
                "s3_access_id": "id",
                "s3_secret_key": CANARY,
                "s3_configurations": {
                    "provider": "powerscale",
                    "endpoint_url": "http://127.0.0.1:9",
                    "boot_endpoint_url": "",
                },
                "oim_hostname": OIM,
                "status_image_build_type": "x",
                "build_completed_images": {},
                "s3_endpoint": "http://127.0.0.1:9",
                "s3_boot_endpoint_url": "",
            },
        )
        written = status.exists()
    playbook = yaml.safe_load(
        (ds.IBM / "playbooks" / "build" / "build_image_x86_64.yml").read_text("utf-8")
    )
    roles = [
        (item.get("name") or item.get("role"))
        for play in playbook
        for task in (play.get("tasks") or [])
        for item in [task.get("ansible.builtin.include_role") or task.get("include_role") or {}]
    ] + [
        role if isinstance(role, str) else role.get("role")
        for play in playbook
        for role in (play.get("roles") or [])
    ]
    ordered = roles.index("validate_build_runtime") < roles.index("build_os_images")
    finish(
        tl,
        result["rc"] != 0 and not written and ordered,
        "The failed endpoint check stopped the run; no status file; verification precedes build",
        "A status file was written after a failed endpoint check, or the order is wrong",
        {"rc": result["rc"], "status written": written, "validate before build": ordered},
    )
    assert result["rc"] != 0, "an unreachable S3 endpoint must fail the run"
    assert not written, "build_status.yml was written after a failed endpoint verification"
    assert ordered, f"validate_build_runtime must run before build_os_images: {roles}"


@pytest.mark.nft
@pytest.mark.order(42)
def test_an_unchanged_rerun_keeps_containers_and_images_and_a_fix_needs_no_cleanup():  # pylint: disable=too-many-locals
    """NFR-2.5: the reconcile tasks change nothing; after a failure the fixed input just passes."""
    tc = TC["ds_rerun_is_idempotent"]
    tl = TestLogger(tc["title"], tc["id"])
    services = {"minio-server": "minio", "registry": "registry"}
    ids_before = img.container_ids(list(services))
    if not all(ids_before.values()):
        pytest.skip("MinIO and the registry containers must be running for the rerun check")
    for unit in services.values():
        if not img.service_active(unit):
            pytest.skip(f"the {unit} service is not active: a rerun would start it, not be a no-op")
    images_before = img.image_ids()
    runs = {
        "MinIO": ds.run_tasks(
            ds.role_tasks(
                "deploy_minio", "main.yml", ["Reconcile MinIO service with the configured image"]
            ),
            {"minio_quadlet": {"changed": False}, "minio_image_pull": {"changed": False}},
        ),
        "registry": ds.run_tasks(
            ds.role_tasks(
                "deploy_registry",
                "main.yml",
                ["Reconcile registry service with the configured image"],
            ),
            {"registry_quadlet": {"changed": False}, "registry_image_pull": {"changed": False}},
        ),
    }
    ids_after = img.container_ids(list(services))
    images_after = img.image_ids()
    changed = {
        label: any(entry.get("changed") for entry in run["results"].values())
        for label, run in runs.items()
    }
    restart_state = yaml.safe_load(
        (ds.ROLES / "deploy_registry" / "tasks" / "main.yml").read_text("utf-8")
    )
    state_expression = next(
        task["ansible.builtin.systemd_service"]["state"]
        for task in restart_state
        if task.get("name") == "Reconcile registry service with the configured image"
    )
    rendered = {}
    for flag in (False, True):
        probe = ds.run_tasks(
            [{"name": "State", "ansible.builtin.debug": {"msg": state_expression}}],
            {"registry_quadlet": {"changed": flag}, "registry_image_pull": {"changed": False}},
        )
        rendered[flag] = ds.debug_text(probe, "State")
    bad = tooling_run(["iproute"], {"login_x86_64": {"packages": []}})
    fixed = tooling_run(
        ["iproute", "NetworkManager", "cloud-init"], {"login_x86_64": {"packages": []}}
    )
    ok = (
        all(run["rc"] == 0 for run in runs.values())
        and not any(changed.values())
        and ids_before == ids_after
        and images_before == images_after
        and rendered == {False: "started", True: "restarted"}
        and bad["rc"] != 0
        and fixed["rc"] == 0
    )
    finish(
        tl,
        ok,
        "The unchanged rerun kept both containers and all images; a change restarts; a fix passes",
        "A rerun changed a container, an image, or a fixed input still fails",
        {
            "Containers unchanged": ids_before == ids_after,
            "Images unchanged": images_before == images_after,
            "Tasks changed": changed,
            "State (unchanged, changed)": [rendered[False], rendered[True]],
            "Failure then fix": [bad["rc"], fixed["rc"]],
        },
    )
    assert all(run["rc"] == 0 for run in runs.values()), [run["failed"] for run in runs.values()]
    assert ids_before == ids_after, "a container was recreated by an unchanged rerun"
    assert images_before == images_after, "the image set changed on an unchanged rerun"
    assert not any(changed.values()), f"reconcile reported a change: {changed}"
    assert rendered == {False: "started", True: "restarted"}, rendered
    assert bad["rc"] != 0 and fixed["rc"] == 0, "fix and rerun must need no manual cleanup"


@pytest.mark.nft
@pytest.mark.order(43)
def test_the_run_output_lists_the_served_families_and_the_endpoints_in_every_mode():
    """NFR-4.1: dual-stack, IPv4-only, an IPv6-literal external S3 and a rerun all print them."""
    tc = TC["ds_run_output_lists_families_and_endpoints"]
    tl = TestLogger(tc["title"], tc["id"])
    dual, dual_text = report_lines("fd00::150")
    ipv4, ipv4_text = report_lines("")
    boot, boot_text = report_lines("fd00::150", boot="https://172.16.107.200:9021")
    again, again_text = report_lines("fd00::150")
    checks = {
        "dual-stack lists IPv4 and IPv6": all(
            part in dual_text
            for part in (
                "MinIO serves IPv4 at http://10.41.12.150:9000",
                "MinIO serves IPv6 at http://[fd00::150]:9000",
                "The registry serves IPv6 at http://[fd00::150]:5000",
            )
        ),
        "IPv4-only says no IPv6": "MinIO serves no IPv6" in ipv4_text
        and "The registry serves no IPv6" in ipv4_text,
        "endpoint_url printed": f"endpoint_url: http://{OIM}:9000" in dual_text,
        "empty boot endpoint shown": "boot_endpoint_url: (empty)" in dual_text,
        "boot endpoint value shown": "boot_endpoint_url: https://172.16.107.200:9021" in boot_text,
        "a rerun prints the same": dual_text == again_text,
        "no secret in the output": CANARY
        not in dual["output"] + ipv4["output"] + boot["output"] + again["output"],
    }
    finish(
        tl,
        all(checks.values()),
        "Every mode prints the served families and the endpoints",
        "A mode omits the families or the endpoints",
        checks,
    )
    for label, passed in checks.items():
        assert passed, label


@pytest.mark.nft
@pytest.mark.order(44)
def test_rollback_by_removing_the_ipv6_value_and_the_upgrade_certificate_transition():  # pylint: disable=too-many-locals
    """NFR-5.2, NFR-5.1: removing IPv6 keeps hostname endpoints; an old certificate is flagged."""
    tc = TC["ds_rollback_and_upgrade"]
    tl = TestLogger(tc["title"], tc["id"])
    _dual, dual_text = report_lines("fd00::150")
    _ipv4, ipv4_text = report_lines("")
    endpoint = f"endpoint_url: http://{OIM}:9000"
    precheck = podman_run("none", ipv6="")
    rolled_back = (
        endpoint in dual_text
        and endpoint in ipv4_text
        and "IPv6 at" in dual_text
        and "IPv6 at" not in ipv4_text
        and precheck["rc"] == 0
    )
    with img.temp_directory() as directory:
        root = Path(directory)
        old_cert, _old_key = img.make_certificate(root, OIM, "old")
        new_cert, new_key = img.make_certificate(root, OIM, "new")
        with img.TlsEndpoint(new_cert, new_key) as server:
            old_result = img.fetch_verified(OIM, server.port, old_cert)
            new_result = img.fetch_verified(OIM, server.port, new_cert)
    plan = ds.run_tasks(
        ds.role_tasks(
            "deploy_pulp",
            "prepare_tls.yml",
            ["Print the certificate transition plan before any change"],
            img.RM_ROLES,
        ),
        {
            "_pulp_certificate_valid": False,
            "_pulp_tls_files": {"results": [{"stat": {"exists": True}}]},
            "_pulp_old_cert_fingerprint": {"stdout": "AB:CD"},
            "cert_subject_alt_names": [f"DNS:{OIM}"],
        },
    )
    text = ds.debug_text(plan, "Print the certificate transition plan before any change")
    upgrade = old_result[0] == 60 and new_result == (0, "200") and "rebuild images" in text
    finish(
        tl,
        rolled_back and upgrade,
        "Removing IPv6 gives the IPv4-only result with the same endpoint; an old certificate fails",
        "Rollback or the certificate transition is not as specified",
        {
            "Rollback keeps the hostname endpoint": rolled_back,
            "Old anchor (curl exit, HTTP)": old_result,
            "New anchor": new_result,
            "Plan says rebuild images": "rebuild images" in text,
        },
    )
    assert (
        rolled_back
    ), "removing the IPv6 value must give the IPv4-only result with the hostname endpoint"
    assert upgrade, f"certificate transition: old={old_result} new={new_result} plan={text[:120]}"
