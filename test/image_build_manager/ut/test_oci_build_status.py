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
# Applicable rules used: CG-CONFIG-001.5
# ****
"""Unit tests for the build_status.yml oci section template (TC-UT-008).

Covers FR-1.2, AC-001, AC-004 and NFR-5. The real template is rendered with fixture
data, so no registry, build or Ansible run is required. The five cases of the test
plan are covered: full section, packaging failure, push failure, deleted local image
and no OCI data.
"""

# Test names describe the case, so per-test docstrings are redundant.
# pylint: disable=missing-function-docstring,duplicate-code

from pathlib import Path

import jinja2
import yaml
from ansible.plugins.filter.core import FilterModule

REPO_ROOT = Path(__file__).resolve().parents[3]
ROLE_DIR = REPO_ROOT / "src/image_build_manager/roles/build_os_images"
SLURM, LOGIN = "slurm_node_rhel_10_2_x86_64", "login_node_rhel_10_2_x86_64"
DIGEST = "sha256:" + "a" * 64
EXISTING_KEYS = {"functional_group", "kernel", "initrd", "image"}
OCI_KEYS = {"registry_mode", "reference", "external_reference", "digest", "push_status",
            "pushed_at", "retained", "architecture", "tags", "annotations", "error"}


def _render(results, s3_endpoint="http://192.0.2.10:9000"):
    env = jinja2.Environment(undefined=jinja2.Undefined, keep_trailing_newline=True)
    filters = FilterModule().filters()
    env.filters.update({name: filters[name] for name in ("to_json", "dict2items")})
    source = (ROLE_DIR / "templates/build_status.yml.j2").read_text(encoding="utf-8")
    template = env.from_string(source)
    images = {"x86_64": [
        {"functional_group": SLURM, "kernel": "boot-images/a/vmlinuz",
         "initrd": "boot-images/a/initramfs.img", "image": "boot-images/a/rootfs.squashfs"},
        {"functional_group": LOGIN, "kernel": "boot-images/b/vmlinuz",
         "initrd": "boot-images/b/initramfs.img", "image": "boot-images/b/rootfs.squashfs"},
    ]}
    rendered = template.render(
        build_completed_images=images, status_image_build_type="image-thrillhouse",
        admin_nic_ip="192.0.2.10", oim_hostname="omniacp.omnia.test",
        s3_configurations={"bucket": "boot-images"},
        **({"s3_endpoint": s3_endpoint} if s3_endpoint else {}),
        hostvars={"localhost": {"oci_publish_results": results} if results is not None else {}},
    )
    return yaml.safe_load(rendered)


def _entries(status):
    return status["functional_group_images"][0]["x86_64"]


def _result(**extra):
    base = {"registry_mode": "local", "reference": "registry.example.com:5000/oim/img:2.3.0.0",
            "digest": DIGEST, "architecture": "amd64", "tags": ["10.2", "2.3.0.0"],
            "annotations": {"io.dell.omnia.published_by": "buildstream"},
            "retained": True, "push_status": "not_configured", "local_repo": "internal-only"}
    base.update(extra)
    return base


def test_imgbm_ut_250_full_external_section_after_a_verified_push():
    pushed = _result(registry_mode="external", push_status="pushed",
                     external_reference="harbor.example.com/omnia/oim/img:2.3.0.0",
                     pushed_at="2026-12-01T10:00:00Z")
    status = _render({SLURM: pushed})
    slurm, login = _entries(status)
    oci = slurm["oci"]
    assert oci["registry_mode"] == "external" and oci["push_status"] == "pushed"
    assert oci["external_reference"] == pushed["external_reference"]
    assert oci["reference"] == pushed["reference"] and oci["digest"] == DIGEST
    assert oci["retained"] is True and oci["pushed_at"] == "2026-12-01T10:00:00Z"
    assert oci["tags"] == pushed["tags"] and oci["annotations"] == pushed["annotations"]
    assert oci["architecture"] == "amd64" and "oci" not in login
    assert set(oci) <= OCI_KEYS and "local_repo" not in oci
    assert status["overall_status"] == "success"


