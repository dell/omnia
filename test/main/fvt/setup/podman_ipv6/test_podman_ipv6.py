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
Omnia Main Setup — Podman IPv6 network, IPv4-only behaviour and enablement.

Story ER-MAIN-002-oim-dual-stack-identity-contract-container-network-and-enablement
(FR-2.3, FR-3.1, FR-3.2) and ER-level cases TC-FVT-010, 011, 012, 013, 014 and 017.

MAIN_FVT_PODMAN_V001: IPv6 subnet added after operator confirmation (TC-FVT-010)
MAIN_FVT_PODMAN_V002: Operator declines IPv6 enablement (TC-FVT-010)
MAIN_FVT_PODMAN_V003: Closed or piped stdin skips the prompt (TC-FVT-010)
MAIN_FVT_PODMAN_V004: Prompt warns about forwarding, RA and redeploy (TC-FVT-010)
MAIN_FVT_PODMAN_V005: Existing IPv6 subnet accepted without a prompt (TC-FVT-010)
MAIN_FVT_PODMAN_V006: Fixed subnet, no omnia.env override (TC-FVT-010)
MAIN_FVT_PODMAN_V007: Overlapping admin /64 fails naming both prefixes (TC-FVT-011)
MAIN_FVT_PODMAN_V008: IPv6 removed, subnet retained with advisory (TC-FVT-011)
MAIN_FVT_PODMAN_V009: No Router Advertisement service (TC-FVT-012)
MAIN_FVT_PODMAN_V010: Published port answers over IPv6 from forwarding 0 (TC-FVT-012)
MAIN_FVT_PODMAN_V011: IPv4-only setup unchanged (TC-FVT-013)
MAIN_FVT_PODMAN_V012: Empty IPv6 value treated as absent (TC-FVT-013)
MAIN_FVT_PODMAN_V013: Enable dual-stack (TC-FVT-014)
MAIN_FVT_PODMAN_V014: Disable dual-stack (TC-FVT-014)
MAIN_FVT_PODMAN_V015: Network file absent (TC-FVT-017)
MAIN_FVT_PODMAN_V016: Existing foreign IPv6 subnet accepted as is (TC-FVT-017)
MAIN_FVT_PODMAN_V022: Flag-only network prompted, named and repaired (TC-FVT-010)

The domain-precheck scenario of TC-FVT-010 belongs to the repo_manager and
image_build_manager suites; "domain outputs match the IPv4-only release" of
TC-FVT-013 is verified by those domains' own IPv4-only regression runs.

