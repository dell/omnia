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

"""Kubernetes core images are pinned by tag+digest from the catalog.

orchestrator_setup builds ``catalog_image_refs`` ("name:tag" -> "name:tag@sha256:...")
from the catalog. kube-vip reads it directly; kubeadm-managed images are pinned
on the node by ``omnia-kubeadm-pinned-images.sh`` (kubeadm ``--patches``), and
kube-proxy by ``kubectl set image``. Images without a digest keep their tag.
"""

from __future__ import annotations

import json
import os
import re
import stat
import subprocess
import textwrap
from pathlib import Path

import jinja2
import pytest
import yaml

pytestmark = pytest.mark.unit

_REPO_ROOT = Path(__file__).resolve().parents[3]
_ROLES = _REPO_ROOT / "src" / "orchestrator" / "roles"
_SETUP_TASKS = _ROLES / "orchestrator_setup" / "tasks" / "main.yml"
_K8S_CONFIG_TASKS = _ROLES / "k8s_config" / "tasks" / "create_k8s_config_nfs.yml"
_TEMPLATES = _ROLES / "provision_common" / "templates"
_INCLUDE = _TEMPLATES / "kubeadm_pinned_images.yaml.j2"
_MS = _TEMPLATES / "metadata_svc"
_CP_FIRST = _MS / "ms-group-service_kube_control_plane_first_x86_64.yaml.j2"
_CP_JOIN = _MS / "ms-group-service_kube_control_plane_x86_64.yaml.j2"
_WORKER = _MS / "ms-group-service_kube_node_x86_64.yaml.j2"
_SHIPPED_CATALOGS = sorted(
    [_REPO_ROOT / "src" / "main" / "samples" / "catalog_rhel.json"]
    + list((_REPO_ROOT / "src" / "main" / "samples" / "catalogs").rglob("*.json")))

PATCH_DIR_VAR = "kubeadm_patch_dir"
DIGEST = "sha256:" + "b" * 64
KUBEADM_IMAGES = [
    "registry.k8s.io/kube-apiserver:v1.35.1",
    "registry.k8s.io/kube-controller-manager:v1.35.1",
    "registry.k8s.io/kube-scheduler:v1.35.1",
    "registry.k8s.io/kube-proxy:v1.35.1",
    "registry.k8s.io/coredns/coredns:v1.13.1",
    "registry.k8s.io/pause:3.10.1",
    "registry.k8s.io/etcd:3.6.6-0",
]


def _env():
    return jinja2.Environment(trim_blocks=True, undefined=jinja2.StrictUndefined)


def _task(path, name):
    tasks = yaml.safe_load(path.read_text(encoding="utf-8"))
    return next(task for task in tasks if task.get("name") == name)


def _build_refs(catalog):
    task = _task(_SETUP_TASKS, "Build pinned image references from the catalog")
    expression = task["ansible.builtin.set_fact"]["catalog_image_refs"]
    rendered = _env().from_string(expression).render(catalog_data=catalog)
    return yaml.safe_load(rendered)


def _digest_pattern():
    task = _task(_SETUP_TASKS, "Validate pinned image digests")
    (condition,) = task["ansible.builtin.assert"]["that"]
    return re.search(r"reject\('match', '([^']+)'\)", condition).group(1)


def _digest_conflicts(catalog):
    task = _task(_SETUP_TASKS, "Validate one digest per catalog image name and tag")
    expression = task["vars"]["_catalog_image_digest_conflicts"]
    return yaml.safe_load(_env().from_string(expression).render(catalog_data=catalog))


def _catalog(*packages):
    return {"catalog": {"packages": {f"pkg{i}": pkg for i, pkg in enumerate(packages)}}}


def _render_include(refs, tmp_path):
    rendered = _env().from_string(_INCLUDE.read_text(encoding="utf-8")).render(
        hostvars={"localhost": {"catalog_image_refs": refs}},
        kubeadm_patch_dir=str(tmp_path / "patches"),
        kube_proxy_image_ref_file=str(tmp_path / "kube-proxy-image.ref"),
    )
    (entry,) = yaml.safe_load(textwrap.dedent(rendered))
    return entry


def _run_script(content, tmp_path, crictl_exit=0):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fakes = {
        "kubeadm": "#!/bin/bash\nprintf '%s\\n' " + " ".join(KUBEADM_IMAGES) + "\n",
        "crictl": f"#!/bin/bash\necho \"$*\" >> {tmp_path}/crictl.log\nexit {crictl_exit}\n",
    }
    for name, body in fakes.items():
        path = bin_dir / name
        path.write_text(body, encoding="utf-8")
        path.chmod(path.stat().st_mode | stat.S_IEXEC)
    script = tmp_path / "pin.sh"
    script.write_text(content, encoding="utf-8")
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}"}
    return subprocess.run(["bash", str(script), "1.35.1"], env=env, capture_output=True,
                          text=True, check=False)


def _pinned(*images):
    return {image: f"{image}@{DIGEST}" for image in images}


