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

# pylint: disable=redefined-outer-name

"""Regression tests for the Build Stream container hardening (CWE-250).

Guards the non-root user, the removal of host networking, digest-pinned
images and hash-verified installs, and the shared-path permission model that
lets the unprivileged API container work with the root playbook watcher.
"""

import ast
import re
from pathlib import Path

import jinja2
import pytest
import yaml

pytestmark = pytest.mark.unit

ROOT = Path(__file__).parents[5]
BS = ROOT / "src" / "build_stream"
CONTAINER = BS / "containers" / "omnia_build_stream"
BSM = BS / "roles" / "deploy_bsm"
POSTGRES = BS / "roles" / "postgres"
CLEANUP = BS / "roles" / "cleanup_build_stream"
UPLOAD_USE_CASE = BS / "app" / "orchestrator" / "upload" / "use_cases" / "upload_files.py"

DIGEST = re.compile(r"@sha256:[0-9a-f]{64}\b")
HOST_IP = "192.0.2.10"
HOST_IPV6 = "fd00::150"


def _text(path):
    return Path(path).read_text(encoding="utf-8")


def _yaml(path):
    return yaml.safe_load(_text(path))


def _tasks(path, name_part):
    """Return the task dicts of a task file whose name contains ``name_part``."""
    found = []

    def walk(items):
        for item in items or []:
            if name_part in str(item.get("name", "")):
                found.append(item)
            for key in ("block", "rescue", "always"):
                walk(item.get(key))

    walk(_yaml(path))
    return found


def _task(path, name_part):
    found = _tasks(path, name_part)
    assert len(found) == 1, f"expected one task matching {name_part!r}, got {len(found)}"
    return found[0]


def _resolve(raw, extra=None):
    """Render role vars that reference each other; unresolvable ones stay raw."""
    env = jinja2.Environment()
    ctx = dict(raw)
    ctx.update(extra or {})
    for _ in range(6):
        for key, value in list(ctx.items()):
            if isinstance(value, str) and "{{" in value:
                try:
                    ctx[key] = env.from_string(value).render(**ctx)
                except Exception:  # pylint: disable=broad-except
                    pass
    return ctx


@pytest.fixture(scope="module")
def bsm_vars():
    return _resolve(
        _yaml(BSM / "vars" / "main.yml"),
        {
            "omnia_path": "/srv/omnia",
            "project_name": "p1",
            "hostvars": {"localhost": {"oim_shared_path": "/srv/omnia", "project_name": "p1"}},
        },
    )


@pytest.fixture(scope="module")
def postgres_vars():
    return _resolve(_yaml(POSTGRES / "vars" / "main.yml"), {"omnia_path": "/srv/omnia"})


def _render(template, ctx):
    env = jinja2.Environment(undefined=jinja2.StrictUndefined)
    env.filters["regex_replace"] = lambda s, pat, rep: re.sub(pat, rep, s)
    return env.from_string(_text(template)).render(**ctx)


@pytest.fixture(scope="module")
def build_stream_quadlet(bsm_vars):
    ctx = dict(bsm_vars)
    ctx.update(
        selinux_option=":z", build_stream_host=HOST_IP, build_stream_port=8010,
        build_stream_api_bind_addresses=[HOST_IP, HOST_IPV6],
        build_stream_container_listen_hosts="0.0.0.0,::",
        postgres_user="admin", postgres_password="pw", project_name="p1",
        omnia_path="/srv/omnia", admin_nic_ip=HOST_IP,
    )
    return _render(BSM / "templates" / "build_stream.j2", ctx)


@pytest.fixture(scope="module")
def postgres_quadlet(postgres_vars):
    ctx = dict(postgres_vars)
    ctx.update(selinux_option=":z", postgres_user="admin", postgres_password="pw")
    return _render(POSTGRES / "templates" / "postgres.j2", ctx)


def _containerfile_arg(name):
    match = re.search(rf"^ARG {name}=(\S+)$", _text(CONTAINER / "Containerfile"), re.M)
    assert match, f"ARG {name} missing from Containerfile"
    return match.group(1)


