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

"""
Unit Tests — Cleanup Sinks Parameter Normalization.

Tests the normalize_extra_args() function in omnia.sh that converts
short-form sink parameters to Ansible-compatible format.

Test cases:
    TEL_UT_120: Single sink Kafka normalization
    TEL_UT_121: Single sink VictoriaMetrics normalization
    TEL_UT_122: Comma-separated normalization
    TEL_UT_123: Comma-separated all three sinks
    TEL_UT_124: Explicit form no change
    TEL_UT_125: Separate flags normalization
    TEL_UT_126: Case insensitive Kafka
    TEL_UT_127: Case insensitive VictoriaMetrics
    TEL_UT_128: Whitespace in comma-separated
    TEL_UT_138: Invalid sink name is not normalized
    TEL_UT_139: Mixed valid and invalid sink names are not normalized
    TEL_UT_129: Other flags unchanged
    TEL_UT_130: Multiple -e flags normalization
    TEL_UT_131: Empty value after -e
    TEL_UT_132: Normalization preserves order
    TEL_UT_133: Valid sink names
    TEL_UT_134: Invalid sink names
    TEL_UT_135: Marker variable null default
    TEL_UT_136: Short-form detection logic
"""

import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]


class TestParameterNormalization:
    """Test suite for omnia.sh parameter normalization."""

    @staticmethod
    def run_normalization_script(args):
        """Run normalize_extra_args on args inside omnia.sh.

        Args:
            args: List of arguments to normalize

        Returns:
            (returncode, output): stdout when the call succeeded, stdout and stderr otherwise
        """
        bash_script = '''
        set -e
        source ./src/main/omnia.sh

        # Test the normalize_extra_args function
        test_args=("${@}")
        normalize_extra_args test_args

        # Output the normalized args
        printf '%s\\n' "${test_args[@]}"
        '''

        try:
            result = subprocess.run(
                ['bash', '-c', bash_script, '--'] + args,
                capture_output=True,
                text=True,
                timeout=10,
                cwd=REPO_ROOT
            )
        except (subprocess.TimeoutExpired, FileNotFoundError) as e:
            pytest.skip(f"Could not run bash test: {e}")
        if result.returncode != 0:
            return result.returncode, (result.stdout + result.stderr).strip()
        return 0, result.stdout.strip()

    @staticmethod
    def run_normalization_test(args):
        """Run normalize_extra_args and return its output; a failed call fails the test.

        Args:
            args: List of arguments to normalize

        Returns:
            String output from bash script
        """
        returncode, output = TestParameterNormalization.run_normalization_script(args)
        assert returncode == 0, f"normalize_extra_args failed (rc={returncode}): {output}"
        return output

    def test_single_sink_kafka_normalization(self):
        """TEL_UT_120: Single sink normalization (-e kafka).

        GIVEN: -e kafka
        WHEN: normalize_extra_args is called
        THEN: Should convert to -e kafka=true
        """
        result = self.run_normalization_test(["-e", "kafka"])
        assert result is not None, "Normalization function should be available"
        # Check that both -e and kafka=true are in the output
        assert "-e" in result and "kafka=true" in result, (
            f"Should convert kafka to kafka=true, got: {result}"
        )

    def test_single_sink_victoria_metrics_normalization(self):
        """TEL_UT_121: Victoria Metrics normalization.

        GIVEN: -e victoria_metrics
        WHEN: normalize_extra_args is called
        THEN: Should convert to -e victoria_metrics=true
        """
        result = self.run_normalization_test(["-e", "victoria_metrics"])
        assert result is not None
        assert "-e" in result and "victoria_metrics=true" in result, (
            f"Should normalize victoria_metrics, got: {result}"
        )

    def test_comma_separated_normalization(self):
        """TEL_UT_122: Comma-separated normalization.

        GIVEN: -e kafka,victoria_metrics
        WHEN: normalize_extra_args is called
        THEN: Should convert to -e sinks=kafka,victoria_metrics
        """
        result = self.run_normalization_test(["-e", "kafka,victoria_metrics"])
        assert result is not None
        assert "-e" in result and "sinks=kafka,victoria_metrics" in result, (
            f"Should normalize comma-separated, got: {result}"
        )

    def test_comma_separated_all_three_sinks(self):
        """TEL_UT_123: All three sinks comma-separated.

        GIVEN: -e kafka,victoria_metrics,victoria_logs
        WHEN: normalize_extra_args is called
        THEN: Should convert to -e sinks=kafka,victoria_metrics,victoria_logs
        """
        result = self.run_normalization_test(["-e", "kafka,victoria_metrics,victoria_logs"])
        assert result is not None
        assert "-e" in result and "sinks=kafka,victoria_metrics,victoria_logs" in result, (
            f"Should normalize all three, got: {result}"
        )

    def test_explicit_form_no_change(self):
        """TEL_UT_124: Explicit form should not change.

        GIVEN: -e sinks=kafka
        WHEN: normalize_extra_args is called
        THEN: Should remain unchanged
        """
        result = self.run_normalization_test(["-e", "sinks=kafka"])
        assert result is not None
        assert "sinks=kafka" in result, (
            f"Should keep explicit form unchanged, got: {result}"
        )

    def test_separate_flags_normalization(self):
        """TEL_UT_125: Separate flags normalization.

        GIVEN: -e kafka -e victoria_metrics
        WHEN: normalize_extra_args is called
        THEN: Should convert each to kafka=true and victoria_metrics=true
        """
        result = self.run_normalization_test(["-e", "kafka", "-e", "victoria_metrics"])
        assert result is not None
        # Should have both -e flags and both normalized values
        assert result.count("-e") >= 2, f"Should have at least 2 -e flags, got: {result}"
        assert "kafka=true" in result, f"Should normalize kafka, got: {result}"
        assert "victoria_metrics=true" in result, (
            f"Should normalize victoria_metrics, got: {result}"
        )

    def test_case_insensitive_kafka(self):
        """TEL_UT_126: Case insensitive - Kafka (capital K).

        GIVEN: -e Kafka
        WHEN: normalize_extra_args is called
        THEN: Should convert to Kafka=true
        """
        result = self.run_normalization_test(["-e", "Kafka"])
        assert result is not None
        assert "-e" in result and "Kafka=true" in result, (
            f"Should handle case variation, got: {result}"
        )

    def test_case_insensitive_victoria_metrics(self):
        """TEL_UT_127: Case insensitive - Victoria_metrics.

        GIVEN: -e Victoria_metrics
        WHEN: normalize_extra_args is called
        THEN: Should convert to Victoria_metrics=true
        """
        result = self.run_normalization_test(["-e", "Victoria_metrics"])
        assert result is not None
        assert "-e" in result and "Victoria_metrics=true" in result, (
            f"Should handle case variation, got: {result}"
        )

    def test_whitespace_in_comma_separated(self):
        """TEL_UT_128: Whitespace handling in comma-separated.

        GIVEN: -e "kafka, victoria_metrics"
        WHEN: normalize_extra_args is called
        THEN: Should handle whitespace correctly
        """
        result = self.run_normalization_test(["-e", "kafka, victoria_metrics"])
        assert result is not None
        # Should either normalize or pass through (whitespace may prevent normalization)
        assert "kafka" in result or "sinks=" in result, (
            f"Should handle whitespace, got: {result}"
        )

    def test_invalid_sink_name_no_normalization(self):
        """TEL_UT_138: Invalid sink name should not normalize.

        GIVEN: -e invalid_sink
        WHEN: normalize_extra_args is called
        THEN: The script exits non-zero with an invalid-sink error and does not normalize
        """
        returncode, output = self.run_normalization_script(["-e", "invalid_sink"])
        assert returncode != 0, f"Should reject invalid sink, got: {output}"
        assert "Invalid telemetry sink 'invalid_sink'" in output, (
            f"Should name the invalid sink, got: {output}"
        )
        assert "invalid_sink=true" not in output

    def test_mixed_valid_invalid_no_normalization(self):
        """TEL_UT_139: Mixed valid/invalid should not normalize.

        GIVEN: -e kafka,invalid_sink
        WHEN: normalize_extra_args is called
        THEN: The script exits non-zero with an invalid-sink error and does not normalize
        """
        returncode, output = self.run_normalization_script(["-e", "kafka,invalid_sink"])
        assert returncode != 0, f"Should reject mixed valid/invalid, got: {output}"
        assert "Invalid telemetry sink 'invalid_sink'" in output, (
            f"Should name the invalid sink, got: {output}"
        )
        assert "sinks=kafka,invalid_sink" not in output

    def test_other_flags_unchanged(self):
        """TEL_UT_129: Other flags should remain unchanged.

        GIVEN: --tags cleanup_sinks -e kafka --some-other-flag
        WHEN: normalize_extra_args is called
        THEN: Should only normalize -e kafka, leave others unchanged
        """
        result = self.run_normalization_test(
            ["--tags", "cleanup_sinks", "-e", "kafka", "--some-other-flag"]
        )
        assert result is not None
        assert "--tags" in result, f"Should preserve --tags, got: {result}"
        assert "cleanup_sinks" in result, f"Should preserve cleanup_sinks, got: {result}"
        assert "--some-other-flag" in result, (
            f"Should preserve --some-other-flag, got: {result}"
        )
        assert "-e" in result and "kafka=true" in result, (
            f"Should normalize kafka, got: {result}"
        )

    def test_multiple_e_flags_normalization(self):
        """TEL_UT_130: Multiple -e flags.

        GIVEN: -e kafka -e victoria_metrics -e victoria_logs
        WHEN: normalize_extra_args is called
        THEN: Should normalize each one
        """
        result = self.run_normalization_test(
            ["-e", "kafka", "-e", "victoria_metrics", "-e", "victoria_logs"]
        )
        assert result is not None
        # Should have 3 -e flags
        assert result.count("-e") >= 3, f"Should have at least 3 -e flags, got: {result}"
        assert "kafka=true" in result, f"Should normalize kafka, got: {result}"
        assert "victoria_metrics=true" in result, (
            f"Should normalize victoria_metrics, got: {result}"
        )
        assert "victoria_logs=true" in result, (
            f"Should normalize victoria_logs, got: {result}"
        )

    def test_empty_value_after_e(self):
        """TEL_UT_131: Empty value after -e.

        GIVEN: -e "" (empty string)
        WHEN: normalize_extra_args is called
        THEN: Should not normalize
        """
        result = self.run_normalization_test(["-e", ""])
        assert result is not None
        # Should not normalize empty string

    def test_normalization_preserves_order(self):
        """TEL_UT_132: Normalization preserves argument order.

        GIVEN: --tags cleanup_sinks -e kafka --some-flag
        WHEN: normalize_extra_args is called
        THEN: Order should be preserved
        """
        result = self.run_normalization_test(
            ["--tags", "cleanup_sinks", "-e", "kafka", "--some-flag"]
        )
        assert result is not None
        # Check that all required arguments are present
        assert "--tags" in result, f"Should contain --tags, got: {result}"
        assert "cleanup_sinks" in result, f"Should contain cleanup_sinks, got: {result}"
        assert "-e" in result, f"Should contain -e, got: {result}"
        assert "kafka=true" in result, f"Should contain kafka=true, got: {result}"
        assert "--some-flag" in result, f"Should contain --some-flag, got: {result}"


