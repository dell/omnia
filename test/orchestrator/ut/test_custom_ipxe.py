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

"""custom_ipxe role: pinned inputs, offline mode, release staging, root verification, activation.

No address or host name is hardcoded.
"""

from __future__ import annotations

import importlib.util
import io
import json
import lzma
import os
import re
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.unit

_REPO = Path(__file__).resolve().parents[3]
_IPXE = _REPO / "src" / "orchestrator" / "roles" / "custom_ipxe"
_TOOLS = bool(shutil.which("ansible-playbook") and shutil.which("openssl"))

needs_tools = pytest.mark.skipif(not _TOOLS, reason="ansible-playbook and openssl required")


def _load(path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _walk(tasks):
    for task in tasks:
        yield task
        yield from _walk(task.get("block", []))


_VERIFY = _IPXE / "files" / "verify_ipxe_root.py"
_SPEC = importlib.util.spec_from_file_location("verify_ipxe_root", _VERIFY)
verify_ipxe_root = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(verify_ipxe_root)

_EXPECTED = _load(_IPXE / "vars" / "main.yml")["ipxe_expected_binaries"]


def _kpxe(payload):
    """Build a minimal BIOS image: a raw prefix followed by an iPXE-style LZMA1 payload."""
    packed = lzma.compress(payload, format=lzma.FORMAT_RAW, filters=verify_ipxe_root.LZMA_FILTERS)
    return b"\xfa" * 4096 + b"\x00" * 8 + packed


def _efi(fingerprint=None, cross_cert=False):
    data = b"MZ" + os.urandom(128)
    if fingerprint:
        data += bytes.fromhex(fingerprint)
    if cross_cert:
        data += b"http://ca.ipxe.org/auto"
    return data + os.urandom(64)


_FILLER = bytes(range(256)) * 32  # deterministic, contains none of the TLS marker strings


def _binary_set(fingerprint):
    """A complete, correct served set for the given root fingerprint."""
    tls_payload = os.urandom(8192) + b"crosscert" + bytes.fromhex(fingerprint) + os.urandom(1024)
    plain_payload = _FILLER + b"undionly https" + _FILLER
    files = {}
    for name in _EXPECTED:
        if name.endswith(".efi"):
            files[name] = _efi(fingerprint)
        elif name == "undionly.kpxe":
            files[name] = _kpxe(plain_payload)
        elif name.endswith(".kpxe"):
            files[name] = _kpxe(tls_payload)
        else:
            files[name] = b"#!ipxe\n"
    return files


def _write_set(directory, files):
    directory.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        (directory / name).write_bytes(data)


def _binaries(names=None):
    return [n for n in (names or _EXPECTED) if not n.startswith("config.")]


def test_custom_ipxe_build_inputs_are_immutable():
    """ORCH_UT_492: The iPXE source commit and build image are pinned and verified."""
    role_vars = _load(_IPXE / "vars" / "main.yml")
    assert re.fullmatch(r"[0-9a-f]{40}", role_vars["ipxe_binaries_commit"])
    assert re.search(r"@sha256:[0-9a-f]{64}$", role_vars["ipxe_build_image"])
    assert role_vars["ipxe_binaries_repo"].startswith("https://github.com/OpenCHAMI/")
    tasks = list(_walk(_load(_IPXE / "tasks" / "main.yml")))
    head_check = next(t for t in tasks if t.get("name", "").startswith("Verify the checked-out"))
    assert "ipxe_binaries_commit" in head_check["failed_when"]
    text = (_IPXE / "tasks" / "main.yml").read_text(encoding="utf-8")
    fingerprint = text[text.index("_ipxe_fingerprint:"):text.index("- name: Check that all expected")]
    for item in ("ipxe_binaries_commit", "ipxe_build_image", "ipxe_binaries_repo", "ipxe_version"):
        assert item in fingerprint
    assert role_vars["ipxe_release_dir"].endswith("{{ _ipxe_fingerprint }}")


def test_custom_ipxe_requires_the_root_ca_and_embeds_only_it():
    """ORCH_UT_493: The role stops without the root and the root is the only trust anchor."""
    text = (_IPXE / "tasks" / "main.yml").read_text(encoding="utf-8")
    tasks = list(_walk(_load(_IPXE / "tasks" / "main.yml")))
    fail = next(t for t in tasks if t.get("name") == "Fail if the cluster root CA is missing")
    assert "--setup-pki" in fail["ansible.builtin.fail"]["msg"]
    assert "IPXE_TRUST_CA={{ (['/work/ca.crt'] + (_ipxe_extra_ca_names" in text
    assert "prebuilt" not in text and "prebuilt" not in (_IPXE / "vars" / "main.yml").read_text(
        encoding="utf-8")


def test_custom_ipxe_offline_mode_skips_all_downloads():
    """ORCH_UT_494: With ipxe_offline_tarball set nothing is cloned, pulled or built."""
    assert _load(_IPXE / "vars" / "main.yml")["ipxe_offline_tarball"] == ""
    tasks = _load(_IPXE / "tasks" / "main.yml")
    build = next(t for t in tasks if t.get("name", "").startswith("Build custom iPXE"))
    assert any("ipxe_offline_tarball | length == 0" in str(c) for c in build["when"])
    offline = next(t for t in tasks if t.get("name", "").startswith("Stage the offline"))
    assert any(t.get("ansible.builtin.include_tasks") == "stage_release.yml" for t in offline["block"])
    modules = {key for t in offline["block"] for key in t if key.startswith("ansible.")}
    assert "ansible.builtin.git" not in modules
    assert "containers.podman.podman_image" not in modules


def test_efi_verification_distinguishes_custom_stock_and_crosscert_binaries():
    """ORCH_UT_495: EFI images pass only with the current root and without ca.ipxe.org."""
    fp = os.urandom(32)
    good = verify_ipxe_root.check_efi(_efi(fp.hex()), fp)
    assert good is None
    assert verify_ipxe_root.check_efi(_efi(), fp) is not None
    assert verify_ipxe_root.check_efi(_efi(os.urandom(32).hex()), fp) is not None
    assert "ca.ipxe.org" in verify_ipxe_root.check_efi(_efi(fp.hex(), cross_cert=True), fp)


def test_bios_kpxe_images_must_embed_the_current_root_except_the_named_non_tls_image():
    """ORCH_UT_503: Strict BIOS policy: current root required; only undionly.kpxe may lack a TLS stack."""
    fp = os.urandom(32)
    with_root = _kpxe(_FILLER + b"crosscert" + fp + _FILLER)
    assert verify_ipxe_root.check_kpxe(with_root, fp, "ipxe-i386.kpxe") is None
    assert verify_ipxe_root.check_kpxe(with_root, fp, "undionly.kpxe") is None
    # Old/random root and the crosscert marker.
    wrong_with_marker = _kpxe(_FILLER + b"crosscert" + os.urandom(32) + _FILLER)
    assert "not embedded" in verify_ipxe_root.check_kpxe(wrong_with_marker, fp, "ipxe-i386.kpxe")
    # Old/random root and NO crosscert marker (cross-certificates disabled): must still fail.
    wrong_no_marker = _kpxe(_FILLER + os.urandom(32) + _FILLER + b"https")
    for name in ("ipxe-i386.kpxe", "some-other.kpxe"):
        assert "not embedded" in verify_ipxe_root.check_kpxe(wrong_no_marker, fp, name)
    # A stock image with no indicators at all is accepted only for the named exception.
    plain = _kpxe(_FILLER + b"undionly https" + _FILLER)
    assert verify_ipxe_root.check_kpxe(plain, fp, "undionly.kpxe") is None
    assert verify_ipxe_root.check_kpxe(plain, fp, "ipxe-i386.kpxe") is not None
    # The exception needs a positive identification, not only the absence of TLS strings.
    unidentified = _kpxe(_FILLER + b"https" + _FILLER)
    assert "not the expected no-TLS image" in verify_ipxe_root.check_kpxe(unidentified, fp, "undionly.kpxe")
    # ipxe-i386.kpxe without the root fails whether or not any TLS marker exists.
    for body in (_FILLER, _FILLER + b"crosscert" + _FILLER, _FILLER + b"undionly" + _FILLER):
        assert "not embedded" in verify_ipxe_root.check_kpxe(_kpxe(body), fp, "ipxe-i386.kpxe")
    # The exception does not hide a TLS-capable image, whichever indicator it carries.
    for marker in verify_ipxe_root.TLS_MARKERS:
        tls_capable = _kpxe(_FILLER + b"undionly " + marker + _FILLER)
        assert "TLS indicators" in verify_ipxe_root.check_kpxe(tls_capable, fp, "undionly.kpxe")
    assert "cannot be decompressed" in verify_ipxe_root.check_kpxe(os.urandom(9000), fp, "undionly.kpxe")


def test_verifier_checks_every_served_file_and_rejects_missing_or_empty(tmp_path):
    """ORCH_UT_504: A mixed set with one stale BIOS file fails; a clean set passes."""
    fp = os.urandom(32).hex()
    files = _binary_set(fp)
    _write_set(tmp_path, files)
    results = verify_ipxe_root.verify(tmp_path, _binaries(), bytes.fromhex(fp))
    assert all(error is None for _, error in results)
    files["ipxe-i386.kpxe"] = _kpxe(_FILLER + os.urandom(32) + _FILLER)
    _write_set(tmp_path, files)
    failed = [name for name, error in verify_ipxe_root.verify(tmp_path, _binaries(), bytes.fromhex(fp))
              if error]
    assert failed == ["ipxe-i386.kpxe"]
    (tmp_path / "ipxe-arm64.efi").write_bytes(b"")
    (tmp_path / "ipxe-arm32.efi").unlink()
    failed = {name for name, error in verify_ipxe_root.verify(tmp_path, _binaries(), bytes.fromhex(fp))
              if error}
    assert {"ipxe-arm64.efi", "ipxe-arm32.efi", "ipxe-i386.kpxe"} == failed
    cli = subprocess.run([sys.executable, str(_VERIFY), "--root-fp", fp, "--dir", str(tmp_path),
                          *_binaries()], check=False, capture_output=True, text=True)
    assert cli.returncode == 1 and "ipxe-i386.kpxe: FAIL" in cli.stdout


def _stage(tmp_path, tarball, fingerprint, release_root_files=None):
    """Run the real stage_release.yml for a tarball and return (result, release_dir)."""
    data = tmp_path / "data"
    release_root = data / "pki" / "ipxe" / "releases"
    release_root.mkdir(parents=True, exist_ok=True)
    for rel, content in (release_root_files or {}).items():
        path = release_root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    play = [{"hosts": "localhost", "connection": "local", "gather_facts": False,
             "tasks": [{"ansible.builtin.include_role": {"name": "custom_ipxe",
                                                         "tasks_from": "stage_release.yml"}}]}]
    playbook = tmp_path / "stage.yml"
    playbook.write_text(yaml.safe_dump(play), encoding="utf-8")
    extra = tmp_path / "extra.json"
    extra.write_text(json.dumps({
        "_ipxe_fingerprint": "release1", "_ipxe_source_tarball": str(tarball),
        "_ipxe_root_fp": fingerprint, "ipxe_verify_python": sys.executable}), encoding="utf-8")
    result = subprocess.run(
        ["ansible-playbook", str(playbook), "-e", f"@{extra}"], check=False, capture_output=True,
        text=True, timeout=180,
        env=dict(os.environ, OMNIA_DATA_PATH=str(data), ANSIBLE_LOG_PATH=str(tmp_path / "a.log"),
                 ANSIBLE_ROLES_PATH=str(_IPXE.parent)))
    return result, release_root / "release1"


def _tar(tmp_path, files, name="ipxe.tar.gz", extra_members=()):
    source = tmp_path / "src"
    shutil.rmtree(source, ignore_errors=True)
    _write_set(source, files)
    tarball = tmp_path / name
    with tarfile.open(tarball, "w:gz") as archive:
        for member in files:
            archive.add(source / member, arcname=member)
        for arcname, payload in extra_members:
            info = tarfile.TarInfo(arcname)
            info.size = len(payload)
            archive.addfile(info, fileobj=io.BytesIO(payload))
    return tarball


@needs_tools
def test_staging_creates_a_complete_fresh_release_and_drops_stale_files(tmp_path):
    """ORCH_UT_505: A valid archive becomes a new release containing only archive members."""
    fp = os.urandom(32).hex()
    tarball = _tar(tmp_path, _binary_set(fp))
    result, release = _stage(tmp_path, tarball, fp, {
        "release1/stale-from-earlier-build.efi": b"stale", ".staging/leftover": b"x"})
    assert result.returncode == 0, result.stdout[-2000:]
    assert sorted(p.name for p in release.iterdir()) == sorted(_EXPECTED)
    assert not (release.parent / ".staging").exists()


@needs_tools
def test_incomplete_archive_cannot_pass_by_reusing_earlier_files(tmp_path):
    """ORCH_UT_506: Files left by an earlier build never complete a partial archive."""
    fp = os.urandom(32).hex()
    full = _binary_set(fp)
    partial = {name: data for name, data in full.items() if name != "snponly-arm64.efi"}
    tarball = _tar(tmp_path, partial)
    stale = {f"release1/{name}": data for name, data in full.items()}
    stale.update({f".staging/{name}": data for name, data in full.items()})
    result, release = _stage(tmp_path, tarball, fp, stale)
    assert result.returncode != 0
    assert "snponly-arm64.efi" in result.stdout
    assert (release.parent / "release1" / "snponly-arm64.efi").read_bytes() == full["snponly-arm64.efi"]
    assert not (release.parent / ".staging" / "snponly-arm64.efi").exists()


@needs_tools
def test_archive_with_stale_bios_binary_is_rejected_and_not_activated(tmp_path):
    """ORCH_UT_507: An archive with current-root EFI but a stale BIOS image is not staged."""
    fp = os.urandom(32).hex()
    files = _binary_set(fp)
    files["ipxe-i386.kpxe"] = _kpxe(_FILLER + os.urandom(32) + _FILLER)
    result, release = _stage(tmp_path, _tar(tmp_path, files), fp)
    assert result.returncode != 0
    assert "ipxe-i386.kpxe: FAIL" in result.stdout
    assert not release.exists()


@needs_tools
def test_archive_with_unsafe_member_paths_is_rejected(tmp_path):
    """ORCH_UT_508: Absolute or parent-relative archive members are refused before extraction."""
    fp = os.urandom(32).hex()
    tarball = _tar(tmp_path, _binary_set(fp), extra_members=[("../escape.efi", b"x")])
    result, release = _stage(tmp_path, tarball, fp)
    assert result.returncode != 0 and "member paths" in result.stdout
    assert not release.exists() and not (tmp_path / "data" / "pki" / "ipxe" / "escape.efi").exists()


def test_coresmd_serves_the_release_directory_and_failures_are_not_suppressed():
    """ORCH_UT_496: CoreSMD mounts the active release, restarts on state, and failures stay visible."""
    tasks = _load(_IPXE / "tasks" / "overlay_coresmd.yml")
    by_name = {t.get("name", ""): t for t in tasks}
    dropin = by_name["Install coresmd TFTP overlay drop-in (mount the active iPXE release)"]
    assert "Volume={{ ipxe_release_dir }}:" in dropin["ansible.builtin.copy"]["content"]
    restart = next(t for t in tasks if t.get("name", "").startswith("Restart coresmd"))
    assert "failed_when" not in restart and "ignore_errors" not in restart
    assert "ipxe_release_dir not in" in restart["when"]
    names = list(by_name)
    assert "Require the coresmd TFTP service to be active" in names
    assert "Require the active iPXE release to be mounted in the running container" in names
    suppressed = [t["name"] for t in tasks if "failed_when" in t]
    assert suppressed == ["Read the mounts of the coresmd TFTP container(s)"]
    assert "tftpboot" not in (_IPXE / "tasks" / "overlay_coresmd.yml").read_text(
        encoding="utf-8").replace("/tftpboot", "").replace("legacy_tftpboot", "")


def _prepare_role_run(tmp_path):
    """Create a throwaway root CA; return (root fingerprint hex, data dir, release dir)."""
    data = tmp_path / "data"
    ca_dir = data / "pki" / "ca"
    ca_dir.mkdir(parents=True)
    key, crt = ca_dir / "cluster-root-ca.key", ca_dir / "cluster-root-ca.crt"
    made = subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "5",
         "-subj", "/CN=Test Cluster Root CA", "-keyout", str(key), "-out", str(crt),
         "-addext", "basicConstraints=critical,CA:TRUE"],
        check=False, capture_output=True, text=True)
    assert made.returncode == 0, made.stderr
    out = subprocess.run(["openssl", "x509", "-in", str(crt), "-noout", "-sha256", "-fingerprint"],
                         check=True, capture_output=True, text=True).stdout
    fingerprint = out.split("=")[1].strip().replace(":", "").lower()
    return fingerprint, data, data / "pki" / "ipxe" / "releases" / "release1"