# --------------------------------------------------------------------------
# Containerfile and scripts
# --------------------------------------------------------------------------


def test_containerfile_final_user_is_numeric_non_root():
    """The last USER instruction is a non-zero numeric UID:GID."""
    users = re.findall(r"^USER\s+(\S+)", _text(CONTAINER / "Containerfile"), re.M)
    assert users, "Containerfile has no USER instruction"
    assert users[-1] == "${BS_UID}:${BS_GID}"
    assert int(_containerfile_arg("BS_UID")) > 0
    assert int(_containerfile_arg("BS_GID")) > 0
    assert not re.search(r"^USER\s+(root|0)\b", _text(CONTAINER / "Containerfile"), re.M)


def test_containerfile_ids_match_deploy_role(bsm_vars):
    """The image user and the host permission model use the same UID/GID."""
    assert int(_containerfile_arg("BS_UID")) == bsm_vars["build_stream_container_uid"]
    assert int(_containerfile_arg("BS_GID")) == bsm_vars["build_stream_container_gid"]


def test_containerfile_base_and_uv_pinned_by_digest():
    """Wolfi keeps a readable tag in an ARG and both images are digest-pinned."""
    text = _text(CONTAINER / "Containerfile")
    assert re.search(r"^ARG WOLFI_TAG=\S+$", text, re.M)
    assert re.search(r"^ARG WOLFI_DIGEST=sha256:[0-9a-f]{64}$", text, re.M)
    assert re.search(
        r"^FROM cgr\.dev/chainguard/wolfi-base:\$\{WOLFI_TAG\}@\$\{WOLFI_DIGEST\}$", text, re.M
    )
    copy_from = re.search(r"^COPY --from=(\S+)", text, re.M).group(1)
    assert copy_from.startswith("ghcr.io/astral-sh/uv:") and DIGEST.search(copy_from)


def test_containerfile_installs_dependencies_with_hashes():
    """Hashes are exported and verified at install time."""
    text = _text(CONTAINER / "Containerfile")
    assert "--no-hashes" not in text
    assert "--require-hashes" in text


def test_s3_config_is_not_written_under_root_home():
    """s3cmd credentials go to the unprivileged user's home, not /root."""
    script = _text(CONTAINER / "init_s3cfg.sh")
    assert 'readonly S3CFG_FILE="/home/bsuser/.s3cfg"' in script
    assert "/root/" not in script
    assert "ENV HOME=/home/bsuser" in _text(CONTAINER / "Containerfile")


def test_build_script_has_no_host_network_and_matches_deployed_tag(bsm_vars):
    """Image builds do not use host networking and default to the deployed tag."""
    script = _text(BS / "containers" / "build_images.sh")
    assert "--network=host" not in script and "--network host" not in script
    default_tag = re.search(r'^BUILD_STREAM_TAG="([^"]+)"', script, re.M).group(1)
    assert default_tag == bsm_vars["build_stream_image_tag"]


# --------------------------------------------------------------------------
# Quadlets and role vars
# --------------------------------------------------------------------------


@pytest.mark.parametrize("fixture_name", ["build_stream_quadlet", "postgres_quadlet"])
def test_quadlets_use_dedicated_network_and_pinned_image(fixture_name, request):
    """No host networking, the shared quadlet network, and a digest-pinned image."""
    quadlet = request.getfixturevalue(fixture_name)
    assert not re.search(r"^Network=host\s*$", quadlet, re.M)
    assert re.search(r"^Network=omnia_build_stream\.network$", quadlet, re.M)
    image = re.search(r"^Image=(\S+)$", quadlet, re.M).group(1)
    assert DIGEST.search(image), image


def test_only_the_api_port_is_published_on_the_host_ip(build_stream_quadlet, postgres_quadlet):
    """The API port is bound to each declared address; Postgres is not published at all."""
    published = re.findall(r"^PublishPort=(\S+)$", build_stream_quadlet, re.M)
    assert published == [f"{HOST_IP}:8010:8010", f"[{HOST_IPV6}]:8010:8010"]
    assert "PublishPort" not in postgres_quadlet


