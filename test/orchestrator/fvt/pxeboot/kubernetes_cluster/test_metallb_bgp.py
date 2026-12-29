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

"""MetalLB BGP lab verification for multi-subnet clusters (ER-ORCH-012).

Story: ER-ORCH-012-metallb-bgp-lab-verification
  TC-FVT-008  Multi-subnet selects BGP and external IP reachable from every rack
  TC-FVT-010  Failover moves the external IP to another rack
  TC-FVT-021  External pool is reachable from another rack after deployment
  TC-FVT-026  Service pool LoadBalancer IP reachable from the OIM, control plane and speakers
  TC-FVT-031  MetalLB speakers run only on labelled nodes
  TC-FVT-033  BGP peer ASN mismatch and unconfigured ToR are reported
  TC-FVT-034  One BGP speaker per node, DaemonSet scoping, Calico CrossSubnet
  TC-FVT-035  Speaker removal and zero-match peer selector

Story: ER-ORCH-012-bgp-id-and-per-speaker-peers (AC-026, AC-027)
  TC-FVT-038  One BGPPeer per speaker: count, routerID, selector, no stale peers
  TC-FVT-039  BFDProfile rendered only when bfd.enabled=true; peers reference it
  TC-FVT-040  bgp-speaker-ip label on speaker nodes only
"""

import pytest
from library.functions import (
    TestLogger,
    check_metallb_bgp_bfd_profile_conditional,
    check_metallb_bgp_daemonset_scoping,
    check_metallb_bgp_external_ip_reachable,
    check_metallb_bgp_failover,
    check_metallb_bgp_one_peer_per_speaker,
    check_metallb_bgp_peer_asn_mismatch,
    check_metallb_bgp_pool_reachable_cross_rack,
    check_metallb_bgp_speaker_ip_label,
    check_metallb_bgp_speaker_placement,
    check_metallb_bgp_speaker_removal,
    check_metallb_bgp_lb_reachable_from_oim_cp_speakers,
    to_runtime_result,
)
from library.vars import TEST_CASES as TC
from library.vars.test_case_vars import FVT_BGP_PEER_TEST_CASES as BGP_TC

from fvt.result import verify_pxeboot


# ---------------------------------------------------------------------------
# TC-FVT-008: Multi-subnet selects BGP and external IP reachable from every rack
# ---------------------------------------------------------------------------


@pytest.mark.functional
@pytest.mark.kubernetes
@pytest.mark.order(40920)
def test_metallb_bgp_external_ip_reachable(host):
    """BGP mode auto-selected; external IP reachable from every rack.

    Covers ER-ORCH-012 TC-FVT-008: multi-subnet deployment selects BGP
    automatically, BGP sessions are established from every rack switch, and a
    LoadBalancer service IP is reachable from clients in each rack. Skipped on
    flat (single-subnet) clusters.
    """
    tc = TC["metallb_bgp_external_ip_reachable"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_metallb_bgp_external_ip_reachable)


# ---------------------------------------------------------------------------
# TC-FVT-010: Failover moves the external IP to another rack
# ---------------------------------------------------------------------------


@pytest.mark.functional
@pytest.mark.kubernetes
@pytest.mark.destructive
@pytest.mark.order(40921)
def test_metallb_bgp_failover(host):
    """Service IP stays reachable after the backing pod moves rack.

    Covers ER-ORCH-012 TC-FVT-010: with externalTrafficPolicy Cluster, the
    service IP remains reachable from every rack after the backing pod is
    rescheduled to a different rack. Destructive: cordons a node and deletes
    a pod; both are restored. Skipped on flat clusters.
    """
    tc = TC["metallb_bgp_failover"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_metallb_bgp_failover)


# ---------------------------------------------------------------------------
# TC-FVT-021: External pool reachable from another rack after deployment
# ---------------------------------------------------------------------------


