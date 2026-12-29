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

"""Unit tests for UFM max_scrape_size configuration and VMServiceScrape template rendering."""

import importlib
import json
import os
from pathlib import Path
from unittest.mock import MagicMock

import ansible.module_utils
import jinja2
import jsonschema
import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
TEMPLATE_PATH = (
    REPO_ROOT
    / "src"
    / "telemetry"
    / "roles"
    / "deploy_victoria"
    / "metrics"
    / "templates"
    / "victoria-operator-vmscrape.yaml.j2"
)
SCHEMA_PATH = (
    REPO_ROOT
    / "src"
    / "telemetry"
    / "plugins"
    / "module_utils"
    / "input_validation"
    / "schema"
    / "telemetry_config.json"
)

_MODULE_UTILS = os.path.abspath(
    os.path.join(
        os.path.dirname(__file__),
        "..", "..", "..",
        "src", "telemetry", "plugins", "module_utils",
    )
)
if _MODULE_UTILS not in ansible.module_utils.__path__:
    ansible.module_utils.__path__.insert(0, _MODULE_UTILS)

telemetry_validation = importlib.import_module(
    "ansible.module_utils.input_validation.validators.telemetry_validation"
)


def _base_telemetry_sources():
    """Return base telemetry_sources dictionary with default booleans."""
    return {
        "idrac": {"metrics_enabled": False},
        "powerscale": {"metrics_enabled": False, "logs_enabled": False},
        "ufm": {"metrics_enabled": True, "logs_enabled": False},
        "vast": {"metrics_enabled": False, "logs_enabled": False},
        "ldms": {"metrics_enabled": False},
        "ome": {"metrics_enabled": False, "logs_enabled": False},
    }


def _render_vmscrape(telemetry_config: dict) -> list[dict]:
    """Render victoria-operator-vmscrape.yaml.j2 with given telemetry_config."""
    template_content = TEMPLATE_PATH.read_text(encoding="utf-8")
    env = jinja2.Environment()
    env.filters["bool"] = bool
    template = env.from_string(template_content)

    sources = _base_telemetry_sources()
    if "telemetry_sources" in telemetry_config:
        sources.update(telemetry_config["telemetry_sources"])

    full_config = {
        "telemetry_sources": sources,
        "ufm_configuration": telemetry_config.get("ufm_configuration", {}),
        "vast_configuration": telemetry_config.get("vast_configuration", {}),
    }

    rendered = template.render(
        telemetry_config=full_config,
        telemetry_namespace="telemetry",
    )
    return [doc for doc in yaml.safe_load_all(rendered) if doc]


def _get_ufm_endpoint(docs: list[dict]) -> dict:
    """Find the ufm-infiniband-metrics VMServiceScrape and return its first endpoint."""
    for doc in docs:
        if (
            doc.get("kind") == "VMServiceScrape"
            and doc.get("metadata", {}).get("name") == "ufm-infiniband-metrics"
        ):
            endpoints = doc.get("spec", {}).get("endpoints", [])
            assert len(endpoints) > 0, "No endpoints found in ufm-infiniband-metrics"
            return endpoints[0]
    pytest.fail("ufm-infiniband-metrics VMServiceScrape document not found")


class TestUfmMaxScrapeSizeTemplate:
    """Tests for max_scrape_size in victoria-operator-vmscrape.yaml.j2."""

    def test_max_scrape_size_rendered_when_configured(self):
        """When max_scrape_size is set to '64MiB', it should appear on the UFM endpoint."""
        cfg = {
            "ufm_configuration": {
                "scrape_interval": "30s",
                "scrape_timeout": "15s",
                "tls_mode": "self_signed",
                "auth_mode": "none",
                "max_scrape_size": "64MiB",
            },
        }
        docs = _render_vmscrape(cfg)
        endpoint = _get_ufm_endpoint(docs)
        assert endpoint.get("max_scrape_size") == "64MiB"

    def test_max_scrape_size_rendered_with_mb_units(self):
        """When max_scrape_size is set to '32MB', it should render '32MB'."""
        cfg = {
            "ufm_configuration": {
                "scrape_interval": "30s",
                "scrape_timeout": "15s",
                "tls_mode": "self_signed",
                "auth_mode": "basic",
                "max_scrape_size": "32MB",
            },
        }
        docs = _render_vmscrape(cfg)
        endpoint = _get_ufm_endpoint(docs)
        assert endpoint.get("max_scrape_size") == "32MB"

    def test_max_scrape_size_omitted_when_empty_string(self):
        """When max_scrape_size is empty string, the key should NOT be present in endpoint."""
        cfg = {
            "ufm_configuration": {
                "scrape_interval": "30s",
                "scrape_timeout": "15s",
                "tls_mode": "self_signed",
                "auth_mode": "basic",
                "max_scrape_size": "",
            },
        }
        docs = _render_vmscrape(cfg)
        endpoint = _get_ufm_endpoint(docs)
        assert "max_scrape_size" not in endpoint

    def test_max_scrape_size_omitted_when_not_specified(self):
        """When max_scrape_size is absent from ufm_configuration, it is omitted."""
        cfg = {
            "ufm_configuration": {
                "scrape_interval": "30s",
                "scrape_timeout": "15s",
                "tls_mode": "self_signed",
                "auth_mode": "basic",
            },
        }
        docs = _render_vmscrape(cfg)
        endpoint = _get_ufm_endpoint(docs)
        assert "max_scrape_size" not in endpoint

    def test_vast_and_other_scrapes_do_not_have_max_scrape_size(self):
        """Other scrape jobs (e.g. VAST) should not be affected by UFM max_scrape_size."""
        cfg = {
            "telemetry_sources": {
                "ufm": {"metrics_enabled": True},
                "vast": {"metrics_enabled": True},
            },
            "ufm_configuration": {
                "max_scrape_size": "64MiB",
            },
            "vast_configuration": {
                "scrape_interval": "30s",
                "scrape_timeout": "15s",
                "metrics_path": "/api/prometheusmetrics/all",
            },
        }
        docs = _render_vmscrape(cfg)
        vast_doc = next(
            doc for doc in docs
            if doc.get("metadata", {}).get("name") == "vast-storage-metrics"
        )
        vast_endpoint = vast_doc.get("spec", {}).get("endpoints", [])[0]
        assert "max_scrape_size" not in vast_endpoint


