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
"""Where the OCI lab tests find the local registry and the base image they copy from.

The registry is addressed the way every client of this release addresses it: by the OIM name on
port 5000, in IPv4-only and in dual-stack mode (ER-IMG-001 FR-2.1). OMNIA_LOCAL_REGISTRY overrides
it, and localhost:5000 is the last resort when the OIM name cannot be determined.

The base image is the repository `<short host>/rhel-x86_64-base-imgth` that the last build pushed.
Its prefix follows the host name, so a fixed name cannot be assumed; OMNIA_PROVENANCE_SOURCE
overrides it. A lab without a reachable registry or such an image is reported as a skip with the
reason.
"""

import os
import re
import subprocess
from typing import Optional, Tuple

from .dual_stack_func import oim_identity

REGCTL = os.environ.get("OMNIA_REGCTL_BIN", "/usr/local/bin/regctl")
REGISTRY_PORT = 5000
BASE_TAG = "10.2"
BASE_REPO = re.compile(r"^[^/]+/rhel-x86_64-base-imgth$")


def local_registry() -> str:
    """Return the local registry as host:port (the OIM name unless overridden)."""
    override = os.environ.get("OMNIA_LOCAL_REGISTRY", "").strip()
    if override:
        return override
    name = oim_identity()["name"]
    return f"{name or 'localhost'}:{REGISTRY_PORT}"


def _regctl(*arguments: str) -> Tuple[int, str]:
    try:
        result = subprocess.run([REGCTL, *arguments], capture_output=True, text=True, check=False)
    except OSError:
        return 127, ""
    return result.returncode, result.stdout


def ensure_plain_http(registry: str) -> None:
    """Mark the local registry as TLS-disabled in regctl when it is not (it serves plain HTTP)."""
    code, output = _regctl("registry", "config", registry, "--format", "{{.TLS}}")
    if code != 0 or output.strip() != "disabled":
        _regctl("registry", "set", "--tls", "disabled", registry)


def source_repository(registry: str) -> Optional[str]:
    """Return the base-image repository that has the fixture tag, or None."""
    override = os.environ.get("OMNIA_PROVENANCE_SOURCE", "").strip()
    if override:
        return override
    code, listing = _regctl("repo", "ls", registry)
    if code != 0:
        return None
    short = oim_identity()["name"].split(".")[0]
    candidates = sorted(
        (repo for repo in listing.split() if BASE_REPO.match(repo)),
        key=lambda repo: (repo.split("/")[0] not in (short, "oim"), repo),
    )
    for repo in candidates:
        code, tags = _regctl("tag", "ls", f"{registry}/{repo}")
        if code == 0 and BASE_TAG in tags.split():
            return repo
    return None


def lab_skip_reason() -> str:
    """Return why the OCI lab tests cannot run here, or an empty string when they can."""
    registry = local_registry()
    ensure_plain_http(registry)
    code, _ = _regctl("repo", "ls", registry)
    if code != 0:
        return f"the local registry {registry} is not reachable through regctl"
    if source_repository(registry) is None:
        return (
            f"{registry} has no <host>/rhel-x86_64-base-imgth:{BASE_TAG} image to copy; "
            "run a build or set OMNIA_PROVENANCE_SOURCE"
        )
    return ""
