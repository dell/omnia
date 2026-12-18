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

"""Unit tests for /etc/kubernetes local disk mounting and persistence.

Verifies that CP cloud-init templates skip NFS fstab entries for paths
managed by local disk (etcd_disk_entry.extra_mounts), preventing NFS
exposure of PKI material while preserving backward compatibility.
"""

# pylint: disable=missing-function-docstring,redefined-outer-name

import re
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

    def test_etcd_disk_entry_undefined_retains_all_nfs(self):
        """When etcd_disk_entry is completely undefined, all NFS entries are emitted.

        Regression test for Kratika-P Issue 5: the Jinja guard must use
        'is defined and is not none', not just 'is not none', to prevent
        UndefinedError when etcd_disk_entry is absent from the context.
        """
        # The production template uses:
        #   etcd_disk_entry is defined and etcd_disk_entry is not none
        # Update the snippet to match the production guard:
        snippet_with_defined_guard = """
{% set _local_mounts = (etcd_disk_entry.extra_mounts | default([]) | map(attribute='mount_point') | list) if (etcd_disk_entry is defined and etcd_disk_entry is not none) else [] %}
{% if etcd_disk_entry is not defined or etcd_disk_entry is none %}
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
        env = jinja2.Environment(undefined=jinja2.Undefined, autoescape=False)
        # Render WITHOUT passing etcd_disk_entry at all — simulates undefined
        rendered = env.from_string(snippet_with_defined_guard).render()
        assert "/var/lib/etcd" in rendered
        assert "/var/lib/kubelet" in rendered
        assert "/etc/kubernetes" in rendered
        assert "/var/log/pods" in rendered


class TestEtcKubernetesLocalMountGuard:
    """Contract: templates must use 'is defined and is not none' guard."""

    def test_first_cp_uses_defined_guard(self, first_cp_template_text):
        """First CP must guard _local_mounts with 'is defined and ... is not none'."""
        assert "etcd_disk_entry is defined" in first_cp_template_text, (
            "First CP template must check 'etcd_disk_entry is defined' "
            "to prevent UndefinedError when variable is absent"
        )
        assert "etcd_disk_entry is not none" in first_cp_template_text

    def test_additional_cp_uses_defined_guard(self, additional_cp_template_text):
        """Additional CP must guard _local_mounts with 'is defined and ... is not none'."""
        assert "etcd_disk_entry is defined" in additional_cp_template_text, (
            "Additional CP template must check 'etcd_disk_entry is defined'"
        )
        assert "etcd_disk_entry is not none" in additional_cp_template_text


# =========================================================================
# AC: Atomic SCP Download and Content Validation
# =========================================================================

class TestAtomicSCPDownload:
    """Verify SCP join config download uses temp file + content validation."""

    def test_worker_atomic_temp_file(self, worker_template_text):
        """Worker template must download to TMP_PATH and mv atomically."""
        assert 'TMP_PATH="${LOCAL_PATH}.tmp"' in worker_template_text
        assert 'mv "$TMP_PATH" "$LOCAL_PATH"' in worker_template_text

    def test_worker_content_validation(self, worker_template_text):
        """Worker must validate content with grep before accepting."""
        assert 'grep -q "kind: JoinConfiguration" "$TMP_PATH"' in worker_template_text

    def test_worker_failed_download_cleanup(self, worker_template_text):
        """Failed SCP attempts must clean up the temp file."""
        assert 'rm -f "$TMP_PATH"' in worker_template_text

    def test_additional_cp_atomic_temp_file(self, additional_cp_template_text):
        """Additional CP template must download to TMP_PATH and mv atomically."""
        assert 'TMP_PATH="${LOCAL_PATH}.tmp"' in additional_cp_template_text
        assert 'mv "$TMP_PATH" "$LOCAL_PATH"' in additional_cp_template_text

    def test_additional_cp_content_validation(self, additional_cp_template_text):
        """Additional CP must validate content with grep before accepting."""
        assert 'grep -q "kind: JoinConfiguration" "$TMP_PATH"' in additional_cp_template_text

    def test_additional_cp_failed_download_cleanup(self, additional_cp_template_text):
        """Failed SCP attempts must clean up the temp file."""
        assert 'rm -f "$TMP_PATH"' in additional_cp_template_text

    def test_additional_cp_post_loop_apiversion_check(self, additional_cp_template_text):
        """Additional CP must validate apiVersion after the SCP loop."""
        assert 'grep -q "apiVersion: kubeadm.k8s.io"' in additional_cp_template_text

    def test_additional_cp_post_loop_certificate_key_check(self, additional_cp_template_text):
        """Additional CP must validate certificateKey presence after the SCP loop."""
        assert 'grep -q "certificateKey"' in additional_cp_template_text


# =========================================================================
# AC: chmod 600 on admin.conf kubeconfig copies
# =========================================================================

class TestAdminConfPermissions:
    """Verify chmod 600 is applied after every admin.conf copy to /root/.kube/config."""

    @staticmethod
    def _count_admin_conf_copies(text):
        """Count occurrences of cp admin.conf to .kube/config."""
        return len(re.findall(
            r'cp -f /etc/kubernetes/admin\.conf /root/\.kube/config', text
        ))

    @staticmethod
    def _count_chmod_kube_config(text):
        """Count occurrences of chmod 600 /root/.kube/config."""
        return len(re.findall(
            r'chmod 600 /root/\.kube/config', text
        ))

    def test_first_cp_chmod_on_every_copy(self, first_cp_template_text):
        """First CP: every cp of admin.conf must be followed by chmod 600."""
        copies = self._count_admin_conf_copies(first_cp_template_text)
        chmods = self._count_chmod_kube_config(first_cp_template_text)
        assert copies > 0, "Expected at least one admin.conf copy"
        assert chmods >= copies, (
            f"First CP has {copies} admin.conf copies but only {chmods} chmod 600 calls"
        )

    def test_additional_cp_chmod_on_every_copy(self, additional_cp_template_text):
        """Additional CP: every cp of admin.conf must be followed by chmod 600."""
        copies = self._count_admin_conf_copies(additional_cp_template_text)
        chmods = self._count_chmod_kube_config(additional_cp_template_text)
        assert copies > 0, "Expected at least one admin.conf copy"
        assert chmods >= copies, (
            f"Additional CP has {copies} admin.conf copies but only {chmods} chmod 600 calls"
        )
