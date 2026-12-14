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

"""Phase 3: run repo_manager and image_build_manager on OIM1, fetch contracts, configure orchestrator on OIM2.

On the external OIM (OIM1), runs ``repo_manager`` and
``image_build_manager`` to produce the contracts, then fetches both
contracts and the Pulp certificate to OIM2 and updates the orchestrator
configuration to consume them.

Needs ``external_oim`` in ``test_config.yml`` and ``external_oim_password``
in ``test_creds.yml`` or ``SVT_EXTERNAL_OIM_PASS``.
"""

import os
import tempfile

import pytest

from omnia_auto import TestLogger, load_test_config
from library.functions.contract_remote_func import (
    external_oim_config,
    external_oim_secret,
    fetch_build_status,
    fetch_repo_status,
    run_remote_image_build_manager,
    run_remote_repo_manager,
    update_orchestrator_config,
    verify_remote_oim_ready,
)
from library.vars import TEST_CASES as TC
from library.messages import (
    CONTRACT_TEST_LOG_MSGS as LOG,
    CONTRACT_TEST_ASSERT_MSGS as ASSERT,
)

_STAGING_DIR = os.path.join(tempfile.gettempdir(), "omnia_contract_test")


def _skip_or_fail(tl, msg):
    """Skip, or fail when REQUIRE_EXTERNAL_OIM=1 (the SVT must not pass without OIM1)."""
    if os.environ.get("REQUIRE_EXTERNAL_OIM") == "1":
        tl.failed(msg, msg)
        pytest.fail(msg)
    tl.skipped(msg)
    pytest.skip(msg)


def _require(tl, ok, log_msg, details, assert_msg):
    if not ok:
        tl.failed(log_msg, details)
        pytest.fail(assert_msg)


@pytest.mark.deploy
@pytest.mark.order(60)
def test_orchestrator_remote_fetch():
    """Run repo_manager and image_build_manager on OIM1, fetch contracts, configure orchestrator."""
    tc = TC["deploy_external_orchestrator_contracts"]
    tl = TestLogger(tc["title"], tc["id"])

    config = load_test_config()
    try:
        oim_cfg = external_oim_config(config)
    except ValueError as exc:
        _skip_or_fail(tl, str(exc))

    secret = external_oim_secret()
    if not secret:
        msg = "external_oim_password not set in test_creds.yml or SVT_EXTERNAL_OIM_PASS"
        _skip_or_fail(tl, msg)

    # Readiness check
    tl.info(f"Checking external OIM at {oim_cfg['ip']}...")
    ready = verify_remote_oim_ready(oim_cfg, secret)
    _require(tl, ready["success"],
             LOG["contract_remote_oim_failed"].format(error=ready["error"]),
             ready["error"],
             ASSERT["contract_remote_oim_not_ready"].format(error=ready["error"]))
    tl.info(LOG["contract_remote_oim_ready"].format(details=ready["details"]))

    # Run repo_manager on OIM1
    tl.info(LOG["contract_remote_repo_manager_started"].format(
        ip=oim_cfg["ip"], tags=oim_cfg["repo_manager_tags"]))
    run_rm = run_remote_repo_manager(
        oim_cfg, secret, log_callback=lambda line: tl.info(f"  [OIM1-RM] {line}"))
    _require(tl, run_rm["success"],
             LOG["contract_remote_repo_manager_failed"].format(
                 rc=run_rm["rc"], duration=run_rm.get("duration", 0)),
             run_rm.get("error", ""),
             ASSERT["contract_remote_repo_manager_failed"].format(
                 ip=oim_cfg["ip"], tags=oim_cfg["repo_manager_tags"],
                 rc=run_rm["rc"], duration=run_rm.get("duration", 0)))

    # Run image_build_manager on OIM1
    tl.info(f"Running image_build_manager on {oim_cfg['ip']}...")
    run_ib = run_remote_image_build_manager(
        oim_cfg, secret, log_callback=lambda line: tl.info(f"  [OIM1-IB] {line}"))
    _require(tl, run_ib["success"],
             LOG["contract_remote_imgbm_failed"].format(
                 rc=run_ib["rc"], error=run_ib.get("error", "")),
             run_ib.get("error", ""),
             ASSERT["contract_remote_imgbm_failed"].format(rc=run_ib["rc"]))

    # Fetch repo_status.yml
    tl.info("Fetching repo_status.yml from OIM1...")
    fetch_rs = fetch_repo_status(oim_cfg, secret, _STAGING_DIR)
    _require(tl, fetch_rs["success"],
             LOG["contract_remote_fetch_failed"].format(error=fetch_rs.get("error", "")),
             fetch_rs.get("error", ""),
             ASSERT["contract_remote_fetch_failed"].format(
                 ip=oim_cfg["ip"], remote_path=fetch_rs.get("remote_path", ""),
                 error=fetch_rs.get("error", "")))
    tl.info(f"repo_status.yml fetched to {fetch_rs['path']}")

    # Fetch build_status.yml
    tl.info("Fetching build_status.yml from OIM1...")
    fetch_bs = fetch_build_status(oim_cfg, secret, _STAGING_DIR)
    _require(tl, fetch_bs["success"],
             LOG["contract_remote_build_fetch_failed"].format(
                 error=fetch_bs.get("error", "")),
             fetch_bs.get("error", ""),
             ASSERT["contract_remote_build_fetch_failed"].format(
                 ip=oim_cfg["ip"], remote_path=fetch_bs.get("remote_path", ""),
                 error=fetch_bs.get("error", "")))
    tl.info(f"build_status.yml fetched to {fetch_bs['path']}")

    # Verify both files exist locally
    for name, path in [("repo_status.yml", fetch_rs["path"]),
                       ("build_status.yml", fetch_bs["path"])]:
        assert os.path.isfile(path), f"{name} not found at {path}"

    # Update orchestrator config to point at the fetched contracts
    tl.info("Updating orchestrator config with fetched contract paths...")
    cfg_result = update_orchestrator_config(fetch_rs["path"], fetch_bs["path"])
    _require(tl, cfg_result["success"],
             LOG["orchestrator_config_update_failed"].format(
                 error=cfg_result.get("error", "")),
             cfg_result.get("error", ""),
             ASSERT["orchestrator_config_update_failed"].format(
                 error=cfg_result.get("error", "")))
    tl.info(f"orchestrator_config.yml updated: {cfg_result['config_path']}")

    tl.passed(f"Contracts fetched to {_STAGING_DIR}, orchestrator configured")