def test_api_publishes_no_wildcard_address(build_stream_quadlet):
    """TC-UT-001 (ER-BSM-006 FR-1.1): an undeclared interface gets no published port."""
    for entry in re.findall(r"^PublishPort=(\S+)$", build_stream_quadlet, re.M):
        assert not entry.startswith(("0.0.0.0:", "[::]:", "8010:")), entry


def test_api_container_listens_on_both_families(build_stream_quadlet, bsm_vars):
    """The launcher gets IPv4 and IPv6 listen sockets; HOST stays for older images."""
    assert "Environment=HOSTS=0.0.0.0,::" in build_stream_quadlet
    assert "Environment=HOST=0.0.0.0" in build_stream_quadlet
    template = bsm_vars["build_stream_container_listen_hosts"]
    assert "'0.0.0.0,::'" in template and "build_stream_api_network_ipv6" in template


def test_containerfile_starts_the_multi_bind_launcher():
    """HLD D1: the image runs bsm_serve.py, which binds every address in HOSTS."""
    text = _text(CONTAINER / "Containerfile")
    assert "COPY bsm_serve.py /usr/local/lib/omnia/bsm_serve.py" in text
    entrypoint = re.search(r"^ENTRYPOINT (.+)$", text, re.M).group(1)
    assert "/usr/local/lib/omnia/bsm_serve.py" in entrypoint
    assert "--host" not in entrypoint


def test_api_network_gets_ipv6_when_an_ipv6_address_is_bound(postgres_vars):
    """FR-1.1: the shared network has an IPv6 subnet when the API binds IPv6."""
    path = POSTGRES / "tasks" / "deploy_postgres.yml"
    network = _task(path, "Create dedicated Podman network Quadlet")
    content = network["ansible.builtin.copy"]["content"]
    assert "{% if bs_network_ipv6 | bool %}" in content and "IPv6=true" in content
    assert "build_stream_api_network_ipv6" in postgres_vars["bs_network_ipv6"]
    recreate = _task(path, "Recreate the network when its IPv6 setting changed")
    assert any("ipv6_enabled" in cond for cond in recreate["when"])
    remove = _task(path, "Remove the network so it is recreated")
    assert "podman network rm" in remove["ansible.builtin.command"]


def test_api_container_identity_and_database_host(build_stream_quadlet, bsm_vars):
    """Non-root identity, listen on all container addresses, DB by container name."""
    assert f"User={bsm_vars['build_stream_container_uid']}" in build_stream_quadlet
    assert f"Group={bsm_vars['build_stream_container_gid']}" in build_stream_quadlet
    assert "NoNewPrivileges=true" in build_stream_quadlet
    assert "DropCapability=ALL" in build_stream_quadlet
    assert "Environment=HOST=0.0.0.0" in build_stream_quadlet
    assert "@omnia_postgres:5432/" in build_stream_quadlet
    assert "localhost" not in build_stream_quadlet


def test_image_versions_are_full_and_digests_are_sha256(bsm_vars, postgres_vars):
    """Postgres is pinned to a full version, not the floating major tag."""
    assert re.fullmatch(r"\d+\.\d+(\.\d+)?", postgres_vars["postgres_image_tag"])
    assert re.fullmatch(r"sha256:[0-9a-f]{64}", postgres_vars["postgres_image_digest"])
    assert re.fullmatch(r"sha256:[0-9a-f]{64}", bsm_vars["build_stream_image_digest"])
    assert DIGEST.search(postgres_vars["postgres_image_ref"])
    assert DIGEST.search(bsm_vars["build_stream_image_ref"])


def test_watcher_unit_shares_queue_with_api_group(bsm_vars):
    """The watcher gets the API GID and a group-writable umask."""
    ctx = dict(bsm_vars)
    ctx.update(
        oim_shared_path="/srv/omnia", project_name="p1",
        watcher_no_new_privileges=True, watcher_private_tmp=True,
    )
    unit = _render(BSM / "templates" / "playbook_watcher.service.j2", ctx)
    assert f'Environment="QUEUE_SHARED_GID={bsm_vars["build_stream_container_gid"]}"' in unit
    assert re.search(r"^UMask=0002$", unit, re.M)


