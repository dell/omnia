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
"""Unit cases of ER-IMG-001 FR-4.1 and NFR-4.1 (Story 1924): TC-UT-007 and the run-output lines.

TC-UT-007 (tooling validation): every image needs NetworkManager, nmcli and the cloud-init
NetworkManager integration for post-boot static IPv6. The checks run the pure functions of
module_utils/build_image/image_tooling.py, and the real task of fetch_build_packages with the real
validate_image_tooling module through ansible-playbook with the package lists as variables; no
image is built and no host state changes.
"""

import importlib.util

import pytest

from library.functions import dual_stack_func as ds

SPEC = importlib.util.spec_from_file_location(
    "image_tooling_ut", ds.IBM / "plugins" / "module_utils" / "build_image" / "image_tooling.py"
)
tooling = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(tooling)

REQUIREMENTS = ds.role_vars("fetch_build_packages")["image_ipv6_tooling_requirements"]["rhel"]
GOOD_BASE = ["systemd", "NetworkManager", "cloud-init", "iproute"]
TOOLING_TASKS = [
    "Validate the IPv6 network tooling of every image",
    "Report that the IPv6 tooling was not validated for this OS",
]


def run_tooling(**variables):
    """Run the real tooling task of fetch_build_packages with the given facts."""
    base = {
        **ds.role_vars("fetch_build_packages"),
        "_pkg_source": "config",
        "cluster_os_type": "rhel",
        "base_image_packages": GOOD_BASE,
        "compute_images_dict": {},
    }
    return ds.run_tasks(
        ds.role_tasks("fetch_build_packages", "main.yml", TOOLING_TASKS), {**base, **variables}
    )


def test_the_requirements_name_the_three_components_for_rhel():
    """TC-UT-007: NetworkManager, nmcli and the cloud-init NetworkManager integration, no DHCPv6."""
    components = [item["component"] for item in REQUIREMENTS]
    assert components == ["NetworkManager", "nmcli", "cloud-init NetworkManager integration"]
    assert all(item["packages"] for item in REQUIREMENTS)
    assert not any(
        "dhcp" in package.lower() for item in REQUIREMENTS for package in item["packages"]
    )


def test_a_complete_base_satisfies_every_image():
    """TC-UT-007: the base packages alone provide the tooling for every functional group."""
    groups = {"slurm_node_x86_64": ["slurm"], "login_x86_64": {"packages": ["gcc"]}}
    assert tooling.find_missing(GOOD_BASE, groups, REQUIREMENTS) == []


def test_a_group_can_supply_what_the_base_lacks_but_the_base_image_still_fails():
    """TC-UT-007: a group's packages complete its own image; the base image is checked as well."""
    missing = tooling.find_missing(
        ["NetworkManager"],
        {"login_x86_64": ["cloud-init"], "slurm_x86_64": ["slurm"]},
        REQUIREMENTS,
    )
    by_image = {(item["image"], item["component"]) for item in missing}
    assert by_image == {
        ("base image", "cloud-init NetworkManager integration"),
        ("slurm_x86_64", "cloud-init NetworkManager integration"),
    }


def test_architecture_suffixes_and_blank_entries_are_normalised():
    """TC-UT-007: NetworkManager.x86_64 counts as NetworkManager; blank and null are ignored."""
    assert tooling.package_names(["NetworkManager.x86_64", " cloud-init ", "", None]) == {
        "NetworkManager",
        "cloud-init",
    }
    assert (
        tooling.find_missing(["NetworkManager.aarch64", "cloud-init.noarch"], {}, REQUIREMENTS)
        == []
    )


def test_a_similarly_named_package_does_not_satisfy_a_component():
    """TC-UT-007: NetworkManager-tui is not NetworkManager; cloud-init-config is not cloud-init."""
    missing = tooling.find_missing(["NetworkManager-tui", "cloud-init-config"], {}, REQUIREMENTS)
    assert {item["component"] for item in missing} == {item["component"] for item in REQUIREMENTS}


def test_each_catalog_base_version_is_checked_on_its_own():
    """TC-UT-007: a version whose base list lacks the tooling is not hidden by another version."""
    missing = tooling.find_missing(
        GOOD_BASE, {}, REQUIREMENTS, {"10.0": GOOD_BASE, "10.1": ["iproute"]}
    )
    assert {item["image"] for item in missing} == {"base image 10.1"}


def test_os_family_maps_the_rhel_family_and_leaves_others_unvalidated():
    """TC-UT-007: rhel, rocky, almalinux and centos share the requirements; others have none."""
    assert [tooling.os_family(name) for name in ("rhel", "Rocky", "almalinux", "centos")] == [
        "rhel"
    ] * 4
    assert tooling.os_family("ubuntu") == "" and tooling.os_family(None) == ""


def test_the_message_names_each_image_with_the_components_it_lacks():
    """TC-UT-007: 'Image <name> lacks <component>', one sentence per image, with the fix."""
    missing = tooling.find_missing(["iproute"], {"login_x86_64": ["gcc"]}, REQUIREMENTS)
    message = tooling.format_message(missing, "config")
    assert (
        "Image base image lacks NetworkManager, nmcli, cloud-init NetworkManager integration"
        in message
    )
    assert (
        "Image login_x86_64 lacks NetworkManager, nmcli, cloud-init NetworkManager integration"
        in message
    )
    assert "package_groups.yml" in message and "NetworkManager: NetworkManager" in message
    assert "the catalog" in tooling.format_message(missing, "catalog")


