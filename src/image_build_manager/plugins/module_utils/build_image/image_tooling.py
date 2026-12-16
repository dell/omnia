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

"""Check that every image carries the post-boot IPv6 network tooling (ER-IMG-001 FR-4.1).

The check works on package-group entries, not on fixed package names: each required component
lists the package names that provide it for an OS family, and one of them in the base packages or
in a functional group's packages satisfies it. Pure functions, no Ansible dependency.
"""

import re

ARCH_SUFFIX = re.compile(r"\.(x86_64|aarch64|noarch)$")
RHEL_FAMILY = ("rhel", "rocky", "almalinux", "centos")
BASE_IMAGE_NAME = "base image"


def os_family(os_type):
    """Return the OS family name used to look up the requirements, or "" when unknown."""
    return "rhel" if str(os_type or "").strip().lower() in RHEL_FAMILY else ""


def package_names(entries):
    """Return the set of package names in *entries*, without an architecture suffix."""
    names = (str(entry).strip() for entry in entries or [] if entry is not None)
    return {ARCH_SUFFIX.sub("", name) for name in names if name}


def group_packages(value):
    """Return the package list of a functional-group record (a list or a dict with packages)."""
    if isinstance(value, dict):
        return value.get("packages") or []
    return value or []


def find_missing(base_packages, functional_groups, requirements, base_packages_by_version=None):
    """Return one record per (image, component) that is not provided.

    An image is a base image or a functional group; a compute image is the base packages plus
    the group's packages. When the catalog gives a base list per OS version, each version's base
    image is checked on its own, so a version without the tooling is not hidden by another one.
    A record has the image name, the component and the accepted packages.
    """
    base = package_names(base_packages)
    images = [(BASE_IMAGE_NAME, base)]
    if base_packages_by_version:
        images = [
            (f"{BASE_IMAGE_NAME} {version}", package_names(packages))
            for version, packages in sorted(base_packages_by_version.items())
        ]
    for name in sorted(functional_groups or {}):
        images.append((name, base | package_names(group_packages(functional_groups[name]))))
    missing = []
    for image, available in images:
        for requirement in requirements:
            accepted = list(requirement["packages"])
            if not available.intersection(accepted):
                missing.append(
                    {"image": image, "component": requirement["component"], "accepted": accepted}
                )
    return missing


def format_message(missing, package_source):
    """Return the failure message: each image, the components it lacks, and how to supply them."""
    where = "the catalog" if package_source == "catalog" else "package_groups.yml"
    by_image = {}
    for item in missing:
        by_image.setdefault(item["image"], []).append(item["component"])
    lines = [f"Image {image} lacks {', '.join(parts)}" for image, parts in by_image.items()]
    provided = {}
    for item in missing:
        provided[item["component"]] = ", ".join(item["accepted"])
    hints = "; ".join(f"{component}: {packages}" for component, packages in provided.items())
    return (
        "; ".join(lines)
        + f". Post-boot static IPv6 needs NetworkManager, nmcli and the cloud-init "
        f"NetworkManager integration in every image. Add one of these packages to the base "
        f"packages or to the functional group in {where} ({hints})."
    )
