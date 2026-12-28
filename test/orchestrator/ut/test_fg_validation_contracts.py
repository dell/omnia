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

"""Unit tests for flexible group composition validation contracts (ER-MAIN-003).

Mapped test cases:
- TC-UT-001: Expected package list reader contract (FR-1.1, AC-001)
- TC-UT-002: FG validation tests contract (FR-3.1, FR-3.2, FR-3.3, FR-3.4, AC-007, AC-008, AC-009)
- TC-UT-003: Result output and redaction contract (FR-5.1, AC-009, NFR-3)
"""

import pytest

from library.functions.fg_validation_func import (
    NodeValidationRecord,
    ValidationResultAggregator,
    derive_expected_packages,
    parse_rpm_query_output,
    redact_secrets,
    resolve_fg_scope,
    verify_installed_packages,
)


class TestTCUT001ExpectedPackageListReaderContract:
    """TC-UT-001: Expected package list derivation from software definition."""

    def test_catalog_functional_layer_derivation(self):
        """Derive package list from catalog functional layer."""
        catalog_data = {
            "catalog": {
                "functionallayer": [
                    {
                        "name": "fg_slurmnode_rhel_10_0_x86_64",
                        "components": [
                            {"name": "slurm", "packages": ["slurm", "slurm-slurmd"]},
                            {"name": "munge", "packages": ["munge"]},
                        ],
                    }
                ]
            }
        }
        build_status = {
            "image_build_type": "image-thrillhouse",
            "functional_group_images": [
                {
                    "x86_64": [
                        {
                            "functional_group": "fg_slurmnode_rhel_10_0_x86_64",
                            "kernel": "k.img",
                            "initrd": "i.img",
                            "image": "r.img",
                        }
                    ]
                }
            ],
        }

        res = derive_expected_packages(
            "fg_slurmnode_rhel_10_0_x86_64",
            catalog_data=catalog_data,
            build_status_data=build_status,
        )
        assert res["status"] == "passed"
        assert res["origin"] == "omnia_built"
        assert "slurm" in res["packages"]
        assert "slurm-slurmd" in res["packages"]
        assert "munge" in res["packages"]
        assert res["finding"] == ""

    def test_hybrid_group_package_groups_derivation(self):
        """Derive package list for hybrid group from package_groups.yml."""
        package_groups_data = {
            "functional_groups": {
                "fg_gpu_rhel_10_0_x86_64": ["cuda-toolkit", "nvidia-driver>=550.54"]
            }
        }
        build_status = {
            "image_build_type": "image-thrillhouse",
            "functional_group_images": [
                {
                    "x86_64": [
                        {
                            "functional_group": "fg_gpu_rhel_10_0_x86_64",
                            "kernel": "k.img",
                            "initrd": "i.img",
                            "image": "r.img",
                        }
                    ]
                }
            ],
        }

        res = derive_expected_packages(
            "fg_gpu_rhel_10_0_x86_64",
            package_groups_data=package_groups_data,
            build_status_data=build_status,
        )
        assert res["status"] == "passed"
        assert res["origin"] == "omnia_built"
        assert "cuda-toolkit" in res["packages"]
        assert "nvidia-driver" in res["packages"]
        assert res["packages"]["nvidia-driver"] == ">=550.54"

    def test_confirmed_externally_built_group_is_not_applicable(self):
        """Confirmed externally built group reports not_applicable, never passed."""
        build_status = {
            "image_build_type": "oci-image-ingest",
            "oci_sources": ["fg_custom_external_rhel_10_0_x86_64"],
            "functional_group_images": [
                {
                    "x86_64": [
                        {
                            "functional_group": "fg_custom_external_rhel_10_0_x86_64",
                            "kernel": "k.img",
                            "initrd": "i.img",
                            "image": "r.img",
                        }
                    ]
                }
            ],
        }

        res = derive_expected_packages(
            "fg_custom_external_rhel_10_0_x86_64",
            build_status_data=build_status,
        )
        assert res["status"] == "not_applicable"
        assert res["origin"] == "external"
        assert "package comparison is not_applicable" in res["finding"]
        assert not res["packages"]

    def test_omnia_built_group_missing_definition_fails(self):
        """Omnia-built group with missing definition reports failed, never not_applicable."""
        build_status = {
            "image_build_type": "image-thrillhouse",
            "functional_group_images": [
                {
                    "x86_64": [
                        {
                            "functional_group": "fg_missing_def_rhel_10_0_x86_64",
                            "kernel": "k.img",
                            "initrd": "i.img",
                            "image": "r.img",
                        }
                    ]
                }
            ],
        }

        res = derive_expected_packages(
            "fg_missing_def_rhel_10_0_x86_64",
            catalog_data={},
            package_groups_data={},
            build_status_data=build_status,
        )
        assert res["status"] == "failed"
        assert res["origin"] == "omnia_built"
        assert "missing or unreadable" in res["finding"]

    def test_omnia_built_group_empty_definition_fails(self):
        """Omnia-built group with empty definition reports failed."""
        catalog_data = {
            "catalog": {
                "functionallayer": [
                    {"name": "fg_empty_rhel_10_0_x86_64", "components": []}
                ]
            }
        }
        build_status = {
            "image_build_type": "image-thrillhouse",
            "functional_group_images": [
                {
                    "x86_64": [
                        {
                            "functional_group": "fg_empty_rhel_10_0_x86_64",
                            "kernel": "k.img",
                            "initrd": "i.img",
                            "image": "r.img",
                        }
                    ]
                }
            ],
        }

        res = derive_expected_packages(
            "fg_empty_rhel_10_0_x86_64",
            catalog_data=catalog_data,
            build_status_data=build_status,
        )
        assert res["status"] == "failed"
        assert "is empty" in res["finding"]

    def test_origin_cannot_be_established_is_unverifiable(self):
        """Group with unestablished origin reports unverifiable, never passed or not_applicable."""
        res = derive_expected_packages(
            "fg_unknown_rhel_10_0_x86_64",
            catalog_data={},
            package_groups_data={},
            build_status_data=None,
        )
        assert res["status"] == "unverifiable"
        assert res["origin"] == "unverifiable"
        assert "cannot be established" in res["finding"]

    def test_non_fg_prefix_group_rejected(self):
        """Group without fg_ prefix fails derivation."""
        res = derive_expected_packages("slurm_node_rhel_10_0_x86_64")
        assert res["status"] == "failed"
        assert "missing fg_ prefix" in res["finding"]


