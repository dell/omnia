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
Image Build Validate — IPv6 images, IPv4-only behaviour and cleanup (ER-IMG-001, Story 1924).

ER test cases TC-FVT-010, 011 and 012 (FR-4.1, FR-5.1).

IMGBM_FVT_VALIDATE_V040: The configured package groups provide the tooling (TC-FVT-010)
IMGBM_FVT_VALIDATE_V041: A missing component fails naming it and every group (TC-FVT-010)
IMGBM_FVT_VALIDATE_V042: Cleanup removes the published ports of both families (TC-FVT-011)
IMGBM_FVT_VALIDATE_V043: A retained Podman IPv6 subnet keeps the exposure (TC-FVT-011)
IMGBM_FVT_VALIDATE_V044: The exposure ends when the network has no IPv6 subnet (TC-FVT-011)
IMGBM_FVT_VALIDATE_V045: IPv4-only mode uses hostnames and serves no IPv6 (TC-FVT-012)
IMGBM_FVT_VALIDATE_V046: An image trusting the previous Pulp certificate fails TLS (TC-FVT-012)

The scenarios the other suites already cover are mapped, not repeated: TC-FVT-012 "IPv4-only
without hostname" is IMGBM_FVT_VALIDATE_V033 and "IPv4-only uses hostname endpoint" is V032.

