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

"""BSM_UT_005_005: render and validate complete CI routing (ER-BSM-005 FR-4, FR-5, AC-004/005/006).

HLD BSM-005-C5, IF-5, IF-9, D15. Runs against the real managed CI documents and
executes the real deploy and cleanup child-pipeline generators offline.
"""

import json
import subprocess
import sys

import pytest
import yaml

from .conftest import CI_DIR, ROLES

pytestmark = pytest.mark.unit

TAGS = ("on-prem", "hpc-cluster", "site:a/b+1")
CI_FILES = sorted(p.name for p in CI_DIR.glob(".gitlab-ci*.yml"))


def _sources():
    return {name: (CI_DIR / name).read_text(encoding="utf-8") for name in CI_FILES}


def _jobs(document, ci):
    return {
        k: v for k, v in document.items() if k not in ci.GLOBAL_KEYWORDS and isinstance(v, dict)
    }


def test_inventory_matches_every_document_with_runner_jobs(bs):
    """GIVEN the shipped CI set THEN exactly the documents with Runner jobs are routed (IF-9)."""
    ci = bs.util("ci_routing")
    routed = set()
    for name, text in _sources().items():
        jobs = _jobs(yaml.safe_load(text), ci)
        if any("trigger" not in body and not job.startswith(".") for job, body in jobs.items()):
            routed.add(name)
    assert routed == set(ci.ROUTED_DOCUMENTS)
    assert set(bs.util("ci_routing").ROUTED_DOCUMENTS) <= set(CI_FILES)


def test_every_routed_document_carries_the_tags_in_default(bs):
    """GIVEN a non-empty policy THEN each routed document has default.tags and no job
    tags (AC-004)."""
    ci = bs.util("ci_routing")
    rendered, report = ci.render_all(_sources(), TAGS)
    for name, text in rendered.items():
        document = yaml.safe_load(text)
        jobs = _jobs(document, ci)
        assert not any("tags" in body for body in jobs.values()), name
        if name in ci.ROUTED_DOCUMENTS:
            assert document["default"]["tags"] == list(TAGS), name
        else:
            assert "default" not in document and text == _sources()[name]
    assert sum(r["runner_jobs"] for r in report) >= 20


def test_existing_default_settings_are_preserved(bs):
    """GIVEN a document with before_script in default THEN rendering keeps it."""
    ci = bs.util("ci_routing")
    source = _sources()[".gitlab-ci-build.yml"]
    before = yaml.safe_load(source)["default"]
    after = yaml.safe_load(ci.render(".gitlab-ci-build.yml", source, TAGS))["default"]
    assert {k: v for k, v in after.items() if k != "tags"} == before


def test_empty_policy_renders_byte_identical_documents(bs):
    """GIVEN the empty policy THEN no generated tags key appears (AC-005)."""
    rendered, _ = bs.util("ci_routing").render_all(_sources(), ())
    assert rendered == _sources()


def test_hosted_sources_and_hosted_push_stay_untagged():
    """GIVEN hosted mode THEN the shipped templates carry no tags and hosted push is unchanged
    (AC-006)."""
    for text in _sources().values():
        assert "\n  tags:" not in text
    push = (ROLES / "hosted_gitlab" / "tasks" / "push_ci_files.yml").read_text(encoding="utf-8")
    assert "render_ci_routing" not in push


@pytest.mark.parametrize(
    "mutation,needle",
    [
        (
            lambda s: s.replace(
                "summary:\n  stage: summary\n", "summary:\n  stage: summary\n  tags: [cloud]\n", 1
            ),
            "declares its own tags",
        ),
        (lambda s: s + "\ndefault:\n  image: x\n", "more than one default"),
        (lambda s: s + "\n  broken: [\n", "not valid YAML"),
    ],
)
def test_conflicts_and_invalid_documents_fail_before_push(bs, mutation, needle):
    """GIVEN a job override, duplicate default or invalid YAML THEN validation fails (AC-004)."""
    ci = bs.util("ci_routing")
    sources = _sources()
    sources[".gitlab-ci-build.yml"] = mutation(sources[".gitlab-ci-build.yml"])
    with pytest.raises(ci.RoutingError) as excinfo:
        ci.render_all(sources, TAGS)
    assert needle in str(excinfo.value) and ".gitlab-ci-build.yml" in str(excinfo.value)


