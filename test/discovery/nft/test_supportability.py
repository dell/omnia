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
Discovery — Non-Functional Supportability Tests.

TC-NFT-006  Task names, failure messages, log lines and the status name the
            selected console, so an operator can tell which one failed.

The real task files run on localhost, so no console is required.
"""

# pylint: disable=redefined-outer-name,unused-argument,too-many-arguments,too-many-positional-arguments

import importlib.util
import logging
import sys
from unittest import mock

import pytest

from library.functions import TestLogger
from library.functions.nft_func import (
    CONSOLES,
    GUARD_TASK,
    MODULES,
    guarded,
    main_block,
    output_of,
    pipeline_tail,
    run_tasks,
    status_of,
    verify,
)
from library.vars import TEST_CASES as TC


@pytest.mark.nft
@pytest.mark.supportability
@pytest.mark.order(70110)
def test_pipeline_task_names_use_the_selected_console_label():
    """Require the pipeline play name to use the selected console label."""
    tc = TC["pipeline_names_console"]
    tl = TestLogger(tc["title"], tc["id"])
    name = main_block()["name"]
    verify(
        tl,
        "discovery_console_label" in name,
        f"Pipeline play name is resolved per console: {name!r}.",
        f"Pipeline play name is fixed and does not name the console: {name!r}",
    )


@pytest.mark.nft
@pytest.mark.supportability
@pytest.mark.order(70111)
@pytest.mark.parametrize("mechanism,label,other,ip_var", CONSOLES)
def test_failure_names_the_selected_console_and_only_that_console(
    tmp_path, mechanism, label, other, ip_var
):
    """Require a failure to name the selected console and never the other one."""
    tc = TC["failure_names_console"]
    tl = TestLogger(tc["title"], tc["id"])
    play_vars = {
        "discovery_console_ip": "192.0.2.1",
        "discovery_console_label": label,
        "discovery_console_ip_var": ip_var,
        "discovery_mechanism": mechanism,
        "discovery_ome_connect_timeout": 1,
        "discovery_ome_connectivity_timeout": 3,
    }
    result = run_tasks(tmp_path, play_vars, GUARD_TASK)
    text = output_of(result)
    message = f"{label} endpoint connectivity check failed"
    verify(
        tl,
        result.returncode != 0 and message in text and other not in text,
        f"{label} failure names {label} and never {other}.",
        f"{label} failure: rc={result.returncode}, names {label}={message in text}, "
        f"mentions {other}={other in text}",
    )


@pytest.mark.nft
@pytest.mark.supportability
@pytest.mark.order(70112)
@pytest.mark.parametrize("mechanism,label,other,ip_var", CONSOLES)
def test_status_records_the_selected_console_on_success_and_failure(
    outputs, mechanism, label, other, ip_var
):
    """Require discovery_status.yml to record the selected console on success and failure."""
    tc = TC["status_records_console"]
    tl = TestLogger(tc["title"], tc["id"])
    tail = pipeline_tail("Publish the canonical PXE mapping link")
    success_play, play_vars = guarded(tail, outputs, mechanism, label)
    play_vars["discovered_servers"] = [{"name": "node1"}]
    success = run_tasks(outputs["dir"], play_vars, success_play)
    ok_status = status_of(outputs)

    failing = [{"ansible.builtin.fail": {"msg": "inventory failed"}}]
    failure = run_tasks(outputs["dir"], play_vars, guarded(failing, outputs, mechanism, label)[0])
    failed_status = status_of(outputs)
    verify(
        tl,
        success.returncode == 0
        and ok_status["overall_status"] == "success"
        and ok_status["discovery_mechanism"] == mechanism
        and failure.returncode != 0
        and failed_status["overall_status"] == "failed"
        and failed_status["discovery_mechanism"] == mechanism,
        f"{label} status records discovery_mechanism={mechanism} on success and on failure.",
        f"{label} status: success={ok_status}, failure={failed_status}",
    )


@pytest.fixture(name="inventory_module")
def fixture_inventory_module():
    """The real inventory client module, without retry sleeps."""
    spec = importlib.util.spec_from_file_location(
        "ome_server_inventory_nft_supportability", str(MODULES / "ome_server_inventory.py")
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["ome_server_inventory_nft_supportability"] = module
    spec.loader.exec_module(module)
    with mock.patch.object(module.time, "sleep"):
        yield module


@pytest.mark.nft
@pytest.mark.supportability
@pytest.mark.order(70113)
@pytest.mark.parametrize("mechanism,label,other,ip_var", CONSOLES)
def test_inventory_log_lines_name_the_selected_console(
    inventory_module, caplog, mechanism, label, other, ip_var
):
    """Require inventory log lines and retry warnings to name the selected console."""
    tc = TC["inventory_logs_name_console"]
    tl = TestLogger(tc["title"], tc["id"])
    client = inventory_module.OMEClient(
        "10.0.0.5", "admin", "secret", page_size=2, discovery_mechanism=mechanism
    )
    client.session = mock.MagicMock()
    page = mock.MagicMock()
    page.status_code = 200
    page.json.return_value = {"@odata.count": 2, "value": [{"Id": 1}, {"Id": 2}]}
    failure = mock.MagicMock()
    failure.status_code = 503
    client.session.request.side_effect = [page, failure, failure, failure]
    with caplog.at_level(logging.INFO):
        client.get_paginated("https://10.0.0.5/api/DeviceService/Devices")
        client._request_with_retry("GET", "https://10.0.0.5/api/x")  # pylint: disable=W0212
    verify(
        tl,
        f"{label} page 1/1 fetched" in caplog.text
        and f"{label} returned 503" in caplog.text
        and other not in caplog.text,
        f"{label} log lines and retry warnings name {label} and never {other}.",
        f"{label} log lines: {caplog.text}",
    )
