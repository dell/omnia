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

"""Functions of the pipeline library, run on the OIM."""

from .release_qualification_func import (
    CADENCE_STAGES,
    MINIMUM_RELEASE_SUITE_MEMBERS,
    REQUIRED_FG_TESTS,
    TRACE_REQUIRED_PHASES,
    GitLabModeRunEvidence,
    ImmutableCadenceEvidenceArtifact,
    SingleBuildQualificationReport,
    SuiteMemberResult,
    canonical_instance,
    evaluate_cadence_evidence_artifact,
    evaluate_dual_gitlab_cadence_evidence,
    evaluate_single_build_release_qualification,
    is_git_sha,
    verify_airgap_network_trace,
)

__all__ = [
    "CADENCE_STAGES",
    "MINIMUM_RELEASE_SUITE_MEMBERS",
    "REQUIRED_FG_TESTS",
    "TRACE_REQUIRED_PHASES",
    "GitLabModeRunEvidence",
    "ImmutableCadenceEvidenceArtifact",
    "SingleBuildQualificationReport",
    "SuiteMemberResult",
    "canonical_instance",
    "evaluate_cadence_evidence_artifact",
    "evaluate_dual_gitlab_cadence_evidence",
    "evaluate_single_build_release_qualification",
    "is_git_sha",
    "verify_airgap_network_trace",
]
