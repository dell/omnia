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

"""Log and assertion messages for the Podman IPv6 setup FVT."""

from typing import Dict

PODMAN_IPV6_LOG_MSGS: Dict[str, str] = {
    "subnet_added": "IPv6 subnet {subnet} added after confirmation; IPv4 subnet kept",
    "declined": "Declined prompt left the Podman network unchanged",
    "non_interactive": "{mode} input left the Podman network unchanged",
    "warnings_shown": "Prompt warns about forwarding, Router Advertisement and redeploy",
    "already_enabled": "Existing IPv6 subnet accepted without a prompt",
    "fixed_subnet": "Subnet is the fixed value and no omnia.env key can change it",
    "overlap_rejected": "Overlapping admin prefix rejected naming both prefixes",
    "subnet_retained": "IPv6 value removed; subnet retained with the advisory",
    "no_ra_service": "No Router Advertisement service is running",
    "port_over_ipv6": "Published container port answered over IPv6 from forwarding 0",
    "ipv4_only_unchanged": "IPv4-only setup ran clean and left the network unchanged",
    "empty_is_absent": "Empty IPv6 value treated as absent and exported empty",
    "enabled": "Dual-stack enabled; domain runs receive IPv6 {ipv6}",
    "disabled": "Dual-stack disabled; empty IPv6 exported, subnet kept",
    "network_file_absent": "Setup created podman.json with IPv4 and IPv6 subnets",
    "existing_subnet": "Existing foreign IPv6 subnet left as is",
    "flag_only": "Flag-only network prompted, named the missing subnet and was repaired",
    "skipped": "Skipped: {reason}",
    "sanity_ipv4": "Default Podman network keeps IPv4 subnet {subnet}",
    "sanity_flag": "ipv6_enabled={flag} agrees with the subnets {subnets}",
    "sanity_env_clean": "omnia.env carries no Podman subnet override key",
    "sanity_declared": "Declared admin IPv6 {address} is valid and outside {subnet}",
}

PODMAN_IPV6_ASSERT_MSGS: Dict[str, str] = {
    "setup_failed": "Setup exited {rc} but must succeed. Output tail: {tail}",
    "setup_succeeded": "Setup exited 0 but must fail. Output tail: {tail}",
    "subnets": "Podman subnets expected {expected}, observed {observed}",
    "ipv6_flag": "Podman ipv6_enabled expected {expected}, observed {observed}",
    "network_changed": "Podman network file changed ({before} -> {after}) but must not",
    "text_missing": "Expected text not in setup output: {text!r}. Output tail: {tail}",
    "text_present": "Unexpected text in setup output: {text!r}",
    "env_key": "omnia.env must not carry a Podman subnet key, found: {found}",
    "exported": "Exported SYSTEM_ADMIN_NIC_IPV6 expected {expected!r}, observed {observed!r}",
    "ra_running": "Router Advertisement service running: {services}",
    "port_status": "Published port over IPv6 expected HTTP 200, observed {status}",
    "no_ipv4_subnet": "Default Podman network has no IPv4 subnet: {observed}",
    "flag_mismatch": "ipv6_enabled={flag} but IPv6 subnets are {ipv6_subnets}",
    "bad_ipv6": ("Declared SYSTEM_ADMIN_NIC_IPV6 {address!r} is not a usable global "
                 "or unique-local address"),
    "ipv6_overlap": "Declared admin IPv6 {address} lies inside the Podman subnet {subnet}",
    "no_state": "Lab state could not be saved: {error}",
}