def test_imgbm_ut_251_full_local_section_without_an_external_registry():
    oci = _entries(_render({SLURM: _result()}))[0]["oci"]
    assert oci["registry_mode"] == "local" and oci["push_status"] == "not_configured"
    assert oci["retained"] is True and oci["reference"] and oci["digest"] == DIGEST
    assert "external_reference" not in oci and "pushed_at" not in oci and "error" not in oci


def test_imgbm_ut_252_packaging_failure_holds_only_the_error():
    status = _render({SLURM: {"error": "OCI packaging failed (class: not_found)"}})
    assert _entries(status)[0]["oci"] == {"error": "OCI packaging failed (class: not_found)"}
    assert status["overall_status"] == "success"


def test_imgbm_ut_253_push_failure_keeps_a_complete_local_section_and_the_error():
    failed = _result(push_status="failed", error="OCI push failed (class: auth)")
    oci = _entries(_render({LOGIN: failed}))[1]["oci"]
    assert oci["registry_mode"] == "local" and oci["retained"] is True
    assert oci["push_status"] == "failed" and oci["error"] == failed["error"]
    assert oci["reference"] and oci["digest"] == DIGEST
    assert "external_reference" not in oci and "pushed_at" not in oci


def test_imgbm_ut_254_deleted_local_image_has_no_reference_and_retained_false():
    deleted = _result(retained=False)
    del deleted["reference"]
    oci = _entries(_render({SLURM: deleted}))[0]["oci"]
    assert oci["retained"] is False and "reference" not in oci
    assert oci["digest"] == DIGEST and oci["push_status"] == "not_configured"


def test_imgbm_ut_255_no_oci_data_renders_no_oci_section_and_keeps_existing_keys():
    for results in (None, {}):
        status = _render(results)
        assert status["overall_status"] == "success"
        for entry in _entries(status):
            assert set(entry) == EXISTING_KEYS


def test_imgbm_ut_256_existing_keys_keep_their_values_beside_the_oci_section():
    slurm, login = _entries(_render({SLURM: _result()}))
    assert slurm["kernel"] == "boot-images/a/vmlinuz" and slurm["initrd"].endswith("initramfs.img")
    assert slurm["image"].endswith("rootfs.squashfs") and set(slurm) == EXISTING_KEYS | {"oci"}
    assert set(login) == EXISTING_KEYS


def test_imgbm_ut_257_every_copy_is_written_from_the_same_template():
    tasks = yaml.safe_load((ROLE_DIR / "tasks/write_build_status.yml").read_text(encoding="utf-8"))
    written = {task["name"]: task["ansible.builtin.template"] for task in tasks
               if "ansible.builtin.template" in task}
    assert set(written) == {"Write latest project-level build_status.yml",
                            "Write catalog-version build_status.yml",
                            "Write versioned build_status copy"}
    assert all(spec["src"].endswith("templates/build_status.yml.j2") for spec in written.values())


def test_imgbm_ut_258_publish_tasks_record_retained_push_status_and_pushed_at():
    text = (ROLE_DIR / "tasks/publish_oci_image.yml").read_text(encoding="utf-8")
    assert text.count("'retained': true") == 3
    for status in ("not_configured", "pushed", "failed"):
        assert f"'push_status': '{status}'" in text
    pushed_block = text.split("'push_status': 'pushed'")[1][:200]
    assert text.count("'pushed_at'") == 1 and "'pushed_at'" in pushed_block


def test_imgbm_ut_259_failure_text_uses_the_push_module_message_with_its_error_class():
    text = (ROLE_DIR / "tasks/publish_oci_image.yml").read_text(encoding="utf-8")
    failed_text = text.split("_fg_failed_text: >-", 1)[1].split("_fg_error_text:", 1)[0]
    item_msg = "(_fg_failed_items | first | default({})).msg"
    assert "stderr" in failed_text and item_msg in failed_text
    assert failed_text.index("stderr") < failed_text.index(item_msg)
    assert failed_text.index(item_msg) < failed_text.index("ansible_failed_result.msg")


def test_imgbm_ut_260_endpoint_defaults_to_the_oim_hostname_and_a_given_endpoint_wins():
    """No s3_endpoint: the status names the OIM host (hostname contract); a given one is kept."""
    assert _render({}, s3_endpoint=None)["s3_configurations"]["endpoint_url"] == "http://omniacp.omnia.test:9000"
    assert _render({})["s3_configurations"]["endpoint_url"] == "http://192.0.2.10:9000"
