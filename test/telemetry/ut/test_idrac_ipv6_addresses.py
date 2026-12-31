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

"""Unit tests for the iDRAC BMC address helpers and modules.

ER-TELE-001-telemetry-dual-stack-endpoints-idrac-source:
    TC-UT-002  per-source address handling (validation, canonical form, brackets)
    TC-UT-003  iDRAC address selection (IPv6 first, IPv4 fallback, missing column)
    NFR-2      invalid input fails before any change and names the field, the
               value and the check
"""

import importlib.util
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
PLUGINS = REPO_ROOT / "src/telemetry/plugins"


def _load(name, path):
    """Import a production file by path under the name Ansible gives it."""
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


bmc = _load("ansible.module_utils.bmc_address", PLUGINS / "module_utils/bmc_address.py")
update_entry = _load("update_bmc_group_entry", PLUGINS / "modules/update_bmc_group_entry.py")
parse_module = _load("parse_bmc_group_data", PLUGINS / "modules/parse_bmc_group_data.py")

LEGACY_CSV = (
    "BMC_IP,GROUP_NAME,PARENT\n"
    "# comment line\n"
    "10.0.0.1,grp0,\n"
    "\n"
    "10.0.0.2,grp1,SVC1\n"
    "10.0.0.3,grp1\n"
    "BMC_IP,GROUP_NAME,PARENT\n"
    "10.0.0.4,grp2,SVC2\n"
)


def _legacy_bmc_ips_dict(text):
    """Python port of the positional Jinja parser removed from prepare_bmc_inventory.yml."""
    result = {"MGMT_node": []}
    for line in text.split("\n")[1:]:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = line.split(",")
        if len(parts) >= 3 and parts[0].strip() and parts[0].strip() != "BMC_IP":
            parent = parts[2].strip()
            result.setdefault(parent or "MGMT_node", []).append(parts[0].strip())
    return result


def _select(text, **kwargs):
    _, entries, invalid = bmc.parse_bmc_entries(text)
    return bmc.select_bmc_addresses(entries, **kwargs), invalid


@pytest.mark.parametrize(
    "value",
    [
        "fe80::1",
        "fe80::1%eth0",
        "::1",
        "ff02::1",
        "::",
        "::ffff:10.0.0.1",
        "fec0::1",
        "fe00::1",
        "100::1",
        "64:ff9b::1",
        "10.0.0.1",
        "2001:db8::zz",
        "",
    ],
)
def test_ipv6_rejects_unusable_classes(value):
    """Only 2000::/3 and fc00::/7 pass; every other range, zone IDs and junk are rejected."""
    assert bmc.canonical_ipv6(value) is None


@pytest.mark.parametrize("value", ["2001:db8::1", "fd00:10:43:1::12", "2a00::1", "fc00::1"])
def test_ipv6_accepts_global_and_unique_local(value):
    """Global unicast (2000::/3) and unique-local (fc00::/7) addresses are accepted."""
    assert bmc.canonical_ipv6(value) == value


@pytest.mark.parametrize(
    "value",
    ["127.0.0.1", "0.0.0.0", "169.254.1.1", "224.0.0.1", "255.255.255.255", "250.1.1.1", "localhost"],
)
def test_ipv4_column_rejects_unusable_addresses(value):
    """Loopback, unspecified, link-local, multicast, reserved and broadcast are never BMC addresses."""
    assert bmc.normalize_primary_address(value) is None


@pytest.mark.parametrize("value", ["10.0.0.1", "192.0.2.104", "172.16.5.9", "idrac-01.example.com"])
def test_ipv4_column_keeps_accepting_previous_values(value):
    """Private and documentation IPv4 addresses and hostnames keep working as in earlier releases."""
    assert bmc.normalize_primary_address(value) == value


def test_ipv6_canonical_form_and_url_brackets():
    """IPv6 is stored lowercase compressed; URLs bracket IPv6 only."""
    assert bmc.canonical_ipv6("2001:DB8:0::5") == "2001:db8::5"
    assert bmc.canonical_ipv6("[2001:db8::5]") == "2001:db8::5"
    assert bmc.format_url_host("2001:db8::5") == "[2001:db8::5]"
    assert bmc.format_url_host("[2001:db8::5]") == "[2001:db8::5]"
    assert bmc.format_url_host("10.0.0.1") == "10.0.0.1"
    assert bmc.format_url_host("idrac-01.example.com") == "idrac-01.example.com"