def _run_role(tmp_path, data, extra=None):
    """Run the whole custom_ipxe role against a prepared tree (no CoreSMD quadlet exists)."""
    play = [{"hosts": "localhost", "connection": "local", "gather_facts": False,
             "roles": ["custom_ipxe"]}]
    playbook = tmp_path / "role.yml"
    playbook.write_text(yaml.safe_dump(play), encoding="utf-8")
    # Isolation: the quadlet search is confined to an empty temporary directory, so the role
    # stops before the overlay and can never touch the host's real CoreSMD service.
    empty_quadlets = tmp_path / "no-quadlets"
    empty_quadlets.mkdir(exist_ok=True)
    values = {"_ipxe_fingerprint": "release1", "ipxe_build_root": str(tmp_path / "build"),
              "ipxe_verify_python": sys.executable,
              "coresmd_quadlet_glob_dirs": [str(empty_quadlets)], **(extra or {})}
    extra_file = tmp_path / "role-extra.json"
    extra_file.write_text(json.dumps(values), encoding="utf-8")
    result = subprocess.run(
        ["ansible-playbook", str(playbook), "-e", f"@{extra_file}"], check=False,
        capture_output=True, text=True, timeout=180,
        env=dict(os.environ, OMNIA_DATA_PATH=str(data), ANSIBLE_LOG_PATH=str(tmp_path / "a.log"),
                 ANSIBLE_ROLES_PATH=str(_IPXE.parent)))
    assert "Install coresmd TFTP overlay drop-in" not in result.stdout
    return result


