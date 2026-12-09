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
Discovery — Non-Functional Resilience Tests (fault injection).

TC-NFT-002  Invalid input fails before any connection; a failed run publishes
            no complete-looking mapping and writes a failed status.
TC-NFT-008  A failed inventory page, report write or link update never
            publishes a partial mapping or moves the canonical link.

The real task files run on localhost with the fault injected, so no console
is required.
"""

# pylint: disable=redefined-outer-name,unused-argument,too-many-arguments,too-many-positional-arguments

import importlib.util
import os
import sys
from unittest import mock

import pytest
import requests

from library.functions import TestLogger
from library.functions.nft_func import (
    CONSOLES,
    GUARD_TASK,
    MODULES,
    guarded,
    output_of,
    pipeline_tail,
    run_tasks,
    snapshot,
    status_of,
    verify,
)
from library.vars import TEST_CASES as TC


def _mapping_state(outputs):
    """Everything except the status file, so a failed run is proven to have changed nothing else."""
    return {k: v for k, v in snapshot(outputs["out"]).items() if k != "discovery_status.yml"}


# ─── TC-NFT-002: failure before connection and failed status ──────────────────


@pytest.mark.nft
@pytest.mark.resilience
@pytest.mark.order(70101)
@pytest.mark.parametrize("mechanism,label,other,ip_var", CONSOLES)
@pytest.mark.parametrize("address", ["", "not-an-ip", "999.1.1.1", "127.0.0.1"])
def test_invalid_input_fails_before_any_connection(
    tmp_path, mechanism, label, other, ip_var, address
):
    """Require an unusable console address to fail before any connection."""
    tc = TC["invalid_input_before_connection"]
    tl = TestLogger(tc["title"], tc["id"])
    play_vars = {
        "discovery_console_ip": address,
        "discovery_console_label": label,
        "discovery_console_ip_var": ip_var,
        "discovery_mechanism": mechanism,
    }
    result = run_tasks(tmp_path, play_vars, GUARD_TASK)
    text = output_of(result)
    verify(
        tl,
        result.returncode != 0
        and "Probe discovery console HTTPS port" not in text
        and label in text
        and ip_var in text,
        f"{label} address {address!r} rejected before any connection, naming {ip_var}.",
        f"{label} address {address!r}: rc={result.returncode}, probe reached="
        f"{'Probe discovery console HTTPS port' in text}, named console/key="
        f"{label in text and ip_var in text}",
    )


@pytest.mark.nft
@pytest.mark.resilience
@pytest.mark.order(70102)
@pytest.mark.parametrize("mechanism,label,other,ip_var", CONSOLES)
def test_unreachable_console_fails_and_publishes_nothing(outputs, mechanism, label, other, ip_var):
    """Require an unreachable console to fail and leave every mapping unchanged."""
    tc = TC["unreachable_console_publishes_nothing"]
    tl = TestLogger(tc["title"], tc["id"])
    tasks, play_vars = guarded(GUARD_TASK, outputs, mechanism, label)
    play_vars.update(
        {
            "discovery_console_ip": "192.0.2.1",
            "discovery_console_ip_var": ip_var,
            "discovery_ome_connect_timeout": 1,
            "discovery_ome_connectivity_timeout": 3,
        }
    )
    before = _mapping_state(outputs)
    result = run_tasks(outputs["dir"], play_vars, tasks)
    status = status_of(outputs)
    verify(
        tl,
        result.returncode != 0
        and f"{label} endpoint connectivity check failed" in output_of(result)
        and status["overall_status"] == "failed"
        and status["discovery_mechanism"] == mechanism
        and _mapping_state(outputs) == before,
        f"Unreachable {label}: run failed naming the console, status failed, no mapping changed.",
        f"Unreachable {label}: rc={result.returncode}, status={status.get('overall_status')}, "
        f"mechanism={status.get('discovery_mechanism')}, "
        f"mapping unchanged={_mapping_state(outputs) == before}",
    )


# ─── TC-NFT-008: complete inventory and link integrity under fault ────────────


def _load_inventory_module():
    spec = importlib.util.spec_from_file_location(
        "ome_server_inventory_nft", str(MODULES / "ome_server_inventory.py")
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["ome_server_inventory_nft"] = module
    spec.loader.exec_module(module)
    return module


def _page(status, count=3, items=None):
    response = mock.MagicMock()
    response.status_code = status
    response.json.return_value = {"@odata.count": count, "value": items or []}
    return response


@pytest.fixture(name="no_backoff")
def fixture_no_backoff():
    """Skip the retry sleeps of the inventory client."""
    module = _load_inventory_module()
    with mock.patch.object(module.time, "sleep"):
        yield module


@pytest.mark.nft
@pytest.mark.resilience
@pytest.mark.order(70103)
@pytest.mark.parametrize("status_code", [401, 503])
@pytest.mark.parametrize("mechanism,label,other,ip_var", CONSOLES)
def test_failed_later_page_publishes_no_partial_inventory(
    no_backoff, mechanism, label, other, ip_var, status_code
):
    """Require a failed inventory page to return no partial inventory."""
    tc = TC["failed_page_no_partial_inventory"]
    tl = TestLogger(tc["title"], tc["id"])
    client = no_backoff.OMEClient(
        "10.0.0.5", "admin", "secret", page_size=2, discovery_mechanism=mechanism
    )
    client.session = mock.MagicMock()
    client.session.request.side_effect = [
        _page(200, 3, [{"Id": 1}, {"Id": 2}]),
        _page(status_code),
        _page(status_code),
        _page(status_code),
    ]
    returned = None
    error = None
    try:
        returned = client.get_paginated("https://10.0.0.5/api/v1/DeviceService/Devices")
    except requests.exceptions.HTTPError as exc:
        error = exc
    verify(
        tl,
        returned is None
        and error is not None
        and label in str(error)
        and str(status_code) in str(error),
        f"{label} page 2 HTTP {status_code}: collection failed naming the console, "
        "no partial inventory.",
        f"{label} page 2 HTTP {status_code}: returned={returned!r}, error={error!r}",
    )


@pytest.mark.nft
@pytest.mark.resilience
@pytest.mark.order(70104)
@pytest.mark.parametrize("mechanism,label,other,ip_var", CONSOLES)
def test_inventory_failure_keeps_the_link_and_writes_a_failed_status(
    outputs, mechanism, label, other, ip_var
):
    """Require an inventory failure to keep the canonical link and write a failed status."""
    tc = TC["inventory_failure_keeps_link"]
    tl = TestLogger(tc["title"], tc["id"])
    tail = pipeline_tail("Collect server inventory from the discovery console")
    tail[0] = {
        "name": tail[0]["name"],
        "ansible.builtin.fail": {"msg": f"{label} returned HTTP 503 on page 2"},
    }
    tasks, play_vars = guarded(tail, outputs, mechanism, label)
    before = _mapping_state(outputs)
    result = run_tasks(outputs["dir"], play_vars, tasks)
    status = status_of(outputs)
    verify(
        tl,
        result.returncode != 0
        and status["overall_status"] == "failed"
        and os.readlink(outputs["link"]) == str(outputs["previous"])
        and _mapping_state(outputs) == before,
        f"{label} inventory failure: failed status, link on the prior mapping, no mapping changed.",
        f"{label} inventory failure: rc={result.returncode}, "
        f"status={status.get('overall_status')}, "
        f"link={os.readlink(outputs['link'])}",
    )


@pytest.mark.nft
@pytest.mark.resilience
@pytest.mark.order(70105)
@pytest.mark.parametrize("mechanism,label,other,ip_var", CONSOLES)
def test_report_write_failure_keeps_the_link_and_writes_a_failed_status(
    outputs, mechanism, label, other, ip_var
):
    """Require a report write failure to keep the canonical link and write a failed status."""
    tc = TC["report_failure_keeps_link"]
    tl = TestLogger(tc["title"], tc["id"])
    tail = pipeline_tail("Generate BMC discovery report")
    tail[0] = {"name": tail[0]["name"], "ansible.builtin.fail": {"msg": "report write failed"}}
    tasks, play_vars = guarded(tail, outputs, mechanism, label)
    before = _mapping_state(outputs)
    result = run_tasks(outputs["dir"], play_vars, tasks)
    status = status_of(outputs)
    verify(
        tl,
        result.returncode != 0
        and status["overall_status"] == "failed"
        and status["failed_task"] == "Generate BMC discovery report"
        and os.readlink(outputs["link"]) == str(outputs["previous"])
        and _mapping_state(outputs) == before,
        f"{label} report failure: failed status, link still on the prior mapping.",
        f"{label} report failure: rc={result.returncode}, status={status.get('overall_status')}, "
        f"failed_task={status.get('failed_task')}, link={os.readlink(outputs['link'])}",
    )


@pytest.mark.nft
@pytest.mark.resilience
@pytest.mark.order(70106)
@pytest.mark.parametrize("mechanism,label,other,ip_var", CONSOLES)
def test_link_update_failure_writes_a_failed_status_never_success(
    outputs, mechanism, label, other, ip_var
):
    """Require a failed link replacement to write a failed status, never success."""
    tc = TC["link_update_failure_status"]
    tl = TestLogger(tc["title"], tc["id"])
    tail = pipeline_tail("Publish the canonical PXE mapping link")
    tasks, play_vars = guarded(tail, outputs, mechanism, label)
    shim_dir = outputs["dir"] / "shim"
    shim_dir.mkdir()
    shim = shim_dir / "mv"
    shim.write_text("#!/bin/sh\necho simulated rename failure >&2\nexit 1\n", encoding="utf-8")
    shim.chmod(0o755)
    result = run_tasks(outputs["dir"], play_vars, tasks, path_prefix=str(shim_dir))
    status = status_of(outputs)
    verify(
        tl,
        result.returncode != 0
        and status["overall_status"] == "failed"
        and os.readlink(outputs["link"]) == str(outputs["previous"])
        and not any(p.name.endswith(".new") for p in outputs["out"].iterdir()),
        f"{label} link failure: failed status, link on the prior mapping, no temporary link left.",
        f"{label} link failure: rc={result.returncode}, status={status.get('overall_status')}, "
        f"link={os.readlink(outputs['link'])}",
    )
