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

"""Kubernetes add-ons, node pre-pull and HPC images pinned by tag+digest.

Covers pin_manifest_images (Calico, MetalLB, PowerScale CSI values), the
nfs-subdir Helm tag, snapshot-controller, the crictl pre-pull of pinned refs,
and the Apptainer list and download script (digest checked in Pulp, pulled by tag).
"""

from __future__ import annotations

import importlib.util
import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import jinja2
import pytest
import yaml

pytestmark = pytest.mark.unit

_REPO_ROOT = Path(__file__).resolve().parents[3]
_ORCH = _REPO_ROOT / "src" / "orchestrator"
_ROLES = _ORCH / "roles"
_MODULE = _ORCH / "plugins" / "modules" / "pin_manifest_images.py"
_K8S_TASKS = _ROLES / "k8s_config" / "tasks" / "create_k8s_config_nfs.yml"
_PS_TASKS = _ROLES / "k8s_config" / "tasks" / "get_powerscale_dependencies.yml"
_PC_TEMPLATES = _ROLES / "provision_common" / "templates"
_CP_FIRST = (_PC_TEMPLATES / "metadata_svc"
             / "ms-group-service_kube_control_plane_first_x86_64.yaml.j2")
_PS_SCRIPT = _PC_TEMPLATES / "powerscale" / "deploy_powerscale_csi.sh.j2"
_PULL_TEMPLATE = _PC_TEMPLATES / "pull_additional_images.yaml.j2"
_SLURM_TEMPLATES = _ROLES / "slurm_config" / "templates"
_LIST_TEMPLATE = _SLURM_TEMPLATES / "container_image.list.j2"
_DOWNLOAD_TEMPLATE = _SLURM_TEMPLATES / "download_container_image.sh.j2"

_spec = importlib.util.spec_from_file_location("pin_manifest_images", _MODULE)
pinner = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pinner)

D1 = "sha256:" + "1" * 64
D2 = "sha256:" + "2" * 64
HPL = "nvcr.io/nvidia/hpc-benchmarks:25.09"
SNAP = "registry.k8s.io/sig-storage/snapshot-controller:v8.5.0"
NFS = "registry.k8s.io/sig-storage/nfs-subdir-external-provisioner"


def _env():
    env = jinja2.Environment(trim_blocks=True, undefined=jinja2.StrictUndefined)
    env.filters["from_yaml"] = yaml.safe_load
    return env


def _task(path, name):
    tasks = yaml.safe_load(path.read_text(encoding="utf-8"))
    for task in tasks:
        if task.get("name") == name:
            return task
        for inner in task.get("block", []):
            if inner.get("name") == name:
                return inner
    raise AssertionError(f"task not found: {name}")