def test_ipv4_only_file_matches_previous_release():
    """A legacy 3-column file selects exactly what the positional parser produced (F-6)."""
    selection, invalid = _select(LEGACY_CSV, evaluate_ipv6=True, cluster_ipv6_capable=True)
    assert selection["bmc_ips_dict"] == _legacy_bmc_ips_dict(LEGACY_CSV)
    assert not invalid and not selection["unselected"]
    assert bmc.parent_tags_from_text(LEGACY_CSV) == ["SVC1", "SVC2"]


def test_column_order_and_bmc_ipv4_alias_do_not_matter():
    """BMC_IPV4 is accepted for BMC_IP and columns are matched by name."""
    text = "PARENT,BMC_IPV6,GROUP_NAME,BMC_IPV4\nSVC1,,grp1,10.0.0.2\n,,grp0,10.0.0.1\n"
    selection, _ = _select(text)
    assert selection["bmc_ips_dict"] == {"MGMT_node": ["10.0.0.1"], "SVC1": ["10.0.0.2"]}


def test_missing_required_column_names_the_column():
    """A header without GROUP_NAME fails before any change and names the column."""
    with pytest.raises(ValueError, match="GROUP_NAME"):
        bmc.parse_bmc_entries("BMC_IP,PARENT\n10.0.0.1,\n")


def test_invalid_address_is_reported_with_line_column_and_value():
    """The parser reports each invalid address with its line, column and value, and stores none."""
    text = "BMC_IP,GROUP_NAME,PARENT,BMC_IPV6\n10.0.0.1,grp0,,fe80::1\n"
    selection, invalid = _select(
        text, evaluate_ipv6=True, cluster_ipv6_capable=True, ipv6_reachable=["fe80::1"]
    )
    assert invalid == [
        {"line": 2, "column": "BMC_IPV6", "value": "fe80::1", "reason": bmc.REASON_INVALID_ADDRESS}
    ]
    assert selection["bmc_ips_dict"] == {"MGMT_node": ["10.0.0.1"]}


class _Done(Exception):
    """Raised by the fake module to stop main() the way exit_json and fail_json do."""

    def __init__(self, failed, result):
        super().__init__(result)
        self.failed = failed
        self.result = result


class _FakeAnsibleModule:  # pylint: disable=too-few-public-methods
    params = {}

    def __init__(self, argument_spec, **_kwargs):
        self.params = {
            name: spec.get("default") for name, spec in argument_spec.items()
        } | type(self).params
        self.warnings = []

    def warn(self, message):
        """Record a warning the way AnsibleModule.warn does."""
        self.warnings.append(message)

    def exit_json(self, **kwargs):
        """Stop with a successful result."""
        raise _Done(False, kwargs)

    def fail_json(self, **kwargs):
        """Stop with a failed result."""
        raise _Done(True, kwargs)


def _run_parse_module(monkeypatch, tmp_path, text, **params):
    path = tmp_path / "bmc_group_data.csv"
    path.write_text(text, encoding="utf-8")
    fake = type("FakeAnsibleModule", (_FakeAnsibleModule,), {"params": {"csv_path": str(path), **params}})
    monkeypatch.setattr(parse_module, "AnsibleModule", fake)
    with pytest.raises(_Done) as outcome:
        parse_module.main()
    return outcome.value


def test_invalid_address_fails_before_any_selection(monkeypatch, tmp_path):
    """A typo in BMC_IPV6 fails the module and names the line, column, value and check."""
    text = "BMC_IP,GROUP_NAME,PARENT,BMC_IPV6\n10.0.0.1,grp0,,fe80::1\n"
    done = _run_parse_module(monkeypatch, tmp_path, text, evaluate_ipv6=True)
    assert done.failed
    message = done.result["msg"]
    assert "line 2 BMC_IPV6='fe80::1'" in message and "2000::/3" in message
    assert done.result["invalid_entries"][0]["reason"] == bmc.REASON_INVALID_ADDRESS
    assert "bmc_ips_dict" not in done.result


