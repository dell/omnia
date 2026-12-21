# Copyright 2026 Dell Inc. or its subsidiaries. All Rights Reserved.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0

"""Static contracts for the Image Build Manager SELinux compatibility policy."""

from pathlib import Path

import pytest


_ROOT = Path(__file__).resolve().parents[3]
_IBM = _ROOT / "src" / "image_build_manager"
_ROLE = _IBM / "roles" / "build_os_images"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_policy_allows_watcher_runtime_transition_and_bpf_execution():
    policy = _read(_ROLE / "files" / "omnia-crun-bpf.te")

    assert "module omnia-crun-bpf 1.1;" in policy
    assert "allow init_t container_runtime_t:bpf prog_run;" in policy
    assert "allow unconfined_service_t container_runtime_t:process2" in policy
    assert "nnp_transition" in policy
    assert "nosuid_transition" in policy


def test_policy_refresh_uses_managed_checksum_and_records_after_install():
    preflight = _read(_ROLE / "tasks" / "preflight_selinux_check.yml")

    checksum = preflight.index("Calculate managed SELinux policy checksum")
    refresh = preflight.index("Determine whether SELinux policy refresh is required")
    install = preflight.index("name: Load SELinux policy module")
    verify = preflight.index("name: Verify omnia-crun-bpf SELinux module is enabled")
    marker = preflight.index("name: Record installed SELinux policy checksum")

    assert checksum < refresh < install < verify < marker
    assert "not _selinux_policy_checksum_marker.stat.exists" in preflight
    assert "!= _selinux_policy_checksum" in preflight


def test_policy_installation_fails_early_when_selinux_is_enforcing():
    preflight = _read(_ROLE / "tasks" / "preflight_selinux_check.yml")

    assert "name: Check SELinux enforcement state" in preflight
    assert "name: Fail when SELinux policy installation fails while enforcing" in preflight
    assert "== 'Enforcing'" in preflight


def test_local_prepare_installs_policy_before_podman_roles():
    prepare = _read(_IBM / "playbooks" / "prepare" / "prepare_image_build_manager.yml")

    policy = prepare.index("tasks_from: preflight_selinux_check.yml")
    minio = prepare.index("name: deploy_minio")
    registry = prepare.index("name: deploy_registry")

    assert policy < minio < registry


def test_build_execute_installs_policy_before_builder_image_lookup():
    main = _read(_ROLE / "tasks" / "main.yml")

    policy = main.index("include_tasks: preflight_selinux_check.yml")
    builder = main.index("include_tasks: prepare_repo_builder_image.yml")

    assert policy < builder


def test_aarch64_preparation_installs_policy_before_podman_lookup():
    prepare = _read(_IBM / "roles" / "prepare_aarch64_node" / "tasks" / "main.yml")

    policy = prepare.index("tasks_from: preflight_selinux_check.yml")
    podman = prepare.index("containers.podman.podman_image_info:")

    assert policy < podman


def _load_yaml(path: Path):
    import yaml

    return yaml.safe_load(_read(path))


def _task(arch: str, name: str) -> dict:
    tasks = _load_yaml(_ROLE / "tasks" / f"build_compute_image_{arch}.yml")
    for block in tasks:
        for task in block.get("block", [block]):
            if task.get("name") == name:
                return task
    raise AssertionError(f"task {name!r} not found in {arch}")


def _render(expr: str, **context):
    from jinja2 import Environment, StrictUndefined

    return Environment(undefined=StrictUndefined).from_string(expr).render(**context)


def test_compute_images_relabel_last_without_autorelabel():
    relabel = _load_yaml(_IBM / "vars" / "openchami_image_cmd.yml")[
        "thrillhouse_compute_selinux_relabel_commands"
    ]
    template = _read(_ROLE / "templates" / "images" / "thrillhouse-compute-config.yaml.j2")

    assert any("setfiles" in cmd for cmd in relabel)
    assert not any("autorelabel" in cmd for cmd in relabel)
    assert not any("set -e" in cmd for cmd in relabel)
    assert "+ (thrillhouse_compute_selinux_relabel_commands | default([]))" in template


