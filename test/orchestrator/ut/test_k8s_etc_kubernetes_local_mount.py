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

"""Unit tests for /etc/kubernetes local disk mounting and persistence (Ticket #2109).

Verifies that CP cloud-init templates skip NFS fstab entries for paths
managed by local disk (etcd_disk_entry.extra_mounts), preventing NFS
exposure of PKI material while preserving backward compatibility.
"""

from pathlib import Path
import jinja2
import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
TEMPLATE_DIR = (
    REPO_ROOT / "src" / "orchestrator" / "roles" / "provision_common"
    / "templates" / "metadata_svc"
)


@pytest.fixture
def first_cp_template_text():
    path = TEMPLATE_DIR / "ms-group-service_kube_control_plane_first_x86_64.yaml.j2"
    assert path.is_file(), f"Missing template: {path}"
    return path.read_text(encoding="utf-8")


@pytest.fixture
def additional_cp_template_text():
    path = TEMPLATE_DIR / "ms-group-service_kube_control_plane_x86_64.yaml.j2"
    assert path.is_file(), f"Missing template: {path}"
    return path.read_text(encoding="utf-8")


@pytest.fixture
def worker_template_text():
    path = TEMPLATE_DIR / "ms-group-service_kube_node_x86_64.yaml.j2"
    assert path.is_file(), f"Missing template: {path}"
    return path.read_text(encoding="utf-8")


class TestEtcKubernetesLocalMountContract:
    """Contract tests for /etc/kubernetes conditional NFS fstab emission."""

    def test_first_cp_defines_local_mounts_set(self, first_cp_template_text):
        """First CP template must define _local_mounts from etcd_disk_entry."""
        assert "_local_mounts" in first_cp_template_text
        assert "etcd_disk_entry.extra_mounts" in first_cp_template_text

    def test_first_cp_guards_etc_kubernetes_nfs(self, first_cp_template_text):
        """First CP template must conditionally guard /etc/kubernetes NFS fstab."""
        assert "'/etc/kubernetes' not in _local_mounts" in first_cp_template_text

    def test_first_cp_guards_kubelet_and_pod_logs(self, first_cp_template_text):
        """First CP template must conditionally guard /var/lib/kubelet and /var/log/pods."""
        assert "'/var/lib/kubelet' not in _local_mounts" in first_cp_template_text
        assert "'/var/log/pods' not in _local_mounts" in first_cp_template_text

    def test_additional_cp_defines_local_mounts_set(self, additional_cp_template_text):
        """Additional CP template must define _local_mounts from etcd_disk_entry."""
        assert "_local_mounts" in additional_cp_template_text
        assert "etcd_disk_entry.extra_mounts" in additional_cp_template_text

    def test_additional_cp_guards_etc_kubernetes_nfs(self, additional_cp_template_text):
        """Additional CP template must conditionally guard /etc/kubernetes NFS fstab."""
        assert "'/etc/kubernetes' not in _local_mounts" in additional_cp_template_text

    def test_additional_cp_guards_kubelet_and_pod_logs(self, additional_cp_template_text):
        """Additional CP template must conditionally guard /var/lib/kubelet and /var/log/pods."""
        assert "'/var/lib/kubelet' not in _local_mounts" in additional_cp_template_text
        assert "'/var/log/pods' not in _local_mounts" in additional_cp_template_text

    def test_worker_template_unaffected(self, worker_template_text):
        """Worker template must keep /etc/kubernetes NFS mount (AC5)."""
        assert "/etc/kubernetes" in worker_template_text
        assert "echo" in worker_template_text
        assert "/etc/fstab" in worker_template_text


class TestJinjaRenderingSimulation:
    """Simulate the Jinja2 snippet used to skip NFS fstab entries."""

    SNIPPET = """
{% set _local_mounts = (etcd_disk_entry.extra_mounts | default([]) | map(attribute='mount_point') | list) if etcd_disk_entry is not none else [] %}
{% if etcd_disk_entry is none %}
- echo "nfs /var/lib/etcd" >> /etc/fstab
{% endif %}
{% if '/var/lib/kubelet' not in _local_mounts %}
- echo "nfs /var/lib/kubelet" >> /etc/fstab
{% endif %}
{% if '/etc/kubernetes' not in _local_mounts %}
- echo "nfs /etc/kubernetes" >> /etc/fstab
{% endif %}
{% if '/var/log/pods' not in _local_mounts %}
- echo "nfs /var/log/pods" >> /etc/fstab
{% endif %}
"""

    def test_extra_mounts_skips_etc_kubernetes_nfs(self):
        """When /etc/kubernetes is in extra_mounts, its NFS entry is omitted."""
        etcd_disk_entry = {
            "name": "etcd_disk",
            "purpose": "etcd",
            "extra_mounts": [
                {"name": "kubelet_lv", "mount_point": "/var/lib/kubelet", "percentage": 40},
                {"name": "kubernetes_lv", "mount_point": "/etc/kubernetes", "percentage": 20},
                {"name": "pod_logs_lv", "mount_point": "/var/log/pods", "percentage": 10},
            ],
        }
        env = jinja2.Environment(autoescape=False)
        rendered = env.from_string(self.SNIPPET).render(etcd_disk_entry=etcd_disk_entry)
        assert "/etc/kubernetes" not in rendered
        assert "/var/lib/kubelet" not in rendered
        assert "/var/log/pods" not in rendered
        assert "/var/lib/etcd" not in rendered

    def test_no_extra_mounts_retains_nfs_entries(self):
        """When extra_mounts is empty, all NFS entries are emitted."""
        etcd_disk_entry = {
            "name": "etcd_disk",
            "purpose": "etcd",
            "extra_mounts": [],
        }
        env = jinja2.Environment(autoescape=False)
        rendered = env.from_string(self.SNIPPET).render(etcd_disk_entry=etcd_disk_entry)
        assert "/etc/kubernetes" in rendered
        assert "/var/lib/kubelet" in rendered
        assert "/var/log/pods" in rendered
        # etcd still skipped because etcd_disk_entry is not None
        assert "/var/lib/etcd" not in rendered

    def test_no_etcd_disk_entry_retains_all_nfs(self):
        """When etcd_disk_entry is None, all NFS entries including etcd are emitted."""
        env = jinja2.Environment(autoescape=False)
        rendered = env.from_string(self.SNIPPET).render(etcd_disk_entry=None)
        assert "/var/lib/etcd" in rendered
        assert "/var/lib/kubelet" in rendered
        assert "/etc/kubernetes" in rendered
        assert "/var/log/pods" in rendered
