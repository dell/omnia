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

"""Phase 2 cleanup: clean external OIM1 (image_build_manager, repo_manager) and local staging.

Needs ``external_oim`` in ``test_config.yml`` and ``external_oim_password`` in
``test_creds.yml`` or ``SVT_EXTERNAL_OIM_PASS``.
"""

import os
import shutil
import tempfile

import pytest

from library.functions import TestLogger, load_test_config
from library.functions.contract_remote_func import (
    cleanup_remote_image_build_manager,
    cleanup_remote_repo_manager,
    external_oim_config,
    external_oim_secret,
    verify_remote_cleanup,
)
from library.vars import TEST_CASES as TC
from library.messages import (
    TEST_LOG_MSGS as LOG,
    TEST_ASSERT_MSGS as ASSERT,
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
@pytest.mark.phase2
@pytest.mark.order(50)
def test_cleanup_remote_repo_manager():
    """Run repo_manager --tags cleanup on the external OIM (OIM1)."""
    tc = TC["cleanup_remote_repo_manager"]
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

    tl.info(f"Running image_build_manager cleanup on {oim_cfg['ip']}...")
    result = cleanup_remote_image_build_manager(
        oim_cfg, secret, log_callback=lambda line: tl.info(f"  [OIM1-IB] {line}"))
    _require(tl, result["success"],
             LOG["contract_cleanup_remote_failed"].format(error=result.get("error", "")),
             result.get("error", ""),
             ASSERT["contract_cleanup_remote_failed"].format(error=result.get("error", "")))
    tl.info(f"image_build_manager cleanup completed on {oim_cfg['ip']}")

    tl.info(f"Running repo_manager cleanup on {oim_cfg['ip']}...")
    result = cleanup_remote_repo_manager(
        oim_cfg, secret, log_callback=lambda line: tl.info(f"  [OIM1-RM] {line}"))
    _require(tl, result["success"],
             LOG["contract_cleanup_remote_failed"].format(error=result.get("error", "")),
             result.get("error", ""),
             ASSERT["contract_cleanup_remote_failed"].format(error=result.get("error", "")))
    tl.passed(LOG["contract_cleanup_remote_ok"].format(ip=oim_cfg["ip"]))

    tl.info("Verifying repo_status.yml and build_status.yml removed on OIM1...")
    verify = verify_remote_cleanup(oim_cfg, secret)
    _require(tl, verify["success"],
             LOG["contract_cleanup_verify_failed"].format(details=verify.get("error", "")),
             verify.get("error", ""),
             ASSERT["contract_cleanup_verify_failed"].format(details=verify.get("error", "")))
    tl.passed(LOG["contract_cleanup_verify_ok"].format(details=verify["details"]))


@pytest.mark.deploy
@pytest.mark.phase2
@pytest.mark.order(51)
def test_cleanup_local_staging():
    """Remove the local contract staging directory on OIM2."""
    tc = TC["cleanup_local_staging"]
    tl = TestLogger(tc["title"], tc["id"])

    if not os.path.isdir(_STAGING_DIR):
        tl.passed(LOG["contract_cleanup_staging_absent"].format(path=_STAGING_DIR))
        return

    tl.info(f"Removing staging directory: {_STAGING_DIR}")
    shutil.rmtree(_STAGING_DIR, ignore_errors=True)
    still_exists = os.path.isdir(_STAGING_DIR)
    _require(tl, not still_exists,
             LOG["contract_cleanup_staging_failed"].format(path=_STAGING_DIR),
             _STAGING_DIR,
             ASSERT["contract_cleanup_staging_failed"].format(path=_STAGING_DIR))
    tl.passed(LOG["contract_cleanup_staging_ok"].format(path=_STAGING_DIR))