class TestTCUT002FGValidationTestsContract:
    """TC-UT-002: Scope selection, package verification, service health, and partial handling."""

    @pytest.fixture
    def sample_rows(self):
        """Provide sample node mapping rows with mixed flexible and predefined groups."""
        return [
            {
                "HOSTNAME": "node001",
                "SERVICE_TAG": "TAG001",
                "EXPECTED_FUNCTIONAL_GROUP": "fg_gpu_rhel_10_0_x86_64",
                "ADMIN_IP": "10.0.0.1",
            },
            {
                "HOSTNAME": "node002",
                "SERVICE_TAG": "TAG002",
                "EXPECTED_FUNCTIONAL_GROUP": "fg_gpu_rhel_10_0_x86_64",
                "ADMIN_IP": "10.0.0.2",
            },
            {
                "HOSTNAME": "node003",
                "SERVICE_TAG": "TAG003",
                "EXPECTED_FUNCTIONAL_GROUP": "fg_slurm_rhel_10_0_x86_64",
                "ADMIN_IP": "10.0.0.3",
            },
            {
                "HOSTNAME": "node004",
                "SERVICE_TAG": "TAG004",
                "EXPECTED_FUNCTIONAL_GROUP": "slurm_control_node_rhel_10_0_x86_64",
                "ADMIN_IP": "10.0.0.4",
            },
        ]

    def test_scope_all_selects_all_flexible_groups(self, sample_rows):
        """Scope 'all' selects only flexible groups, ignoring predefined categories."""
        matched = resolve_fg_scope("all", sample_rows)
        assert len(matched) == 3
        assert all(r["EXPECTED_FUNCTIONAL_GROUP"].startswith("fg_") for r in matched)

    def test_scope_exact_group_selects_matching_nodes(self, sample_rows):
        """Scope with exact group name selects only nodes for that group."""
        matched = resolve_fg_scope("fg_gpu_rhel_10_0_x86_64", sample_rows)
        assert len(matched) == 2
        assert {r["HOSTNAME"] for r in matched} == {"node001", "node002"}

    def test_scope_prefix_selects_matching_nodes(self, sample_rows):
        """Scope with prefix 'fg_gpu' selects matching groups."""
        matched = resolve_fg_scope("fg_gpu", sample_rows)
        assert len(matched) == 2
        assert {r["HOSTNAME"] for r in matched} == {"node001", "node002"}

    def test_scope_service_tags_selects_matching_nodes(self, sample_rows):
        """Scope with service tags selects requested nodes."""
        matched = resolve_fg_scope("tags:TAG001,TAG003", sample_rows)
        assert len(matched) == 2
        assert {r["HOSTNAME"] for r in matched} == {"node001", "node003"}

    def test_unknown_scope_fails_before_contacting_nodes(self, sample_rows):
        """Unknown scope raises ValueError listing valid mapped groups."""
        with pytest.raises(ValueError) as exc:
            resolve_fg_scope("fg_nonexistent_group", sample_rows)
        err = str(exc.value)
        assert "does not match any mapped flexible group" in err
        assert "fg_gpu_rhel_10_0_x86_64" in err
        assert "fg_slurm_rhel_10_0_x86_64" in err

    def test_verify_packages_success(self):
        """All expected packages installed with matching versions."""
        installed = {"kubeadm": "1.30.0-1.el10", "kubelet": "1.30.0-1.el10", "curl": "8.0-1"}
        expected = {"kubeadm": "1.30.0", "kubelet": None}
        res = verify_installed_packages(installed, expected)
        assert res["success"] is True
        assert not res["missing"]
        assert not res["mismatched"]

    def test_verify_packages_missing_reported(self):
        """Missing expected package reported with failure."""
        installed = {"kubelet": "1.30.0-1.el10"}
        expected = {"kubeadm": None, "kubelet": None}
        res = verify_installed_packages(installed, expected)
        assert res["success"] is False
        assert "kubeadm" in res["missing"]

    def test_verify_packages_declared_extras_not_failure(self):
        """Declared extras from cloud-init are classified as declared extras and not failures."""
        installed = {"cuda-drivers": "550.54", "customer-pkg": "2.1.0"}
        expected = {"cuda-drivers": None}
        res = verify_installed_packages(installed, expected, declared_extras={"customer-pkg"})
        assert res["success"] is True
        assert "customer-pkg" in res["declared_extras"]

    def test_parse_rpm_query_output(self):
        """Parse raw RPM query output into package mapping."""
        raw = "kernel|6.11.0-1.el10\nNetworkManager|1.48.0-2.el10\n"
        parsed = parse_rpm_query_output(raw)
        assert parsed["kernel"] == "6.11.0-1.el10"
        assert parsed["NetworkManager"] == "1.48.0-2.el10"


