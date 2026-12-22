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
Stale playbook-watcher environment check (ER-BSM-006 FR-4.2).

The watcher passes the OIM identity of omnia.env (``SYSTEM_OIM_HOSTNAME`` and
``SYSTEM_ADMIN_NIC_IPV6``) to the domain runs it starts. The values are fixed
when Build Stream deploys the watcher unit, so a watcher deployed before the
identity changed (for example before the IPv6 value was added) starts runs
with the old endpoints. The Build Stream precheck compares the deployed unit
with omnia.env and reports the watcher as stale.
"""

import shlex
from typing import Dict, List, Mapping, Optional, Tuple

IDENTITY_KEYS = ("SYSTEM_OIM_HOSTNAME", "SYSTEM_ADMIN_NIC_IPV6")
WATCHER_UNIT = "playbook-watcher.service"
OMNIA_ENV_PATH = "/etc/omnia/omnia.env"


def read_omnia_env(path: str = OMNIA_ENV_PATH) -> Optional[Dict[str, str]]:
    """Return the identity keys of omnia.env, parsed as the watcher parses it.

    Returns None when the file cannot be read, so the check is skipped.
    """
    values: Dict[str, str] = {}
    try:
        with open(path, "r", encoding="utf-8") as handle:
            lines = handle.readlines()
    except OSError:
        return None
    for line in lines:
        line = line.strip()
        if line.startswith("export "):
            line = line[len("export "):].strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        if key.strip() in IDENTITY_KEYS:
            values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def parse_unit_environment(text: str) -> Dict[str, str]:
    """Parse ``systemctl show -p Environment --value`` output into a dict."""
    try:
        words = shlex.split(text or "")
    except ValueError:
        words = (text or "").split()
    result: Dict[str, str] = {}
    for word in words:
        key, sep, value = word.partition("=")
        if sep and key:
            result[key] = value
    return result


def stale_keys(unit_environment: Mapping[str, str],
               expected: Mapping[str, str]) -> List[Tuple[str, str, str]]:
    """Return (key, value in the unit, value in omnia.env) for each identity key that differs.

    A key missing from the unit (a unit deployed by an earlier release) counts
    as empty, so it is stale only when omnia.env declares a value.
    """
    differences = []
    for key in IDENTITY_KEYS:
        deployed = (unit_environment.get(key) or "").strip()
        current = (expected.get(key) or "").strip()
        if deployed != current:
            differences.append((key, deployed, current))
    return differences


def stale_message(differences: List[Tuple[str, str, str]]) -> str:
    """Return the precheck report for a stale watcher, or an empty string."""
    if not differences:
        return ""
    details = "; ".join(
        f"{key} is '{deployed or '<unset>'}' in the watcher, '{current or '<unset>'}' in omnia.env"
        for key, deployed, current in differences
    )
    return (
        f"playbook-watcher environment is stale; redeploy Build Stream ({details}). "
        "Runs started by Build Stream pipelines would otherwise use the old OIM endpoints. "
        "Run 'ansible-playbook build_stream.yml' (the prepare step redeploys and restarts "
        f"{WATCHER_UNIT})."
    )