def test_relabel_writes_marker_and_skips_build_mounts():
    cmd = " ".join(
        _load_yaml(_IBM / "vars" / "openchami_image_cmd.yml")[
            "thrillhouse_compute_selinux_relabel_commands"
        ]
    )
    assert "\n" not in cmd
    for exclude in ("/proc", "/sys", "/dev", "/run", "/tmp", "/var/lib/containers"):
        assert f"-e {exclude} " in cmd
    marker = cmd.index('echo failed > "$M"')
    assert marker < cmd.index("setfiles -F")
    assert 'echo ok > "$M"' in cmd and 'echo skipped > "$M"' in cmd


def test_compute_image_cache_key_tracks_relabel_and_storage():
    for arch in ("x86_64", "aarch64"):
        tasks = _read(_ROLE / "tasks" / f"build_compute_image_{arch}.yml")
        assert "'|selinux_relabel:' ~ (thrillhouse_compute_selinux_relabel_commands" in tasks
        assert "'|storage:' ~ ('native' if _compute_storage_opts | length > 0 else 'fuse')" in tasks
        assert tasks.index("Probe label-capable build storage") < tasks.index(
            "Compute per-group package hashes"
        )


def test_probe_uses_the_build_options_and_runs_only_in_auto():
    role_vars = _load_yaml(_ROLE / "vars" / "main.yml")
    conf = role_vars["thrillhouse_compute_storage_conf"]
    probe = role_vars["_compute_storage_probe_argv"]
    script = role_vars["_compute_storage_probe_script"]

    assert 'driver = "overlay"' in conf and "mount_program" not in conf
    assert "-v /var/lib/containers" in role_vars["_compute_storage_opts_native"]
    assert "_privilege_opts | join(' ')" in probe
    assert "_compute_storage_opts_native | join(' ')" in probe
    assert "ochami_image" in probe and "_compute_storage_probe_script" in probe
    assert "chcon" in script and "mount -t overlay" in script
    for arch in ("x86_64", "aarch64"):
        assert _task(arch, "Probe label-capable build storage")["when"] == (
            "compute_image_label_storage == 'auto'"
        )
        tasks = _read(_ROLE / "tasks" / f"build_compute_image_{arch}.yml")
        assert "{{ _compute_storage_opts | join(' ') }}" in tasks


@pytest.mark.parametrize("arch", ["x86_64", "aarch64"])
@pytest.mark.parametrize(
    ("mode", "probe", "native"),
    [
        ("auto", {"rc": 0}, True),
        ("auto", {"rc": 1, "stderr": "overlay: invalid argument"}, False),
        ("auto", {"skipped": True}, False),
        ("enabled", {"skipped": True}, True),
        ("enabled", {"rc": 1}, True),
        ("disabled", {"skipped": True}, False),
        ("disabled", {"rc": 0}, False),
    ],
)
def test_storage_selection_matrix(arch, mode, probe, native):
    native_opts = ["-v /var/lib/containers", "-v conf:/etc/containers/storage.conf:ro,z"]
    expr = _task(arch, "Choose compute build storage")["ansible.builtin.set_fact"][
        "_compute_storage_opts"
    ]
    rendered = _render(
        expr,
        compute_image_label_storage=mode,
        _storage_probe=probe,
        _compute_storage_opts_native=native_opts,
    ).strip()
    assert rendered == (str(native_opts) if native else "[]")

    warn = _task(arch, "Warn when SELinux labels cannot be written")
    message = _render(
        warn["ansible.builtin.debug"]["msg"],
        compute_image_label_storage=mode,
        _storage_probe=probe,
    )
    if mode == "disabled":
        assert "compute_image_label_storage is disabled" in message
    elif "stderr" in probe:
        assert probe["stderr"] in message