@pytest.mark.functional
@pytest.mark.kubernetes
@pytest.mark.order(40922)
def test_metallb_bgp_pool_reachable_cross_rack(host):
    """Service IP is reachable from a different rack.

    Covers ER-ORCH-012 TC-FVT-021: advertisement is confirmed after
    deployment; a LoadBalancer service IP is reachable from nodes in a rack
    different from where the backing pod runs. Skipped on flat clusters.
    """
    tc = TC["metallb_bgp_pool_reachable_cross_rack"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_metallb_bgp_pool_reachable_cross_rack)


# ---------------------------------------------------------------------------
# TC-FVT-026: Service pool IP reachable from the OIM, a control plane and every speaker
# NOTE: Rewritten from the original telemetry-based check to a throwaway-service probe.
# A spec PR is needed to update the test plan to reflect this change.
# ---------------------------------------------------------------------------


@pytest.mark.functional
@pytest.mark.kubernetes
@pytest.mark.order(40923)
def test_metallb_bgp_lb_reachable_from_oim_cp_speakers(host):
    """A service pool LoadBalancer IP is reachable from the OIM, control plane and speakers.

    Covers ER-ORCH-012 TC-FVT-026 without depending on telemetry, which is deployed after
    the orchestrator: a throwaway LoadBalancer service is created, probed from the OIM
    (collector position), every control-plane node and every speaker node, then removed.
    Skipped on flat clusters.
    """
    tc = TC["metallb_bgp_lb_reachable_from_oim_cp_speakers"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_metallb_bgp_lb_reachable_from_oim_cp_speakers)


# ---------------------------------------------------------------------------
# TC-FVT-031: MetalLB speakers run only on labelled nodes
# ---------------------------------------------------------------------------


@pytest.mark.functional
@pytest.mark.kubernetes
@pytest.mark.order(40924)
def test_metallb_bgp_speaker_placement(host):
    """Speaker pods run only on labelled nodes.

    Covers ER-ORCH-012 TC-FVT-031: only nodes labelled
    omnia.dell.com/bgp-speaker=true run a speaker and open BGP sessions.
    Verifies speaker and frr-k8s DaemonSet pods are confined to labelled
    nodes and no unlabelled node runs a speaker. Skipped on flat clusters.
    """
    tc = TC["metallb_bgp_speaker_placement"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_metallb_bgp_speaker_placement)


# ---------------------------------------------------------------------------
# TC-FVT-033: BGP peer ASN mismatch and unconfigured ToR are reported
# ---------------------------------------------------------------------------


@pytest.mark.functional
@pytest.mark.kubernetes
@pytest.mark.order(40925)
def test_metallb_bgp_peer_asn_mismatch(host):
    """Failed BGP sessions are reported with their peer address.

    Covers ER-ORCH-012 TC-FVT-033: a peer that does not establish is
    reported, and the run does not report success while a configured peer
    is down. Checks FRR BGP summary on each speaker for session state.
    Skipped on flat clusters.
    """
    tc = TC["metallb_bgp_peer_asn_mismatch"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_metallb_bgp_peer_asn_mismatch)


# ---------------------------------------------------------------------------
# TC-FVT-034: One BGP speaker per node, DaemonSet scoping, Calico CrossSubnet
# ---------------------------------------------------------------------------


@pytest.mark.functional
@pytest.mark.kubernetes
@pytest.mark.order(40926)
def test_metallb_bgp_daemonset_scoping(host):
    """DaemonSets scoped to speakers; Calico CrossSubnet; no TCP 179 on non-speakers.

    Covers ER-ORCH-012 TC-FVT-034: speaker and frr-k8s DaemonSets run only
    on speaker-labelled nodes, non-speaker worker nodes have no TCP 179
    listener, and Calico cross-subnet encapsulation is in CrossSubnet mode.
    Skipped on flat clusters.
    """
    tc = TC["metallb_bgp_daemonset_scoping"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_metallb_bgp_daemonset_scoping)