def test_the_role_task_passes_a_complete_configuration():
    """TC-UT-007: the real task and module accept a configuration that provides the tooling."""
    result = run_tooling(compute_images_dict={"slurm_node_x86_64": {"packages": ["slurm"]}})
    assert result["rc"] == 0, result["failed"]
    assert result["results"][TOOLING_TASKS[0]]["validated"] is True


def test_the_role_task_fails_naming_the_functional_group_and_the_component():
    """TC-UT-007: a group of a build without cloud-init fails before the build, naming both."""
    result = run_tooling(
        base_image_packages=["NetworkManager"],
        compute_images_dict={"slurm_node_x86_64": {"packages": ["slurm"]}},
    )
    message = ds.message_of(result)
    assert result["rc"] != 0
    assert "Image slurm_node_x86_64 lacks cloud-init NetworkManager integration" in message
    assert "Image base image lacks cloud-init NetworkManager integration" in message


def test_the_role_task_points_at_the_catalog_in_catalog_mode():
    """TC-UT-007: in catalog mode the fix names the catalog, not package_groups.yml."""
    result = run_tooling(
        _pkg_source="catalog",
        base_image_packages=[],
        compute_images_dict={"g_x86_64": {"packages": []}},
    )
    assert result["rc"] != 0 and "the catalog" in ds.message_of(result)


def test_an_unknown_os_is_reported_as_not_validated_never_as_passed():
    """TC-UT-007: no requirements for the OS: the run continues with a visible warning."""
    result = run_tooling(cluster_os_type="ubuntu", base_image_packages=[])
    assert result["rc"] == 0
    assert result["results"][TOOLING_TASKS[0]]["validated"] is False
    assert "not validated for OS type 'ubuntu'" in ds.debug_text(result, TOOLING_TASKS[1])


def test_the_validation_runs_between_resolution_and_the_repository_fetch():
    """TC-UT-007: both package sources reach the check, and nothing is fetched before it."""
    import yaml  # pylint: disable=import-outside-toplevel

    path = ds.ROLES / "fetch_build_packages" / "tasks" / "main.yml"
    names = [task.get("name") for task in yaml.safe_load(path.read_text("utf-8"))]
    check = names.index(TOOLING_TASKS[0])
    assert (
        names.index("Debug package resolution")
        < check
        < names.index("Fetch repo manager endpoint repos")
    )


@pytest.mark.parametrize(
    "role, file_name, names, variables, expected",
    [
        (
            "deploy_minio",
            "main.yml",
            ["Report the address families MinIO serves"],
            {
                "admin_nic_ip": "10.0.0.5",
                "admin_nic_ipv6": "fd00::5",
                "minio_port": 9000,
                "minio_console_port": 9001,
            },
            ["IPv4 at http://10.0.0.5:9000", "IPv6 at http://[fd00::5]:9000"],
        ),
        (
            "deploy_minio",
            "main.yml",
            ["Report the address families MinIO serves"],
            {
                "admin_nic_ip": "10.0.0.5",
                "admin_nic_ipv6": "",
                "minio_port": 9000,
                "minio_console_port": 9001,
            },
            ["IPv4 at http://10.0.0.5:9000", "serves no IPv6"],
        ),
        (
            "deploy_registry",
            "main.yml",
            ["Report the address families the registry serves"],
            {"admin_nic_ip": "10.0.0.5", "admin_nic_ipv6": "fd00::5", "registry_port": 5000},
            ["IPv4 at http://10.0.0.5:5000", "IPv6 at http://[fd00::5]:5000"],
        ),
        (
            "deploy_registry",
            "main.yml",
            ["Report the address families the registry serves"],
            {"admin_nic_ip": "10.0.0.5", "admin_nic_ipv6": "", "registry_port": 5000},
            ["IPv4 at http://10.0.0.5:5000", "serves no IPv6"],
        ),
    ],
)
def test_the_run_lists_the_address_families_each_service_serves(
    role, file_name, names, variables, expected
):
    """NFR-4.1: the run output names the families MinIO and the registry serve, per mode."""
    result = ds.run_tasks(ds.role_tasks(role, file_name, names), variables)
    assert result["rc"] == 0, result["failed"]
    text = " ".join(str(item) for item in result["results"][names[0]].get("msg", []))
    for part in expected:
        assert part in text, text


@pytest.mark.parametrize(
    "boot, shown",
    [("", "(empty)"), ("https://172.16.107.200:9021", "https://172.16.107.200:9021")],
)
def test_the_run_lists_the_endpoints_written_to_build_status(boot, shown):
    """NFR-4.1: the run output shows endpoint_url and boot_endpoint_url as written."""
    tasks = ds.role_tasks(
        "build_os_images", "write_build_status.yml", ["Display build status output locations"]
    )
    result = ds.run_tasks(
        tasks,
        {
            "_output_base": "/out",
            "_output_domain": "/out/cat",
            "_catalog_status_output": False,
            "_versioned_build_status": "/out/build_status_x.yml",
            "s3_endpoint": "https://[fd00::200]:9021",
            "s3_boot_endpoint_url": boot,
            "oim_hostname": "omniacp.omnia.test",
        },
    )
    assert result["rc"] == 0, result["failed"]
    text = " ".join(str(item) for item in result["results"][tasks[0]["name"]]["msg"])
    assert "endpoint_url: https://[fd00::200]:9021" in text
    assert f"boot_endpoint_url: {shown}" in text