def test_every_invalid_address_is_listed_in_the_failure(monkeypatch, tmp_path):
    """All invalid values are reported at once, for the IPv4 and the IPv6 column."""
    text = (
        "BMC_IPV4,GROUP_NAME,PARENT,BMC_IPV6\n"
        "bad_host!,grp0,,2001:db8::1\n"
        "10.0.0.2,grp1,,2001:db8::zz\n"
        "10.0.0.3,grp1,,\n"
    )
    done = _run_parse_module(monkeypatch, tmp_path, text)
    assert done.failed
    message = done.result["msg"]
    assert "line 2 BMC_IPV4='bad_host!'" in message and "usable IPv4 address" in message
    assert "line 3 BMC_IPV6='2001:db8::zz'" in message
    assert [item["line"] for item in done.result["invalid_entries"]] == [2, 3]


def test_valid_file_is_parsed_without_warnings(monkeypatch, tmp_path):
    """A valid dual-stack file exits successfully and returns the selection."""
    text = "BMC_IP,GROUP_NAME,PARENT,BMC_IPV6\n10.0.0.1,grp0,,2001:DB8::1\n10.0.0.2,grp0,,\n"
    done = _run_parse_module(
        monkeypatch,
        tmp_path,
        text,
        evaluate_ipv6=True,
        cluster_ipv6_capable=True,
        ipv6_reachable=["2001:db8::1"],
    )
    assert not done.failed
    assert done.result["bmc_ips_dict"] == {"MGMT_node": ["2001:db8::1", "10.0.0.2"]}
    assert done.result["ipv6_candidates"] == ["2001:db8::1"]
    assert "invalid_entries" not in done.result


def test_legacy_file_and_missing_file_through_the_module(monkeypatch, tmp_path):
    """An IPv4-only file keeps the previous result; a missing file or column fails."""
    done = _run_parse_module(monkeypatch, tmp_path, LEGACY_CSV)
    assert not done.failed
    assert done.result["bmc_ips_dict"] == _legacy_bmc_ips_dict(LEGACY_CSV)
    assert done.result["parent_tags"] == ["SVC1", "SVC2"]
    bad_header = _run_parse_module(monkeypatch, tmp_path, "BMC_IP,PARENT\n10.0.0.1,\n")
    assert bad_header.failed and "GROUP_NAME" in bad_header.result["msg"]
    missing = tmp_path / "absent.csv"
    fake = type("FakeAnsibleModule", (_FakeAnsibleModule,), {"params": {"csv_path": str(missing)}})
    monkeypatch.setattr(parse_module, "AnsibleModule", fake)
    with pytest.raises(_Done) as outcome:
        parse_module.main()
    assert outcome.value.failed and "not found" in outcome.value.result["msg"]


DUAL_CSV = (
    "BMC_IP,GROUP_NAME,PARENT,BMC_IPV6\n"
    "10.0.0.1,grp0,,2001:db8::1\n"
    ",grp1,SVC1,2001:db8::2\n"
    "10.0.0.3,grp1,SVC1,\n"
)


@pytest.mark.parametrize(
    "kwargs, expected, reason",
    [
        (
            {
                "evaluate_ipv6": True,
                "cluster_ipv6_capable": True,
                "ipv6_reachable": ["2001:db8::1"],
            },
            "2001:db8::1",
            "",
        ),
        (
            {"evaluate_ipv6": True, "cluster_ipv6_capable": False},
            "10.0.0.1",
            bmc.REASON_CLUSTER_NOT_IPV6,
        ),
        (
            {"evaluate_ipv6": True, "cluster_ipv6_capable": True, "ipv6_reachable": []},
            "10.0.0.1",
            bmc.REASON_IPV6_UNREACHABLE,
        ),
        (
            {
                "evaluate_ipv6": True,
                "cluster_ipv6_capable": True,
                "ipv6_reachable": ["2001:db8::1"],
                "ipv6_validation_failed": ["2001:DB8::1"],
            },
            "10.0.0.1",
            bmc.REASON_IPV6_VALIDATION_FAILED,
        ),
        ({}, "10.0.0.1", bmc.REASON_IPV6_NOT_EVALUATED),
    ],
)
def test_dual_stack_bmc_uses_one_address(kwargs, expected, reason):
    """F-1 and F-4: IPv6 first, otherwise IPv4 with the reason; never both addresses."""
    selection, _ = _select(DUAL_CSV, **kwargs)
    record = selection["selection"][0]
    assert (record["selected"], record["reason"]) == (expected, reason)
    stored = [ip for ips in selection["bmc_ips_dict"].values() for ip in ips]
    assert stored.count("10.0.0.1") + stored.count("2001:db8::1") == 1