_NO_QUADLET = "Could not find a coresmd TFTP quadlet"


@needs_tools
@pytest.mark.parametrize("victim", ["ipxe-x86_64.efi", "ipxe-i386.kpxe"])
def test_rerun_detects_binaries_replaced_after_staging(tmp_path, victim):
    """ORCH_UT_509: An idempotent rerun verifies the release and fails on a replaced EFI or BIOS file."""
    fingerprint, data, release = _prepare_role_run(tmp_path)
    _write_set(release, _binary_set(fingerprint))
    clean = _run_role(tmp_path, data)
    assert _NO_QUADLET in clean.stdout, clean.stdout[-1500:]
    assert ": FAIL - " not in clean.stdout
    stock = _efi() if victim.endswith(".efi") else _kpxe(_FILLER + os.urandom(32) + _FILLER)
    (release / victim).write_bytes(stock)
    tampered = _run_role(tmp_path, data)
    assert tampered.returncode != 0
    assert f"{victim}: FAIL - " in tampered.stdout
    assert _NO_QUADLET not in tampered.stdout


@needs_tools
def test_offline_tarball_requires_a_matching_sha256(tmp_path):
    """ORCH_UT_510: The offline tarball is used only with its recorded SHA-256."""
    fingerprint, data, _ = _prepare_role_run(tmp_path)
    tarball = _tar(tmp_path, _binary_set(fingerprint))
    digest = subprocess.run(["sha256sum", str(tarball)], check=True, capture_output=True,
                            text=True).stdout.split()[0]
    missing = _run_role(tmp_path, data, {"ipxe_offline_tarball": str(tarball)})
    assert missing.returncode != 0 and "ipxe_offline_tarball_sha256" in missing.stdout
    wrong = _run_role(tmp_path, data, {"ipxe_offline_tarball": str(tarball),
                                       "ipxe_offline_tarball_sha256": os.urandom(32).hex()})
    assert wrong.returncode != 0 and "must match the file" in wrong.stdout
    ok = _run_role(tmp_path, data, {"ipxe_offline_tarball": str(tarball),
                                    "ipxe_offline_tarball_sha256": digest.upper()})
    assert _NO_QUADLET in ok.stdout, ok.stdout[-1500:]