@pytest.mark.parametrize("catalog_path", _SHIPPED_CATALOGS, ids=lambda p: p.name)
def test_shipped_catalogs_build_tag_and_digest_refs(catalog_path):
    """ORCH_UT_390: Every shipped catalog image becomes name:tag@sha256 and passes the check."""
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    refs = _build_refs(catalog)
    images = [p for p in catalog["catalog"]["packages"].values() if p.get("packagetype") == "image"]
    assert refs and len(refs) == len({f"{p['name']}:{p['tag']}" for p in images})
    pattern = re.compile(_digest_pattern())
    for pkg in images:
        ref = refs[f"{pkg['name']}:{pkg['tag']}"]
        assert ref == f"{pkg['name']}:{pkg['tag']}@{pkg['digest']}"
        assert pattern.match(ref)


def test_refs_keep_tag_only_and_skip_untagged_and_non_images():
    """ORCH_UT_391: No digest keeps name:tag; untagged images and non-image packages are skipped."""
    refs = _build_refs(_catalog(
        {"name": "docker.io/a/pinned", "packagetype": "image", "tag": "1", "digest": DIGEST},
        {"name": "docker.io/a/tagonly", "packagetype": "image", "tag": "2"},
        {"name": "docker.io/a/untagged", "packagetype": "image", "digest": DIGEST},
        {"name": "kubeadm-1.35.1", "packagetype": "rpm"},
    ))
    assert refs == {
        "docker.io/a/pinned:1": f"docker.io/a/pinned:1@{DIGEST}",
        "docker.io/a/tagonly:2": "docker.io/a/tagonly:2",
    }


@pytest.mark.parametrize("bad", ["sha256:" + "a" * 63, "sha256:" + "A" * 64, "md5:" + "a" * 64])
def test_digest_check_rejects_malformed_digests(bad):
    """ORCH_UT_392: The orchestrator digest check rejects malformed catalog digests."""
    assert not re.match(_digest_pattern(), f"docker.io/a/b:1@{bad}")


def test_conflicting_digests_for_one_name_and_tag_are_rejected():
    """ORCH_UT_420: One name:tag with two digests, or with and without one, fails;
    identical duplicates and the shipped catalogs pass."""
    other = "sha256:" + "c" * 64
    image = {"name": "docker.io/a/b", "packagetype": "image", "tag": "1"}
    assert _digest_conflicts(_catalog({**image, "digest": DIGEST},
                                      {**image, "digest": other})) == ["docker.io/a/b:1"]
    assert _digest_conflicts(_catalog({**image, "digest": DIGEST}, image)) == ["docker.io/a/b:1"]
    assert _digest_conflicts(_catalog({**image, "digest": DIGEST},
                                      {**image, "digest": DIGEST})) == []
    assert _digest_conflicts(_catalog({**image, "digest": DIGEST},
                                      {**image, "tag": "2", "digest": other})) == []
    task = _task(_SETUP_TASKS, "Validate one digest per catalog image name and tag")
    assert task["ansible.builtin.assert"]["that"] == ["_catalog_image_digest_conflicts | length == 0"]
    names = [t.get("name") for t in yaml.safe_load(_SETUP_TASKS.read_text(encoding="utf-8"))]
    assert names.index(task["name"]) < names.index("Build pinned image references from the catalog")
    for path in _SHIPPED_CATALOGS:
        assert _digest_conflicts(json.loads(path.read_text(encoding="utf-8"))) == [], path.name


@pytest.mark.parametrize("refs, expected", [
    ({"ghcr.io/kube-vip/kube-vip:v1.2.2": f"ghcr.io/kube-vip/kube-vip:v1.2.2@{DIGEST}"},
     f"ghcr.io/kube-vip/kube-vip:v1.2.2@{DIGEST}"),
    ({}, "ghcr.io/kube-vip/kube-vip:v1.2.2"),
], ids=["pinned", "no-digest-keeps-tag"])
def test_kube_vip_image_uses_catalog_digest_with_tag_fallback(refs, expected):
    """ORCH_UT_393: kube_vip_image is tag+digest when pinned, otherwise the old name:tag."""
    task = _task(_K8S_CONFIG_TASKS,
                 "Compose kube-vip image reference from package, tag and catalog digest")
    expression = task["ansible.builtin.set_fact"]["kube_vip_image"]
    rendered = _env().from_string(expression).render(
        hostvars={"localhost": {"catalog_image_refs": refs}},
        kube_vip_package="ghcr.io/kube-vip/kube-vip", kube_vip_tag="v1.2.2")
    assert rendered.strip() == expected