# ---------------------------------------------------------------------------
# TC-FVT-035: Speaker removal and zero-match peer selector
# ---------------------------------------------------------------------------


@pytest.mark.functional
@pytest.mark.kubernetes
@pytest.mark.destructive
@pytest.mark.order(40927)
def test_metallb_bgp_speaker_removal(host):
    """Removing a speaker label removes only that speaker.

    Covers ER-ORCH-012 TC-FVT-035: removing the speaker label from one node
    removes that node's speaker pod and BGP session while other speakers
    remain. Also checks that BGPPeers with zero-match selectors are detected.
    Destructive: temporarily removes a node label; the label is always
    restored. Skipped on flat clusters.
    """
    tc = TC["metallb_bgp_speaker_removal"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_metallb_bgp_speaker_removal)


# ---------------------------------------------------------------------------
# TC-FVT-038: One BGPPeer per speaker — count, routerID, selector, no stale peers
# Story: ER-ORCH-012-bgp-id-and-per-speaker-peers (AC-026)
# ---------------------------------------------------------------------------


@pytest.mark.functional
@pytest.mark.kubernetes
@pytest.mark.order(40928)
def test_metallb_bgp_one_peer_per_speaker(host):
    """BGPPeer count equals speaker count; each has routerID, selector, no stale peers.

    Covers ER-ORCH-012 TC-FVT-038 (AC-026):
    1. BGPPeer count equals the number of k8s_bgp.speakers.
    2. Sorted routerID list equals sorted bgp_id values from input; all distinct.
    3. Each peer's nodeSelector includes subnet, bgp-speaker, and bgp-speaker-ip labels.
    4. Each selector matches exactly one node (risk R-1).
    5. No stale Omnia-managed BGPPeers without speaker-IP selector remain.
    Skipped on flat clusters.
    """
    tc = BGP_TC["metallb_bgp_one_peer_per_speaker"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, lambda h: to_runtime_result(check_metallb_bgp_one_peer_per_speaker(h)))


# ---------------------------------------------------------------------------
# TC-FVT-039: BFDProfile conditional rendering
# ---------------------------------------------------------------------------


@pytest.mark.functional
@pytest.mark.kubernetes
@pytest.mark.order(40929)
def test_metallb_bgp_bfd_profile_conditional(host):
    """BFDProfile rendered only when bfd.enabled=true; peers reference it only then.

    Covers ER-ORCH-012 NFR-3 (sub-check of TC-FVT-038; pending dedicated test-plan ID):
    - bfd.enabled=false (default): no BFDProfile resource; bfdProfile absent from every peer.
    - bfd.enabled=true: exactly one BFDProfile resource; every peer carries bfdProfile.
    - BFDProfile values (receiveInterval, transmitInterval, detectMultiplier) match input.
    Skipped on flat clusters.
    """
    tc = BGP_TC["metallb_bgp_bfd_profile_conditional"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, lambda h: to_runtime_result(check_metallb_bgp_bfd_profile_conditional(h)))


# ---------------------------------------------------------------------------
# AC-026 FR-7: bgp-speaker-ip label on speaker nodes only (sub-check of TC-FVT-038)
# ---------------------------------------------------------------------------


@pytest.mark.functional
@pytest.mark.kubernetes
@pytest.mark.order(40930)
def test_metallb_bgp_speaker_ip_label(host):
    """omnia.dell.com/bgp-speaker-ip present on speaker nodes and absent elsewhere.

    Covers ER-ORCH-012 AC-026 FR-7 (sub-check of TC-FVT-038; pending dedicated test-plan ID):
    - Every speaker node carries bgp-speaker-ip equal to its node name with dots→dashes.
    - Non-speaker Kubernetes nodes do not carry bgp-speaker-ip.
    Skipped on flat clusters.
    """
    tc = BGP_TC["metallb_bgp_speaker_ip_label"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, lambda h: to_runtime_result(check_metallb_bgp_speaker_ip_label(h)))
