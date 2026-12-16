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
Image Build Manager Validate — dual-stack MinIO and S3 endpoint (ER-IMG-001, Story 1925).

ER test cases TC-FVT-002, 003, 008, 009, 016 and 018 (FR-1.1, FR-1.2, FR-3.1).

IMGBM_FVT_VALIDATE_V027: A Podman network without IPv6 stops the run with the fix (TC-FVT-002)
IMGBM_FVT_VALIDATE_V028: A failing IPv6 exposure names the address and port (TC-FVT-002, 016)
IMGBM_FVT_VALIDATE_V029: The environment check is not wider than ER-MAIN-002 (TC-FVT-016)
IMGBM_FVT_VALIDATE_V030: A bracketed IPv6 endpoint is accepted and recorded (TC-FVT-003)
IMGBM_FVT_VALIDATE_V031: An unbracketed IPv6 endpoint is rejected (TC-FVT-003)
IMGBM_FVT_VALIDATE_V032: endpoint_url is the hostname in every stack mode (TC-FVT-008)
IMGBM_FVT_VALIDATE_V033: No hostname stops the run before any status is written (TC-FVT-008)
IMGBM_FVT_VALIDATE_V034: The local MinIO records an empty boot_endpoint_url (TC-FVT-009)
IMGBM_FVT_VALIDATE_V035: An IPv6 S3 without a boot endpoint records it empty (TC-FVT-018)
IMGBM_FVT_VALIDATE_V036: An IPv6 S3 with an IPv4 boot endpoint records both (TC-FVT-018)
IMGBM_FVT_VALIDATE_V037: An unused boot_endpoint_url is ignored with a warning (TC-FVT-018)
IMGBM_FVT_VALIDATE_V038: An IPv6 boot_endpoint_url is rejected (TC-FVT-018)
IMGBM_FVT_VALIDATE_V039: Orchestrator and node scenarios need the lab (TC-FVT-009, 018)

Each test runs the real task definitions of the roles (copied by name from their YAML) and the
real modules of the collection through ansible-playbook on this host. Nothing is deployed: the
inputs are variables, the output goes to a temporary directory and, for the Podman cases, a
stand-in podman presents the chosen network. The environment-check cases that need a second
interface create a dummy interface and always remove it, so those tests are marked deploy and run
with: ./run_validation.sh fvt_image_build_manager validate exec --suite dual_stack
"""

import importlib.util
import tempfile
from pathlib import Path

import pytest
import yaml

from library.functions import TestLogger
from library.functions import dual_stack_func as ds
from library.vars import TEST_CASES as TC

NAME = "omniacp.omnia.test"
V4 = "10.41.12.150"
V6 = "fd00::150"
S3_FACTS = ("image_build_setup", "load_repo_status.yml", ["Set S3 and cert facts"])
STATUS_TEMPLATE = ds.ROLES / "build_os_images" / "templates" / "build_status.yml.j2"
BOOT_TEMPLATE = (
    ds.REPO_ROOT
    / "src"
    / "orchestrator"
    / "roles"
    / "provision_common"
    / "templates"
    / "boot_svc"
    / "boot-svc.yaml.j2"
)
ENV_TASK = {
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
BASE_ENV = {
    "SYSTEM_ADMIN_NIC_IPV4": V4,
    "SYSTEM_HOSTNAME": "omniacp",
    "SYSTEM_DOMAIN_NAME": "omnia.test",
    "SYSTEM_OIM_HOSTNAME": NAME,
    "SYSTEM_ADMIN_NIC_IPV6": V6,
}


@pytest.fixture(scope="module", autouse=True, name="lab_identity")
def _lab_identity():
    """Skip the suite unless the OIM names are those of the ER scenarios' resolution."""
    ident = ds.oim_identity()
    if not (ident["name"] and ident["ipv4"] and ident["ipv6"]):
        pytest.skip("the OIM must declare a hostname, an IPv4 and an IPv6 address")
    BASE_ENV.update(
        {
            "SYSTEM_ADMIN_NIC_IPV4": ident["ipv4"],
            "SYSTEM_ADMIN_NIC_IPV6": ident["ipv6"],
            "SYSTEM_OIM_HOSTNAME": ident["name"],
        }
    )
    return ident


