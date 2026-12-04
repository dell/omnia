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

"""Phase 4b: deploy all on OIM1, fetch orchestrator outputs to OIM2, configure telemetry.

Runs ``repo_manager``, ``image_build_manager`` and ``orchestrator`` on the
external OIM (OIM1), then copies the orchestrator inventory and BMC group data
to OIM2, configures ``telemetry_packages.yml`` for the OIM1 cluster, and
propagates OIM2's SSH key to the K8s nodes so telemetry can reach them.

Shared SSH infrastructure is imported from the canonical implementation in
``test/image_build_manager/library/functions/contract_remote_func.py`` via
``importlib.util`` (same pattern as the orchestrator domain wrapper).

Needs ``external_oim`` in ``test_config.yml`` and ``external_oim_password`` in
``test_creds.yml`` or ``SVT_EXTERNAL_OIM_PASS``.
"""

import importlib.util
import os
import pathlib

import pytest

from omnia_auto import TestLogger, load_test_config
from library.vars import TEST_CASES as TC
from library.messages import (
    TEST_LOG_MSGS as LOG,
    TEST_ASSERT_MSGS as ASSERT,
)

# ── Load shared helpers from image_build_manager ───────────────────────
_IMGBM_PATH = (pathlib.Path(__file__).resolve().parents[4]
               / "image_build_manager" / "library" / "functions"
               / "contract_remote_func.py")
_spec = importlib.util.spec_from_file_location("_imgbm_contract_remote", str(_IMGBM_PATH))
_imgbm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_imgbm)

external_oim_config = _imgbm.external_oim_config
external_oim_secret = _imgbm.external_oim_secret
verify_remote_oim_ready = _imgbm.verify_remote_oim_ready
run_remote_repo_manager = _imgbm.run_remote_repo_manager
run_remote_image_build_manager = _imgbm.run_remote_image_build_manager
run_remote_orchestrator = _imgbm.run_remote_orchestrator
fetch_orchestrator_outputs = _imgbm.fetch_orchestrator_outputs
fetch_repo_status = _imgbm.fetch_repo_status
configure_telemetry_packages = _imgbm.configure_telemetry_packages
propagate_ssh_keys = _imgbm.propagate_ssh_keys

# run_remote_image_build_manager lives in the orchestrator wrapper
_ORCH_PATH = (pathlib.Path(__file__).resolve().parents[4]
              / "orchestrator" / "library" / "functions"
              / "contract_remote_func.py")
_orch_spec = importlib.util.spec_from_file_location("_orch_contract_remote", str(_ORCH_PATH))
_orch = importlib.util.module_from_spec(_orch_spec)
_orch_spec.loader.exec_module(_orch)

run_remote_image_build_manager = _orch.run_remote_image_build_manager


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
@pytest.mark.phase4
@pytest.mark.order(70)
def test_telemetry_remote_deploy():
    """Run repo_manager, image_build_manager and orchestrator on OIM1."""
    tc = TC["telemetry_remote_deploy"]
    tl = TestLogger(tc["title"], tc["id"])

    config = load_test_config()
    try:
        oim_cfg = external_oim_config(config)
    except ValueError as exc:
        _skip_or_fail(tl, str(exc))

    secret = external_oim_secret()
    if not secret:
        _skip_or_fail(tl, "external_oim_password not set in test_creds.yml or SVT_EXTERNAL_OIM_PASS")

    # Readiness check
    tl.info(f"Checking external OIM at {oim_cfg['ip']}...")
    ready = verify_remote_oim_ready(oim_cfg, secret)
    _require(tl, ready["success"],
             LOG["telemetry_remote_oim_failed"].format(error=ready["error"]),
             ready["error"],
             ASSERT["telemetry_remote_oim_not_ready"].format(error=ready["error"]))
    tl.info(LOG["telemetry_remote_oim_ready"].format(details=ready["details"]))

    # Run repo_manager on OIM1
    tl.info(LOG["telemetry_remote_repo_manager_started"].format(
        ip=oim_cfg["ip"], tags=oim_cfg["repo_manager_tags"]))
    run_rm = run_remote_repo_manager(
        oim_cfg, secret, log_callback=lambda line: tl.info(f"  [OIM1-RM] {line}"))
    _require(tl, run_rm["success"],
             LOG["telemetry_remote_repo_manager_failed"].format(
                 rc=run_rm["rc"], duration=run_rm.get("duration", 0)),
             run_rm.get("error", ""),
             ASSERT["telemetry_remote_repo_manager_failed"].format(
                 ip=oim_cfg["ip"], rc=run_rm["rc"],
                 duration=run_rm.get("duration", 0)))

    # Run image_build_manager on OIM1
    tl.info(f"Running image_build_manager on {oim_cfg['ip']}...")
    run_ib = run_remote_image_build_manager(
        oim_cfg, secret, log_callback=lambda line: tl.info(f"  [OIM1-IB] {line}"))
    _require(tl, run_ib["success"],
             LOG["telemetry_remote_imgbm_failed"].format(
                 rc=run_ib["rc"], error=run_ib.get("error", "")),
             run_ib.get("error", ""),
             ASSERT["telemetry_remote_imgbm_failed"].format(rc=run_ib["rc"]))

    # Run orchestrator on OIM1 (provision + pxeboot)
    tl.info(LOG["telemetry_remote_orchestrator_started"].format(ip=oim_cfg["ip"]))
    run_orch = run_remote_orchestrator(
        oim_cfg, secret, log_callback=lambda line: tl.info(f"  [OIM1-ORCH] {line}"))
    _require(tl, run_orch["success"],
             LOG["telemetry_remote_orchestrator_failed"].format(
                 rc=run_orch["rc"], error=run_orch.get("error", "")),
             run_orch.get("error", ""),
             ASSERT["telemetry_remote_orchestrator_failed"].format(
                 rc=run_orch["rc"], error=run_orch.get("error", "")))

    tl.passed(LOG["telemetry_remote_deploy_ok"].format(ip=oim_cfg["ip"]))


