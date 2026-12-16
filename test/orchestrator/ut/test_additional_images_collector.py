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

"""Node image pre-pull references built from catalog image entries."""

import importlib.util
from pathlib import Path

import ansible.module_utils

_PLUGINS = Path(__file__).resolve().parents[3] / "src" / "orchestrator" / "plugins"
if str(_PLUGINS / "module_utils") not in ansible.module_utils.__path__:
    ansible.module_utils.__path__.insert(0, str(_PLUGINS / "module_utils"))

_MODULE_PATH = _PLUGINS / "modules" / "additional_images_collector.py"
_spec = importlib.util.spec_from_file_location("additional_images_collector", _MODULE_PATH)
collector = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(collector)

DIGEST = "sha256:" + "a" * 64
NAME = "registry.k8s.io/pause"


def _catalog(**image_fields):
    package = {"name": NAME, "packagetype": "image", **image_fields}
    return {"catalog": {
        "functionallayer": [{"name": "service_kube_node_x86_64", "components": ["k8s"]}],
        "groups": {"k8s": {"components": ["pause"]}},
        "packages": {"pause": package},
    }}


def _entry(**image_fields):
    (images,) = collector.collect_images_from_catalog(_catalog(**image_fields)).values()
    return images[0]


def test_tag_and_digest_pull_by_tag_and_carry_digest():
    """ORCH_UT_385: A pinned image is still pre-pulled by tag; tag+digest is the pinned ref."""
    assert _entry(tag="3.10.1", digest=DIGEST) == {
        "package": NAME, "tag": "3.10.1", "digest": DIGEST, "pull_ref": f"{NAME}:3.10.1",
        "pinned_ref": f"{NAME}:3.10.1@{DIGEST}"}


def test_tag_only_entry_is_unchanged():
    """ORCH_UT_386: A tag-only image keeps the existing pull reference."""
    assert _entry(tag="3.10.1") == {"package": NAME, "tag": "3.10.1",
                                    "pull_ref": f"{NAME}:3.10.1"}


def test_digest_only_entry_pulls_by_digest():
    """ORCH_UT_387: A digest-only image keeps pulling by digest."""
    assert _entry(digest=DIGEST) == {"package": NAME, "digest": DIGEST,
                                     "pull_ref": f"{NAME}@{DIGEST}"}


def test_untagged_unpinned_entry_defaults_to_latest():
    """ORCH_UT_388: An image with neither tag nor digest keeps the 'latest' default."""
    assert _entry()["pull_ref"] == f"{NAME}:latest"