def _executable(path, body):
    path.write_text(body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


def test_pin_text_pins_only_catalog_images_by_tag_and_digest():
    """ORCH_UT_400: image lines get name:tag@digest; a different existing digest is kept."""
    refs = {"docker.io/calico/node:v3.32.1": f"docker.io/calico/node:v3.32.1@{D1}",
            "quay.io/metallb/speaker:v0.16.1": f"quay.io/metallb/speaker:v0.16.1@{D2}",
            "docker.io/a/tagonly:1": "docker.io/a/tagonly:1"}
    text = ("kind: DaemonSet\n"
            "          image: quay.io/calico/node:v3.32.1\n"
            "        - image: \"quay.io/metallb/speaker:v0.16.1\"\n"
            f"    image: quay.io/metallb/speaker:v0.16.1@{D1}\n"
            "    image: docker.io/a/tagonly:1\n"
            "    image: docker.io/unknown/x:2\n"
            "    imagePullPolicy: IfNotPresent\n")
    pinned_text, pinned, unpinned, conflicting = pinner.pin_text(
        text, refs, match_across_registries=True)
    assert pinned_text.splitlines() == [
        "kind: DaemonSet",
        f"          image: quay.io/calico/node:v3.32.1@{D1}",
        f"        - image: \"quay.io/metallb/speaker:v0.16.1@{D2}\"",
        f"    image: quay.io/metallb/speaker:v0.16.1@{D1}",
        "    image: docker.io/a/tagonly:1",
        "    image: docker.io/unknown/x:2",
        "    imagePullPolicy: IfNotPresent",
    ]
    assert pinned == ["quay.io/calico/node:v3.32.1", "quay.io/metallb/speaker:v0.16.1"]
    assert unpinned == ["docker.io/a/tagonly:1", "docker.io/unknown/x:2"]
    assert conflicting == ["quay.io/metallb/speaker:v0.16.1"]
    assert pinner.pin_text(pinned_text, refs, match_across_registries=True)[0] == pinned_text


def test_pin_text_cross_registry_match_is_opt_in_and_unambiguous():
    """ORCH_UT_401: Another registry matches only when enabled and with exactly one digest."""
    text = "  image: quay.io/calico/cni:v1\n"
    single = {"docker.io/calico/cni:v1": f"docker.io/calico/cni:v1@{D1}"}
    assert pinner.pin_text(text, single) == (text, [], ["quay.io/calico/cni:v1"], [])
    assert pinner.pin_text(text, single, match_across_registries=True)[0] == (
        f"  image: quay.io/calico/cni:v1@{D1}\n")
    ambiguous = {**single, "ghcr.io/calico/cni:v1": f"ghcr.io/calico/cni:v1@{D2}"}
    assert pinner.pin_text(text, ambiguous, match_across_registries=True) == (
        text, [], ["quay.io/calico/cni:v1"], [])


def test_pull_policy_added_after_pinned_images_only_when_missing():
    """ORCH_UT_417: IfNotPresent is added to pinned containers lacking one, never overwritten."""
    refs = {"quay.io/a/x:1": f"quay.io/a/x:1@{D1}", "quay.io/a/y:2": f"quay.io/a/y:2@{D2}"}
    text = ("      containers:\n"
            "      - image: quay.io/a/x:1\n"
            "        name: x\n"
            "      - name: y\n"
            "        image: quay.io/a/y:2\n"
            "        imagePullPolicy: Always\n"
            "      - name: z\n"
            "        image: quay.io/a/unknown:3\n"
            "        name2: z")
    out = pinner.pin_text(text, refs, "IfNotPresent")[0]
    assert out.splitlines() == [
        "      containers:",
        f"      - image: quay.io/a/x:1@{D1}",
        "        imagePullPolicy: IfNotPresent",
        "        name: x",
        "      - name: y",
        f"        image: quay.io/a/y:2@{D2}",
        "        imagePullPolicy: Always",
        "      - name: z",
        "        image: quay.io/a/unknown:3",
        "        name2: z"]
    assert pinner.pin_text(out, refs, "IfNotPresent")[0] == out
    assert pinner.pin_text(text, refs)[0].count("imagePullPolicy") == 1


def test_pull_policy_check_stays_inside_the_list_item():
    """ORCH_UT_419: A "- image:" item gets IfNotPresent even after an item with a policy,
    and a policy written first ("- imagePullPolicy:") is not added twice."""
    refs = {"quay.io/a/x:1": f"quay.io/a/x:1@{D1}", "quay.io/a/y:2": f"quay.io/a/y:2@{D2}"}
    text = ("    containers:\n"
            "    - image: quay.io/a/x:1\n"
            "      imagePullPolicy: Always\n"
            "      name: x\n"
            "    - image: quay.io/a/y:2\n"
            "      name: y\n"
            "    initContainers:\n"
            "    - imagePullPolicy: Never\n"
            "      image: quay.io/a/x:1\n")
    out = pinner.pin_text(text, refs, "IfNotPresent")[0]
    assert out.splitlines() == [
        "    containers:",
        f"    - image: quay.io/a/x:1@{D1}",
        "      imagePullPolicy: Always",
        "      name: x",
        f"    - image: quay.io/a/y:2@{D2}",
        "      imagePullPolicy: IfNotPresent",
        "      name: y",
        "    initContainers:",
        "    - imagePullPolicy: Never",
        f"      image: quay.io/a/x:1@{D1}"]
    assert pinner.pin_text(out, refs, "IfNotPresent")[0] == out


def test_metallb_and_nfs_helm_set_pull_policy():
    """ORCH_UT_418: MetalLB manifests and the pinned nfs chart image get IfNotPresent."""
    task = _task(_K8S_TASKS, "Pin Calico and MetalLB manifest images by tag and digest")
    assert task["pin_manifest_images"]["pull_policy"] == "IfNotPresent"
    template = _CP_FIRST.read_text(encoding="utf-8")
    pinned = template.index("--set image.tag={{ nfs_provisioner_image_tag }} \\\n")
    policy = template.index("--set image.pullPolicy=IfNotPresent \\\n")
    assert pinned < policy < template.index("{% endif %}", pinned)
    csi = _task(_PS_TASKS, "Copy PowerScale CSI values file with images pinned by tag and digest")
    assert "pull_policy" not in csi["pin_manifest_images"]


def _run_module(tmp_path, args):
    args_file = tmp_path / "args.json"
    args_file.write_text(json.dumps({"ANSIBLE_MODULE_ARGS": args}), encoding="utf-8")
    result = subprocess.run([sys.executable, str(_MODULE), str(args_file)],
                            capture_output=True, text=True, check=False)
    return json.loads(result.stdout)


def test_module_src_dest_keeps_user_file_and_is_idempotent(tmp_path):
    """ORCH_UT_402: src+dest writes a pinned copy, leaves src unchanged, and is idempotent."""
    src = tmp_path / "csi_values.yaml"
    src.write_text("images:\n  driver:\n    image: quay.io/dell/csi-isilon:v2.18.0\n",
                   encoding="utf-8")
    dest = tmp_path / "values.yaml"
    args = {"src": str(src), "dest": str(dest), "mode": "0644",
            "image_refs": {"quay.io/dell/csi-isilon:v2.18.0":
                           f"quay.io/dell/csi-isilon:v2.18.0@{D1}"}}
    first = _run_module(tmp_path, args)
    assert first["changed"] is True and first["pinned"] == ["quay.io/dell/csi-isilon:v2.18.0"]
    assert f"quay.io/dell/csi-isilon:v2.18.0@{D1}" in dest.read_text(encoding="utf-8")
    assert "@sha256" not in src.read_text(encoding="utf-8")
    assert oct(dest.stat().st_mode & 0o777) == "0o644"
    assert _run_module(tmp_path, args)["changed"] is False


def test_k8s_config_pins_calico_metallb_and_powerscale_values():
    """ORCH_UT_403: Calico/MetalLB are pinned in place; the CSI values copy uses the module."""
    task = _task(_K8S_TASKS, "Pin Calico and MetalLB manifest images by tag and digest")
    assert task["pin_manifest_images"]["path"] == "{{ item }}"
    assert task["pin_manifest_images"]["match_across_registries"] is True
    assert task["loop"] == ["{{ k8s_client_mount_path }}/calico/{{ calico_package }}.yml",
                            "{{ k8s_client_mount_path }}/metallb/{{ metallb_package }}.yml"]
    order = [t.get("name") for t in yaml.safe_load(_K8S_TASKS.read_text(encoding="utf-8"))]
    assert order.index("Download metallb-native manifest") < order.index(task["name"])
    copy = _task(_PS_TASKS, "Copy PowerScale CSI values file with images pinned by tag and digest")
    assert copy["pin_manifest_images"]["src"] == "{{ csi_powerscale_driver_values_file_path }}"
    assert copy["pin_manifest_images"]["dest"].endswith("/values.yaml")
    assert "match_across_registries" not in copy["pin_manifest_images"]


@pytest.mark.parametrize("refs, chart_rc, expected", [
    ({f"{NFS}:v4.0.2": f"{NFS}:v4.0.2@{D1}"}, 0, f"v4.0.2@{D1}"),
    ({f"{NFS}:v4.0.3": f"{NFS}:v4.0.3@{D1}"}, 0, ""),
    ({f"{NFS}:v4.0.2": f"{NFS}:v4.0.2"}, 0, ""),
    ({f"{NFS}:v4.0.2": f"{NFS}:v4.0.2@{D1}"}, 1, ""),
], ids=["pinned", "catalog-tag-differs", "no-digest", "chart-unreadable"])
def test_nfs_chart_tag_is_pinned_only_for_the_chart_default(refs, chart_rc, expected):
    """ORCH_UT_404: image.tag is set to tag@digest only for the chart's own default image."""
    task = _task(_K8S_TASKS, "Pin nfs-subdir-external-provisioner image tag by catalog digest")
    env, context = _env(), {"hostvars": {"localhost": {"catalog_image_refs": refs}},
                            "_nfs_chart_values": {"rc": chart_rc, "stdout": (
                                f"image:\n  repository: {NFS}\n  tag: v4.0.2\n")}}
    for key in ("_nfs_chart_image", "_nfs_chart_key", "_nfs_chart_ref"):
        rendered = env.from_string(task["vars"][key]).render(**context).strip()
        context[key] = yaml.safe_load(rendered) if key == "_nfs_chart_image" else rendered
    value = env.from_string(task["ansible.builtin.set_fact"]["nfs_provisioner_image_tag"])
    assert value.render(**context).strip() == expected
    template = _CP_FIRST.read_text(encoding="utf-8")
    assert "--set image.tag={{ nfs_provisioner_image_tag }} \\" in template
    assert "{% if nfs_provisioner_image_tag | default('') | length > 0 %}" in template


@pytest.mark.parametrize("refs, expected", [
    ({SNAP: f"{SNAP}@{D1}"}, f"{SNAP}@{D1}"), ({}, SNAP)], ids=["pinned", "fallback"])
def test_snapshot_controller_uses_catalog_digest_with_tag_fallback(refs, expected):
    """ORCH_UT_405: snapshot-controller is set to tag+digest, or the old tag without a digest."""
    (line,) = [l for l in _PS_SCRIPT.read_text(encoding="utf-8").splitlines()
               if "kubectl set image deployment/snapshot-controller" in l]
    rendered = _env().from_string(line).render(hostvars={"localhost": {"catalog_image_refs": refs}})
    assert f"snapshot-controller={expected} -n kube-system" in rendered


def test_prepull_keeps_tag_pull_then_verifies_pinned_ref(tmp_path):
    """ORCH_UT_406: The node pulls by tag as before, then tag+digest; failures stay non-fatal."""
    images = [{"package": "a/x", "tag": "1", "digest": D1, "pull_ref": "a/x:1",
               "pinned_ref": f"a/x:1@{D1}"},
              {"package": "a/y", "tag": "2", "pull_ref": "a/y:2"}]
    rendered = _env().from_string(_PULL_TEMPLATE.read_text(encoding="utf-8")).render(
        additional_images_dict={"role": images}, role_name="role")
    dedented = rendered.replace("        - |", "- |", 1).replace("\n          ", "\n  ")
    (entry,) = yaml.safe_load(dedented)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _executable(bin_dir / "crictl", f"#!/bin/bash\necho \"$*\" >> {tmp_path}/log\n"
                                    "[[ \"$2\" == *@* ]] && exit 1\nexit 0\n")
    result = subprocess.run(["bash", "-c", entry], capture_output=True, text=True, check=False,
                            env={**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}"})
    assert result.returncode == 0
    assert (tmp_path / "log").read_text().splitlines() == [
        "pull a/x:1", "pull a/y:2", f"pull a/x:1@{D1}"]
    assert f"WARNING: pinned digest not available for a/x:1@{D1}" in result.stdout


@pytest.mark.parametrize("refs, expected", [
    ({HPL: f"{HPL}@{D1}"}, f"{HPL}@{D1}"), ({}, HPL)], ids=["pinned", "fallback"])
def test_container_image_list_renders_tag_and_digest(refs, expected):
    """ORCH_UT_407: container_image.list carries the HPL image as tag+digest from the catalog."""
    rendered = _env().from_string(_LIST_TEMPLATE.read_text(encoding="utf-8")).render(
        hostvars={"localhost": {"catalog_image_refs": refs}})
    assert [l for l in rendered.splitlines() if l and not l.startswith("#")] == [expected]


def _run_download(tmp_path, list_line, pulp_digest):
    script = _env().from_string(_DOWNLOAD_TEMPLATE.read_text(encoding="utf-8")).render(
        hostvars={"localhost": {"admin_nic_ip": "192.0.2.1"}})
    work = tmp_path / "images"
    script = (script.replace("/hpc_tools/container_images", str(work))
              .replace("/var/log/", f"{tmp_path}/"))
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    (scripts / "container_image.list").write_text(list_line + "\n", encoding="utf-8")
    (scripts / "download.sh").write_text(script, encoding="utf-8")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _executable(bin_dir / "curl", f"#!/bin/bash\necho \"$*\" >> {tmp_path}/curl.log\n"
                                  "printf 'HTTP/1.1 200 OK\\r\\n"
                                  f"Docker-Content-Digest: {pulp_digest}\\r\\n'\n")
    _executable(bin_dir / "apptainer", "#!/bin/bash\n[ \"$1\" = --version ] && exit 0\n"
                f"echo \"$*\" >> {tmp_path}/apptainer.log\n"
                "while [ $# -gt 1 ]; do case $1 in --name) n=$2;; --dir) d=$2;; esac; shift; done\n"
                "touch \"$d/$n\"\n")
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}"}
    result = subprocess.run(["bash", str(scripts / "download.sh")], capture_output=True, text=True,
                            check=False, env=env)
    logs = {}
    for name in ("curl", "apptainer"):
        log = tmp_path / f"{name}.log"
        logs[name] = log.read_text() if log.exists() else ""
    return result, logs, work


def test_download_verifies_digest_then_pulls_by_tag(tmp_path):
    """ORCH_UT_408: A matching Pulp digest pulls by tag; the SIF name keeps the tag."""
    result, logs, work = _run_download(tmp_path, f"{HPL}@{D1}", D1)
    assert result.returncode == 0, result.stdout
    assert "https://192.0.2.1:2225/v2/nvidia/hpc-benchmarks/manifests/25.09" in logs["curl"]
    assert "docker://192.0.2.1:2225/nvidia/hpc-benchmarks:25.09" in logs["apptainer"]
    assert "@sha256" not in logs["apptainer"]
    assert (work / "hpc-benchmarks_25.09.sif").exists()


def test_download_digest_mismatch_fails_image_without_pulling(tmp_path):
    """ORCH_UT_409: A digest mismatch fails that image (option A) and nothing is pulled."""
    result, logs, work = _run_download(tmp_path, f"{HPL}@{D1}", D2)
    assert result.returncode == 1
    expected = f"Digest mismatch for {HPL}: pulp={D2} catalog={D1}"
    assert expected in result.stdout
    assert logs["apptainer"] == "" and not (work / "hpc-benchmarks_25.09.sif").exists()


def test_download_tag_only_line_is_unchanged(tmp_path):
    """ORCH_UT_410: A tag-only line skips the digest check and pulls by tag as before."""
    result, logs, work = _run_download(tmp_path, HPL, D2)
    assert result.returncode == 0, result.stdout
    assert logs["curl"] == ""
    assert "docker://192.0.2.1:2225/nvidia/hpc-benchmarks:25.09" in logs["apptainer"]
    assert (work / "hpc-benchmarks_25.09.sif").exists()
