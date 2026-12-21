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

"""MetalLB BGP non-functional verification for multi-subnet clusters (ER-ORCH-012).

Story: ER-ORCH-012-metallb-bgp-lab-verification
  TC-NFT-003  Peer session count stays proportional to subnet count
  TC-NFT-006  Rerun with unchanged inputs changes nothing
  TC-NFT-008  Run completes with no internet access
  TC-NFT-009  Node identity cannot change speaker or subnet labels

Story: ER-ORCH-012-bgp-id-and-per-speaker-peers (AC-026)
  TC-NFT-003  (updated) distinct router IDs; FRR reports unique local router IDs per session
"""

import pytest
from library.functions import (
    TestLogger,
    check_metallb_bgp_no_internet_access,
    check_metallb_bgp_node_identity_labels,
    check_metallb_bgp_one_peer_per_speaker,
    check_metallb_bgp_peer_session_count,
    check_metallb_bgp_rerun_idempotency,
)
from library.vars import TEST_CASES as TC
from library.vars.test_case_vars import FVT_BGP_PEER_TEST_CASES as BGP_TC

from nft.result import verify_nft


# ---------------------------------------------------------------------------
# TC-NFT-003: Peer session count stays proportional to subnet count
# ---------------------------------------------------------------------------


@pytest.mark.nft
@pytest.mark.scale
@pytest.mark.order(60020)
def test_metallb_bgp_peer_session_count(host):
    """Each speaker peers only with its own subnet's ToR.

    Covers ER-ORCH-012 TC-NFT-003: per speaker node, the BGP sessions equal
    the peers selected for that node's subnet; total sessions equal speaker
    nodes times the peers selected for each node's subnet, with zero sessions
    to a switch outside the node's own subnet. Skipped on flat clusters.
    """
    tc = TC["metallb_bgp_peer_session_count"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_nft(test_log, tc, host, check_metallb_bgp_peer_session_count)


# ---------------------------------------------------------------------------
# TC-NFT-006: Rerun with unchanged inputs changes nothing
# ---------------------------------------------------------------------------


@pytest.mark.nft
@pytest.mark.idempotency
@pytest.mark.order(60021)
def test_metallb_bgp_rerun_idempotency(host):
    """Second apply with identical inputs reports no change.

    Covers ER-ORCH-012 TC-NFT-006: IPAddressPool, BGPAdvertisement, and
    BGPPeer resources applied once; the same apply step runs again with
    unchanged inputs; every resource reports unchanged. Skipped on flat
    clusters.
    """
    tc = TC["metallb_bgp_rerun_idempotency"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_nft(test_log, tc, host, check_metallb_bgp_rerun_idempotency)


# ---------------------------------------------------------------------------
# TC-NFT-008: Run completes with no internet access
# ---------------------------------------------------------------------------


@pytest.mark.nft
@pytest.mark.airgap
@pytest.mark.order(60022)
def test_metallb_bgp_no_internet_access(host):
    """Run completes using only the Pulp mirror.

    Covers ER-ORCH-012 TC-NFT-008: outbound internet access is blocked and
    the Pulp mirror is reachable; the orchestrator runs and every image and
    package is fetched from Pulp. Verifies all MetalLB pods are running and
    their images are available. Skipped on flat clusters.
    """
    tc = TC["metallb_bgp_no_internet_access"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_nft(test_log, tc, host, check_metallb_bgp_no_internet_access)


# ---------------------------------------------------------------------------
# TC-NFT-009: Node identity cannot change speaker or subnet labels
# ---------------------------------------------------------------------------


@pytest.mark.nft
@pytest.mark.security
@pytest.mark.order(60023)
def test_metallb_bgp_node_identity_labels(host):
    """Node identity cannot relabel itself as a speaker or move to another subnet.

    Covers ER-ORCH-012 TC-NFT-009: a node identity with its kubelet
    credentials attempts to set omnia.dell.com/bgp-speaker=true or a
    different omnia.dell.com/subnet value; the admission policy rejects
    the change and the node's labels are unchanged. Skipped on flat clusters.
    """
    tc = TC["metallb_bgp_node_identity_labels"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_nft(test_log, tc, host, check_metallb_bgp_node_identity_labels)


# ---------------------------------------------------------------------------
# TC-NFT-003 (updated): distinct router IDs per speaker — AC-026
# Story: ER-ORCH-012-bgp-id-and-per-speaker-peers
# ---------------------------------------------------------------------------


@pytest.mark.nft
@pytest.mark.scale
@pytest.mark.order(60024)
def test_metallb_bgp_per_speaker_router_id(host):
    """One BGPPeer per speaker; FRR reports distinct local router IDs on every session.

    Covers ER-ORCH-012 TC-NFT-003 (updated, AC-026): the number of BGPPeer
    objects equals the number of k8s_bgp.speakers; every peer carries a
    distinct routerID that equals its speaker's bgp_id from the input; FRR
    reports all BGP sessions Established with unique local router IDs; the
    ToR switch sees no duplicate router ID events. Skipped on flat clusters.
    """
    tc = BGP_TC["metallb_bgp_per_speaker_router_id"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_nft(test_log, tc, host, check_metallb_bgp_one_peer_per_speaker)