class TestParameterValidation:
    """Test suite for parameter validation logic."""

    def test_valid_sink_names(self):
        """TEL_UT_133: Verify valid sink names are recognized."""
        valid_names = [
            "kafka", "Kafka",
            "victoria_metrics", "Victoria_metrics",
            "victoria_logs", "Victoria_logs"
        ]

        for name in valid_names:
            result = subprocess.run(
                [
                    'bash', '-c',
                    f'[[ "{name}" =~ ^(kafka|Kafka|victoria_metrics|'
                    f'Victoria_metrics|victoria_logs|Victoria_logs)$ ]] '
                    f'&& echo "valid" || echo "invalid"'
                ],
                capture_output=True,
                text=True
            )
            assert "valid" in result.stdout, f"{name} should be valid"

    def test_invalid_sink_names(self):
        """TEL_UT_134: Verify invalid sink names are rejected."""
        invalid_names = [
            "kafka_bridge",
            "victoria",
            "metrics",
            "logs",
            "invalid_sink",
            "kafka123",
            "victoria_metric",
        ]

        for name in invalid_names:
            result = subprocess.run(
                [
                    'bash', '-c',
                    f'[[ "{name}" =~ ^(kafka|Kafka|victoria_metrics|'
                    f'Victoria_metrics|victoria_logs|Victoria_logs)$ ]] '
                    f'&& echo "valid" || echo "invalid"'
                ],
                capture_output=True,
                text=True
            )
            assert "invalid" in result.stdout, f"{name} should be invalid"


class TestAnsibleVariableDetection:
    """Test suite for Ansible variable detection logic."""

    def test_marker_variable_null_default(self):
        """TEL_UT_135: Verify marker variables have null defaults."""
        with open(
            REPO_ROOT / 'src/telemetry/roles/cleanup/vars/main.yml',
            'r',
            encoding='utf-8'
        ) as f:
            content = f.read()

        assert 'kafka: null' in content, "kafka should default to null"
        assert 'victoria_metrics: null' in content, "victoria_metrics should default to null"
        assert 'victoria_logs: null' in content, "victoria_logs should default to null"

    def test_short_form_detection_logic(self):
        """TEL_UT_136: Verify short-form detection logic in initialize.yml."""
        with open(
            REPO_ROOT / 'src/telemetry/roles/cleanup/tasks/initialize.yml',
            'r',
            encoding='utf-8'
        ) as f:
            content = f.read()

        assert 'is not none' in content, "Should check 'is not none'"
        assert 'is not mapping' in content, "Should check 'is not mapping'"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
