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
Omnia Main Setup — OIM identity, hosts entry and customer pages.

ER-MAIN-002 cases TC-FVT-001 to 009, 015, 018 and 019 (FR-1.1, FR-1.2, FR-2.1,
FR-2.2 and FR-4.1).

MAIN_FVT_IDENTITY_V001: Valid admin IPv6, canonical and non-canonical (TC-FVT-001)
MAIN_FVT_IDENTITY_V002: Address on another interface rejected (TC-FVT-002)
MAIN_FVT_IDENTITY_V003: Link-local, IPv4-mapped, site-local, reserved rejected (TC-FVT-002)
MAIN_FVT_IDENTITY_V004: Malformed address rejected (TC-FVT-003)
MAIN_FVT_IDENTITY_V005: Canonical OIM name derived and shown (TC-FVT-004)
MAIN_FVT_IDENTITY_V006: Invalid domain label rejected (TC-FVT-004)
MAIN_FVT_IDENTITY_V007: Hostname that differs from the host blocks setup (TC-FVT-005)
MAIN_FVT_IDENTITY_V008: omnia.sh and omnia-cli runs receive the same identity (TC-FVT-006)
MAIN_FVT_IDENTITY_V009: The contract carries no credentials (TC-FVT-006)
MAIN_FVT_IDENTITY_V010: omnia-cli stops on an environment edited after setup (TC-FVT-007)
MAIN_FVT_IDENTITY_V011: Managed entries resolve the name and are idempotent (TC-FVT-008)
MAIN_FVT_IDENTITY_V012: Matching operator lines are kept (TC-FVT-008)
MAIN_FVT_IDENTITY_V013: Conflicting operator line stops setup (TC-FVT-009)
MAIN_FVT_IDENTITY_V014: IPv6 removed leaves the IPv4 managed entry (TC-FVT-009)
MAIN_FVT_IDENTITY_V015: Two disagreeing operator lines both named (TC-FVT-019)
MAIN_FVT_IDENTITY_V016: Several errors reported together with a count (TC-FVT-018)
MAIN_FVT_IDENTITY_V017: Customer pages document the contract and every error (TC-FVT-015)

The "domain endpoint override takes precedence" scenario of TC-FVT-006 belongs to the
repo_manager suite (pulp_server_hostname precedence); here only the identity every
run receives is checked.

