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
"""TC-NFT-007: a registry outage is recovered by a retry that reproduces the source digest.

Two disposable registry containers run on local ports. The destination is stopped to
simulate an outage and restarted for the retry. Only these containers are created and
removed by the test; the production registry is not used.
"""

import os

import pytest

from library.functions import TestLogger
from library.functions.nft_oci_func import (
    copy_image,
    image_digest,
    make_small_layer,
    push_image,
    regctl_available,
    remove_dir,
    scratch_dir,
    set_insecure,
    start_registry,
    start_stopped,
    stop_registry,
    transient,
    wait_for_registry,
    classify,
)
from library.vars import TEST_CASES as TC

SRC = {"name": "omnia-nft-src", "port": int(os.environ.get("BSM_NFT_SRC_PORT", "5057"))}
DST = {"name": "omnia-nft-dst", "port": int(os.environ.get("BSM_NFT_DST_PORT", "5058"))}


@pytest.fixture(scope="module")
def registries():
    """Start the two disposable registries and remove them afterwards."""
    if not regctl_available():
        pytest.skip("podman or regctl is not installed")
    data = scratch_dir("omnia-nft-recovery-")
    config = os.path.join(data, "regctl.json")
    with open(config, "w", encoding="utf-8") as handle:
        handle.write("{}")
    for registry in (SRC, DST):
        start_registry(registry["name"], registry["port"])
    try:
        for registry in (SRC, DST):
            wait_for_registry(registry["port"])
            set_insecure(registry["port"], config)
        yield {"env": {**os.environ, "REGCTL_CONFIG": config}, "data": data}
    finally:
        for registry in (SRC, DST):
            stop_registry(registry["name"])
        remove_dir(data)


@pytest.mark.nft
@pytest.mark.resilience
@pytest.mark.order(521)
def test_outage_is_classified_and_retry_reproduces_digest(registries):
    """A copy during the outage fails with the connect class; the retry after restart keeps the digest."""
    tc = TC["nft_registry_recovery"]
    tl = TestLogger(tc["title"], tc["id"])
    env, data = registries["env"], registries["data"]
    source_digest = push_image(SRC["port"], "1", make_small_layer(data, "outage.bin"))
    first = copy_image(SRC["port"], DST["port"], "1", env)
    assert first.returncode == 0, first.stderr
    if image_digest(DST["port"], "1", env) != source_digest:
        tl.failed("initial copy digest differs from the source")
        pytest.fail("initial copy digest differs from the source")
    assert stop_registry(DST["name"], stop_only=True), "could not stop the destination"
    try:
        during = copy_image(SRC["port"], DST["port"], "1", env)
        error_class = classify(during.stderr + during.stdout)
    finally:
        assert start_stopped(DST["name"]), "could not restart the destination"
    failed_during = during.returncode != 0
    if failed_during and error_class == "connect":
        tl.passed(f"outage classified as {error_class}")
    else:
        tl.failed(f"outage: rc={during.returncode}, class={error_class}")
    assert failed_during, "the copy succeeded while the destination was down"
    assert error_class == "connect", f"outage classified as {error_class!r}"
    retry = copy_image(SRC["port"], DST["port"], "1", env)
    assert retry.returncode == 0, retry.stderr
    assert image_digest(DST["port"], "1", env) == source_digest, "the retry did not reproduce the digest"


@pytest.mark.nft
@pytest.mark.resilience
@pytest.mark.order(522)
def test_repeat_copy_is_idempotent(registries):
    """Copying an image that is already in the destination leaves the same digest."""
    tc = TC["nft_registry_recovery"]
    tl = TestLogger(tc["title"], tc["id"])
    env = registries["env"]
    before = image_digest(DST["port"], "1", env)
    again = copy_image(SRC["port"], DST["port"], "1", env)
    after = image_digest(DST["port"], "1", env)
    ok = again.returncode == 0 and after == before
    if ok:
        tl.passed("repeat copy kept the digest")
    else:
        tl.failed(f"repeat copy: rc={again.returncode}")
    assert ok, again.stderr


@pytest.mark.nft
@pytest.mark.resilience
@pytest.mark.order(523)
@pytest.mark.xfail(strict=True, reason="defect: a connection refused during an outage is not transient")
def test_outage_class_is_retried():
    """A connection refused during a registry outage is transient, so the stage retries it."""
    tc = TC["nft_outage_retry_defect"]
    tl = TestLogger(tc["title"], tc["id"])
    ok = transient("connect")
    if ok:
        tl.passed("connect is transient")
    else:
        tl.failed("connect is not transient")
    assert ok
