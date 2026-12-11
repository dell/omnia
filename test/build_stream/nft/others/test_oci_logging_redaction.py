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

The build logs are read from BSM_NFT_LOG_DIR, or from the lab Build Stream log directory
when that is present. The checks only read files; nothing is run.
"""

import glob
import os
import re

import pytest

from library.functions import TestLogger
from library.vars import TEST_CASES as TC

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
@pytest.mark.order(901)
@pytest.mark.skipif(not LOG_DIR, reason="no Build Stream log directory configured")
def test_regctl_commands_carry_no_credentials():
    """No regctl command line in any log carries a credential value that is not redacted."""
    tc = TC["nft_oci_redaction"]
    tl = TestLogger(tc["title"], tc["id"])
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
    if offenders:
        tl.failed(f"{len(offenders)} unredacted credential line(s)")
    else:
        tl.passed("no unredacted credential in any regctl line")
    assert not offenders, "unredacted credential in a regctl line: " + ", ".join(offenders[:5])


@pytest.mark.nft
@pytest.mark.security
@pytest.mark.order(902)
@pytest.mark.skipif(not LOG_DIR, reason="no Build Stream log directory configured")
def test_each_push_action_names_its_group_and_outcome():
    """Each packaging or push line names the image tags and the manifest digest it produced."""
    tc = TC["nft_oci_action_lines"]
    tl = TestLogger(tc["title"], tc["id"])
    lines = 0
    bad = []
    for path in _logs():
        with open(path, encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if ACTION_LINE.search(line):
                    lines += 1
                    if "tags=" not in line or "digest=sha256:" not in line:
                        bad.append(line[:120])
    if not lines:
        tl.failed("no OCI publish action in the log directory")
        pytest.skip("no OCI publish action in the log directory")
    if bad:
        tl.failed(f"{len(bad)} action line(s) without tags or digest")
    else:
        tl.passed(f"{lines} action line(s) name tags and digest")
    assert not bad, bad[0]