def test_ipv6_only_bmc_and_ipv4_only_bmc():
    """F-2, F-3, F-5: IPv6-only is used when reachable, else reported unselected."""
    reachable, _ = _select(
        DUAL_CSV, evaluate_ipv6=True, cluster_ipv6_capable=True, ipv6_reachable=["2001:db8::2"]
    )
    assert reachable["bmc_ips_dict"]["SVC1"] == ["2001:db8::2", "10.0.0.3"]
    blocked, _ = _select(DUAL_CSV, evaluate_ipv6=True, cluster_ipv6_capable=False)
    assert blocked["bmc_ips_dict"]["SVC1"] == ["10.0.0.3"]
    assert [(u["ipv6"], u["reason"]) for u in blocked["unselected"]] == [
        ("2001:db8::2", bmc.REASON_CLUSTER_NOT_IPV6)
    ]
    assert bmc.parent_tags_from_text(DUAL_CSV) == ["SVC1"]


def test_unreachable_ipv6_only_bmc_is_unselected_with_the_reason():
    """An IPv6-only BMC on an IPv6-capable cluster is not stored when no pod reaches it."""
    selection, _ = _select(
        DUAL_CSV, evaluate_ipv6=True, cluster_ipv6_capable=True, ipv6_reachable=["2001:db8::1"]
    )
    assert selection["bmc_ips_dict"]["SVC1"] == ["10.0.0.3"]
    assert [(u["ipv6"], u["selected"], u["reason"]) for u in selection["unselected"]] == [
        ("2001:db8::2", "", bmc.REASON_IPV6_UNREACHABLE)
    ]


DUAL_ROW = {
    "10.0.0.1": {
        "BMC_IP": "10.0.0.1",
        "GROUP_NAME": "grp",
        "PARENT": "TAG1",
        "BMC_IPV6": "2001:db8::1",
    }
}


def _result():
    return {"deleted": [], "added": [], "changed": False, "invalid_creds": [],
            "unreachable_bmc": [], "redfish_disabled": []}


@pytest.mark.parametrize("address", ["10.0.0.1", "2001:db8::1", "2001:DB8:0::1", "[2001:db8::1]"])
def test_delete_finds_a_dual_stack_row_by_either_address(address):
    """Deleting a BMC by its IPv4 or its IPv6 address removes the one row."""
    entries = {key: dict(row) for key, row in DUAL_ROW.items()}
    result = _result()
    update_entry.delete_bmc_entries([{"bmc_ip": address}], entries, result)
    assert entries == {} and result["deleted"] == [address] and result["changed"]


def test_delete_ignores_an_unknown_address():
    """An address that is in no column deletes nothing."""
    entries = {key: dict(row) for key, row in DUAL_ROW.items()}
    result = _result()
    update_entry.delete_bmc_entries([{"bmc_ip": "2001:db8::9"}, {"bmc_ip": "10.0.0.9"}], entries, result)
    assert len(entries) == 1 and result["deleted"] == [] and not result["changed"]


def test_add_skips_an_address_already_in_either_column(monkeypatch):
    """Adding the IPv6 address of an existing dual-stack row does not create a second row."""
    monkeypatch.setattr(update_entry, "is_bmc_reachable_or_auth", lambda *_args: (True, 200))
    entries = {key: dict(row) for key, row in DUAL_ROW.items()}
    result = _result()
    nodes = [
        {"bmc_ip": "2001:db8::1", "group_name": "grp", "parent": "TAG1"},
        {"bmc_ip": "10.0.0.1", "group_name": "grp", "parent": "TAG1"},
    ]
    update_entry.add_bmc_entries(
        nodes, entries, {"username": "u", "password": "p"}, _FakeModule(), result,
        fieldnames=["BMC_IP", "GROUP_NAME", "PARENT", "BMC_IPV6"],
    )
    assert list(entries) == ["10.0.0.1"] and result["added"] == []
    _, parsed, _ = bmc.parse_bmc_entries(
        "BMC_IP,GROUP_NAME,PARENT,BMC_IPV6\n10.0.0.1,grp,TAG1,2001:db8::1\n"
    )
    selection = bmc.select_bmc_addresses(
        parsed, evaluate_ipv6=True, cluster_ipv6_capable=True, ipv6_reachable=["2001:db8::1"]
    )
    assert selection["bmc_ips_dict"] == {"MGMT_node": [], "TAG1": ["2001:db8::1"]}