# --------------------------------------------------------------------------
# Shared-path permission model
# --------------------------------------------------------------------------


def test_queue_layout_keeps_watcher_only_directories_private(bsm_vars):
    """Only requests/results/archive(/results) are opened to the API group."""
    layout = {d["path"]: d for d in bsm_vars["build_stream_queue_subdirs"]}
    assert bsm_vars["build_stream_queue_base_mode"] == "0710"
    for path in ("requests", "results", "archive/results"):
        assert layout[path]["mode"] == "2770" and layout[path]["shared"] is True
    for path in ("processing", "archive/requests"):
        assert layout[path]["mode"] == "0700" and layout[path]["shared"] is False
    assert layout["archive"]["mode"] == "0710"


def test_upload_files_list_matches_what_the_api_may_write(bsm_vars):
    """The group-writable file list mirrors ALLOWED_CONFIG_FILES (minus omnia.env)."""
    tree = ast.parse(_text(UPLOAD_USE_CASE))
    allowed = next(
        ast.literal_eval(node.value)
        for node in tree.body
        if isinstance(node, ast.Assign)
        and any(getattr(t, "id", "") == "ALLOWED_CONFIG_FILES" for t in node.targets)
    )
    assert set(bsm_vars["build_stream_upload_files"]) == set(allowed) - {"omnia.env"}


def test_uploadable_files_are_group_readable_but_never_group_writable():
    """The PXE mapping validator rejects group-write; the API replaces files atomically."""
    task = _task(
        BSM / "tasks" / "set_container_permissions.yml",
        "Keep the uploadable files readable by the container group",
    )
    spec = task["ansible.builtin.file"]
    assert spec["owner"] == "root" and spec["mode"] == "0640"
    assert int(spec["mode"], 8) & 0o027 == 0


def test_vault_key_is_read_only_and_credentials_owned_by_container(bsm_vars):
    """The key is group-read only; the credentials file is owned by the API user."""
    path = BSM / "tasks" / "fix_credential_ownership.yml"
    key = _task(path, "Set vault key readable")["ansible.builtin.file"]
    creds = _task(path, "Set credentials file owned")["ansible.builtin.file"]
    assert key["owner"] == "root" and key["mode"] == "0640"
    assert creds["owner"] == "{{ build_stream_container_uid }}" and creds["mode"] == "0600"
    assert "{{ build_stream_container_gid }}" in (key["group"], creds["group"])


def test_secrets_are_not_world_readable():
    """TLS key, JWT private key and vault stay group-read only (no 'other' bits)."""
    perms = BSM / "tasks" / "set_container_permissions.yml"
    jwt = _task(perms, "Set JWT key permissions")["loop"]
    tls = _task(perms, "Set TLS directory and certificate permissions")["loop"]
    private = {i["name"]: i["mode"] for i in jwt}["jwt_private.pem"]
    key_mode = next(i["mode"] for i in tls if i["path"].endswith("ssl_key }}"))
    for mode in (private, key_mode):
        assert int(mode, 8) & 0o007 == 0, mode


def test_tls_private_key_is_owner_only_for_the_api_user():
    """GH-1985 (CG-CERT-001.4): bs_key.pem is 0600 and owned by the container user."""
    tls = _task(BSM / "tasks" / "set_container_permissions.yml",
                "Set TLS directory and certificate permissions")
    key = next(i for i in tls["loop"] if i["path"].endswith("ssl_key }}"))
    assert key["mode"] == "0600"
    assert key["owner"] == "{{ build_stream_container_uid }}"
    assert tls["ansible.builtin.file"]["owner"] == "{{ item.owner | default('root') }}"


