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
Omnia Main — Non-Functional Tests for the OIM dual-stack contract.

ER-MAIN-002 cases TC-NFT-004 (error handling and idempotent rerun), TC-NFT-006
(logging and supportability) and TC-NFT-007 (upgrade and rollback):

  MAIN_NFT_012: Validation errors stop setup before any change (NFR-2.3)
  MAIN_NFT_013: Several errors are counted and reported together (NFR-2.4)
  MAIN_NFT_014: A rerun with unchanged values changes nothing (NFR-2.5)
  MAIN_NFT_015: A failed run is rerun after the fix without cleanup (NFR-2.5)
  MAIN_NFT_016: Setup interrupted at each phase is rerun without cleanup (NFR-2.5)
  MAIN_NFT_017: No credential or secret in the output or the environment (TC-NFT-004)
  MAIN_NFT_018: The summary reports the identity and the Podman IPv6 state (NFR-4.1)
  MAIN_NFT_019: Setup on an existing IPv4-only installation (NFR-5.1)
  MAIN_NFT_020: Rollback = remove the IPv6 value and rerun setup (NFR-5.2)
  MAIN_NFT_021: Re-adding the IPv6 value after a rollback (NFR-5.2, forward recovery)

Every test changes the installed omnia.env, /etc/hosts or the Podman network file
on the target, so the module saves them first and restores them afterwards. Run on
a lab OIM only. Use ``--order-scope=module``.
"""

import pytest

from library.functions import TestLogger
from library.functions.dual_stack_nft_func import (
    clear_oim_hosts,
    credential_names,
    hosts_hash,
    MILESTONES,
    interrupted_setup,
    managed_addresses,
    managed_lines,
    resolved,
    restore_identity,
    secret_findings,
    set_env_key,
    snapshot,
)
from library.functions.podman_ipv6_func import (
    PODMAN_IPV6_SUBNET,
    STATE_DIR,
    backup_lab_state,
    exported_ipv6,
    network_file_hash,
    network_state,
    read_env_value,
    restore_lab_state,
    run_setup,
    set_env_ipv6,
    set_network,
    tail,
)
from library.vars import TEST_CASES as TC

SUMMARY_NOT_CHANGED = "IPv6 is declared but the Podman network was not changed"
SETUP_STARTED_CHANGES = "Creating base directory structure"
COMPLETE = "Setup Complete"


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
        pytest.skip("no SYSTEM_ADMIN_NIC_IPV6 on the target")
    return value


def prepare(host, ipv6, network):
    """Restore name and domain, declare *ipv6* (None removes it), shape Podman, clear hosts."""
    name = restore_identity(host)
    set_env_ipv6(host, ipv6)
    if network == "enabled":
        set_network(host, [PODMAN_IPV6_SUBNET], True)
    else:
        set_network(host, [], False)
    clear_oim_hosts(host, name)
    return name


def flat(text):
    """Return *text* with whitespace collapsed."""
    return " ".join(text.split())


def done(tl, ok, passed, failed, fields):
    """Log a passed or failed result with its evidence fields."""
    if ok:
        tl.passed_fields(passed, fields)
    else:
        tl.failed_fields(failed, fields)


def must_succeed(result):
    """Assert setup succeeded."""
    assert result["success"], f"setup exited {result['rc']}: {tail(result['output'])}"


def must_fail(result):
    """Assert setup failed."""
    assert not result["success"], f"setup exited 0 but must fail: {tail(result['output'])}"


@pytest.mark.nft
@pytest.mark.order(1)
def test_validation_error_stops_before_any_change(host):
    """MAIN_NFT_012 (TC-NFT-004, NFR-2.3): an invalid value stops setup and changes nothing."""
    tc = TC["dual_stack_errors_stop_setup"]
    tl = TestLogger(tc["title"], tc["id"])
    prepare(host, "fd00::zz", "enabled")
    before = (hosts_hash(host), network_file_hash(host))
    result = run_setup(host, "closed")
    tl.bind_result(result)
    text = flat(result["text"])
    ok = (not result["success"] and "SYSTEM_ADMIN_NIC_IPV6 (fd00::zz)" in text
          and "Fix: update SYSTEM_ADMIN_NIC_IPV6" in text
          and SETUP_STARTED_CHANGES not in text
          and (hosts_hash(host), network_file_hash(host)) == before)
    done(tl, ok, "Setup stopped before any change and named the variable, value and fix",
         "Setup did not stop cleanly or did not name the variable, value and fix",
         {"rc": result["rc"]})
    must_fail(result)
    assert "SYSTEM_ADMIN_NIC_IPV6 (fd00::zz) is not a valid IPv6 address" in text
    assert "Fix: update SYSTEM_ADMIN_NIC_IPV6" in text, "the error names no fix"
    assert SETUP_STARTED_CHANGES not in text, "setup went on after the validation error"
    assert (hosts_hash(host), network_file_hash(host)) == before, "setup changed the system"


@pytest.mark.nft
@pytest.mark.order(2)
def test_errors_are_counted_and_reported_together(host):
    """MAIN_NFT_013 (TC-NFT-004, NFR-2.4): two errors are reported in one run with a count."""
    tc = TC["dual_stack_errors_counted"]
    tl = TestLogger(tc["title"], tc["id"])
    prepare(host, "fd00::zz", "enabled")
    set_env_key(host, "SYSTEM_DOMAIN_NAME", "omnia_test")
    result = run_setup(host, "closed")
    tl.bind_result(result)
    text = flat(result["text"])
    ok = (not result["success"] and "Environment validation failed with 2 error(s)" in text
          and "is not a valid IPv6 address" in text and "invalid DNS label" in text)
    done(tl, ok, "Both errors reported with the count", "The errors were not reported together",
         {"rc": result["rc"]})
    must_fail(result)
    for expected in ("is not a valid IPv6 address", "invalid DNS label",
                     "Environment validation failed with 2 error(s)"):
        assert expected in text, f"{expected!r} missing: {tail(result['output'])}"


@pytest.mark.nft
@pytest.mark.order(3)
def test_rerun_with_unchanged_values_changes_nothing(host, admin_ipv6):
    """MAIN_NFT_014 (TC-NFT-004, NFR-2.5): a second run leaves hosts, Podman and env alone."""
    tc = TC["dual_stack_rerun_idempotent"]
    tl = TestLogger(tc["title"], tc["id"])
    prepare(host, admin_ipv6, "enabled")
    first = run_setup(host, "closed")
    state_after_first = snapshot(host)
    second = run_setup(host, "closed")
    tl.bind_result(second)
    state_after_second = snapshot(host)
    ok = first["success"] and second["success"] and state_after_first == state_after_second
    done(tl, ok, "A rerun changed nothing", "A rerun changed hosts, Podman or the environment",
         {"Managed lines": len(state_after_second["managed"])})
    must_succeed(first)
    must_succeed(second)
    assert len(state_after_second["managed"]) == 2, state_after_second["managed"]
    assert state_after_first == state_after_second, (state_after_first, state_after_second)


@pytest.mark.nft
@pytest.mark.order(4)
def test_failed_run_is_rerun_after_the_fix(host, admin_ipv6):
    """MAIN_NFT_015 (TC-NFT-004, NFR-2.5): fix the value and rerun; no manual cleanup."""
    tc = TC["dual_stack_failed_run_rerunnable"]
    tl = TestLogger(tc["title"], tc["id"])
    prepare(host, "fd00::zz", "enabled")
    failed = run_setup(host, "closed")
    leftover = managed_lines(host)
    set_env_ipv6(host, admin_ipv6)
    fixed = run_setup(host, "closed")
    tl.bind_result(fixed)
    addresses = managed_addresses(host)
    ok = (not failed["success"] and not leftover and fixed["success"] and len(addresses) == 2
          and admin_ipv6 in addresses)
    done(tl, ok, "The failed run left nothing behind and the rerun succeeded",
         "The failed run left state behind or the rerun failed",
         {"Left behind": len(leftover), "Managed": addresses})
    must_fail(failed)
    assert not leftover, f"the failed run left lines in /etc/hosts: {leftover}"
    must_succeed(fixed)
    assert len(addresses) == 2 and admin_ipv6 in addresses, addresses


@pytest.mark.nft
@pytest.mark.order(5)
@pytest.mark.parametrize("phase", list(MILESTONES))
def test_interrupted_run_is_rerun_without_cleanup(host, admin_ipv6, phase):
    """MAIN_NFT_016 (TC-NFT-004, NFR-2.5): SIGINT at a phase of setup, then a clean rerun."""
    tc = TC["dual_stack_interrupted_run"]
    tl = TestLogger(f"{tc['title']} ({phase})", tc["id"])
    prepare(host, admin_ipv6, "enabled")
    interrupt = interrupted_setup(host, MILESTONES[phase])
    partial = managed_addresses(host)
    rerun = run_setup(host, "closed")
    tl.bind_result(rerun)
    addresses = managed_addresses(host)
    interrupted = (interrupt["seen"] and interrupt["alive"] and interrupt["rc"] != 0
                   and COMPLETE not in interrupt["output"])
    ok = (interrupted and len(partial) == len(set(partial)) and rerun["success"]
          and len(addresses) == 2 and len(set(addresses)) == 2)
    done(tl, ok, f"Setup was interrupted at '{phase}' (exit {interrupt['rc']}); the rerun is clean",
         "Setup was not interrupted at the phase or the rerun was not clean",
         {"Phase": phase, "Milestone seen": interrupt["seen"],
          "Running at signal": interrupt["alive"], "Setup exit": interrupt["rc"],
          "Managed after interrupt": partial, "Managed after rerun": addresses})
    assert interrupt["seen"], f"the milestone {MILESTONES[phase]!r} never appeared"
    assert interrupt["alive"], "setup had already finished when the signal was sent"
    assert interrupt["rc"] != 0, f"setup exited {interrupt['rc']} despite SIGINT"
    assert COMPLETE not in interrupt["output"], "setup reached its end"
    assert len(partial) == len(set(partial)), f"duplicate managed lines: {partial}"
    if phase != "environment-installed":
        assert len(partial) == 2, f"hosts entries are written before the {phase} phase: {partial}"
    must_succeed(rerun)
    assert len(addresses) == 2 and len(set(addresses)) == 2, addresses
    assert network_state(host)["subnets"].count(PODMAN_IPV6_SUBNET) == 1


@pytest.mark.nft
@pytest.mark.order(6)
def test_no_secrets_in_output_or_environment(host, admin_ipv6):
    """MAIN_NFT_017 (TC-NFT-004): setup output and the installed environment hold no secret."""
    tc = TC["dual_stack_no_secrets"]
    tl = TestLogger(tc["title"], tc["id"])
    prepare(host, admin_ipv6, "enabled")
    outputs = [run_setup(host, "closed")["text"]]
    prepare(host, "fd00::zz", "enabled")
    outputs.append(run_setup(host, "closed")["text"])
    findings = [item for text in outputs for item in secret_findings(text)]
    names = credential_names(host)
    done(tl, not findings and not names, "No credential or secret found",
         "A credential-like value or variable was found",
         {"Findings": findings or "none", "Variables": names or "none"})
    assert not findings, f"credential-looking output: {findings}"
    assert not names, f"credential-like variables in omnia.env: {names}"


@pytest.mark.nft
@pytest.mark.order(7)
@pytest.mark.parametrize("state", ["enabled", "declined", "skipped", "retained"])
def test_summary_reports_identity_and_podman_state(host, admin_ipv6, state):
    """MAIN_NFT_018 (TC-NFT-006, NFR-4.1): the summary prints the identity and the state."""
    tc = TC["dual_stack_summary"]
    tl = TestLogger(f"{tc['title']} ({state})", tc["id"])
    ipv6 = None if state == "retained" else admin_ipv6
    name = prepare(host, ipv6, "enabled" if state in ("enabled", "retained") else "ipv4-only")
    if state == "retained":
        set_env_ipv6(host, "")
    result = run_setup(host, "tty" if state == "declined" else "closed", "n")
    tl.bind_result(result)
    text = flat(result["text"])
    expected = {
        "enabled": [f"Podman IPv6: enabled ({PODMAN_IPV6_SUBNET})"],
        "declined": [f"Podman IPv6: {SUMMARY_NOT_CHANGED} (operator declined)"],
        "skipped": [f"Podman IPv6: {SUMMARY_NOT_CHANGED} (non-interactive run)"],
        "retained": ["IPv4 identity with residual IPv6 exposure"],
    }[state]
    expected += [f"FQDN: {name}", "Admin IPv4:", "(verified on interface)"]
    if state != "retained":
        expected.append(f"Admin IPv6: {admin_ipv6} (verified on interface)")
    missing = [item for item in expected if item not in text]
    done(tl, result["success"] and not missing, f"Summary for the {state} state is complete",
         f"The summary for the {state} state lacks required lines", {"Missing": missing or "none"})
    must_succeed(result)
    assert not missing, f"summary lacks {missing}: {tail(result['output'])}"


@pytest.mark.nft
@pytest.mark.order(8)
def test_setup_on_an_existing_ipv4_only_installation(host):
    """MAIN_NFT_019 (TC-NFT-007, NFR-5.1): an IPv4-only installation gains only its entry.

    A domain-name warning that exists without the IPv6 feature is not a new message.
    """
    tc = TC["dual_stack_upgrade"]
    tl = TestLogger(tc["title"], tc["id"])
    prepare(host, None, "ipv4-only")
    network_before = network_file_hash(host)
    result = run_setup(host, "closed")
    tl.bind_result(result)
    text = result["text"]
    new_warnings = [line for line in text.splitlines()
                    if "WARNING" in line and "does not match system domain" not in line]
    unwanted = new_warnings + [item for item in ("ERROR", "Enable IPv6", "Podman IPv6",
                                                 "Admin IPv6") if item in text]
    addresses = managed_addresses(host)
    exported = exported_ipv6(host)
    ok = (result["success"] and not unwanted and len(addresses) == 1 and exported == ""
          and network_file_hash(host) == network_before)
    done(tl, ok, "An IPv4-only installation upgraded with only its IPv4 entry",
         "The upgrade printed new messages or changed more than the IPv4 entry",
         {"Unwanted": unwanted or "none", "Managed": addresses, "Exported IPv6": repr(exported)})
    must_succeed(result)
    assert not unwanted, f"new messages in an IPv4-only run: {unwanted}"
    assert len(addresses) == 1 and exported == "", (addresses, exported)
    assert network_file_hash(host) == network_before, "the Podman network changed"


@pytest.mark.nft
@pytest.mark.order(9)
def test_rollback_removes_the_ipv6_value_and_reruns_setup(host, admin_ipv6):
    """MAIN_NFT_020 (TC-NFT-007, NFR-5.2): remove the IPv6 value, rerun, IPv4 intact."""
    tc = TC["dual_stack_rollback"]
    tl = TestLogger(tc["title"], tc["id"])
    name = prepare(host, admin_ipv6, "enabled")
    must_succeed(run_setup(host, "closed"))
    both = managed_addresses(host)
    set_env_ipv6(host, "")
    result = run_setup(host, "closed")
    tl.bind_result(result)
    after = managed_addresses(host)
    ipv4 = resolved(host, name, 4)
    ipv6 = resolved(host, name, 6)
    exported = exported_ipv6(host)
    ok = (result["success"] and len(both) == 2 and len(after) == 1 and exported == ""
          and len(ipv4) == 1 and not ipv6
          and PODMAN_IPV6_SUBNET in network_state(host)["subnets"])
    done(tl, ok, "Rollback left the IPv4 identity intact and kept the Podman subnet",
         "Rollback did not remove the IPv6 identity as specified",
         {"Before": both, "After": after, "IPv4": ipv4, "IPv6": ipv6})
    must_succeed(result)
    assert len(both) == 2 and len(after) == 1, (both, after)
    assert exported == "", f"IPv6 still exported: {exported!r}"
    assert len(ipv4) == 1 and not ipv6, (ipv4, ipv6)
    assert PODMAN_IPV6_SUBNET in network_state(host)["subnets"], "setup removed the subnet"
    assert "IPv4 identity with residual IPv6 exposure" in result["text"]


@pytest.mark.nft
@pytest.mark.order(10)
def test_readding_the_ipv6_value_restores_dual_stack(host, admin_ipv6):
    """MAIN_NFT_021 (TC-NFT-007, NFR-5.2): forward recovery after a rollback."""
    tc = TC["dual_stack_forward_recovery"]
    tl = TestLogger(tc["title"], tc["id"])
    name = prepare(host, admin_ipv6, "enabled")
    set_env_ipv6(host, "")
    must_succeed(run_setup(host, "closed"))
    set_env_ipv6(host, admin_ipv6)
    result = run_setup(host, "closed")
    tl.bind_result(result)
    addresses = managed_addresses(host)
    ipv6 = resolved(host, name, 6)
    exported = exported_ipv6(host)
    ok = (result["success"] and len(addresses) == 2 and ipv6 == [admin_ipv6]
          and exported == admin_ipv6)
    done(tl, ok, "Dual-stack restored after the rollback",
         "Dual-stack was not restored", {"Managed": addresses, "IPv6": ipv6})
    must_succeed(result)
    assert len(addresses) == 2 and ipv6 == [admin_ipv6], (addresses, ipv6)
    assert exported == admin_ipv6, f"exported {exported!r}"