def test_ipv4_only_rows_are_added_and_deleted_as_before(monkeypatch):
    """An IPv4-only file keeps the previous add and delete behaviour."""
    monkeypatch.setattr(update_entry, "is_bmc_reachable_or_auth", lambda *_args: (True, 200))
    entries = {"10.0.0.1": {"BMC_IP": "10.0.0.1", "GROUP_NAME": "grp0", "PARENT": ""}}
    result = _result()
    nodes = [{"bmc_ip": "10.0.0.1"}, {"bmc_ip": "10.0.0.2", "group_name": "grp1", "parent": "SVC1"}]
    update_entry.add_bmc_entries(nodes, entries, {"username": "u", "password": "p"}, _FakeModule(), result)
    assert result["added"] == ["10.0.0.2"]
    assert entries["10.0.0.2"] == {"BMC_IP": "10.0.0.2", "GROUP_NAME": "grp1", "PARENT": "SVC1"}
    update_entry.delete_bmc_entries([{"bmc_ip": "10.0.0.1"}, {"bmc_ip": "10.9.9.9"}], entries, result)
    assert result["deleted"] == ["10.0.0.1"] and list(entries) == ["10.0.0.2"]


class _FakeModule:  # pylint: disable=too-few-public-methods
    def __init__(self):
        self.warnings = []

    def warn(self, message):
        """Record a warning the way AnsibleModule.warn does."""
        self.warnings.append(message)


def _verify(nodes, answers, monkeypatch):
    calls = []

    def fake_check(ip, _user, _password, _module):
        calls.append(ip)
        return answers[ip]

    monkeypatch.setattr(update_entry, "is_bmc_reachable_or_auth", fake_check)
    result = {
        "invalid_creds": [],
        "unreachable_bmc": [],
        "redfish_disabled": [],
        "verified_bmc": [],
        "address_fallback": [],
    }
    update_entry.verify_bmc_entries(
        nodes, {"username": "u", "password": "p"}, _FakeModule(), result
    )
    return result, calls


def test_verify_falls_back_to_ipv4_when_ipv6_fails(monkeypatch):
    """The IPv4 address is verified only when the IPv6 address fails."""
    nodes = [
        {"bmc_ip": "2001:db8::1", "fallback_bmc_ip": "10.0.0.1"},
        {"bmc_ip": "2001:db8::2", "fallback_bmc_ip": "10.0.0.2"},
    ]
    answers = {"2001:db8::1": (False, 500), "10.0.0.1": (True, 200), "2001:db8::2": (True, 200)}
    result, calls = _verify(nodes, answers, monkeypatch)
    assert result["verified_bmc"] == ["10.0.0.1", "2001:db8::2"]
    assert result["address_fallback"] == [
        {"bmc_ip": "2001:db8::1", "fallback_bmc_ip": "10.0.0.1", "code": 500}
    ]
    assert "10.0.0.2" not in calls and not result["unreachable_bmc"]


def test_verify_reports_selected_address_when_both_fail(monkeypatch):
    """When both families fail, the selected address keeps its own failure category."""
    nodes = [{"bmc_ip": "2001:db8::1", "fallback_bmc_ip": "10.0.0.1"}, {"bmc_ip": "10.0.0.9"}]
    answers = {"2001:db8::1": (False, 401), "10.0.0.1": (False, 401), "10.0.0.9": (False, 404)}
    result, _ = _verify(nodes, answers, monkeypatch)
    assert result["invalid_creds"] == ["2001:db8::1"]
    assert result["redfish_disabled"] == ["10.0.0.9"]
    assert not result["verified_bmc"] and not result["address_fallback"]