Every test changes the installed omnia.env, /etc/hosts or the Podman network file on
the target, so the module saves them first and restores them afterwards. Run on a lab
OIM only (ENV-01).
"""

import ipaddress
import re

import pytest

from library.functions import TestLogger
from library.functions.identity_func import (
    DOCUMENTED_ERRORS,
    HOSTS_MARKER,
    IDENTITY_PAGES,
    add_foreign_address,
    cli_status,
    credential_keys_exported,
    hosts_hash,
    hosts_text,
    identity_received,
    interface_with_address,
    managed_lines,
    non_canonical,
    oim_name,
    page_text,
    remove_foreign_interface,
    reset_hosts,
    resolved_addresses,
    set_env_value,
    zero_padded,
)
from library.functions.podman_ipv6_func import (
    PODMAN_IPV6_SUBNET,
    STATE_DIR,
    admin_interface,
    backup_lab_state,
    read_env_value,
    restore_lab_state,
    run_setup,
    set_network,
    tail,
)
from library.messages import (
    IDENTITY_ASSERT_MSGS as ASSERT,
    IDENTITY_LOG_MSGS as LOG,
)
from library.vars import TEST_CASES as TC

ONLY_GLOBAL = "only global unicast and unique-local addresses are accepted"
FOREIGN_ADDRESS = "fd00:55::150"


@pytest.fixture(scope="module", autouse=True)
def lab_state(host):
    """Save the target state before the suite and restore it afterwards."""
    backup_lab_state(host)
    yield
    restore_lab_state(host)


@pytest.fixture(name="admin_ipv6")
def _admin_ipv6(host):
    """Return the admin IPv6 of the saved environment or skip the test."""
    value = read_env_value(host, "SYSTEM_ADMIN_NIC_IPV6", f"{STATE_DIR}/omnia.env")
    if not value:
        pytest.skip(LOG["skipped"].format(reason="no SYSTEM_ADMIN_NIC_IPV6 on the target"))
    return ipaddress.IPv6Address(value).compressed


@pytest.fixture(name="admin_ipv4")
def _admin_ipv4(host):
    """Return the admin IPv4 of the saved environment."""
    return read_env_value(host, "SYSTEM_ADMIN_NIC_IPV4", f"{STATE_DIR}/omnia.env")


def prepare(host, ipv6, *, hosts=None):
    """Restore name and domain, declare *ipv6* (None removes it), enable Podman IPv6, reset hosts."""
    for key in ("SYSTEM_HOSTNAME", "SYSTEM_DOMAIN_NAME"):
        set_env_value(host, key, read_env_value(host, key, f"{STATE_DIR}/omnia.env"))
    set_env_value(host, "SYSTEM_ADMIN_NIC_IPV6", ipv6)
    set_network(host, [PODMAN_IPV6_SUBNET], True)
    reset_hosts(host, hosts)


def report(tl, ok, passed, failed, fields):
    """Log a passed or failed result with its evidence fields."""
    if ok:
        tl.passed_fields(passed, fields)
    else:
        tl.failed_fields(failed, fields)


def flat(text):
    """Return *text* with whitespace collapsed."""
    return " ".join(text.split())


def flat_lines(text):
    """Return the output lines with whitespace collapsed, joined by newlines."""
    return "\n".join(flat(line) for line in text.splitlines())


def check_ok(result):
    """Assert setup succeeded."""
    assert result["success"], ASSERT["setup_failed"].format(
        rc=result["rc"], tail=tail(result["output"]))


def check_fails(result):
    """Assert setup failed."""
    assert not result["success"], ASSERT["setup_succeeded"].format(tail=tail(result["output"]))


def check_text(result, *texts):
    """Assert every text appears in the output."""
    out = flat(result["text"])
    for text in texts:
        assert flat(text) in out, ASSERT["text_missing"].format(
            text=text, tail=tail(result["output"]))


def check_no_text(result, *texts):
    """Assert none of the texts appear in the output."""
    out = flat(result["text"])
    for text in texts:
        assert flat(text) not in out, ASSERT["text_present"].format(text=text)


def check_hosts_unchanged(host, before):
    """Assert /etc/hosts is byte-identical to *before*."""
    after = hosts_hash(host)
    assert after == before, ASSERT["hosts_changed"].format(before=before, after=after)


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(1)
@pytest.mark.parametrize("form", ["canonical", "non-canonical"])
def test_valid_address_passes(host, admin_ipv6, form):
    """TC-FVT-001: a valid admin IPv6 passes, also when written in a non-canonical form."""
    tc = TC["identity_valid_address"]
    tl = TestLogger(f"{tc['title']} ({form})", tc["id"])
    declared = admin_ipv6 if form == "canonical" else non_canonical(admin_ipv6)
    prepare(host, declared)
    result = run_setup(host, "closed")
    tl.bind_result(result)
    verified = f"Admin IPv6: {admin_ipv6} (verified on interface)"
    ok = result["success"] and verified in flat_lines(result["text"])
    report(tl, ok, LOG["address_verified"].format(address=declared, form=form),
           "Valid address did not pass or was not shown as verified",
           {"Declared": declared, "rc": result["rc"]})
    check_ok(result)
    check_text(result, verified)


@pytest.mark.deploy
@pytest.mark.regression
@pytest.mark.order(2)
@pytest.mark.usefixtures("admin_ipv6")
def test_address_on_another_interface_rejected(host):
    """TC-FVT-002: an address that is not on the admin interface fails naming both."""
    tc = TC["identity_foreign_interface"]
    tl = TestLogger(tc["title"], tc["id"])
    prepare(host, FOREIGN_ADDRESS)
    interface = admin_interface(host)
    add_foreign_address(host, FOREIGN_ADDRESS)
    try:
        carrier = interface_with_address(host, FOREIGN_ADDRESS)
        result = run_setup(host, "closed")
    finally:
        remove_foreign_interface(host)
    tl.bind_result(result)
    ok = (not result["success"] and carrier != interface
          and f"is not assigned to interface '{interface}'" in result["text"])
    report(tl, ok, LOG["foreign_interface"].format(interface=interface),
           "Address on another interface was not rejected as specified",
           {"Admin interface": interface, "Carried by": carrier, "rc": result["rc"]})
    check_fails(result)
    check_text(result, f"SYSTEM_ADMIN_NIC_IPV6 ({FOREIGN_ADDRESS}) is not assigned to interface "
               f"'{interface}'", "same NIC as SYSTEM_ADMIN_NIC_IPV4")


@pytest.mark.deploy
@pytest.mark.regression
@pytest.mark.order(3)
@pytest.mark.usefixtures("admin_ipv6")
@pytest.mark.parametrize("address,reason", [
    ("fe80::1", "is a link-local address"),
    ("::1", "is a loopback address"),
    ("::ffff:10.41.12.150", "is an IPv4-mapped address"),
    ("fec0::1", "is outside the global unicast (2000::/3) and unique-local (fc00::/7) ranges"),
    ("4000::1", "is outside the global unicast (2000::/3) and unique-local (fc00::/7) ranges"),
])
def test_rejected_classes(host, address, reason):
    """TC-FVT-002: every class outside global unicast and unique-local is rejected."""
    tc = TC["identity_rejected_class"]
    tl = TestLogger(f"{tc['title']} ({address})", tc["id"])
    prepare(host, address)
    result = run_setup(host, "closed")
    tl.bind_result(result)
    ok = not result["success"] and reason in result["text"] and ONLY_GLOBAL in result["text"]
    report(tl, ok, LOG["class_rejected"].format(address=address),
           f"{address} was not rejected as specified", {"rc": result["rc"]})
    check_fails(result)
    check_text(result, f"SYSTEM_ADMIN_NIC_IPV6 ({address}) {reason}", ONLY_GLOBAL)


@pytest.mark.deploy
@pytest.mark.regression
@pytest.mark.order(4)
@pytest.mark.usefixtures("admin_ipv6")
def test_malformed_address_rejected(host):
    """TC-FVT-003: a malformed value is rejected naming the variable and the value."""
    tc = TC["identity_malformed"]
    tl = TestLogger(tc["title"], tc["id"])
    prepare(host, "fd00::zz")
    result = run_setup(host, "closed")
    tl.bind_result(result)
    ok = (not result["success"]
          and "SYSTEM_ADMIN_NIC_IPV6 (fd00::zz) is not a valid IPv6 address" in result["text"])
    report(tl, ok, LOG["malformed"], "Malformed value was not rejected as specified",
           {"rc": result["rc"]})
    check_fails(result)
    check_text(result, "SYSTEM_ADMIN_NIC_IPV6 (fd00::zz) is not a valid IPv6 address")


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(5)
def test_canonical_name_derived(host, admin_ipv6):
    """TC-FVT-004: the OIM name is <hostname>.<domain> and the summary shows it."""
    tc = TC["identity_name_derived"]
    tl = TestLogger(tc["title"], tc["id"])
    prepare(host, admin_ipv6)
    name = oim_name(host)
    result = run_setup(host, "closed")
    tl.bind_result(result)
    ok = result["success"] and f"FQDN: {name}" in flat_lines(result["text"])
    report(tl, ok, LOG["name_derived"].format(name=name),
           "Canonical name was not derived or shown", {"Name": name, "rc": result["rc"]})
    check_ok(result)
    check_text(result, f"FQDN: {name}")


@pytest.mark.deploy
@pytest.mark.regression
@pytest.mark.order(6)
def test_invalid_domain_label_rejected(host, admin_ipv6):
    """TC-FVT-004: a domain with an underscore is not a valid DNS name."""
    tc = TC["identity_invalid_domain"]
    tl = TestLogger(tc["title"], tc["id"])
    prepare(host, admin_ipv6)
    set_env_value(host, "SYSTEM_DOMAIN_NAME", "omnia_test")
    result = run_setup(host, "closed")
    tl.bind_result(result)
    ok = (not result["success"] and "invalid DNS label 'omnia_test'" in result["text"]
          and "RFC 1123" in result["text"])
    report(tl, ok, LOG["invalid_domain"], "Invalid domain label was not rejected as specified",
           {"rc": result["rc"]})
    check_fails(result)
    check_text(result, "invalid DNS label 'omnia_test'", "RFC 1123")


@pytest.mark.deploy
@pytest.mark.regression
@pytest.mark.order(7)
def test_hostname_mismatch_blocks_setup(host, admin_ipv6):
    """TC-FVT-005: a SYSTEM_HOSTNAME that differs from the actual host stops setup."""
    tc = TC["identity_hostname_mismatch"]
    tl = TestLogger(tc["title"], tc["id"])
    prepare(host, admin_ipv6)
    set_env_value(host, "SYSTEM_HOSTNAME", "oimmismatch")
    result = run_setup(host, "closed")
    tl.bind_result(result)
    ok = not result["success"] and "does not match actual hostname" in result["text"]
    report(tl, ok, LOG["hostname_mismatch"], "Hostname mismatch did not block setup",
           {"rc": result["rc"]})
    check_fails(result)
    check_text(result, "SYSTEM_HOSTNAME (oimmismatch) does not match actual hostname")


@pytest.mark.functional
@pytest.mark.order(8)
@pytest.mark.parametrize("tool", ["omnia.sh", "omnia-cli"])
def test_every_run_receives_the_identity(host, admin_ipv6, admin_ipv4, tool):
    """TC-FVT-006: omnia.sh and omnia-cli export the same name, IPv4 and IPv6."""
    tc = TC["identity_received"]
    tl = TestLogger(f"{tc['title']} ({tool})", tc["id"])
    prepare(host, admin_ipv6)
    expected = {"hostname": oim_name(host), "ipv4": admin_ipv4, "ipv6": admin_ipv6,
                "exported": "1"}
    observed = identity_received(host, tool)
    report(tl, observed == expected,
           LOG["identity_received"].format(tool=tool, name=expected["hostname"],
                                           ipv4=admin_ipv4, ipv6=admin_ipv6),
           "A run does not receive the declared identity", {"Observed": observed})
    assert observed == expected, ASSERT["identity"].format(
        tool=tool, expected=expected, observed=observed)


@pytest.mark.functional
@pytest.mark.order(9)
def test_contract_carries_no_credentials(host, admin_ipv6):
    """TC-FVT-006: the exported identity contract contains no credential variable."""
    tc = TC["identity_no_credentials"]
    tl = TestLogger(tc["title"], tc["id"])
    prepare(host, admin_ipv6)
    names = credential_keys_exported(host)
    report(tl, not names, LOG["no_credentials"], "Credential-like variables are exported",
           {"Names": names or "none"})
    assert not names, ASSERT["credentials"].format(names=names)


@pytest.mark.deploy
@pytest.mark.regression
@pytest.mark.order(10)
def test_edited_environment_stops_omnia_cli(host):
    """TC-FVT-007: an IPv6 value moved off the admin interface stops omnia-cli."""
    tc = TC["identity_edited_env"]
    tl = TestLogger(tc["title"], tc["id"])
    prepare(host, FOREIGN_ADDRESS)
    add_foreign_address(host, FOREIGN_ADDRESS)
    try:
        result = cli_status(host)
    finally:
        remove_foreign_interface(host)
    text = flat(result["output"])
    interface = admin_interface(host)
    ok = (not result["success"] and f"is not assigned to interface {interface}" in text
          and "the interface of SYSTEM_ADMIN_NIC_IPV4" in text)
    report(tl, ok, LOG["edited_env"], "omnia-cli did not stop with the setup validation error",
           {"rc": result["rc"], "Admin interface": interface})
    assert not result["success"], ASSERT["cli_succeeded"].format(tail=tail(result["output"]))
    expected = f"SYSTEM_ADMIN_NIC_IPV6 ({FOREIGN_ADDRESS}) is not assigned to interface {interface}"
    assert expected in text, ASSERT["text_missing"].format(
        text=expected, tail=tail(result["output"]))


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(11)
def test_managed_entries_resolve_and_are_idempotent(host, admin_ipv6, admin_ipv4):
    """TC-FVT-008: setup writes one managed entry per family; a rerun adds none."""
    tc = TC["identity_managed_entries"]
    tl = TestLogger(tc["title"], tc["id"])
    prepare(host, admin_ipv6)
    name = oim_name(host)
    first = run_setup(host, "closed")
    lines = managed_lines(host)
    second = run_setup(host, "closed")
    tl.bind_result(second)
    v4 = resolved_addresses(host, name, 4)
    v6 = resolved_addresses(host, name, 6)
    ok = (first["success"] and second["success"] and len(lines) == 2
          and managed_lines(host) == lines and v4 == [admin_ipv4] and v6 == [admin_ipv6])
    report(tl, ok, LOG["managed_written"].format(name=name),
           "Managed entries are missing, duplicated or do not resolve",
           {"Lines": len(lines), "IPv4": v4, "IPv6": v6})
    check_ok(first)
    check_ok(second)
    assert len(lines) == 2 and managed_lines(host) == lines, ASSERT["managed"].format(
        expected=2, observed=managed_lines(host))
    assert v4 == [admin_ipv4], ASSERT["resolution"].format(
        name=name, family=4, observed=v4, expected=[admin_ipv4])
    assert v6 == [admin_ipv6], ASSERT["resolution"].format(
        name=name, family=6, observed=v6, expected=[admin_ipv6])


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(12)
@pytest.mark.parametrize("family", ["ipv4", "ipv6-spelling", "ipv6-zero-padded"])
def test_matching_operator_line_kept(host, admin_ipv6, admin_ipv4, family):
    """TC-FVT-008: a matching operator line is kept and only the other family is added."""
    tc = TC["identity_matching_kept"]
    tl = TestLogger(f"{tc['title']} ({family})", tc["id"])
    name = oim_name(host)
    line = {"ipv4": f"{admin_ipv4} {name}",
            "ipv6-spelling": f"{non_canonical(admin_ipv6)} {name}",
            "ipv6-zero-padded": f"{zero_padded(admin_ipv6)} {name} {name.split('.')[0]}"}[family]
    prepare(host, admin_ipv6, hosts=[line])
    result = run_setup(host, "closed")
    tl.bind_result(result)
    text = hosts_text(host)
    added = managed_lines(host)
    ok = result["success"] and line in text.splitlines() and len(added) == 1
    report(tl, ok, LOG["matching_kept"].format(line=line),
           "Matching line was changed or both families were added",
           {"Managed lines": added, "rc": result["rc"]})
    check_ok(result)
    assert line in text.splitlines(), ASSERT["kept_line"].format(line=line)
    assert len(added) == 1, ASSERT["managed"].format(expected=1, observed=added)
    family_added = admin_ipv6 if family == "ipv4" else admin_ipv4
    assert any(entry.split()[0] == family_added for entry in added), ASSERT["managed"].format(
        expected=family_added, observed=added)


@pytest.mark.deploy
@pytest.mark.regression
@pytest.mark.order(13)
@pytest.mark.parametrize("case", ["wrong-address", "later-alias"])
def test_conflicting_operator_line_stops_setup(host, admin_ipv6, admin_ipv4, case):
    """TC-FVT-009: a conflicting operator line stops setup and /etc/hosts is untouched."""
    tc = TC["identity_conflict"]
    tl = TestLogger(f"{tc['title']} ({case})", tc["id"])
    name = oim_name(host)
    line = (f"10.0.0.9 {name}" if case == "wrong-address"
            else f"{admin_ipv4} gateway {name}")
    prepare(host, admin_ipv6, hosts=[line])
    before = hosts_hash(host)
    result = run_setup(host, "closed")
    tl.bind_result(result)
    ok = (not result["success"] and line in result["text"] and hosts_hash(host) == before
          and "conflict with the declared addresses" in result["text"])
    report(tl, ok, LOG["conflict"], "Conflicting line was accepted or /etc/hosts changed",
           {"Line": line, "rc": result["rc"]})
    check_fails(result)
    check_text(result, "conflict with the declared addresses", line)
    check_hosts_unchanged(host, before)


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(14)
def test_ipv6_removed_leaves_the_ipv4_entry(host, admin_ipv6, admin_ipv4):
    """TC-FVT-009: removing the IPv6 value leaves only the IPv4 managed entry."""
    tc = TC["identity_ipv6_removed"]
    tl = TestLogger(tc["title"], tc["id"])
    prepare(host, admin_ipv6)
    check_ok(run_setup(host, "closed"))
    before = managed_lines(host)
    set_env_value(host, "SYSTEM_ADMIN_NIC_IPV6", "")
    result = run_setup(host, "closed")
    tl.bind_result(result)
    after = managed_lines(host)
    ok = (result["success"] and len(before) == 2 and len(after) == 1
          and after[0].split()[0] == admin_ipv4)
    report(tl, ok, LOG["ipv6_removed"], "IPv6 managed entry was not removed",
           {"Before": len(before), "After": after})
    check_ok(result)
    assert len(after) == 1 and after[0].split()[0] == admin_ipv4, ASSERT["managed"].format(
        expected=[admin_ipv4], observed=after)
    assert HOSTS_MARKER in after[0], ASSERT["managed"].format(expected=HOSTS_MARKER,
                                                              observed=after)


@pytest.mark.deploy
@pytest.mark.regression
@pytest.mark.order(15)
def test_two_disagreeing_lines_are_both_named(host, admin_ipv6):
    """TC-FVT-019: two operator lines that disagree are both named; /etc/hosts is untouched."""
    tc = TC["identity_disagreeing"]
    tl = TestLogger(tc["title"], tc["id"])
    name = oim_name(host)
    lines = [f"10.0.0.9 {name}", f"10.0.0.10 {name}"]
    prepare(host, admin_ipv6, hosts=lines)
    before = hosts_hash(host)
    result = run_setup(host, "closed")
    tl.bind_result(result)
    ok = (not result["success"] and all(line in result["text"] for line in lines)
          and hosts_hash(host) == before)
    report(tl, ok, LOG["disagreeing"], "Disagreeing lines were not both named",
           {"Lines": lines, "rc": result["rc"]})
    check_fails(result)
    check_text(result, *lines)
    check_hosts_unchanged(host, before)


@pytest.mark.deploy
@pytest.mark.regression
@pytest.mark.order(16)
def test_several_errors_are_reported_together(host):
    """TC-FVT-018: an invalid IPv6 and an invalid domain are reported in one run."""
    tc = TC["identity_errors_together"]
    tl = TestLogger(tc["title"], tc["id"])
    prepare(host, "fd00::zz")
    set_env_value(host, "SYSTEM_DOMAIN_NAME", "omnia_test")
    result = run_setup(host, "closed")
    tl.bind_result(result)
    counted = re.search(r"Environment validation failed with (\d+) error", result["text"])
    count = int(counted.group(1)) if counted else 0
    ok = (not result["success"] and count >= 2
          and "(fd00::zz) is not a valid IPv6 address" in result["text"]
          and "invalid DNS label 'omnia_test'" in result["text"])
    report(tl, ok, LOG["errors_together"].format(count=count),
           "The errors were not reported together", {"Count": count, "rc": result["rc"]})
    check_fails(result)
    check_text(result, "(fd00::zz) is not a valid IPv6 address", "invalid DNS label 'omnia_test'")
    assert count >= 2, ASSERT["count"].format(count=count)


@pytest.mark.functional
@pytest.mark.order(17)
def test_customer_pages_document_the_contract(host):
    """TC-FVT-015: the pages list the contract and every setup error with its fix."""
    tc = TC["identity_pages"]
    tl = TestLogger(tc["title"], tc["id"])
    missing = []
    for page, texts in IDENTITY_PAGES.items():
        body = page_text(host, page)
        missing.extend(f"{page}: {text}" for text in texts if text not in body)
    setup_body = page_text(host, "omnia-setup.md")
    missing.extend(f"omnia-setup.md: {text}" for text in DOCUMENTED_ERRORS
                   if text not in setup_body)
    report(tl, not missing, LOG["pages"], "The pages lack required content",
           {"Missing": missing or "none"})
    assert not missing, ASSERT["page_missing"].format(page="customer pages", text=missing)
