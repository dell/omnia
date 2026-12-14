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
Repo Manager Endpoint — the hostname-based contract (ER-REPO-001, Story 1938).

ER test cases TC-FVT-004, 005, 006, 007, 008, 014, 015, 017 and 021 (FR-2.1 to FR-2.4, FR-6.1).

RM_FVT_ENDPOINT_V001: Every published URL uses the OIM hostname, dual-stack (TC-FVT-004)
RM_FVT_ENDPOINT_V002: An alias the certificate lacks stops the run (TC-FVT-004, 020)
RM_FVT_ENDPOINT_V003: The repo_manager section carries hostname and IPv6 (TC-FVT-006)
RM_FVT_ENDPOINT_V004: IPv4-only uses hostname URLs (TC-FVT-021)
RM_FVT_ENDPOINT_V005: A run with no hostname fails before any change (TC-FVT-005, 017, 021)
RM_FVT_ENDPOINT_V006: A hostname that resolves elsewhere fails (TC-FVT-005)
RM_FVT_ENDPOINT_V007: An invalid explicit IPv6 names the field and the classes (TC-FVT-007)
RM_FVT_ENDPOINT_V008: An explicit IPv6 on the admin interface replaces the OIM IPv6 (TC-FVT-007)
RM_FVT_ENDPOINT_V009: An unbracketed IPv6 repository URL is rejected (TC-FVT-008)
RM_FVT_ENDPOINT_V010: A bracketed IPv6 registry keeps its brackets in host (TC-FVT-008)
RM_FVT_ENDPOINT_V011: pulp_server_ipv4 is accepted without a warning (TC-FVT-014)
RM_FVT_ENDPOINT_V012: pulp_server_ip is accepted with a deprecation warning (TC-FVT-014)
RM_FVT_ENDPOINT_V013: Both names with different values fail (TC-FVT-015)
RM_FVT_ENDPOINT_V014: IP-based URLs are replaced by hostname URLs that answer 200 (TC-FVT-017)

Not covered here: TC-FVT-016 (node provisioning with the alias, an Orchestrator and lab case),
Pulp bound to an explicit IPv6 (needs a redeploy of the Pulp container), the alias
that the certificate does cover (needs the certificate cleanup and regeneration), and the image
sync from an IPv6 registry (needs a real registry).

