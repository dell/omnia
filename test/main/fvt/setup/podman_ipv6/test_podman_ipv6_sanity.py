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
Omnia Main Setup - read-only Podman IPv6 sanity checks.

These checks only inspect the target. They do not run omnia.sh, change the
Podman network file, omnia.env, /etc/hosts or any sysctl, so they are safe to run
on a live OIM before or after a deployment.

MAIN_FVT_PODMAN_V017: Default Podman network keeps its IPv4 subnet
MAIN_FVT_PODMAN_V018: ipv6_enabled flag matches the IPv6 subnets
MAIN_FVT_PODMAN_V019: No Router Advertisement daemon running
MAIN_FVT_PODMAN_V020: omnia.env carries no Podman subnet override key
MAIN_FVT_PODMAN_V021: Declared admin IPv6 is valid and outside the Podman subnet
"""

import ipaddress

import pytest

from library.functions import TestLogger
from library.functions.podman_ipv6_func import (
    PODMAN_IPV6_SUBNET,
    network_state,
    ra_services_running,
    read_env_value,
)
from library.messages import (
    PODMAN_IPV6_ASSERT_MSGS as ASSERT,
    PODMAN_IPV6_LOG_MSGS as LOG,
)
from library.vars import TEST_CASES as TC

OVERRIDE_KEYS = ("SYSTEM_PODMAN_IPV6_SUBNET", "PODMAN_IPV6_SUBNET")


def report(tl, ok, passed, failed, fields):
    """Log a passed or failed result with its evidence fields."""
    if ok:
        tl.passed_fields(passed, fields)
    else:
        tl.failed_fields(failed, fields)


@pytest.mark.sanity
@pytest.mark.order(1)
def test_podman_keeps_ipv4_subnet(host):
    """The default Podman network still has an IPv4 subnet."""
    tc = TC["podman_sanity_ipv4_subnet"]
    tl = TestLogger(tc["title"], tc["id"])
    subnets = network_state(host)["subnets"]
    ipv4 = [s for s in subnets if ":" not in s]
    report(tl, bool(ipv4), LOG["sanity_ipv4"].format(subnet=ipv4[0] if ipv4 else ""),
           "Default Podman network has no IPv4 subnet", {"Subnets": subnets})
    assert ipv4, ASSERT["no_ipv4_subnet"].format(observed=subnets)


@pytest.mark.sanity
@pytest.mark.order(2)
def test_ipv6_flag_matches_subnets(host):
    """ipv6_enabled is true exactly when the network has an IPv6 subnet."""
    tc = TC["podman_sanity_flag"]
    tl = TestLogger(tc["title"], tc["id"])
    state = network_state(host)
    ipv6_subnets = [s for s in state["subnets"] if ":" in s]
    ok = state["ipv6_enabled"] == bool(ipv6_subnets)
    report(tl, ok, LOG["sanity_flag"].format(flag=state["ipv6_enabled"], subnets=state["subnets"]),
           "ipv6_enabled disagrees with the IPv6 subnets",
           {"ipv6_enabled": state["ipv6_enabled"], "IPv6 subnets": ipv6_subnets or "none"})
    assert ok, ASSERT["flag_mismatch"].format(
        flag=state["ipv6_enabled"], ipv6_subnets=ipv6_subnets)


@pytest.mark.sanity
@pytest.mark.order(3)
def test_no_router_advertisement_daemon(host):
    """No Router Advertisement daemon is running on the OIM."""
    tc = TC["podman_sanity_no_ra"]
    tl = TestLogger(tc["title"], tc["id"])
    running = ra_services_running(host)
    report(tl, not running, LOG["no_ra_service"], "A Router Advertisement daemon is running",
           {"Running": ", ".join(running) or "none"})
    assert not running, ASSERT["ra_running"].format(services=", ".join(running))


@pytest.mark.sanity
@pytest.mark.order(4)
def test_env_has_no_subnet_override_key(host):
    """The installed omnia.env has no key that could override the fixed Podman subnet."""
    tc = TC["podman_sanity_env_key"]
    tl = TestLogger(tc["title"], tc["id"])
    found = [key for key in OVERRIDE_KEYS if read_env_value(host, key)]
    report(tl, not found, LOG["sanity_env_clean"], "An override key exists",
           {"Override keys": ", ".join(found) or "none"})
    assert not found, ASSERT["env_key"].format(found=", ".join(found))


@pytest.mark.sanity
@pytest.mark.order(5)
def test_declared_ipv6_is_valid(host):
    """A declared admin IPv6 is global or unique-local and outside the Podman subnet."""
    tc = TC["podman_sanity_declared_ipv6"]
    tl = TestLogger(tc["title"], tc["id"])
    value = read_env_value(host, "SYSTEM_ADMIN_NIC_IPV6")
    if not value:
        pytest.skip(LOG["skipped"].format(reason="no SYSTEM_ADMIN_NIC_IPV6 declared"))
    try:
        address = ipaddress.IPv6Address(value)
    except ValueError:
        address = None
    usable = address is not None and not (
        address.is_link_local or address.is_loopback or address.is_multicast
        or address.is_unspecified)
    assert usable, ASSERT["bad_ipv6"].format(address=value)
    inside = address in ipaddress.IPv6Network(PODMAN_IPV6_SUBNET)
    report(tl, not inside, LOG["sanity_declared"].format(address=value, subnet=PODMAN_IPV6_SUBNET),
           "Declared admin IPv6 overlaps the Podman subnet", {"Address": value})
    assert not inside, ASSERT["ipv6_overlap"].format(address=value, subnet=PODMAN_IPV6_SUBNET)