def test_final_play_reapplies_credential_ownership_on_every_run():
    """Root rewrites of the vault are always followed by an ownership fix."""
    plays = _yaml(BS / "playbooks" / "build_stream.yml")
    final = plays[-1]
    assert final["hosts"] == "localhost" and final["tags"] == "always"
    role_call = final["tasks"][0]["ansible.builtin.include_role"]
    assert role_call == {"name": "deploy_bsm", "tasks_from": "fix_credential_ownership.yml"}


# --------------------------------------------------------------------------
# Idempotent install and cleanup
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("task_file", "check", "pull", "registered"),
    [
        (BSM / "tasks" / "deploy_build_stream.yml", "omnia_build_stream image is already present",
         "Pull omnia_build_stream image", "bs_image_local"),
        (POSTGRES / "tasks" / "deploy_postgres.yml", "omnia_postgres image is already present",
         "Pull omnia_postgres image", "postgres_image_local"),
    ],
)
def test_image_pull_is_skipped_when_image_is_already_local(task_file, check, pull, registered):
    """The registry pull runs only when `podman image exists` reports it missing."""
    probe = _task(task_file, check)
    assert probe["register"] == registered and probe["changed_when"] is False
    pulled = _task(task_file, pull)
    assert pulled["when"] == f"{registered}.rc != 0"
    assert "@" not in pulled["containers.podman.podman_image"]["name"]


def test_install_recreates_the_network_when_it_is_missing():
    """A stale 'active' network unit must be restarted if the network is gone."""
    path = POSTGRES / "tasks" / "deploy_postgres.yml"
    probe = _task(path, "Check if the dedicated Podman network exists")
    assert "podman network exists" in probe["ansible.builtin.command"]
    ensure = _task(path, "Ensure the dedicated Podman network exists")
    state = ensure["ansible.builtin.systemd_service"]["state"]
    assert "'started' if bs_network_exists.rc == 0 else 'restarted'" in state
    names = [t["name"] for t in _yaml(path)[-1].get("block", [])]
    assert names.index(ensure["name"]) < names.index("Create Quadlet service file")


def test_cleanup_stops_the_network_unit_before_removing_the_network():
    """Cleanup leaves no active ghost unit and no network behind."""
    path = CLEANUP / "tasks" / "cleanup_postgres.yml"
    names = [t["name"] for t in _yaml(path)]
    stop = _task(path, "Stop the dedicated omnia_build_stream Podman network unit")
    remove = _task(path, "Remove the dedicated omnia_build_stream Podman network")
    assert stop["ansible.builtin.systemd_service"]["name"] == "omnia_build_stream-network.service"
    assert stop["ansible.builtin.systemd_service"]["state"] == "stopped"
    assert names.index(stop["name"]) < names.index(remove["name"])
    assert "podman network rm" in remove["ansible.builtin.command"]["cmd"]
    network = _yaml(CLEANUP / "vars" / "main.yml")["build_stream_network_name"]
    assert network == _yaml(POSTGRES / "vars" / "main.yml")["bs_network_name"]


def test_cleanup_stops_every_listed_unit_whatever_service_facts_reports():
    """A oneshot RemainAfterExit unit is active but service_facts says state=stopped.

    omnia_build_stream-network.service stays SUB=exited, and service_facts sets
    state=running only for SUB=running, so a stop loop filtered on state (or on
    status, which service_facts overwrites with the enablement state) skipped it.
    The quadlet file was then removed and the unit was left active, orphaned.
    """
    path = CLEANUP / "tasks" / "cleanup_build_stream_container.yml"
    stop = _task(path, "Stop all matching omnia_build_stream services")
    assert stop["ansible.builtin.systemd_service"]["state"] == "stopped"
    assert stop["when"] == "item in ansible_facts.services"


def test_cleanup_stops_units_before_removing_their_quadlet_files():
    """Removing the quadlet file first would orphan a unit that is still active."""
    path = CLEANUP / "tasks" / "cleanup_build_stream_container.yml"
    names = [t["name"] for t in _yaml(path)]
    assert names.index("Stop all matching omnia_build_stream services") < names.index(
        "Remove omnia_build_stream systemd unit files")