The cleanup and exposure cases never touch the lab's MinIO, registry or Podman network: a
throw-away Quadlet service (removed by the real cleanup tasks) and throw-away Podman networks stand
in for them, and every stand-in is removed also when a test fails. The tests are deploy-marked:
./run_validation.sh fvt_image_build_manager validate exec --suite dual_stack
"""

from pathlib import Path

import pytest

from library.functions import TestLogger
from library.functions import dual_stack_func as ds
from library.functions import image_ipv6_func as img
from library.vars import TEST_CASES as TC

TOOLING_TASK = "Validate the IPv6 network tooling of every image"
CLEANUP_TASKS = [
    "Check if registry service exists",
    "Stop and disable registry service",
    "Remove registry Quadlet service file",
    "Reload systemd after removing registry Quadlet",
]
STAND_IN_PORTS = {"service": 19500, "default": 19503, "v4only": 19501, "dual": 19502}


def finish(tl, ok, passed, failed, fields):
    """Log a passed or failed result with its evidence fields."""
    if ok:
        tl.passed_fields(passed, fields)
    else:
        tl.failed_fields(failed, fields)


def run_tooling(base, groups, os_type="rhel", source="config"):
    """Run the real tooling task of fetch_build_packages on the given package lists."""
    variables = {
        **ds.role_vars("fetch_build_packages"),
        "_pkg_source": source,
        "cluster_os_type": os_type,
        "base_image_packages": base,
        "compute_images_dict": groups,
    }
    return ds.run_tasks(
        ds.role_tasks("fetch_build_packages", "main.yml", [TOOLING_TASK]), variables
    )


@pytest.fixture(scope="module", name="lab")
def _lab():
    """Return the OIM identity and the registry image the stand-ins use, or skip the module."""
    ident = ds.oim_identity()
    image = img.registry_image()
    if not (ident["name"] and ident["ipv4"] and ident["ipv6"]):
        pytest.skip("the OIM must declare a hostname, an IPv4 and an IPv6 address")
    if image is None:
        pytest.skip("the registry image is not available locally for the stand-in services")
    yield {**ident, "image": image}
    assert not img.leftovers(), f"stand-ins left behind: {img.leftovers()}"


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(20)
@pytest.mark.parametrize("arch", ["x86_64", "aarch64"])
def test_the_configured_package_groups_provide_the_tooling_for_every_architecture(arch):
    """TC-FVT-010: every image of the configured groups has NetworkManager, nmcli and cloud-init."""
    tc = TC["ds_package_groups_provide_tooling"]
    tl = TestLogger(f"{tc['title']} ({arch})", tc["id"])
    loaded = img.configured_package_groups(arch)
    if loaded is None or not loaded[1]:
        message = f"no {arch} functional groups in the project's package_groups.yml"
        tl.skipped(message)
        pytest.skip(message)
    base, groups, os_type = loaded
    result = run_tooling(base, groups, os_type)
    validated = result["results"].get(TOOLING_TASK, {}).get("validated")
    finish(
        tl,
        result["rc"] == 0 and validated is True,
        f"Every {arch} image provides the components",
        "A configured image lacks a required component",
        {"Groups": sorted(groups), "Message": ds.message_of(result)[:200] or "none"},
    )
    assert result["rc"] == 0, ds.message_of(result)
    assert validated is True, "the OS family was not validated"


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(21)
@pytest.mark.parametrize(
    "package, components",
    [
        ("cloud-init", ["cloud-init NetworkManager integration"]),
        ("NetworkManager", ["NetworkManager", "nmcli"]),
    ],
)
def test_a_missing_component_fails_naming_the_component_and_every_group(package, components):
    """TC-FVT-010: without the package the build fails naming the component and each group."""
    tc = TC["ds_missing_component_named"]
    tl = TestLogger(f"{tc['title']} ({package})", tc["id"])
    loaded = img.configured_package_groups("x86_64")
    if loaded is None or not loaded[1]:
        message = "no x86_64 functional groups in the project's package_groups.yml"
        tl.skipped(message)
        pytest.skip(message)
    original_base, original_groups, os_type = loaded
    base, groups = img.without_package(original_base, original_groups, package)
    result = run_tooling(base, groups, os_type)
    message = ds.message_of(result)
    named = [f"Image {group} lacks {', '.join(components)}" for group in sorted(groups)]
    named.append(f"Image base image lacks {', '.join(components)}")
    missing = [fragment for fragment in named if fragment not in message]
    finish(
        tl,
        result["rc"] != 0 and not missing,
        f"Failed naming {', '.join(components)} for the base image and {len(groups)} groups",
        "The failure did not name every image and component",
        {"Not named": missing or "none", "Message": message[:200]},
    )
    assert result["rc"] != 0, "the build must fail without the component"
    assert not missing, f"not named in the failure: {missing}"
    fixed = run_tooling(original_base, original_groups, os_type)
    assert fixed["rc"] == 0, "restoring the package must pass again, with no manual cleanup"


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(22)
def test_cleanup_removes_the_published_ports_for_both_families(lab):
    """TC-FVT-011: the real cleanup tasks stop a stand-in service and close both families."""
    tc = TC["ds_cleanup_removes_both_families"]
    tl = TestLogger(tc["title"], tc["id"])
    port = STAND_IN_PORTS["service"]
    with img.stand_in_service("zz-fvt-reg", port, lab["image"]) as quadlet:
        before = {
            "IPv4": img.listening(lab["ipv4"], port),
            "IPv6": img.listening(lab["ipv6"], port),
        }
        result = ds.run_tasks(
            ds.role_tasks("cleanup_build_artifacts", "cleanup_registry.yml", CLEANUP_TASKS),
            {"registry_service_name": "zz-fvt-reg", "registry_quadlet_file": str(quadlet)},
        )
        after = {
            "IPv4": ds.open_ports(lab["ipv4"], [port]),
            "IPv6": ds.open_ports(lab["ipv6"], [port]),
        }
        unit_exists = quadlet.exists()
    containers = img.container_ids(["zz-fvt-reg"])["zz-fvt-reg"]
    ok = all(before.values()) and result["rc"] == 0 and not any(after.values()) and not unit_exists
    finish(
        tl,
        ok,
        "Both families answered before cleanup and neither after; unit and container are gone",
        "Cleanup did not remove the exposure of both families",
        {
            "Before": before,
            "After": after,
            "Unit file left": unit_exists,
            "Container left": bool(containers),
        },
    )
    assert all(before.values()), f"the stand-in must answer on both families first: {before}"
    assert result["rc"] == 0, ds.message_of(result)
    assert not any(after.values()), f"ports still answer after cleanup: {after}"
    assert not unit_exists and not containers


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(23)
def test_a_retained_podman_ipv6_subnet_keeps_the_exposure_and_setup_says_so(lab):
    """TC-FVT-011: on the default network (IPv6 subnet present) a published port answers on IPv6."""
    tc = TC["ds_retained_subnet_keeps_exposure"]
    tl = TestLogger(tc["title"], tc["id"])
    port = STAND_IN_PORTS["default"]
    has_subnet = img.default_network_has_ipv6()
    with img.stand_in_container("zz-fvt-default", port, lab["image"]):
        v4 = img.listening(lab["ipv4"], port)
        v6 = img.listening(lab["ipv6"], port)
    advisory = (ds.REPO_ROOT / "src" / "main" / "omnia.sh").read_text("utf-8")
    said = [
        "residual IPv6 exposure (not IPv4-only until the subnet is removed)" in advisory,
        "stop the affected containers" in advisory,
        "MinIO 9000/9001, container registry 5000" in advisory,
    ]
    finish(
        tl,
        has_subnet and v4 and v6 and all(said),
        "IPv6 answers while the default network keeps its subnet; setup advises removal",
        "The exposure or the advisory is not as specified",
        {
            "Default network has an IPv6 subnet": has_subnet,
            "IPv4": v4,
            "IPv6": v6,
            "Advisory lines": said,
        },
    )
    assert has_subnet, "the lab's default Podman network has no IPv6 subnet"
    assert v4 and v6, f"the stand-in must answer on both families: IPv4={v4} IPv6={v6}"
    assert all(said), f"omnia.sh does not carry the whole advisory: {said}"


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(24)
def test_the_exposure_ends_when_the_network_has_no_ipv6_subnet(lab):
    """TC-FVT-011: the same published port answers on IPv6 only on a network that has a subnet."""
    tc = TC["ds_exposure_ends_without_subnet"]
    tl = TestLogger(tc["title"], tc["id"])
    answers = {}
    for label, ipv6 in (("v4only", False), ("dual", True)):
        port = STAND_IN_PORTS[label]
        with img.stand_in_container(
            f"zz-fvt-{label}", port, lab["image"], f"zz-fvt-net-{label}", ipv6
        ):
            answers[label] = {
                "IPv4": img.listening(lab["ipv4"], port),
                "IPv6": ds.tcp_open(ds.socket.AF_INET6, lab["ipv6"], port, timeout=2.0),
            }
    ok = answers["v4only"] == {"IPv4": True, "IPv6": False} and answers["dual"] == {
        "IPv4": True,
        "IPv6": True,
    }
    finish(
        tl,
        ok,
        "IPv6 is refused on the network without a subnet and accepted on the one with it",
        "Exposure does not follow the network's IPv6 subnet",
        {"Network without subnet": answers["v4only"], "Network with subnet": answers["dual"]},
    )
    assert answers["v4only"] == {"IPv4": True, "IPv6": False}, answers
    assert answers["dual"] == {"IPv4": True, "IPv6": True}, answers


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(25)
def test_ipv4_only_mode_uses_the_hostname_endpoints_and_serves_no_ipv6(lab):
    """TC-FVT-012: no IPv6 declared: hostname endpoints and no IPv6 line in the run output."""
    tc = TC["ds_ipv4_only_hostnames_no_ipv6"]
    tl = TestLogger(tc["title"], tc["id"])
    name = lab["name"]
    report = ds.run_tasks(
        ds.role_tasks("deploy_minio", "main.yml", ["Report the address families MinIO serves"])
        + ds.role_tasks(
            "deploy_registry", "main.yml", ["Report the address families the registry serves"]
        ),
        {
            **ds.role_vars("deploy_minio"),
            **ds.role_vars("deploy_registry"),
            "admin_nic_ip": lab["ipv4"],
            "admin_nic_ipv6": "",
            "minio_port": 9000,
            "minio_console_port": 9001,
            "registry_port": 5000,
        },
    )
    lines = " ".join(
        str(item)
        for task in (
            "Report the address families MinIO serves",
            "Report the address families the registry serves",
        )
        for item in report["results"].get(task, {}).get("msg", [])
    )
    registry_host = ds.run_tasks(
        ds.role_tasks(
            "build_os_images",
            "configure_registry.yml",
            ["Compute registry host (use OIM hostname for service access)"],
        )
        + [{"name": "Report", "ansible.builtin.debug": {"msg": "{{ registry_host }}"}}],
        {
            "host_name": name.split(".")[0],
            "domain_name": name.split(".", 1)[1],
            "oim_hostname": name,
        },
    )
    host_used = ds.debug_text(registry_host, "Report")
    ok = (
        report["rc"] == 0
        and "MinIO serves no IPv6" in lines
        and "The registry serves no IPv6" in lines
        and "[fd00" not in lines
        and host_used == name
    )
    finish(
        tl,
        ok,
        f"IPv4-only reports no IPv6 and addresses the registry as {name}:5000",
        "IPv4-only mode reports IPv6 or does not use the hostname",
        {"Report": lines[:220], "Registry host": host_used},
    )
    assert report["rc"] == 0, ds.message_of(report)
    assert "MinIO serves no IPv6" in lines and "The registry serves no IPv6" in lines, lines
    assert host_used == name, f"registry host is {host_used!r}, expected {name!r}"


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(26)
def test_an_image_trusting_the_previous_pulp_certificate_fails_tls_and_the_operator_is_told(
    lab,
):  # pylint: disable=too-many-locals
    """TC-FVT-012: the old trust anchor rejects the new certificate; the plan says to rebuild."""
    tc = TC["ds_previous_certificate_fails_tls"]
    tl = TestLogger(tc["title"], tc["id"])
    name = lab["name"]
    with img.temp_directory() as directory:
        root = Path(directory)
        old_cert, _old_key = img.make_certificate(root, name, "old")
        new_cert, new_key = img.make_certificate(root, name, "new")
        with img.TlsEndpoint(new_cert, new_key) as endpoint:
            with_old = img.fetch_verified(name, endpoint.port, old_cert)
            with_new = img.fetch_verified(name, endpoint.port, new_cert)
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
            "cert_subject_alt_names": [f"DNS:{name}"],
        },
    )
    text = ds.debug_text(plan, "Print the certificate transition plan before any change")
    told = "image_build_manager built images" in text and "rebuild images" in text
    ok = with_old[0] == 60 and with_new == (0, "200") and told
    finish(
        tl,
        ok,
        "The old anchor fails verification, the new one passes, and the plan names the refresh",
        "The certificate transition is not as specified",
        {
            "Old anchor (curl exit, HTTP)": with_old,
            "New anchor": with_new,
            "Plan tells to rebuild images": told,
        },
    )
    assert with_old[0] == 60, f"the old anchor must fail TLS verification (curl 60): {with_old}"
    assert with_new == (0, "200"), f"the new anchor must pass: {with_new}"
    assert told, f"the transition plan does not say to rebuild the images: {text[:200]}"
