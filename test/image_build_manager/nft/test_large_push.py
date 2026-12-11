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
"""TC-NFT-005: a 10 GiB image pushes within timeout_seconds; a short timeout is retried, then reported.

Two disposable registries run on local ports. The source holds two synthetic images, each
with one layer of the configured size. The real push module runs the real regctl. The
containers and data directory are removed afterwards.
"""

import json
import os
import time

import pytest

from library.functions import TestLogger
from library.functions.nft_oci_func import (
    image_digest,
    make_layer,
    push_image,
    regctl_available,
    remove_dir,
    run_push_module,
    scratch_dir,
    set_insecure,
    start_registry,
    stop_registry,
    wait_for_registry,
)
from library.vars import TEST_CASES as TC

SRC = {"name": "omnia-nft-large-src", "port": int(os.environ.get("BSM_NFT_LARGE_SRC_PORT", "5059"))}
DST = {"name": "omnia-nft-large-dst", "port": int(os.environ.get("BSM_NFT_LARGE_DST_PORT", "5060"))}
LAYER_GIB = int(os.environ.get("BSM_NFT_LARGE_GIB", "10"))
EVIDENCE = os.environ.get("BSM_NFT_EVIDENCE_DIR", "")


@pytest.fixture(scope="module")
def large_registries():
    """Start the source and destination registries; remove them and the data afterwards."""
    if not regctl_available():
        pytest.skip("podman or regctl is not installed")
    data = scratch_dir("omnia-nft-large-")
    config = os.path.join(data, "regctl.json")
    with open(config, "w", encoding="utf-8") as handle:
        handle.write("{}")
    for registry in (SRC, DST):
        start_registry(registry["name"], registry["port"])
    try:
        for registry in (SRC, DST):
            wait_for_registry(registry["port"])
            set_insecure(registry["port"], config)
        os.environ["REGCTL_CONFIG"] = config
        yield data
    finally:
        os.environ.pop("REGCTL_CONFIG", None)
        for registry in (SRC, DST):
            stop_registry(registry["name"])
        remove_dir(data)


def _evidence(name, payload):
    if EVIDENCE:
        with open(os.path.join(EVIDENCE, name), "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2)


@pytest.mark.nft
@pytest.mark.order(531)
def test_large_image_pushes_within_timeout(large_registries):
    """A 10 GiB image pushes within timeout_seconds, and the destination digest matches the source."""
    tc = TC["nft_large_push"]
    tl = TestLogger(tc["title"], tc["id"])
    layer = make_layer(large_registries, "layer-a.bin", LAYER_GIB, 0x41)
    source_digest = push_image(SRC["port"], "large", layer)
    copies = []
    started = time.monotonic()
    module = run_push_module({
        "regctl_bin": "/usr/local/bin/regctl",
        "source_ref": f"127.0.0.1:{SRC['port']}/nft/synthetic:large",
        "target_ref": f"127.0.0.1:{DST['port']}/nft/synthetic:large",
        "timeout_seconds": 3600, "retry_count": 2, "backoff_seconds": 1,
        "tag_policy": "overwrite", "os_version_tag": False,
    }, copies)
    elapsed = time.monotonic() - started
    digest_ok = image_digest(DST["port"], "large", os.environ) == source_digest
    ok = module.failure is None and digest_ok
    if ok:
        tl.passed(f"{LAYER_GIB} GiB pushed in {elapsed:.1f}s, digest matches")
    else:
        tl.failed(f"push failed or digest differs: {module.failure}")
    _evidence("tc-nft-005-large-push.json", {"layer_gib": LAYER_GIB, "push_seconds": round(elapsed, 1),
                                             "timeout_seconds": 3600, "digest": source_digest})
    assert module.failure is None, module.failure
    assert digest_ok, "destination digest differs from source"


@pytest.mark.nft
@pytest.mark.order(532)
def test_short_timeout_is_retried_then_reported_as_timeout(large_registries):
    """A timeout shorter than the push is retried retry_count times, then fails with the timeout class."""
    tc = TC["nft_large_push"]
    tl = TestLogger(tc["title"], tc["id"])
    layer = make_layer(large_registries, "layer-b.bin", LAYER_GIB, 0x42)
    push_image(SRC["port"], "large2", layer)
    copies = []
    module = run_push_module({
        "regctl_bin": "/usr/local/bin/regctl",
        "source_ref": f"127.0.0.1:{SRC['port']}/nft/synthetic:large2",
        "target_ref": f"127.0.0.1:{DST['port']}/nft/synthetic:large2",
        "timeout_seconds": 5, "retry_count": 2, "backoff_seconds": 1,
        "tag_policy": "overwrite", "os_version_tag": False,
    }, copies)
    ok = module.failure is not None and len(copies) == 3 and "timeout" in json.dumps(module.failure)
    if ok:
        tl.passed(f"{len(copies)} copy attempts, then class timeout")
    else:
        tl.failed(f"attempts={len(copies)}, failure={module.failure}")
    _evidence("tc-nft-005-timeout.json", {"attempts": len(copies), "failure": module.failure})
    assert module.failure is not None, "a 5 second timeout should not complete a 10 GiB push"
    assert len(copies) == 3, f"expected 1 attempt and 2 retries, got {len(copies)} copy calls"
    assert "timeout" in json.dumps(module.failure), module.failure
