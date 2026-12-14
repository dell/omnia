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
Repo Manager Local Registry — create, use and remove a user registry (ER-REPO-001 FR-2.4).

ER test case TC-FVT-008 (the part that needs a real registry) and the user-registry checks of
the FVT suite, run against a registry the tests create themselves.

RM_FVT_LOCAL_REGISTRY_V001: The registry is created and answers over verified TLS
RM_FVT_LOCAL_REGISTRY_V002: An image is pushed and listed by name and by address
RM_FVT_LOCAL_REGISTRY_V003: Repo Manager accepts the registry by hostname and by bracketed IPv6
RM_FVT_LOCAL_REGISTRY_V004: The existing user-registry checks pass against it
RM_FVT_LOCAL_REGISTRY_V005: Pulp syncs the image from the registry (hostname and IPv6)
RM_FVT_LOCAL_REGISTRY_V006: Removing the registry leaves nothing behind

The registry is a container of the registry image that is already in the local store, on port
5444 with a TLS certificate that carries the OIM hostname, IPv4 and IPv6, and an image copied from
the local alpine image. Nothing is pulled from the network. The module saves repo_manager_config.yml
and repo_status.yml first and restores them afterwards. Run on a lab OIM with Pulp deployed.
"""

import pytest

from library.functions import (
    TestLogger,
    check_user_registry_base_url_valid,
    check_user_registry_duplicate_hosts,
    check_user_registry_https_cert_no_cn,
    check_user_registry_reachability,
    check_user_registry_section_exists,
    check_user_registry_tls_cert_paths,
    run_playbook,
)
from library.functions import local_registry_func as lr
from library.vars import TEST_CASES as TC


@pytest.fixture(scope="module", autouse=True)
def lab_state(host):
    """Create the registry and save the target state; remove both afterwards."""
    image = lr.registry_image(host)
    if not image or not lr.source_image_present(host):
        pytest.skip("the registry image and the alpine image must be in the local store")
    lr.save_state(host)
    lr.create_registry(host, lr.identity(host), image)
    yield
    lr.remove_registry(host)
    lr.restore_state(host)


@pytest.fixture(name="who")
def _who(host):
    """Return the OIM identity and reset the Repo Manager files before a test."""
    lr.reset_state(host)
    return lr.identity(host)


def authorities(who):
    """Return the registry authorities to test: hostname, IPv4 and, when declared, IPv6."""
    found = {"hostname": f"{who['name']}:{lr.PORT}", "ipv4": f"{who['ipv4']}:{lr.PORT}"}
    if who["ipv6"]:
        found["ipv6"] = f"[{who['ipv6']}]:{lr.PORT}"
    return found


def finish(tl, ok, passed, failed, fields):
    """Log a passed or failed result with its evidence fields."""
    if ok:
        tl.passed_fields(passed, fields)
    else:
        tl.failed_fields(failed, fields)


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(1)
def test_registry_is_created_and_answers_over_verified_tls(host, who):
    """The API answers 200 by name, IPv4 and IPv6, and refuses an untrusted client."""
    tc = TC["local_registry_created"]
    tl = TestLogger(tc["title"], tc["id"])
    statuses = {label: lr.get_status(host, authority)
                for label, authority in authorities(who).items()}
    families = {"IPv4": lr.get_status(host, authorities(who)["hostname"], family="-4")}
    if who["ipv6"]:
        families["IPv6"] = lr.get_status(host, authorities(who)["hostname"], family="-6")
    untrusted = lr.get_status(host, authorities(who)["hostname"], with_ca=False)
    ok = (set(statuses.values()) == {"200"} and set(families.values()) == {"200"}
          and untrusted != "200")
    finish(tl, ok, "The registry answers 200 by every form and refuses an untrusted client",
           "The registry did not answer as specified",
           {"By form": statuses, "By family": families, "Without the CA": untrusted})
    assert set(statuses.values()) == {"200"}, statuses
    assert set(families.values()) == {"200"}, families
    assert untrusted != "200", "an untrusted client was served"


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(2)
def test_image_is_pushed_and_listed_by_name_and_address(host, who):
    """Two tags of the local alpine image are pushed and listed by every authority."""
    tc = TC["local_registry_image"]
    tl = TestLogger(tc["title"], tc["id"])
    authority = authorities(who)["hostname"]
    for tag in lr.TAGS:
        lr.push_image(host, authority, tag)
    listed = {label: lr.get_json(host, other, f"/v2/{lr.REPOSITORY}/tags/list")["tags"]
              for label, other in authorities(who).items()}
    catalog = lr.get_json(host, authority, "/v2/_catalog")["repositories"]
    pushed = lr.digest(host, f"docker://{authority}/{lr.REPOSITORY}:1", lr.TRUST_DIR)
    source = lr.digest(host, f"containers-storage:{lr.SOURCE_IMAGE}")
    ok = (all(sorted(tags) == sorted(lr.TAGS) for tags in listed.values())
          and lr.REPOSITORY in catalog and pushed.startswith("sha256:") and bool(source))
    finish(tl, ok, "Both tags are listed by every authority and the manifest digest is readable",
           "The pushed image is missing or unreadable",
           {"Tags": listed, "Catalog": catalog, "Digest": pushed})
    assert all(sorted(tags) == sorted(lr.TAGS) for tags in listed.values()), listed
    assert lr.REPOSITORY in catalog, catalog
    assert pushed.startswith("sha256:"), pushed


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(3)
def test_repo_manager_accepts_the_registry_by_hostname_and_ipv6(host, who):
    """The precheck passes and repo_status.yml keeps the brackets of an IPv6 registry host."""
    tc = TC["local_registry_configured"]
    tl = TestLogger(tc["title"], tc["id"])
    lr.configure_registries(host, who)
    precheck = run_playbook(tag="precheck")
    status = run_playbook(tag="status")
    registries = lr.read_status_registries(host) if status["success"] else {}
    hosts = {key: value.get("host") for key, value in registries.items()}
    expected = {lr.CONFIG_KEYS["hostname"]: f"{who['name']}:{lr.PORT}"}
    if who["ipv6"]:
        expected[lr.CONFIG_KEYS["ipv6"]] = f"[{who['ipv6']}]:{lr.PORT}"
    ok = precheck["success"] and status["success"] and hosts == expected
    finish(tl, ok, "The precheck passed and repo_status.yml shows the derived hosts",
           "The registry was rejected or its host was derived wrongly",
           {"Hosts": hosts, "Expected": expected})
    assert precheck["success"], "the precheck rejected the registries section"
    assert status["success"], "the status playbook failed with the registries section"
    assert hosts == expected, (hosts, expected)


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(4)
def test_existing_user_registry_checks_pass_against_the_registry(host, who):
    """The reachability, certificate, URL, TLS-path and duplicate checks all pass."""
    tc = TC["local_registry_checks"]
    tl = TestLogger(tc["title"], tc["id"])
    lr.configure_registries(host, who)
    checks = {
        "section": check_user_registry_section_exists,
        "base_url": check_user_registry_base_url_valid,
        "reachable": check_user_registry_reachability,
        "tls paths": check_user_registry_tls_cert_paths,
        "no duplicate hosts": check_user_registry_duplicate_hosts,
        "certificate CN/SAN": check_user_registry_https_cert_no_cn,
    }
    results = {name: check(host) for name, check in checks.items()}
    failed = {name: result["details"] for name, result in results.items() if not result["success"]}
    finish(tl, not failed, f"{len(checks)} existing checks pass", "A user-registry check failed",
           {"Failed": failed or "none", "Name": who["name"]})
    assert not failed, failed


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(5)
@pytest.mark.parametrize("form", ["hostname", "ipv6"])
def test_pulp_syncs_the_image_from_the_registry(host, who, form):
    """Pulp syncs both tags from the registry and no remote or repository is left."""
    tc = TC["local_registry_sync"]
    tl = TestLogger(f"{tc['title']} ({form})", tc["id"])
    if form == "ipv6" and not who["ipv6"]:
        message = "no SYSTEM_ADMIN_NIC_IPV6 on the target"
        tl.skipped(message)
        pytest.skip(message)
    authority = authorities(who)[form]
    counts = lr.pulp_sync(host, form, f"https://{authority}")
    left = lr.leftover_pulp_objects(host)
    ok = counts.get("container.tag") == len(lr.TAGS) and counts.get("container.manifest", 0) >= 1 \
        and not left
    finish(tl, ok, f"Pulp synced {counts} from {authority}",
           "The sync did not bring both tags or left objects behind",
           {"Added": counts, "Left": left or "none"})
    assert counts.get("container.tag") == len(lr.TAGS), counts
    assert counts.get("container.manifest", 0) >= 1, counts
    assert not left, left


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.order(6)
def test_removing_the_registry_leaves_nothing_behind(host, who):
    """The container, its directory and its listener are gone after the removal."""
    tc = TC["local_registry_removed"]
    tl = TestLogger(tc["title"], tc["id"])
    lr.remove_registry(host)
    gone = lr.registry_removed(host)
    status = lr.get_status(host, authorities(who)["hostname"], with_ca=False)
    finish(tl, gone and status != "200", "Container and directory removed, the port is closed",
           "The registry or its data is still there", {"Removed": gone, "Status": status})
    assert gone, "the container or its directory still exists"
    assert status != "200", "the registry still answers"
