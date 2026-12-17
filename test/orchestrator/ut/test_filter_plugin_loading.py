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

"""Unit test verifying standalone loading of the functional_group_config filter plugin (C5)."""

import importlib.util
from pathlib import Path


def test_filter_plugin_standalone_loading_registers_filters():
    """Filter plugin loads without parent package and registers has_matching_build_image."""
    repo_root = Path(__file__).resolve().parents[3]
    plugin_path = repo_root / "src/orchestrator/plugins/filter/functional_group_config.py"

    assert plugin_path.is_file(), f"Filter plugin not found at: {plugin_path}"

    spec = importlib.util.spec_from_file_location("functional_group_config", str(plugin_path))
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert hasattr(module, "FilterModule")
    filters = module.FilterModule().filters()
    assert "has_matching_build_image" in filters and "resolve_functional_group_config" in filters