Every test runs the real repo_manager.yml precheck or status playbook on the OIM after changing
the installed omnia.env, the inputs, /etc/hosts or repo_status.yml, so the module saves them first
and restores them afterwards. Run on a lab OIM with Pulp deployed and content published.
"""

import re

import pytest

from library.functions import TestLogger
from library.functions.endpoint_func import (
    EXTRA_ADDRESS,
    add_extra_address,
    env_value,
    failure_text,
    file_hash,
    http_status,
    literal_ip_authorities,
    oim_name,
    read_file,
    read_status,
    reset_state,
    restore_state,
    run_repo_manager,
    save_state,
    set_endpoint_config,
    set_env_key,
    set_hosts,
    status_urls,
    tail,
    tracked_files,
    write_file,
)
from library.vars import TEST_CASES as TC

PORT = 2225
URL_LINE = re.compile(r'(\n\s+url: )"https?://[^"]+"')
NO_HOSTNAME = "No Pulp endpoint hostname is available"
DEPRECATION = "pulp_server_ip in repo_manager_endpoint_config.yml is deprecated"


@pytest.fixture(scope="module", autouse=True)
def lab_state(host):
    """Save the target state before the suite and restore it afterwards, even on an error."""
    save_state(host)
    try:
        yield
    finally:
        restore_state(host)


@pytest.fixture(name="identity")
def _identity(host):
    """Return the saved OIM identity after resetting every tracked file."""
    reset_state(host)
    return {"name": oim_name(host), "ipv4": env_value(host, "SYSTEM_ADMIN_NIC_IPV4"),
            "ipv6": env_value(host, "SYSTEM_ADMIN_NIC_IPV6")}


def finish(tl, ok, passed, failed, fields):
    """Log a passed or failed result with its evidence fields."""
    if ok:
        tl.passed_fields(passed, fields)
    else:
        tl.failed_fields(failed, fields)


def regenerate(host):
    """Run the status playbook and return the parsed repo_status.yml."""
    result = run_repo_manager(host, "status")
    assert result["success"], f"status run failed (rc={result['rc']}):\n{tail(result['output'])}"
    return read_status(host)


def fails_with(result, *texts):
    """Assert that a run failed and its messages contain every text."""
    assert not result["success"], f"the run must fail:\n{tail(result['output'])}"
    message = failure_text(result)
    for text in texts:
        assert text in message, f"{text!r} not in the failure: {message[:600]}"


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(1)
def test_urls_use_the_oim_hostname(host, identity):
    """TC-FVT-004: every published repository URL starts with the OIM hostname and the port."""
    tc = TC["endpoint_urls_use_hostname"]
    tl = TestLogger(tc["title"], tc["id"])
    urls = status_urls(regenerate(host)["repositories"])
    prefix = f"https://{identity['name']}:{PORT}/"
    wrong = [url for url in urls if not url.startswith(prefix)]
    finish(tl, urls and not wrong, f"{len(urls)} URLs all start with {prefix}",
           "A URL does not use the OIM hostname", {"URLs": len(urls), "Wrong": wrong[:3]})
    assert urls, "repo_status.yml lists no repository URL"
    assert not wrong, f"URLs without {prefix}: {wrong[:3]}"
    assert not literal_ip_authorities(urls), literal_ip_authorities(urls)[:3]


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(2)
def test_alias_missing_from_the_certificate_stops_the_run(host, identity):
    """TC-FVT-004, 020: an explicit hostname the certificate lacks stops before any URL."""
    tc = TC["endpoint_alias_missing_from_certificate"]
    tl = TestLogger(tc["title"], tc["id"])
    alias = "pulp.omnia.test"
    set_endpoint_config(host, pulp_server_hostname=alias)
    lines = [f"{identity['ipv4']} {identity['name']}", f"{identity['ipv4']} {alias}"]
    if identity["ipv6"]:
        lines += [f"{identity['ipv6']} {identity['name']}", f"{identity['ipv6']} {alias}"]
    set_hosts(host, lines)
    before = file_hash(host, tracked_files()["status"])
    result = run_repo_manager(host, "precheck")
    unchanged = file_hash(host, tracked_files()["status"]) == before
    message = failure_text(result)
    finish(tl, not result["success"] and unchanged and alias in message,
           "The alias stopped the run; no URL was written",
           "The alias was accepted or repo_status.yml changed", {"rc": result["rc"]})
    fails_with(result, alias)
    assert unchanged, "repo_status.yml changed although the run stopped"


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(3)
def test_endpoint_fields_are_published(host, identity):
    """TC-FVT-006: hostname and ipv6 are added; port and certificates keep their names."""
    tc = TC["endpoint_fields_published"]
    tl = TestLogger(tc["title"], tc["id"])
    section = regenerate(host)["repo_manager"]
    certificates = section.get("certificates", {})
    ok = (section.get("hostname") == identity["name"] and section.get("ipv6") == identity["ipv6"]
          and section.get("port") == PORT and {"server_crt", "certs_dir"} <= set(certificates))
    finish(tl, ok, "Hostname and IPv6 published beside the unchanged port and certificates",
           "A field is missing or changed", {"Section": section})
    assert section.get("hostname") == identity["name"], section
    assert section.get("ipv6") == identity["ipv6"], section
    assert section.get("port") == PORT and {"server_crt", "certs_dir"} <= set(certificates)


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(4)
def test_ipv4_only_uses_hostname_urls(host, identity):
    """TC-FVT-021: without an OIM IPv6 the URLs still use the hostname and ipv6 is empty."""
    tc = TC["endpoint_ipv4_only_hostname_urls"]
    tl = TestLogger(tc["title"], tc["id"])
    set_env_key(host, "SYSTEM_ADMIN_NIC_IPV6", None)
    document = regenerate(host)
    urls = status_urls(document["repositories"])
    prefix = f"https://{identity['name']}:{PORT}/"
    wrong = [url for url in urls if not url.startswith(prefix)]
    ok = urls and not wrong and document["repo_manager"].get("ipv6") == ""
    finish(tl, ok, "IPv4-only URLs use the hostname and ipv6 is empty",
           "An IPv4-only URL is not hostname-based or ipv6 is not empty",
           {"Wrong": wrong[:3], "ipv6": document["repo_manager"].get("ipv6")})
    assert urls and not wrong, wrong[:3]
    assert document["repo_manager"].get("ipv6") == "", document["repo_manager"]


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(5)
@pytest.mark.parametrize("mode", ["dual-stack", "ipv4-only"])
def test_no_hostname_fails_before_any_change(host, identity, mode):
    """TC-FVT-005, 017, 021: no hostname fails and names the input; no URL uses an address."""
    tc = TC["endpoint_no_hostname_fails"]
    tl = TestLogger(f"{tc['title']} ({mode})", tc["id"])
    for key in ("SYSTEM_HOSTNAME", "SYSTEM_DOMAIN_NAME"):
        set_env_key(host, key, None)
    if mode == "ipv4-only":
        set_env_key(host, "SYSTEM_ADMIN_NIC_IPV6", None)
    before = file_hash(host, tracked_files()["status"])
    result = run_repo_manager(host, "precheck", derive_name=False)
    urls = status_urls(read_status(host)["repositories"])
    literal = literal_ip_authorities(urls)
    finish(tl, not result["success"] and NO_HOSTNAME in result["text"] and not literal
           and file_hash(host, tracked_files()["status"]) == before,
           "The run failed naming the missing hostname and wrote nothing",
           "The run did not fail as specified", {"rc": result["rc"], "Mode": mode})
    fails_with(result, NO_HOSTNAME)
    assert not literal, literal[:3]
    assert file_hash(host, tracked_files()["status"]) == before, "repo_status.yml changed"
    assert identity["ipv4"] not in "".join(urls), "a URL uses the IPv4 address"


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(6)
def test_hostname_resolving_elsewhere_fails(host, identity):
    """TC-FVT-005: a name that resolves to another address names all three values."""
    tc = TC["endpoint_hostname_resolves_elsewhere"]
    tl = TestLogger(tc["title"], tc["id"])
    set_hosts(host, [f"10.0.0.9 {identity['name']}"])
    result = run_repo_manager(host, "precheck")
    finish(tl, not result["success"], "The run failed naming the hostname and the addresses",
           "The run accepted a hostname that resolves elsewhere", {"rc": result["rc"]})
    fails_with(result, identity["name"], "10.0.0.9", identity["ipv4"])


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(7)
@pytest.mark.parametrize("address", ["fe80::1", "::ffff:10.0.0.5", "fec0::1", "4000::1"])
def test_invalid_explicit_ipv6_names_field_and_classes(host, identity, address):
    """TC-FVT-007: link-local, IPv4-mapped, site-local and reserved values are rejected."""
    tc = TC["endpoint_invalid_ipv6"]
    tl = TestLogger(f"{tc['title']} ({address})", tc["id"])
    set_endpoint_config(host, pulp_server_ipv6=address)
    result = run_repo_manager(host, "precheck")
    message = failure_text(result)
    finish(tl, not result["success"] and "pulp_server_ipv6" in message and "2000::/3" in message,
           f"{address} rejected naming pulp_server_ipv6 and the accepted classes",
           f"{address} was not rejected as specified",
           {"rc": result["rc"], "Name": identity["name"]})
    fails_with(result, "pulp_server_ipv6", "2000::/3", "fc00::/7")


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(8)
def test_explicit_ipv6_on_the_admin_interface_replaces_the_oim_ipv6(host, identity):
    """TC-FVT-007: an explicit fd00::151 on the admin interface is the address Pulp is probed on.

    The explicit value passes the class, ownership and hostname checks. Pulp is bound to the
    address only when it is redeployed, so the health check fails naming the explicit address
    and not the OIM IPv6; the exposure itself is a redeploy case, outside this test.
    """
    tc = TC["endpoint_explicit_ipv6_accepted"]
    tl = TestLogger(tc["title"], tc["id"])
    interface = add_extra_address(host)
    set_hosts(host, [f"{identity['ipv4']} {identity['name']}",
                     f"{EXTRA_ADDRESS} {identity['name']}"])
    set_endpoint_config(host, pulp_server_ipv6=EXTRA_ADDRESS)
    result = run_repo_manager(host, "status")
    message = failure_text(result)
    probed = f"https://[{EXTRA_ADDRESS}]:{PORT}" in message
    rejected = "is not assigned to this host" in message or "pulp_server_ipv6 '" in message
    finish(tl, probed and not rejected and identity["ipv6"] not in message,
           f"{EXTRA_ADDRESS} on {interface} passed validation and replaced the OIM IPv6",
           "The explicit IPv6 was rejected or not used",
           {"rc": result["rc"], "Message": message[:200]})
    assert not result["success"], "the health check cannot pass before Pulp is redeployed"
    assert probed, f"the explicit address is not the one probed: {message[:400]}"
    assert not rejected, f"the explicit address was rejected: {message[:400]}"
    assert f"[{identity['ipv6']}]" not in message, "the OIM IPv6 was probed instead"


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(9)
def test_unbracketed_ipv6_url_is_rejected(host, identity):
    """TC-FVT-008: https://fd00::95/repo fails saying IPv6 literals must be bracketed."""
    tc = TC["endpoint_unbracketed_url"]
    tl = TestLogger(tc["title"], tc["id"])
    config = tracked_files()["config"]
    text = read_file(host, config)
    changed, count = URL_LINE.subn(r'\1"https://fd00::95/repo/"', text)
    assert count, "the configuration has no repository url"
    write_file(host, config, changed)
    result = run_repo_manager(host, "precheck")
    message = failure_text(result)
    finish(tl, not result["success"] and "must be bracketed" in message,
           "The URL was rejected as unbracketed", "The unbracketed URL was accepted",
           {"rc": result["rc"], "Name": identity["name"]})
    fails_with(result, "IPv6 literals in URLs must be bracketed")


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(10)
def test_ipv6_registry_keeps_its_brackets_in_host(host, identity):
    """TC-FVT-008: base_url https://[fd00::95] with port 443 gives host [fd00::95]:443."""
    tc = TC["endpoint_ipv6_registry_host"]
    tl = TestLogger(tc["title"], tc["id"])
    config = tracked_files()["config"]
    text = read_file(host, config)
    assert "\nregistries:\n" in text, "the sample configuration has no registries key"
    block = ('\nregistries:\n  private_registry:\n    base_url: "https://[fd00::95]"\n'
             "    port: 443\n    auth:\n      type: none\n")
    write_file(host, config, text.replace("\nregistries:\n", block, 1))
    document = regenerate(host)
    registry = (document.get("registries") or {}).get("private_registry", {})
    finish(tl, registry.get("host") == "[fd00::95]:443", "host is [fd00::95]:443",
           "The brackets were lost", {"Registry": registry, "Name": identity["name"]})
    assert registry.get("host") == "[fd00::95]:443", registry


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(11)
def test_new_name_is_accepted_without_a_warning(host, identity):
    """TC-FVT-014: pulp_server_ipv4 passes and no deprecation is printed."""
    tc = TC["endpoint_new_name_accepted"]
    tl = TestLogger(tc["title"], tc["id"])
    set_endpoint_config(host, pulp_server_ipv4=identity["ipv4"])
    result = run_repo_manager(host, "precheck")
    warned = DEPRECATION in result["text"]
    finish(tl, result["success"] and not warned, "pulp_server_ipv4 accepted without a warning",
           "The new name failed or a deprecation was printed", {"rc": result["rc"]})
    assert result["success"], tail(result["output"])
    assert not warned, "the deprecation warning of pulp_server_ip was printed"


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(12)
def test_old_name_is_accepted_with_a_deprecation_warning(host, identity):
    """TC-FVT-014: pulp_server_ip passes and the warning names pulp_server_ipv4."""
    tc = TC["endpoint_old_name_warns"]
    tl = TestLogger(tc["title"], tc["id"])
    set_endpoint_config(host, pulp_server_ip=identity["ipv4"])
    result = run_repo_manager(host, "precheck")
    warned = DEPRECATION in result["text"] and "Rename it to pulp_server_ipv4" in result["text"]
    finish(tl, result["success"] and warned,
           "pulp_server_ip accepted with a warning naming the new field",
           "The old name failed or the warning is missing", {"rc": result["rc"]})
    assert result["success"], tail(result["output"])
    assert warned, "no deprecation warning naming pulp_server_ipv4"


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(13)
def test_both_names_with_different_values_fail(host, identity):
    """TC-FVT-015: pulp_server_ip and pulp_server_ipv4 with different values name both."""
    tc = TC["endpoint_both_names_fail"]
    tl = TestLogger(tc["title"], tc["id"])
    set_endpoint_config(host, pulp_server_ip=identity["ipv4"], pulp_server_ipv4="10.0.0.9")
    result = run_repo_manager(host, "precheck")
    finish(tl, not result["success"], "The run failed naming both fields",
           "Different values were accepted", {"rc": result["rc"]})
    fails_with(result, "pulp_server_ip", "pulp_server_ipv4")


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(14)
def test_url_form_changes_on_rerun_and_every_url_answers(host, identity):
    """TC-FVT-017: IP-based URLs are replaced and every published URL answers HTTP 200."""
    tc = TC["endpoint_url_form_changes"]
    tl = TestLogger(tc["title"], tc["id"])
    status = tracked_files()["status"]
    old = read_file(host, status)
    assert f"https://{identity['name']}:" in old, "repo_status.yml holds no hostname URL"
    write_file(host, status, old.replace(f"https://{identity['name']}:",
                                         f"https://{identity['ipv4']}:"))
    document = regenerate(host)
    urls = sorted(set(status_urls(document["repositories"])))
    prefix = f"https://{identity['name']}:{PORT}/"
    wrong = [url for url in urls if not url.startswith(prefix)]
    ca_file = document["repo_manager"]["certificates"]["server_crt"]
    answers = {url: http_status(host, url, ca_file) for url in urls}
    not_ok = {url: code for url, code in answers.items() if code != "200"}
    finish(tl, urls and not wrong and not not_ok,
           f"{len(urls)} URLs are hostname-based and answer 200",
           "A URL kept the IP form or does not answer 200",
           {"Wrong": wrong[:3], "Not 200": dict(list(not_ok.items())[:3])})
    assert urls and not wrong, wrong[:3]
    assert not not_ok, dict(list(not_ok.items())[:3])
