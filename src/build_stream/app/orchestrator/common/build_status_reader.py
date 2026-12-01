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

"""Reader for the composite-id ``build_status.yml`` of an Image Build Manager catalog run.

The result poller uses it to find the OCI image name of each functional group.
The path is built only from the validated composite id, the project name and the
Image Build Manager data path, never from a path reported by a stage result. A
file that is missing, unreadable, a symlink, not a regular file, too large, outside
the output directory, not valid YAML, or whose ``overall_status`` is not ``success``
raises :class:`BuildStatusError`. A missing ``oci`` section or an unusable name only
produces a warning. The reader never logs file contents.
"""

import os
import re
import stat
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

import yaml

COMPONENT_PATTERN = re.compile(r"^[A-Za-z0-9._-]+$")
MAX_COMPONENT_LENGTH = 255
MAX_PATH_LENGTH = 1024
MAX_BUILD_STATUS_BYTES = 5 * 1024 * 1024
MAX_OCI_NAME_LENGTH = 512
DEFAULT_PROJECT = "project_default"


class BuildStatusError(Exception):
    """The composite-id build_status.yml cannot be used to register a build."""


@dataclass
class BuildStatusOci:
    """OCI image names read from a build_status.yml.

    Attributes:
        names: Functional group to OCI image name, or None when it has none.
        warnings: One ``group: reason`` text per group without a usable name.
    """

    names: Dict[str, Optional[str]] = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)


def _safe_component(value: str, label: str) -> str:
    """Return a path component after checking it is a plain file name."""
    plain = isinstance(value, str) and 0 < len(value) <= MAX_COMPONENT_LENGTH
    if not plain or value.startswith(".") or ".." in value or not COMPONENT_PATTERN.match(value):
        raise BuildStatusError(f"The {label} is not a valid path component.")
    return value


def build_status_path(composite_id: str) -> Path:
    """Return the build_status.yml path of a composite image group id.

    The layout is ``<data path>/output/<project>/<composite_id>/build_status.yml``, where the
    data path is ``IMAGE_BUILD_MANAGER_DATA_PATH``.
    ``IMAGE_BUILD_MANAGER_DATA_PATH`` defaults to ``<OMNIA_DATA_PATH>/image_build_manager``
    and the project to ``OMNIA_PROJECT_NAME`` or ``project_default``.

    Args:
        composite_id: The validated composite image group id.

    Returns:
        The path of the file. It is not checked for existence here.

    Raises:
        BuildStatusError: When the root is not absolute or a component is unsafe.
    """
    omnia_data = os.environ.get("OMNIA_DATA_PATH", "/opt/omnia")
    root = os.environ.get(
        "IMAGE_BUILD_MANAGER_DATA_PATH", os.path.join(omnia_data, "image_build_manager")
    )
    if not os.path.isabs(root) or ".." in Path(root).parts:
        raise BuildStatusError("The Image Build Manager data path is not an absolute path.")
    project = _safe_component(os.environ.get("OMNIA_PROJECT_NAME") or DEFAULT_PROJECT, "project name")
    group = _safe_component(composite_id, "composite id")
    path = Path(root) / "output" / project / group / "build_status.yml"
    if len(str(path)) > MAX_PATH_LENGTH:
        raise BuildStatusError("The build_status.yml path is too long.")
    return path


def _load_document(path: Path) -> dict:
    """Read and parse the file after the containment and file-type checks."""
    output_root = path.parents[2]
    try:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode):
            raise BuildStatusError("build_status.yml is not a regular file.")
        if info.st_size > MAX_BUILD_STATUS_BYTES:
            raise BuildStatusError("build_status.yml is larger than the allowed size.")
        if not path.resolve().is_relative_to(output_root.resolve()):
            raise BuildStatusError("build_status.yml resolves outside the output directory.")
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(descriptor, "r", encoding="utf-8") as handle:
            document = yaml.safe_load(handle)
    except FileNotFoundError as exc:
        raise BuildStatusError("build_status.yml was not found.") from exc
    except OSError as exc:
        raise BuildStatusError("build_status.yml could not be read.") from exc
    except yaml.YAMLError as exc:
        raise BuildStatusError("build_status.yml is not valid YAML.") from exc
    if not isinstance(document, dict):
        raise BuildStatusError("build_status.yml does not hold a mapping.")
    if document.get("overall_status") != "success":
        raise BuildStatusError("build_status.yml does not report overall_status success.")
    return document


def _oci_name(oci: object) -> tuple:
    """Return ``(name, reason)`` for one oci section.

    The name is None, with a reason, when the section is absent or unusable.
    """
    if not isinstance(oci, dict):
        return None, "no oci section"
    external = oci.get("external_reference")
    local = oci.get("reference") if oci.get("retained") is True else None
    name = external if external else local
    if name is None:
        return None, "oci section holds no image reference"
    if not isinstance(name, str) or not name or len(name) > MAX_OCI_NAME_LENGTH:
        return None, "oci image name is not a string of at most 512 characters"
    return name, ""


def read_oci_names(composite_id: str) -> BuildStatusOci:
    """Read the OCI image name of every functional group of a catalog run.

    The name is ``oci.external_reference`` when the image was pushed, otherwise
    ``oci.reference`` when the image is retained.

    Args:
        composite_id: The validated composite image group id.

    Returns:
        The names by functional group, with a warning for each group that has none.

    Raises:
        BuildStatusError: When the file cannot be used, see the module description.
    """
    document = _load_document(build_status_path(composite_id))
    result = BuildStatusOci()
    for arch_entry in document.get("functional_group_images") or []:
        if not isinstance(arch_entry, dict):
            continue
        for images in arch_entry.values():
            for image in images if isinstance(images, list) else []:
                group = image.get("functional_group") if isinstance(image, dict) else None
                if not isinstance(group, str) or not group:
                    continue
                name, reason = _oci_name(image.get("oci"))
                result.names[group] = name
                if name is None:
                    result.warnings.append(f"{group}: {reason}")
    return result