Every test changes the Podman network file, omnia.env, /etc/hosts or the IPv6
forwarding sysctl on the target, so the module saves them first and restores
them afterwards. Run on a lab OIM only (ENV-01).
"""

import pytest

from library.functions import TestLogger
from library.functions.podman_ipv6_func import (
    PODMAN_IPV6_SUBNET,
    STATE_DIR,
    backup_lab_state,
    exported_ipv6,
    network_file_hash,
    network_state,
    published_port_status_over_ipv6,
    ra_services_running,
    read_env_value,
    registry_image,
    remove_network_file,
    restore_lab_state,
    run_setup,
    set_admin_address,
    set_env_ipv6,
    set_network,
    tail,
)
from library.messages import (
    PODMAN_IPV6_ASSERT_MSGS as ASSERT,
    PODMAN_IPV6_LOG_MSGS as LOG,
)
from library.vars import TEST_CASES as TC

IPV4_SUBNET = "10.88.0.0/16"
SUMMARY = "IPv6 is declared but the Podman network was not changed"
PROMPT = "Enable IPv6 on the default Podman network?"
OVERLAP_ADDRESS = "fd00:88::150"


@pytest.fixture(scope="module", autouse=True)
def lab_state(host):
    """Save the target state before the suite and restore it afterwards."""
    backup_lab_state(host)
    yield
    restore_lab_state(host)


@pytest.fixture(name="admin_ipv6")
def _admin_ipv6(host):
    """Return the admin IPv6 of the installed environment or skip the test."""
    value = read_env_value(host, "SYSTEM_ADMIN_NIC_IPV6", f"{STATE_DIR}/omnia.env")
    if not value:
        pytest.skip(LOG["skipped"].format(reason="no SYSTEM_ADMIN_NIC_IPV6 on the target"))
    return value


def prepare(host, ipv6, network):
    """Set the declared IPv6 value (None removes it) and the Podman network shape."""
    set_env_ipv6(host, ipv6)
    if network == "ipv4-only":
        set_network(host, [], False)
    elif network == "ipv6":
        set_network(host, [PODMAN_IPV6_SUBNET], True)
    elif network == "flag-only":
        set_network(host, [], True)
    elif network == "absent":
        remove_network_file(host)


def report(tl, ok, passed, failed, fields):
    """Log a passed or failed result with its evidence fields."""
    if ok:
        tl.passed_fields(passed, fields)
    else:
        tl.failed_fields(failed, fields)


def check_ok(result):
    """Assert setup succeeded."""
    assert result["success"], ASSERT["setup_failed"].format(
        rc=result["rc"], tail=tail(result["output"]))


def check_text(result, *texts):
    """Assert every text appears in the setup output."""
    flat = " ".join(result["text"].split())
    for text in texts:
        assert " ".join(text.split()) in flat, ASSERT["text_missing"].format(
            text=text, tail=tail(result["output"]))


def check_no_text(result, *texts):
    """Assert none of the texts appear in the setup output."""
    flat = " ".join(result["text"].split())
    for text in texts:
        assert " ".join(text.split()) not in flat, ASSERT["text_present"].format(text=text)


def check_unchanged(host, before):
    """Assert the Podman network file is byte-identical to *before*."""
    after = network_file_hash(host)
    assert after == before, ASSERT["network_changed"].format(before=before, after=after)


def check_subnets(host, expected, ipv6_enabled):
    """Assert the default Podman network has exactly the expected subnets."""
    state = network_state(host)
    assert sorted(state["subnets"]) == sorted(expected), ASSERT["subnets"].format(
        expected=expected, observed=state["subnets"])
    assert state["ipv6_enabled"] == ipv6_enabled, ASSERT["ipv6_flag"].format(
        expected=ipv6_enabled, observed=state["ipv6_enabled"])


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(1)
def test_subnet_added_after_confirmation(host, admin_ipv6):
    """TC-FVT-010: a confirmed prompt adds the IPv6 subnet and keeps IPv4."""
    tc = TC["podman_subnet_added"]
    tl = TestLogger(tc["title"], tc["id"])
    prepare(host, admin_ipv6, "ipv4-only")
    result = run_setup(host, "tty", "y")
    tl.bind_result(result)
    state = network_state(host)
    ok = (result["success"] and PODMAN_IPV6_SUBNET in state["subnets"]
          and IPV4_SUBNET in state["subnets"] and state["ipv6_enabled"])
    report(tl, ok, LOG["subnet_added"].format(subnet=PODMAN_IPV6_SUBNET),
           "IPv6 subnet was not added after confirmation",
           {"Subnets": state["subnets"], "ipv6_enabled": state["ipv6_enabled"]})
    check_ok(result)
    check_subnets(host, [IPV4_SUBNET, PODMAN_IPV6_SUBNET], True)
    check_text(result, f"Podman IPv6: enabled ({PODMAN_IPV6_SUBNET})")


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(2)
def test_prompt_declined(host, admin_ipv6):
    """TC-FVT-010: a declined prompt leaves the network unchanged and says so."""
    tc = TC["podman_declined"]
    tl = TestLogger(tc["title"], tc["id"])
    prepare(host, admin_ipv6, "ipv4-only")
    before = network_file_hash(host)
    result = run_setup(host, "tty", "n")
    tl.bind_result(result)
    ok = (result["success"] and network_file_hash(host) == before
          and "will not be reachable over IPv6" in result["text"])
    report(tl, ok, LOG["declined"], "Declined prompt changed the network or exited non-zero",
           {"rc": result["rc"], "Network file": before})
    check_ok(result)
    check_unchanged(host, before)
    check_text(result, "will not be reachable over IPv6", SUMMARY, "(operator declined)")


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(3)
@pytest.mark.parametrize("mode", ["closed", "piped"])
def test_non_interactive_skips_prompt(host, admin_ipv6, mode):
    """TC-FVT-010: a closed or piped stdin never enables IPv6."""
    tc = TC["podman_non_interactive"]
    tl = TestLogger(f"{tc['title']} ({mode})", tc["id"])
    prepare(host, admin_ipv6, "ipv4-only")
    before = network_file_hash(host)
    result = run_setup(host, mode, "y")
    tl.bind_result(result)
    ok = result["success"] and network_file_hash(host) == before and SUMMARY in result["text"]
    report(tl, ok, LOG["non_interactive"].format(mode=mode),
           f"{mode} input changed the network or lacked the summary line",
           {"rc": result["rc"], "Network file": before})
    check_ok(result)
    check_unchanged(host, before)
    check_text(result, SUMMARY, "(non-interactive run)",
               "until the operator confirms enablement")


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(4)
def test_prompt_warns_about_side_effects(host, admin_ipv6):
    """TC-FVT-010: the prompt warns about forwarding, Router Advertisement and redeploy."""
    tc = TC["podman_prompt_warnings"]
    tl = TestLogger(tc["title"], tc["id"])
    prepare(host, admin_ipv6, "ipv4-only")
    result = run_setup(host, "tty", "n")
    tl.bind_result(result)
    texts = ("global IPv6 forwarding", "Router Advertisement", "must be redeployed")
    ok = all(text in result["text"] for text in texts) and result["text"].index(
        "global IPv6 forwarding") < result["text"].index(PROMPT)
    report(tl, ok, LOG["warnings_shown"], "Prompt warnings are missing or after the question",
           {"Texts": ", ".join(texts)})
    check_text(result, *texts, PROMPT)


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(5)
def test_existing_subnet_needs_no_prompt(host, admin_ipv6):
    """TC-FVT-010: an enabled network is not prompted for or changed."""
    tc = TC["podman_already_enabled"]
    tl = TestLogger(tc["title"], tc["id"])
    prepare(host, admin_ipv6, "ipv6")
    before = network_file_hash(host)
    result = run_setup(host, "closed")
    tl.bind_result(result)
    ok = (result["success"] and network_file_hash(host) == before
          and PROMPT not in result["text"])
    report(tl, ok, LOG["already_enabled"], "Prompt shown or network changed",
           {"Network file": before})
    check_ok(result)
    check_unchanged(host, before)
    check_no_text(result, PROMPT)


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(6)
def test_fixed_subnet_without_env_key(host, admin_ipv6):
    """TC-FVT-010: the subnet is fd00:88::/64 and no omnia.env key can change it."""
    tc = TC["podman_fixed_subnet"]
    tl = TestLogger(tc["title"], tc["id"])
    prepare(host, admin_ipv6, "ipv4-only")
    result = run_setup(host, "tty", "y")
    tl.bind_result(result)
    state = network_state(host)
    keys = read_env_value(host, "SYSTEM_PODMAN_IPV6_SUBNET") + read_env_value(
        host, "PODMAN_IPV6_SUBNET")
    ok = result["success"] and PODMAN_IPV6_SUBNET in state["subnets"] and not keys
    report(tl, ok, LOG["fixed_subnet"], "Subnet differs or an override key exists",
           {"Subnets": state["subnets"], "Override keys": keys or "none"})
    check_ok(result)
    assert PODMAN_IPV6_SUBNET in state["subnets"]
    assert not keys, ASSERT["env_key"].format(found=keys)


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(7)
@pytest.mark.usefixtures("admin_ipv6")
def test_overlapping_prefix_fails(host):
    """TC-FVT-011: an admin /64 that overlaps the Podman subnet fails before any change."""
    tc = TC["podman_overlap"]
    tl = TestLogger(tc["title"], tc["id"])
    prepare(host, OVERLAP_ADDRESS, "ipv4-only")
    before = network_file_hash(host)
    set_admin_address(host, OVERLAP_ADDRESS, True)
    try:
        result = run_setup(host, "closed")
    finally:
        set_admin_address(host, OVERLAP_ADDRESS, False)
    tl.bind_result(result)
    ok = (not result["success"] and network_file_hash(host) == before
          and "overlaps" in result["text"] and PODMAN_IPV6_SUBNET in result["text"])
    report(tl, ok, LOG["overlap_rejected"], "Overlap was not rejected as specified",
           {"rc": result["rc"], "Admin address": OVERLAP_ADDRESS})
    assert not result["success"], ASSERT["setup_succeeded"].format(tail=tail(result["output"]))
    check_text(result, "Subnet collision", "fd00:88::/64", "overlaps")
    check_unchanged(host, before)


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(8)
@pytest.mark.usefixtures("admin_ipv6")
def test_subnet_retained_when_ipv6_removed(host):
    """TC-FVT-011: removing the IPv6 value never removes the subnet."""
    tc = TC["podman_subnet_retained"]
    tl = TestLogger(tc["title"], tc["id"])
    prepare(host, "", "ipv6")
    before = network_file_hash(host)
    result = run_setup(host, "closed")
    tl.bind_result(result)
    state = network_state(host)
    ok = (result["success"] and PODMAN_IPV6_SUBNET in state["subnets"]
          and "IPv4 identity with residual IPv6 exposure" in result["text"])
    report(tl, ok, LOG["subnet_retained"], "Subnet removed or advisory missing",
           {"Subnets": state["subnets"]})
    check_ok(result)
    check_unchanged(host, before)
    check_text(result, "IPv4 identity with residual IPv6 exposure", "MinIO 9000/9001",
               "re-create the default Podman", "verify that no published port")
    check_no_text(result, "--subnet-remove")


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(9)
def test_no_router_advertisement_service(host, admin_ipv6):
    """TC-FVT-012: setup never starts a Router Advertisement service."""
    tc = TC["podman_no_ra"]
    tl = TestLogger(tc["title"], tc["id"])
    prepare(host, admin_ipv6, "ipv4-only")
    result = run_setup(host, "tty", "y")
    tl.bind_result(result)
    running = ra_services_running(host)
    report(tl, result["success"] and not running, LOG["no_ra_service"],
           "A Router Advertisement service is running", {"Running": running or "none"})
    check_ok(result)
    assert not running, ASSERT["ra_running"].format(services=running)


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(10)
def test_published_port_answers_over_ipv6(host, admin_ipv6):
    """TC-FVT-012: with forwarding 0 before, a published port answers over IPv6."""
    tc = TC["podman_port_over_ipv6"]
    tl = TestLogger(tc["title"], tc["id"])
    image = registry_image(host)
    if not image:
        message = LOG["skipped"].format(reason="no local registry image for a throwaway container")
        tl.skipped(message)
        pytest.skip(message)
    prepare(host, admin_ipv6, "ipv4-only")
    result = run_setup(host, "tty", "y")
    status = published_port_status_over_ipv6(host, image, admin_ipv6)
    tl.bind_result(result)
    report(tl, result["success"] and status == "200", LOG["port_over_ipv6"],
           "Published port did not answer over IPv6", {"Image": image, "HTTP status": status})
    check_ok(result)
    assert status == "200", ASSERT["port_status"].format(status=status)


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(11)
def test_ipv4_only_setup_unchanged(host):
    """TC-FVT-013: without an IPv6 value setup shows no new error, warning or prompt."""
    tc = TC["podman_ipv4_only"]
    tl = TestLogger(tc["title"], tc["id"])
    prepare(host, None, "ipv4-only")
    before = network_file_hash(host)
    result = run_setup(host, "closed")
    tl.bind_result(result)
    unwanted = ("ERROR", "WARNING", PROMPT, "Podman IPv6", "Admin IPv6")
    clean = result["success"] and not any(text in result["text"] for text in unwanted)
    report(tl, clean and network_file_hash(host) == before, LOG["ipv4_only_unchanged"],
           "IPv4-only setup printed a new message or changed the network", {"rc": result["rc"]})
    check_ok(result)
    check_no_text(result, *unwanted)
    check_unchanged(host, before)


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(12)
def test_empty_value_treated_as_absent(host):
    """TC-FVT-013: a present but empty IPv6 value is IPv4-only and exported empty."""
    tc = TC["podman_empty_value"]
    tl = TestLogger(tc["title"], tc["id"])
    prepare(host, "", "ipv4-only")
    before = network_file_hash(host)
    result = run_setup(host, "closed")
    tl.bind_result(result)
    exported = exported_ipv6(host)
    ok = (result["success"] and exported == "" and "Admin IPv6" not in result["text"]
          and network_file_hash(host) == before)
    report(tl, ok, LOG["empty_is_absent"], "Empty value was not treated as absent",
           {"Exported": repr(exported)})
    check_ok(result)
    assert exported == "", ASSERT["exported"].format(expected="", observed=exported)
    check_no_text(result, "Admin IPv6")
    check_unchanged(host, before)


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(13)
def test_enable_dual_stack(host, admin_ipv6):
    """TC-FVT-014: adding the IPv6 value and confirming enables dual-stack."""
    tc = TC["podman_enable_dual_stack"]
    tl = TestLogger(tc["title"], tc["id"])
    prepare(host, "", "ipv4-only")
    set_env_ipv6(host, admin_ipv6)
    result = run_setup(host, "tty", "y")
    tl.bind_result(result)
    exported = exported_ipv6(host)
    ok = result["success"] and exported == admin_ipv6 and PODMAN_IPV6_SUBNET in network_state(
        host)["subnets"]
    report(tl, ok, LOG["enabled"].format(ipv6=admin_ipv6), "Dual-stack was not enabled",
           {"Exported": exported})
    check_ok(result)
    assert exported == admin_ipv6, ASSERT["exported"].format(expected=admin_ipv6, observed=exported)
    check_subnets(host, [IPV4_SUBNET, PODMAN_IPV6_SUBNET], True)


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(14)
def test_disable_dual_stack(host, admin_ipv6):
    """TC-FVT-014: removing the value exports empty and keeps the Podman subnet."""
    tc = TC["podman_disable_dual_stack"]
    tl = TestLogger(tc["title"], tc["id"])
    prepare(host, admin_ipv6, "ipv6")
    set_env_ipv6(host, "")
    before = network_file_hash(host)
    result = run_setup(host, "closed")
    tl.bind_result(result)
    exported = exported_ipv6(host)
    ok = (result["success"] and exported == "" and PODMAN_IPV6_SUBNET in network_state(
        host)["subnets"] and "remove a subnet" in " ".join(result["text"].split()))
    report(tl, ok, LOG["disabled"], "Dual-stack disable left an IPv6 value or removed the subnet",
           {"Exported": repr(exported)})
    check_ok(result)
    assert exported == "", ASSERT["exported"].format(expected="", observed=exported)
    check_unchanged(host, before)
    check_text(result, "does not remove a subnet")


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(15)
def test_network_file_absent(host, admin_ipv6):
    """TC-FVT-017: without podman.json a confirmed prompt creates it with both subnets."""
    tc = TC["podman_file_absent"]
    tl = TestLogger(tc["title"], tc["id"])
    prepare(host, admin_ipv6, "absent")
    result = run_setup(host, "tty", "y")
    tl.bind_result(result)
    state = network_state(host)
    ok = (result["success"] and network_file_hash(host) != "absent"
          and sorted(state["subnets"]) == sorted([IPV4_SUBNET, PODMAN_IPV6_SUBNET]))
    report(tl, ok, LOG["network_file_absent"], "podman.json was not created as specified",
           {"Subnets": state["subnets"]})
    check_ok(result)
    check_subnets(host, [IPV4_SUBNET, PODMAN_IPV6_SUBNET], True)


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(16)
def test_existing_foreign_subnet_accepted(host, admin_ipv6):
    """TC-FVT-017: an IPv6 subnet Omnia did not add is accepted as is."""
    tc = TC["podman_foreign_subnet"]
    tl = TestLogger(tc["title"], tc["id"])
    foreign = "fd00:99::/64"
    prepare(host, admin_ipv6, "ipv4-only")
    set_network(host, [foreign], False)
    before = network_file_hash(host)
    result = run_setup(host, "closed")
    tl.bind_result(result)
    state = network_state(host)
    ok = (result["success"] and network_file_hash(host) == before
          and PODMAN_IPV6_SUBNET not in state["subnets"] and PROMPT not in result["text"])
    report(tl, ok, LOG["existing_subnet"], "Foreign subnet was prompted for or changed",
           {"Subnets": state["subnets"]})
    check_ok(result)
    check_unchanged(host, before)
    check_no_text(result, PROMPT)
    assert foreign in state["subnets"], ASSERT["subnets"].format(
        expected=foreign, observed=state["subnets"])


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(17)
def test_flag_only_network_is_prompted_and_repaired(host, admin_ipv6):
    """TC-FVT-010: a network with ipv6_enabled but no IPv6 subnet is named and repaired."""
    tc = TC["podman_flag_only"]
    tl = TestLogger(tc["title"], tc["id"])
    prepare(host, admin_ipv6, "flag-only")
    declined = run_setup(host, "tty", "n")
    unchanged = network_state(host)
    prepare(host, admin_ipv6, "flag-only")
    result = run_setup(host, "tty", "y")
    tl.bind_result(result)
    state = network_state(host)
    ok = (declined["success"] and unchanged["subnets"] == [IPV4_SUBNET]
          and result["success"] and PODMAN_IPV6_SUBNET in state["subnets"]
          and "has ipv6_enabled set but no IPv6 subnet" in " ".join(result["text"].split()))
    report(tl, ok, LOG["flag_only"], "Flag-only network was not named, prompted or repaired",
           {"Subnets": state["subnets"], "Declined left": unchanged["subnets"]})
    check_ok(declined)
    assert unchanged["subnets"] == [IPV4_SUBNET], ASSERT["subnets"].format(
        expected=[IPV4_SUBNET], observed=unchanged["subnets"])
    check_text(declined, "has ipv6_enabled set but no IPv6 subnet", PROMPT)
    check_no_text(declined, "does not have IPv6 enabled")
    check_ok(result)
    check_subnets(host, [IPV4_SUBNET, PODMAN_IPV6_SUBNET], True)
