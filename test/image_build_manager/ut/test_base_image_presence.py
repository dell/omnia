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
"""The base image cache skips a version only when its image is still in the local registry.

The package hash alone says the content is unchanged, not that the image exists. A cleanup
that removes the base image leaves the hash file, so the build must rebuild the base when
its tag is gone.
"""

import ast
import base64
import pathlib

import jinja2
import pytest
import yaml

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
TASKS = REPO_ROOT / "src" / "image_build_manager" / "roles" / "build_os_images" / "tasks"
ARCH_FILES = ("build_base_image_x86_64.yml", "build_base_image_aarch64.yml")
DECIDE_TASK = "Determine which base image versions need rebuild"
PROBE_TASK = "Check the base image tags present in the local registry"
HASH = "h-current"


def _tasks(file_name):
    return yaml.safe_load((TASKS / file_name).read_text(encoding="utf-8"))


def _decide(file_name, prev_hash, local_tags, force_rebuild=False):
    """Render the real rebuild and cached decisions for one version, 10.2."""
    task = next(t for t in _tasks(file_name) if t.get("name") == DECIDE_TASK)
    env = jinja2.Environment()
    env.filters["bool"] = bool
    env.filters["b64decode"] = lambda value: base64.b64decode(value).decode()
    env.tests["failed"] = lambda result: bool(result.get("failed"))
    context = {
        "force_rebuild": force_rebuild,
        "_base_image_versions": ["10.2"],
        "_base_pkg_hashes": {"10.2": HASH},
        "_prev_base_hashes": {"results": [] if prev_hash is None else [{
            "item": "10.2",
            "content": base64.b64encode(prev_hash.encode()).decode(),
        }]},
        "_base_local_tags": {"stdout_lines": local_tags},
    }
    return {
        key: ast.literal_eval(env.from_string(value).render(**context).strip())
        for key, value in task["ansible.builtin.set_fact"].items()
    }


@pytest.mark.parametrize("file_name", ARCH_FILES)
class TestBaseImagePresence:
    """IMGBM_UT_251 to IMGBM_UT_257: base image cache decision."""

    def test_hash_match_and_tag_present_is_cached(self, file_name):
        """IMGBM_UT_251: unchanged content with its image present skips the build."""
        decision = _decide(file_name, HASH, ["10.2"])
        assert decision["_base_versions_cached"] == ["10.2"]
        assert decision["_base_versions_to_build"] == []

    def test_hash_match_and_tag_missing_is_rebuilt(self, file_name):
        """IMGBM_UT_252: unchanged content with its image deleted rebuilds the base."""
        decision = _decide(file_name, HASH, [])
        assert decision["_base_versions_to_build"] == ["10.2"]
        assert decision["_base_versions_cached"] == []

    def test_other_tags_do_not_count(self, file_name):
        """IMGBM_UT_253: a different tag in the repository does not satisfy the version."""
        decision = _decide(file_name, HASH, ["10.0", "latest"])
        assert decision["_base_versions_to_build"] == ["10.2"]

    def test_hash_change_is_rebuilt(self, file_name):
        """IMGBM_UT_254: changed content rebuilds even when the image exists."""
        decision = _decide(file_name, "h-old", ["10.2"])
        assert decision["_base_versions_to_build"] == ["10.2"]
        assert decision["_base_versions_cached"] == []

    def test_no_previous_hash_is_rebuilt(self, file_name):
        """IMGBM_UT_255: a version with no hash file is built."""
        decision = _decide(file_name, None, ["10.2"])
        assert decision["_base_versions_to_build"] == ["10.2"]

    def test_force_rebuild_overrides_cache(self, file_name):
        """IMGBM_UT_256: force_rebuild rebuilds a cached, present base image."""
        decision = _decide(file_name, HASH, ["10.2"], force_rebuild=True)
        assert decision["_base_versions_to_build"] == ["10.2"]
        assert decision["_base_versions_cached"] == []

    def test_probe_runs_before_decision(self, file_name):
        """IMGBM_UT_257: the local tag probe precedes the decision and never fails the play."""
        names = [t.get("name") for t in _tasks(file_name)]
        assert names.index(PROBE_TASK) < names.index(DECIDE_TASK)
        probe = next(t for t in _tasks(file_name) if t.get("name") == PROBE_TASK)
        assert probe["failed_when"] is False
        assert probe["changed_when"] is False
        assert probe["register"] == "_base_local_tags"
        assert "regctl tag ls" in probe["ansible.builtin.shell"]