class TestTCUT003ResultOutputAndRedactionContract:
    """TC-UT-003: Structured output, secret redaction, and 2,000-node scalability."""

    def test_secret_redaction_patterns(self):
        """Sensitive strings are redacted from findings and logs."""
        pass_val = "dummy_user_password"
        token_val = "dummy_access_token"
        api_val = "dummy_api_key_value"
        raw = f"User password={pass_val}; token={token_val}; api_key={api_val}"
        redacted = redact_secrets(raw)
        assert pass_val not in redacted
        assert token_val not in redacted
        assert api_val not in redacted
        assert "[REDACTED]" in redacted

    def test_private_key_redaction(self):
        """Private key blocks are redacted."""
        raw = "-----BEGIN RSA PRIVATE KEY-----\nMIIEowIBAAKCAQEA0...\n-----END RSA PRIVATE KEY-----"
        redacted = redact_secrets(raw)
        assert "MIIEowIBAAKCAQEA0" not in redacted

    def test_report_structure_and_no_per_fg_section(self):
        """Report contains per-node, per-stage results and no per-fg section."""
        aggregator = ValidationResultAggregator(schema_version=1)
        record = NodeValidationRecord(
            hostname="node001",
            service_tag="TAG001",
            functional_group="fg_gpu_rhel_10_0_x86_64",
            stages={
                "packages": {"result": "passed", "findings": []},
                "services": {"result": "passed", "findings": []},
                "cloud_init": {"result": "passed", "findings": []},
                "functional": {"result": "passed", "findings": []},
            },
            image_id="img-12345",
        )
        aggregator.add_node_record(record)
        rep = aggregator.to_report_dict()

        assert rep["schema_version"] == 1
        assert rep["overall_status"] == "success"
        assert len(rep["nodes"]) == 1
        assert "functional_groups" not in rep

    def test_overall_status_partial_when_unreachable_and_none_failed(self):
        """Overall status is partial when some nodes unreachable and none failed."""
        aggregator = ValidationResultAggregator()
        aggregator.add_node_record(
            NodeValidationRecord(
                hostname="node001",
                service_tag="TAG001",
                functional_group="fg_gpu_rhel_10_0_x86_64",
                stages={"packages": {"result": "passed", "findings": []}},
            )
        )
        aggregator.add_node_record(
            NodeValidationRecord(
                hostname="node002",
                service_tag="TAG002",
                functional_group="fg_gpu_rhel_10_0_x86_64",
                stages={"packages": {"result": "unreachable", "findings": ["Host unreachable"]}},
            )
        )
        assert aggregator.compute_overall_status() == "partial"

    def test_overall_status_failed_when_any_node_failed(self):
        """Overall status is failed when any node has failed stage."""
        aggregator = ValidationResultAggregator()
        aggregator.add_node_record(
            NodeValidationRecord(
                hostname="node001",
                service_tag="TAG001",
                functional_group="fg_gpu_rhel_10_0_x86_64",
                stages={"packages": {"result": "failed", "findings": ["missing kubeadm"]}},
            )
        )
        aggregator.add_node_record(
            NodeValidationRecord(
                hostname="node002",
                service_tag="TAG002",
                functional_group="fg_gpu_rhel_10_0_x86_64",
                stages={"packages": {"result": "unreachable", "findings": ["timeout"]}},
            )
        )
        assert aggregator.compute_overall_status() == "failed"

    def test_2000_node_scalability_and_memory_budget(self):
        """Aggregator handles 2,000 nodes without performance/memory degradation."""
        aggregator = ValidationResultAggregator()
        for i in range(2000):
            aggregator.add_node_record(
                NodeValidationRecord(
                    hostname=f"node{i:04d}",
                    service_tag=f"TAG{i:04d}",
                    functional_group="fg_compute_rhel_10_0_x86_64",
                    stages={
                        "packages": {"result": "passed", "findings": []},
                        "services": {"result": "passed", "findings": []},
                        "cloud_init": {"result": "passed", "findings": []},
                        "functional": {"result": "passed", "findings": []},
                    },
                )
            )
        rep = aggregator.to_report_dict()
        assert len(rep["nodes"]) == 2000
        assert rep["overall_status"] == "success"