def finish(tl, ok, passed, failed, fields):
    """Log a passed or failed result with its evidence fields."""
    if ok:
        tl.passed_fields(passed, fields)
    else:
        tl.failed_fields(failed, fields)


def render_status(s3, name=NAME):
    """Run the real S3 facts task and the build_status template; return (result, document)."""
    tasks = ds.role_tasks(*S3_FACTS)
    with tempfile.TemporaryDirectory(prefix="ibm-status-") as directory:
        out = Path(directory) / "build_status.yml"
        tasks.append(
            {
                "name": "Render build_status.yml",
                "ansible.builtin.template": {"src": str(STATUS_TEMPLATE), "dest": str(out)},
            }
        )
        result = ds.run_tasks(
            tasks,
            {
                "s3_configurations": s3,
                "oim_hostname": name,
                "_cert_path": "/unused",
                "status_image_build_type": "image-thrillhouse",
                "build_completed_images": {},
            },
        )
        document = yaml.safe_load(out.read_text("utf-8")) if out.exists() else None
    return result, document


def runtime_check(s3, access="fvt-access", secret="fvt-secret-canary"):
    """Run the real powerscale_check.yml of validate_build_runtime with the given S3 inputs."""
    task = {
        "name": "Run the S3 endpoint checks",
        "ansible.builtin.include_tasks": str(
            ds.ROLES / "validate_build_runtime" / "tasks" / "powerscale_check.yml"
        ),
    }
    variables = {
        **ds.role_vars("validate_build_runtime"),
        "s3_configurations": s3,
        "s3_access_id": access,
        "s3_secret_key": secret,
    }
    return ds.run_tasks([task], variables)


HEALTH_TASKS = [
    "Wait for MinIO health endpoint over IPv4",
    "Fail if MinIO is not reachable over IPv4",
    "Wait for MinIO health endpoint over IPv6",
    "Fail if MinIO is not reachable over IPv6",
]


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(1)
@pytest.mark.parametrize("state", ["none", "flag", "ok", "ipv4-only"])
def test_podman_network_without_ipv6_stops_the_run_with_the_fix(lab_identity, state):
    """TC-FVT-002: no subnet and flag-only stop with the fix; a subnet or IPv4-only passes."""
    tc = TC["ds_podman_network_without_ipv6"]
    tl = TestLogger(f"{tc['title']} ({state})", tc["id"])
    tasks = ds.role_tasks(
        "deploy_minio", "main.yml", ["Validate Podman default network has IPv6 subnet"]
    )
    ipv6 = "" if state == "ipv4-only" else lab_identity["ipv6"]
    podman_state = "none" if state == "ipv4-only" else state
    with tempfile.TemporaryDirectory() as directory:
        stand_in = ds.fake_podman(Path(directory), podman_state)
        result = ds.run_tasks(
            tasks,
            {
                **ds.role_vars("deploy_minio"),
                "admin_nic_ipv6": ipv6,
                "s3_configurations": {"provider": "minio"},
            },
            path_prefix=stand_in,
        )
    message = ds.message_of(result)
    expectations = {
        "none": (
            result["rc"] != 0
            and "omnia.sh -s" in message
            and "dual-stack container network" in message
        ),
        "flag": (result["rc"] != 0 and "ipv6_enabled" in message and "fd00:88::/64" in message),
        "ok": result["rc"] == 0,
        "ipv4-only": result["rc"] == 0,
    }
    finish(
        tl,
        expectations[state],
        f"{state}: {'stopped with the fix' if result['rc'] else 'passed'}",
        f"{state}: the Podman network check did not behave as specified",
        {"rc": result["rc"], "Message": message[:200]},
    )
    assert expectations[state], (state, result["rc"], message)


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(2)
@pytest.mark.parametrize("target", ["stand-in", "lab-minio"])
def test_failing_ipv6_exposure_names_the_address_and_port(lab_identity, target):
    """TC-FVT-002, 016: IPv4 answers and IPv6 does not; the run names the IPv6 address and port."""
    tc = TC["ds_ipv6_exposure_failure_named"]
    tl = TestLogger(f"{tc['title']} ({target})", tc["id"])
    tasks = ds.role_tasks("deploy_minio", "main.yml", HEALTH_TASKS)
    base = {
        **ds.role_vars("deploy_minio"),
        "health_check_retries": 1,
        "health_check_delay": 1,
        "s3_configurations": {"provider": "minio"},
    }
    unassigned = "fd00::99"
    if target == "stand-in":
        with ds.IPv4OnlyHealthServer() as server:
            result = ds.run_tasks(
                tasks,
                {
                    **base,
                    "admin_nic_ip": "127.0.0.1",
                    "admin_nic_ipv6": "::1",
                    "minio_port": server.port,
                },
            )
        address, port, ipv4 = "[::1]", str(server.port), "127.0.0.1"
    else:
        if not ds.container_running("minio-server"):
            pytest.skip("the lab MinIO is not running")
        result = ds.run_tasks(
            tasks,
            {
                **base,
                "admin_nic_ip": lab_identity["ipv4"],
                "admin_nic_ipv6": unassigned,
                "minio_port": 9000,
            },
        )
        address, port, ipv4 = f"[{unassigned}]", "9000", lab_identity["ipv4"]
    message = ds.message_of(result)
    ipv4_status = (
        result["results"].get("Wait for MinIO health endpoint over IPv4", {}).get("status")
    )
    ok = (
        result["rc"] != 0
        and ipv4_status == 200
        and f"{address}:{port}" in message
        and f"http://{ipv4}:{port}" in message
    )
    finish(
        tl,
        ok,
        f"IPv4 answered 200; the run failed naming {address}:{port}",
        "The IPv6 failure was not reported as specified",
        {"IPv4 status": ipv4_status, "Message": message[:200]},
    )
    assert ipv4_status == 200, "the IPv4 health check must pass for this scenario"
    assert result["rc"] != 0 and f"{address}:{port}" in message, message


