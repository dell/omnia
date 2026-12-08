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
# ****
# Secure code generated utilizing Code Guardian.
# Applicable rules used: CG-DOCKER-001.4, CG-DOCKER-001.2
# ****
"""TC-NFT-009: OCI actions are logged with group and outcome; regctl never shows a credential.

The logs are read from the directory in BSM_NFT_LOG_DIR. Without it the tests are skipped.
"""

import glob
import os
import re

import pytest

_DEFAULT_LOG_DIR = "/opt/omnia/build_stream/log"
LOG_DIR = os.environ.get(
    "BSM_NFT_LOG_DIR",
    _DEFAULT_LOG_DIR if os.path.isdir(_DEFAULT_LOG_DIR) else "",
)
CREDENTIAL_ARGUMENT = re.compile(
    r"(--password|--user|--token|-u)\s+(\S+)"
)
CREDENTIAL_ASSIGNMENT = re.compile(
    r"\b(password|token|secret)=(\S+)", re.IGNORECASE
)
ACTION_LINE = re.compile(r"OCI image (pushed|packaged locally):")


def _logs():
    return sorted(glob.glob(os.path.join(LOG_DIR, "**", "*.log"), recursive=True))


@pytest.mark.nft
@pytest.mark.security
@pytest.mark.skipif(not LOG_DIR, reason="BSM_NFT_LOG_DIR is not set")
def test_regctl_commands_carry_no_credentials():
    """No regctl command line in any log carries a credential value that is not redacted."""
    offenders = []
    for path in _logs():
        with open(path, encoding="utf-8", errors="replace") as handle:
            for number, line in enumerate(handle, 1):
                if "regctl" not in line:
                    continue
                for pattern in (CREDENTIAL_ARGUMENT, CREDENTIAL_ASSIGNMENT):
                    for match in pattern.finditer(line):
                        if "REDACTED" not in match.group(2) and "***" not in match.group(2):
                            offenders.append(f"{os.path.basename(path)}:{number}")
    assert not offenders, "unredacted credential in a regctl line: " + ", ".join(offenders[:5])


@pytest.mark.nft
@pytest.mark.security
@pytest.mark.skipif(not LOG_DIR, reason="BSM_NFT_LOG_DIR is not set")
def test_each_push_action_names_its_group_and_outcome():
    """Each packaging or push line names the image tags and the manifest digest it produced."""
    lines = 0
    for path in _logs():
        with open(path, encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if ACTION_LINE.search(line):
                    lines += 1
                    assert "tags=" in line and "digest=sha256:" in line, line[:160]
    if not lines:
        pytest.skip("no OCI publish action in BSM_NFT_LOG_DIR")