@pytest.mark.deploy
@pytest.mark.phase4
@pytest.mark.order(71)
def test_telemetry_fetch_and_configure():
    """Fetch orchestrator outputs from OIM1, configure telemetry, propagate SSH keys."""
    tc = TC["telemetry_fetch_and_configure"]
    tl = TestLogger(tc["title"], tc["id"])

    config = load_test_config()
    try:
        oim_cfg = external_oim_config(config)
    except ValueError as exc:
        _skip_or_fail(tl, str(exc))

    secret = external_oim_secret()
    if not secret:
        _skip_or_fail(tl, "external_oim_password not set")

    # Determine the local orchestrator output directory
    data_path = os.environ.get("OMNIA_DATA_PATH", "/opt/omnia")
    local_dest = os.path.join(data_path, "orchestrator", "output", "project_default")

    # Fetch orchestrator outputs
    tl.info(LOG["telemetry_fetch_outputs_started"].format(ip=oim_cfg["ip"]))
    fetch = fetch_orchestrator_outputs(oim_cfg, secret, local_dest)
    _require(tl, fetch["success"],
             LOG["telemetry_fetch_outputs_failed"].format(error=fetch.get("error", "")),
             fetch.get("error", ""),
             ASSERT["telemetry_fetch_outputs_failed"].format(error=fetch.get("error", "")))
    tl.info(f"Fetched inventory to {fetch['inventory_path']}")
    tl.info(f"Fetched bmc_group_data to {fetch['bmc_path']}")

    # Also fetch repo_status.yml for the Pulp certificate (telemetry needs trusted certs)
    tl.info("Fetching repo_status.yml for Pulp certificate...")
    fetch_rs = fetch_repo_status(oim_cfg, secret, local_dest)
    if fetch_rs["success"]:
        tl.info(f"repo_status.yml fetched to {fetch_rs['path']}")
    else:
        tl.info(f"repo_status.yml fetch skipped: {fetch_rs.get('error', '')}")

    # Configure telemetry_packages.yml
    tl.info(LOG["telemetry_configure_packages_started"])
    repo_url = os.environ.get("SVT_REPO_URL", "")
    pkg = configure_telemetry_packages(oim_cfg, secret, repo_url=repo_url)
    _require(tl, pkg["success"],
             LOG["telemetry_configure_packages_failed"].format(error=pkg.get("error", "")),
             pkg.get("error", ""),
             ASSERT["telemetry_configure_packages_failed"].format(error=pkg.get("error", "")))
    tl.info(f"telemetry_packages.yml updated: repo_url={pkg['repo_url']}")

    # Propagate SSH keys to K8s nodes
    tl.info(LOG["telemetry_ssh_keys_started"])
    node_password = os.environ.get("SVT_NODE_PASSWORD", "")
    ssh_key_path = os.environ.get("SVT_SSH_KEY_PATH", "")
    keys = propagate_ssh_keys(oim_cfg, secret, fetch["inventory_path"], node_password, ssh_key_path)
    _require(tl, keys["success"],
             LOG["telemetry_ssh_keys_failed"].format(error=keys.get("error", "")),
             keys.get("error", ""),
             ASSERT["telemetry_ssh_keys_failed"].format(error=keys.get("error", "")))
    tl.info(f"SSH keys propagated to {len(keys['nodes_ok'])} node(s): {keys['nodes_ok']}")

    tl.passed(LOG["telemetry_fetch_configure_ok"].format(
        ip=oim_cfg["ip"], nodes=len(keys["nodes_ok"])))