def test_pin_script_writes_kubeadm_patches_and_kube_proxy_ref(tmp_path):
    """ORCH_UT_394: The node script pulls tag+digest and writes one patch per kubeadm component."""
    entry = _render_include(_pinned(*KUBEADM_IMAGES), tmp_path)
    assert entry["path"] == "/usr/local/bin/omnia-kubeadm-pinned-images.sh"
    result = _run_script(entry["content"], tmp_path)
    assert result.returncode == 0, result.stderr
    patches = {p.name: json.loads(p.read_text()) for p in (tmp_path / "patches").iterdir()}
    expected_paths = {
        "kube-apiserver+json.json": "/spec/containers/0/image",
        "kube-controller-manager+json.json": "/spec/containers/0/image",
        "kube-scheduler+json.json": "/spec/containers/0/image",
        "etcd+json.json": "/spec/containers/0/image",
        "corednsdeployment+json.json": "/spec/template/spec/containers/0/image",
    }
    assert set(patches) == set(expected_paths)
    for name, path in expected_paths.items():
        (op,) = patches[name]
        assert op["op"] == "replace" and op["path"] == path
        assert op["value"].endswith(f"@{DIGEST}") and ":" in op["value"].split("@")[0]
    assert (tmp_path / "kube-proxy-image.ref").read_text().strip() == \
        f"registry.k8s.io/kube-proxy:v1.35.1@{DIGEST}"
    pulls = (tmp_path / "crictl.log").read_text().splitlines()
    assert pulls == [f"pull {image}@{DIGEST}" for image in KUBEADM_IMAGES]


def test_pin_script_keeps_tag_when_no_digest_and_fails_on_pull_error(tmp_path):
    """ORCH_UT_395: No digest is warned and keeps the tag; a failed pinned pull fails the script."""
    entry = _render_include(_pinned("registry.k8s.io/kube-apiserver:v1.35.1"), tmp_path)
    result = _run_script(entry["content"], tmp_path)
    assert result.returncode == 0, result.stderr
    assert [p.name for p in (tmp_path / "patches").iterdir()] == ["kube-apiserver+json.json"]
    assert "no catalog digest for registry.k8s.io/etcd:3.6.6-0" in result.stdout
    assert not (tmp_path / "kube-proxy-image.ref").exists()

    failing = tmp_path / "failing"
    failing.mkdir()
    entry = _render_include(_pinned(*KUBEADM_IMAGES), failing)
    assert _run_script(entry["content"], failing, crictl_exit=1).returncode != 0


def test_rendered_script_is_safe_for_cloud_init_jinja(tmp_path):
    """ORCH_UT_396: The rendered script has no Jinja delimiters (cloud-init renders it)."""
    content = _render_include(_pinned(*KUBEADM_IMAGES), tmp_path)["content"]
    for delimiter in ("{{", "{%", "{#", "#}", "%}"):
        assert delimiter not in content


def test_control_plane_templates_pass_patches_and_keep_join_contract():
    """ORCH_UT_397: init and join use --patches; join-file regex and workers stay unchanged."""
    first = _CP_FIRST.read_text(encoding="utf-8")
    join = _CP_JOIN.read_text(encoding="utf-8")
    worker = _WORKER.read_text(encoding="utf-8")
    patches_flag = "--patches {{ " + PATCH_DIR_VAR + " }}"
    for text in (first, join):
        assert "{% include 'kubeadm_pinned_images.yaml.j2' %}" in text
        pull = text.index(
            "kubeadm config images pull --kubernetes-version={{ service_k8s_version }}")
        pin = text.index("/usr/local/bin/omnia-kubeadm-pinned-images.sh {{ service_k8s_version }}")
        kubelet = text.index("systemctl start kubelet.service", pull)
        assert pull < pin < kubelet
    init_flags = r"--apiserver-cert-extra-sans \{\{ kube_vip \}\} \\\n\s+"
    assert re.search(init_flags + re.escape(patches_flag), first)
    # Join uses a RAM join config; --patches cannot be combined with --config, so the
    # control-plane JoinConfiguration carries the patches directory instead.
    assert 'kubeadm join --config "$LOCAL_PATH"' in join and "--patches" not in join
    assert 'patches:\n              directory: "{{ ' + PATCH_DIR_VAR + ' }}"' in first
    assert "--patches" not in worker and "omnia-kubeadm-pinned-images" not in worker


def test_first_control_plane_pins_kube_proxy_after_api_ready():
    """ORCH_UT_398: kube-proxy is pinned after the API is ready, before strictARP."""
    first = _CP_FIRST.read_text(encoding="utf-8")
    ready = first.index("Kubernetes API did not become ready within 10 minutes.")
    pin = first.index("kubectl -n kube-system set image daemonset/kube-proxy")
    strict_arp = first.index("Updating strictARP to true in kube-proxy configmap")
    assert ready < pin < strict_arp
    assert 'if [ -s "{{ kube_proxy_image_ref_file }}" ]; then' in first


def test_patch_dir_is_outside_the_wiped_kubernetes_state():
    """ORCH_UT_399: Patch files live outside /etc/kubernetes, which is wiped before init."""
    vars_file = _ROLES / "provision_common" / "vars" / "main.yml"
    role_vars = yaml.safe_load(vars_file.read_text(encoding="utf-8"))
    for key in (PATCH_DIR_VAR, "kube_proxy_image_ref_file"):
        assert role_vars[key].startswith("/etc/omnia/")
    for text in (_CP_FIRST.read_text(encoding="utf-8"), _CP_JOIN.read_text(encoding="utf-8")):
        assert "for state_dir in /var/lib/etcd /var/lib/kubelet /etc/kubernetes; do" in text