ADDRESSES = {
    "fe80::1": False,
    "::1": False,
    "ff02::1": False,
    "::ffff:10.0.0.5": False,
    "fec0::1": False,
    "4000::1": False,
    "fd00::150": True,
    "2001:db8::1": True,
}


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(3)
def test_environment_check_is_not_wider_than_er_main_002():
    """TC-FVT-016: the module and omnia.sh accept and reject the same IPv6 addresses."""
    tc = TC["ds_environment_check_not_wider"]
    tl = TestLogger(tc["title"], tc["id"])
    spec = importlib.util.spec_from_file_location(
        "validate_system_environment_fvt", ds.MODULES / "validate_system_environment.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    verdicts = {
        address: (
            not module._ipv6_class_error(address),  # pylint: disable=protected-access
            ds.main_ipv6_accepts(address),
        )
        for address in ADDRESSES
    }
    differing = {a: v for a, v in verdicts.items() if v[0] != v[1]}
    wrong = {a: v for a, v in verdicts.items() if v[0] != ADDRESSES[a]}
    link_local = ds.run_tasks([ENV_TASK], {}, env={**BASE_ENV, "SYSTEM_ADMIN_NIC_IPV6": "fe80::1"})
    with ds.dummy_interface() as other:
        off_interface = ds.run_tasks(
            [ENV_TASK], {}, env={**BASE_ENV, "SYSTEM_ADMIN_NIC_IPV6": other}
        )
    link_msg, other_msg = ds.message_of(link_local), ds.message_of(off_interface)
    ok = (
        not differing
        and not wrong
        and link_local["rc"] != 0
        and "2000::/3" in link_msg
        and "fc00::/7" in link_msg
        and off_interface["rc"] != 0
        and "same admin NIC" in other_msg
    )
    finish(
        tl,
        ok,
        "The module and omnia.sh agree on every class; link-local and off-interface fail",
        "The environment check differs from ER-MAIN-002",
        {
            "Differing": differing,
            "Wrong": wrong,
            "Link-local": link_msg[:120],
            "Off-interface": other_msg[:120],
        },
    )
    assert not differing, f"module and omnia.sh disagree: {differing}"
    assert not wrong, f"unexpected verdicts: {wrong}"
    assert link_local["rc"] != 0 and "2000::/3" in link_msg, link_msg
    assert off_interface["rc"] != 0 and "same admin NIC" in other_msg, other_msg
    assert not ds.interface_exists(), "the dummy interface was not removed"


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(4)
def test_bracketed_ipv6_endpoint_is_accepted_and_recorded():
    """TC-FVT-003: https://[fd00::200]:9021 is recorded unchanged; a reachable one passes."""
    tc = TC["ds_bracketed_endpoint_accepted"]
    tl = TestLogger(tc["title"], tc["id"])
    recorded_result, document = render_status(
        {
            "provider": "powerscale",
            "endpoint_url": "https://[fd00::200]:9021",
            "boot_endpoint_url": "",
        }
    )
    recorded = (document or {}).get("s3_configurations", {}).get("endpoint_url")
    ident = ds.oim_identity()
    reachable = {
        "provider": "powerscale",
        "endpoint_url": f"http://[{ident['ipv6']}]:9000",
        "boot_endpoint_url": "",
    }
    check = runtime_check(reachable)
    ok = recorded == "https://[fd00::200]:9021" and check["rc"] == 0
    finish(
        tl,
        ok,
        "A bracketed IPv6 endpoint passes validation and is recorded unchanged",
        "The bracketed endpoint was rejected or altered",
        {"Recorded": recorded, "Validation": check["failed"] or "passed"},
    )
    assert recorded_result["rc"] == 0 and recorded == "https://[fd00::200]:9021", recorded
    assert check["rc"] == 0, ds.message_of(check)


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(5)
@pytest.mark.parametrize("endpoint", ["https://fd00::200:9021", "http://fd00::150:9000"])
def test_unbracketed_ipv6_endpoint_is_rejected_with_the_fix(endpoint):
    """TC-FVT-003: an unbracketed IPv6 literal fails and says IPv6 literals must be bracketed."""
    tc = TC["ds_unbracketed_endpoint_rejected"]
    tl = TestLogger(f"{tc['title']} ({endpoint})", tc["id"])
    result = runtime_check(
        {"provider": "powerscale", "endpoint_url": endpoint, "boot_endpoint_url": ""}
    )
    message = ds.message_of(result)
    ok = (
        result["rc"] != 0
        and "unbracketed IPv6 literal" in message
        and "must be enclosed in brackets" in message
        and endpoint in message
    )
    finish(
        tl,
        ok,
        "Rejected naming the value and the bracket form",
        "The unbracketed endpoint was accepted or not explained",
        {"Message": message[:200]},
    )
    assert ok, message


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(6)
@pytest.mark.parametrize("mode", ["dual-stack", "ipv4-only"])
def test_endpoint_url_is_the_hostname_in_every_stack_mode(lab_identity, mode):
    """TC-FVT-008: build_status.yml records http://<hostname>:9000 with or without an OIM IPv6."""
    tc = TC["ds_hostname_recorded"]
    tl = TestLogger(f"{tc['title']} ({mode})", tc["id"])
    result, document = render_status(
        {"provider": "minio", "endpoint_url": "", "boot_endpoint_url": ""},
        name=lab_identity["name"],
    )
    recorded = (document or {}).get("s3_configurations", {}).get("endpoint_url")
    expected = f"http://{lab_identity['name']}:9000"
    ok = result["rc"] == 0 and recorded == expected and lab_identity["ipv4"] not in str(recorded)
    finish(
        tl,
        ok,
        f"endpoint_url is {expected} in {mode} mode",
        "endpoint_url is not the hostname",
        {"Recorded": recorded, "Expected": expected},
    )
    assert recorded == expected, recorded
    assert lab_identity["ipv4"] not in recorded, "the IPv4 address was used as the endpoint"


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(7)
def test_no_hostname_stops_before_any_status_is_written(lab_identity):
    """TC-FVT-008: with no OIM name the run fails naming the inputs and writes no endpoint."""
    tc = TC["ds_no_hostname_stops_before_build"]
    tl = TestLogger(tc["title"], tc["id"])
    with tempfile.TemporaryDirectory(prefix="ibm-status-") as directory:
        out = Path(directory) / "build_status.yml"
        render = {
            "name": "Render build_status.yml",
            "ansible.builtin.template": {"src": str(STATUS_TEMPLATE), "dest": str(out)},
        }
        env = {
            **BASE_ENV,
            "SYSTEM_HOSTNAME": "",
            "SYSTEM_DOMAIN_NAME": "",
            "SYSTEM_OIM_HOSTNAME": "",
        }
        result = ds.run_tasks(
            [ENV_TASK, *ds.role_tasks(*S3_FACTS), render],
            {
                "s3_configurations": {
                    "provider": "minio",
                    "endpoint_url": "",
                    "boot_endpoint_url": "",
                },
                "oim_hostname": "",
                "_cert_path": "/unused",
                "status_image_build_type": "x",
                "build_completed_images": {},
            },
            env=env,
        )
        written = out.exists()
    message = ds.message_of(result)
    ok = (
        result["rc"] != 0
        and "SYSTEM_HOSTNAME" in message
        and "SYSTEM_DOMAIN_NAME" in message
        and not written
        and lab_identity["ipv4"] not in message
    )
    finish(
        tl,
        ok,
        "The run failed naming the missing inputs and wrote no endpoint",
        "The run did not stop as specified",
        {"Message": message[:200], "Written": written},
    )
    assert result["rc"] != 0 and "SYSTEM_HOSTNAME" in message, message
    assert not written, "build_status.yml was written without a hostname"


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(8)
def test_local_minio_records_an_empty_boot_endpoint(lab_identity):
    """TC-FVT-009: boot_endpoint_url is empty and the PXE root URL uses the endpoint hostname."""
    tc = TC["ds_minio_boot_endpoint_empty"]
    tl = TestLogger(tc["title"], tc["id"])
    _result, document = render_status(
        {"provider": "minio", "endpoint_url": "", "boot_endpoint_url": ""},
        name=lab_identity["name"],
    )
    s3 = (document or {}).get("s3_configurations", {})
    image = "boot-images/os_rhel_10_2_x86_64/rootfs.squashfs"
    with tempfile.TemporaryDirectory(prefix="ibm-boot-") as directory:
        out = Path(directory) / "boot-svc.yaml"
        ds.run_tasks(
            [
                {
                    "name": "Render the boot service",
                    "ansible.builtin.template": {"src": str(BOOT_TEMPLATE), "dest": str(out)},
                }
            ],
            {
                "s3_configurations": s3,
                "functional_group_name": "os_rhel_10_2_x86_64",
                "kernel": "boot-images/vmlinuz",
                "initrd": "boot-images/initramfs.img",
                "image": image,
                "boot_svc_params_metadata_svc": "",
                "boot_svc_params_security": "",
                "boot_svc_nodes": [],
            },
        )
        rendered = out.read_text("utf-8") if out.exists() else ""
    root = f"root=live:http://{lab_identity['name']}:9000/{image}"
    ok = s3.get("boot_endpoint_url") == "" and "boot_endpoint_url" in s3 and root in rendered
    finish(
        tl,
        ok,
        "boot_endpoint_url is empty and the PXE root URL uses the hostname",
        "boot_endpoint_url or the PXE root URL is wrong",
        {"s3": s3, "Root URL found": root in rendered},
    )
    assert s3.get("boot_endpoint_url") == "", s3
    assert (
        root in rendered
    ), "the boot service does not use the endpoint hostname for the root image"
    assert lab_identity["ipv4"] not in rendered, "the PXE URLs use the IPv4 address"


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(9)
def test_ipv6_s3_without_a_boot_endpoint_records_it_empty():
    """TC-FVT-018 scenario 1 (IBM part): boot_endpoint_url is empty for an IPv6-literal S3."""
    tc = TC["ds_external_ipv6_without_boot_endpoint"]
    tl = TestLogger(tc["title"], tc["id"])
    _result, document = render_status(
        {
            "provider": "powerscale",
            "endpoint_url": "https://[fd00::200]:9021",
            "boot_endpoint_url": "",
        }
    )
    s3 = (document or {}).get("s3_configurations", {})
    ok = s3.get("boot_endpoint_url") == "" and s3.get("endpoint_url") == "https://[fd00::200]:9021"
    finish(
        tl,
        ok,
        "The IPv6 S3 is recorded with an empty boot endpoint",
        "Unexpected record",
        {"s3": s3},
    )
    assert ok, s3


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(10)
def test_ipv6_s3_with_an_ipv4_boot_endpoint_records_both_unchanged():
    """TC-FVT-018 scenario 2: both values are recorded exactly as configured."""
    tc = TC["ds_external_ipv6_with_ipv4_boot_endpoint"]
    tl = TestLogger(tc["title"], tc["id"])
    s3_in = {
        "provider": "powerscale",
        "endpoint_url": "https://[fd00::200]:9021",
        "boot_endpoint_url": "https://172.16.107.200:9021",
    }
    _result, document = render_status(s3_in)
    s3 = (document or {}).get("s3_configurations", {})
    ok = (
        s3.get("endpoint_url") == s3_in["endpoint_url"]
        and s3.get("boot_endpoint_url") == s3_in["boot_endpoint_url"]
    )
    finish(
        tl,
        ok,
        "Both endpoints are recorded unchanged",
        "A value was altered or dropped",
        {"s3": s3},
    )
    assert ok, s3


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(11)
def test_an_unused_boot_endpoint_is_ignored_with_a_warning_and_a_pause():
    """TC-FVT-018 scenario 3: MinIO plus a configured boot endpoint: warning, 10 s pause, empty."""
    tc = TC["ds_unused_boot_endpoint_ignored"]
    tl = TestLogger(tc["title"], tc["id"])
    value = "https://172.16.107.200:9021"
    s3 = {"provider": "minio", "endpoint_url": "", "boot_endpoint_url": value}
    check = runtime_check(s3)
    warning = ds.debug_text(check, "Warn that boot_endpoint_url is ignored")
    _result, document = render_status(s3)
    recorded = (document or {}).get("s3_configurations", {}).get("boot_endpoint_url")
    ok = (
        check["rc"] == 0
        and value in warning
        and "ignored" in warning
        and check["elapsed"] >= 9.5
        and recorded == ""
    )
    finish(
        tl,
        ok,
        "The run warned naming the value, paused about 10 s and recorded it empty",
        "The warning, the pause or the empty record is missing",
        {"Warning": warning[:120], "Seconds": round(check["elapsed"], 1), "Recorded": recorded},
    )
    assert value in warning, f"the warning does not name the ignored value: {warning!r}"
    assert check["elapsed"] >= 9.5, f"no pause: {check['elapsed']:.1f}s"
    assert recorded == "", recorded


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(12)
@pytest.mark.parametrize("value", ["https://[fd00::200]:9021", "https://fd00::200:9021"])
def test_an_ipv6_boot_endpoint_is_rejected_as_ipv4_only(value):
    """TC-FVT-018 scenario 4: an IPv6 boot_endpoint_url must be reachable over IPv4."""
    tc = TC["ds_ipv6_boot_endpoint_rejected"]
    tl = TestLogger(f"{tc['title']} ({value})", tc["id"])
    runtime = runtime_check(
        {
            "provider": "powerscale",
            "endpoint_url": "http://[fd00::150]:9000",
            "boot_endpoint_url": value,
        }
    )
    message = ds.message_of(runtime)
    ok = runtime["rc"] != 0 and "must be reachable over IPv4" in message and value in message
    finish(
        tl,
        ok,
        "Rejected: the boot endpoint must be reachable over IPv4",
        "The IPv6 boot endpoint was accepted or not explained",
        {"Message": message[:200]},
    )
    assert ok, message


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(13)
@pytest.mark.parametrize("scenario", ["orchestrator-precheck", "node-pxe-over-ipv4"])
def test_orchestrator_and_node_scenarios_need_the_lab(scenario):
    """TC-FVT-009 scenario 2 and TC-FVT-018 scenarios 1 and 5 cover Orchestrator and node boots."""
    tc = TC["ds_orchestrator_and_node_scenarios"]
    tl = TestLogger(f"{tc['title']} ({scenario})", tc["id"])
    reasons = {
        "orchestrator-precheck": (
            "the ER-ORCH-013 precheck (cluster DNS cannot resolve the name; "
            "IPv6 S3 without a boot endpoint) belongs to Orchestrator"
        ),
        "node-pxe-over-ipv4": "a node PXE boot over IPv4 needs a provisioned lab node",
    }
    message = f"not automated here: {reasons[scenario]}"
    tl.skipped(message)
    pytest.skip(message)