def test_uncovered_and_unrouted_documents_are_detected(bs):
    """GIVEN missing default tags, a missing document or Runner jobs in the parent THEN fail."""
    ci = bs.util("ci_routing")
    build = _sources()[".gitlab-ci-build.yml"]
    with pytest.raises(ci.RoutingError, match="does not carry"):
        ci.validate(".gitlab-ci-build.yml", build, TAGS)
    with pytest.raises(ci.RoutingError, match="although the policy is empty"):
        ci.validate(".gitlab-ci-build.yml", ci.render(".gitlab-ci-build.yml", build, TAGS), ())
    sources = _sources()
    del sources[".gitlab-ci-cleanup-child-template.yml"]
    with pytest.raises(ci.RoutingError, match="missing"):
        ci.render_all(sources, TAGS)
    with pytest.raises(ci.RoutingError, match="not routed"):
        ci.validate(".gitlab-ci.yml", "probe:\n  script: [echo]\n", TAGS)


def test_variables_never_appear_in_diagnostics(bs):
    """GIVEN a conflicting job whose script holds a secret THEN the error names only the job."""
    ci = bs.util("ci_routing")
    text = "default:\n  image: x\njob:\n  tags: [x]\n  script: ['echo glpat-SECRETVALUE']\n"
    with pytest.raises(ci.RoutingError) as excinfo:
        ci.validate(".gitlab-ci-build.yml", text, TAGS)
    assert "glpat" not in str(excinfo.value) and "'job'" in str(excinfo.value)


def test_tags_are_serialized_not_interpolated(bs):
    """GIVEN tags with YAML-significant characters THEN they parse back exactly (NFR-3)."""
    ci = bs.util("ci_routing")
    text = ci.render(
        ".gitlab-ci-deploy.yml", _sources()[".gitlab-ci-deploy.yml"], ("a:b", "1.0", "true")
    )
    assert yaml.safe_load(text)["default"]["tags"] == ["a:b", "1.0", "true"]
    assert '  tags: ["a:b", "1.0", "true"]' in text


def _generator(pipeline):
    script = "\n".join(
        yaml.safe_load((CI_DIR / pipeline).read_text(encoding="utf-8"))["list_images"]["script"]
    )
    start = script.index("<< 'GENERATE_CHILD_PIPELINE'\n") + len("<< 'GENERATE_CHILD_PIPELINE'\n")
    return script[start : script.index("\nGENERATE_CHILD_PIPELINE", start)]


@pytest.mark.parametrize(
    "pipeline,template,output",
    [
        (".gitlab-ci-deploy.yml", ".gitlab-ci-deploy-child-template.yml", "deploy_child.yml"),
        (".gitlab-ci-cleanup.yml", ".gitlab-ci-cleanup-child-template.yml", "cleanup_child.yml"),
    ],
)
def test_generated_child_pipelines_inherit_the_template_default(
    bs, tmp_path, pipeline, template, output
):
    """GIVEN a run-time child pipeline THEN every generated job inherits default.tags
    (AC-004, D15)."""
    ci = bs.util("ci_routing")
    rendered = tmp_path / template
    rendered.write_text(ci.render(template, _sources()[template], TAGS), encoding="utf-8")
    (tmp_path / "images_response.json").write_text(
        json.dumps(
            {
                "image_groups": [
                    {
                        "image_group_id": "group-a",
                        "job_id": "job-1",
                        "status": "BUILT",
                        "images": [{"role": "compute"}],
                        "created_at": "now",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    subprocess.run(
        [sys.executable, "-c", _generator(pipeline)],
        cwd=tmp_path,
        check=True,
        env={"TEMPLATE_FILE": str(rendered), "PATH": "/usr/bin:/bin"},
        capture_output=True,
    )
    child = yaml.safe_load((tmp_path / output).read_text(encoding="utf-8"))
    jobs = _jobs(child, ci)
    assert child["default"]["tags"] == list(TAGS)
    assert "group-a" in jobs and not any("tags" in body for body in jobs.values())


def test_module_rejects_path_traversal_names(bs):
    """GIVEN a CI file name with a path THEN rendering refuses it (CG-INPUT-001.5)."""
    module = bs.module("render_ci_routing")
    for bad in ("../x.yml", "/etc/passwd", ".", ""):
        with pytest.raises(bs.util("ci_routing").RoutingError):
            module._checked_name(bad)  # pylint: disable=protected-access
    assert (
        module._checked_name(".gitlab-ci.yml") == ".gitlab-ci.yml"
    )  # pylint: disable=protected-access