class TestUfmMaxScrapeSizeValidation:
    """Tests for max_scrape_size validation in telemetry_validation.py."""

    def _call_validate(self, max_scrape_size_val):
        data = {
            "cluster_inventory": "",
            "telemetry_sources": {
                "idrac": {"metrics_enabled": False},
                "ldms": {"metrics_enabled": False},
                "powerscale": {"metrics_enabled": False, "logs_enabled": False},
                "ufm": {"metrics_enabled": True, "logs_enabled": False},
                "vast": {"metrics_enabled": False, "logs_enabled": False},
                "ome": {"metrics_enabled": False, "logs_enabled": False},
            },
            "telemetry_bridges": {
                "vector_ldms": {"metrics_enabled": False},
                "vector_ome": {"metrics_enabled": False, "logs_enabled": False},
            },
            "telemetry_sinks": {
                "victoria_metrics": {},
                "victoria_logs": {},
                "kafka": {},
            },
            "ufm_configuration": {
                "ufm_endpoint": "10.0.0.1",
                "max_scrape_size": max_scrape_size_val,
            },
        }
        return telemetry_validation.validate_telemetry_config(
            input_file_path="/fake/telemetry_config.yml",
            data=data,
            logger=MagicMock(),
            module=MagicMock(),
            omnia_base_dir="/opt/omnia",
            module_utils_base=_MODULE_UTILS,
            project_name="project_default",
        )

    def test_valid_max_scrape_size_accepted(self):
        """Valid size strings (e.g., '64MiB', '32MB', '128MB') should produce no errors."""
        for valid_size in ["16MB", "32MB", "64MiB", "128MB", "1GiB"]:
            errors = self._call_validate(valid_size)
            size_errors = [e for e in errors if "max_scrape_size" in str(e)]
            assert not size_errors, f"Expected {valid_size} to be valid, got: {size_errors}"

    def test_empty_or_omitted_max_scrape_size_accepted(self):
        """Empty string or omitted max_scrape_size should produce no errors."""
        for empty_val in ["", None]:
            errors = self._call_validate(empty_val)
            size_errors = [e for e in errors if "max_scrape_size" in str(e)]
            assert not size_errors, f"Expected {empty_val} to be valid, got: {size_errors}"

    def test_invalid_max_scrape_size_rejected(self):
        """Invalid units or formats (e.g., '64', '64M', '64 MB', 'abc') should be rejected."""
        for invalid_size in ["64", "64M", "64 MB", "abc", "-1MB", "0MB"]:
            errors = self._call_validate(invalid_size)
            size_errors = [e for e in errors if "max_scrape_size" in str(e)]
            assert len(size_errors) > 0, f"Expected {invalid_size} to be rejected"


class TestUfmMaxScrapeSizeSchema:
    """Tests for JSON schema validation of ufm_configuration.max_scrape_size."""

    @pytest.fixture(autouse=True)
    def load_schema(self):
        with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
            self.schema = json.load(f)
        self.prop_schema = (
            self.schema["properties"]["ufm_configuration"]["properties"]["max_scrape_size"]
        )

    def test_schema_allows_empty_string(self):
        """Schema must accept empty string for max_scrape_size."""
        jsonschema.validate("", self.prop_schema)

    def test_schema_accepts_valid_units(self):
        """Schema accepts binary (MiB, GiB) and decimal (MB, GB) units."""
        for valid in ["16MB", "32MB", "64MiB", "128MB", "1GiB", "512KB", "2TiB"]:
            jsonschema.validate(valid, self.prop_schema)

    def test_schema_rejects_invalid_values(self):
        """Schema rejects numbers without units, negative numbers, or invalid units."""
        for invalid in ["64", "64M", "64 MB", "invalid", "0MB", "-10MB"]:
            with pytest.raises(jsonschema.ValidationError):
                jsonschema.validate(invalid, self.prop_schema)
