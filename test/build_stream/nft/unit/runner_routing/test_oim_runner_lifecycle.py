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

"""BSM_UT_005_004: reconcile the OIM Runner desired state (ER-BSM-005 FR-2, AC-002/007/008).

HLD BSM-005-C4, IF-2, IF-3, IF-7, D1, D6, D7, D11 to D14, NFR-3 RTI-1 to RTI-10.
The GitLab Runner API is faked; Podman, systemd and nftables are verified through
the rendered role templates and the declared task contract.
"""

import hashlib
import ipaddress
import json
import os
import shutil
import subprocess
import tomllib

import jinja2
import pytest
import yaml

from .conftest import ROLES, load_tasks, task_names

pytestmark = pytest.mark.unit

ROLE = ROLES / "oim_gitlab_runner"
# Synthetic sentinel assembled at run time so secret scanners see no token shape.
TOKEN = "glrt-" + "sentinel-runner-token-0001"
HOSTED_TEMPLATE_SHA256 = "79b361db1c43ad2d068014df14b3c0bcca4082a9b50c70176fbe3d7e92b2f08f"


class FakeClient:
    """Fake GitLabClient: project Runners, Runner details and recorded mutations."""

    def __init__(self, runners=None, details=None, create=None):
        self.runners = runners or []
        self.details = details or {}
        self.create = create if create is not None else {"id": 77, "token": TOKEN}
        self.calls = []

    def get(self, path, ok=(200,), retry=True):  # pylint: disable=unused-argument
        """GET project Runners or one Runner."""
        self.calls.append(("GET", path, None))
        if "/runners?" in path:
            return 200, self.runners
        runner_id = int(path.rsplit("/", 1)[1])
        return (200, self.details[runner_id]) if runner_id in self.details else (404, None)

    def request(
        self, method, path, body=None, ok=(200,), retry=True
    ):  # pylint: disable=unused-argument
        """Record a mutation."""
        self.calls.append((method, path, body))
        return (201, self.create) if method == "POST" else (200, {})

    def mutations(self):
        """Non-GET calls."""
        return [c for c in self.calls if c[0] != "GET"]


def _desired(bs, tags=("on-prem", "hpc-cluster")):
    return bs.util("runner_record").desired_attributes(
        "Omnia OIM Runner", tags, "ref_protected", True
    )


def _detail(runner_id, **override):
    detail = {
        "id": runner_id,
        "description": "Omnia OIM Runner",
        "tag_list": ["hpc-cluster", "on-prem"],
        "run_untagged": False,
        "locked": True,
        "access_level": "ref_protected",
        "paused": False,
    }
    detail.update(override)
    return detail


def test_new_runner_is_locked_protected_project_scoped_and_strict(bs):
    """GIVEN no owned Runner THEN one project Runner is created with the exact policy (AC-002)."""
    client = FakeClient()
    result = bs.util("runner_record").reconcile(client, "42", _desired(bs), [], "")
    method, path, body = client.mutations()[0]
    assert (method, path) == ("POST", "/user/runners")
    assert body == {
        "description": "Omnia OIM Runner",
        "tag_list": ["on-prem", "hpc-cluster"],
        "run_untagged": False,
        "locked": True,
        "access_level": "ref_protected",
        "paused": False,
        "runner_type": "project_type",
        "project_id": 42,
    }
    assert result["action"] == "created" and result["runner_id"] == 77 and result["token"] == TOKEN


def test_empty_policy_registers_untagged_runner(bs):
    """GIVEN the empty policy THEN the Runner keeps the compatible untagged policy (D5)."""
    client = FakeClient()
    bs.util("runner_record").reconcile(client, "42", _desired(bs, ()), [], "")
    assert (
        client.mutations()[0][2]["run_untagged"] is True
        and client.mutations()[0][2]["tag_list"] == []
    )


def test_identical_rerun_reuses_the_owned_runner_without_mutation(bs):
    """GIVEN a healthy owned Runner and its local token THEN no duplicate registration (NFR-2.1)."""
    client = FakeClient(
        runners=[{"id": 5, "description": "Omnia OIM Runner"}], details={5: _detail(5)}
    )
    result = bs.util("runner_record").reconcile(client, "42", _desired(bs), [5], TOKEN)
    assert result["action"] == "unchanged" and result["runner_id"] == 5 and result["token"] == ""
    assert client.mutations() == []


def test_owned_drift_is_reconciled_and_previous_state_kept(bs):
    """GIVEN a policy change THEN the owned Runner is updated and its old state kept for restore."""
    client = FakeClient(details={5: _detail(5, tag_list=["old"], run_untagged=True)})
    result = bs.util("runner_record").reconcile(client, "42", _desired(bs), [5], TOKEN)
    assert result["action"] == "reconciled" and set(result["drift"]) == {"tag_list", "run_untagged"}
    assert result["previous"]["tag_list"] == ["old"]
    assert client.mutations() == [("PUT", "/runners/5", _desired(bs))]


def test_owned_runner_without_local_token_is_replaced(bs):
    """GIVEN the token was lost locally THEN only the owned record is deleted and re-created."""
    client = FakeClient(details={5: _detail(5)})
    result = bs.util("runner_record").reconcile(client, "42", _desired(bs), [5], "")
    assert [c[:2] for c in client.mutations()] == [
        ("DELETE", "/runners/5"),
        ("POST", "/user/runners"),
    ]
    assert result["deleted_ids"] == [5] and result["action"] == "created"


def test_owned_runner_missing_remotely_is_recreated(bs):
    """GIVEN the journal names a Runner GitLab no longer has THEN it is stale and a new
    one is made."""
    client = FakeClient()
    result = bs.util("runner_record").reconcile(client, "42", _desired(bs), [5], TOKEN)
    assert result["stale_ids"] == [5] and result["action"] == "created"


def test_unowned_same_named_runner_fails_without_mutation(bs):
    """GIVEN a same-named Runner the journal does not prove THEN fail closed (AC-008)."""
    record = bs.util("runner_record")
    client = FakeClient(
        runners=[
            {"id": 9, "description": "Omnia OIM Runner"},
            {"id": 3, "description": "customer runner"},
        ]
    )
    with pytest.raises(record.RecordError, match="unowned_collision"):
        record.reconcile(client, "42", _desired(bs), [5], TOKEN)
    assert client.mutations() == []


def test_unusable_create_response_fails_closed(bs):
    """GIVEN GitLab returns no authentication token THEN registration fails."""
    record = bs.util("runner_record")
    with pytest.raises(record.RecordError) as excinfo:
        record.reconcile(FakeClient(create={"id": 1, "token": ""}), "42", _desired(bs), [], "")
    assert TOKEN not in str(excinfo.value)


# --- Declared runtime (role contract) ---------------------------------------


def _role_vars(**extra):
    raw = yaml.safe_load((ROLE / "vars" / "main.yml").read_text(encoding="utf-8"))
    context = {
        "build_stream_port": 8010,
        "_ogr_uid": "1501",
        "_ogr_runtime_dir": "/run/user/1501",
        "_ogr_helper_image": "registry.example/helper@sha256:abc",
        "_egl_url": "https://gitlab.example.test",
        "_egl_ca": "/etc/pki/ca.pem",
        "_ogr_runner_token": TOKEN,
        "ansible_managed": "managed",
        "_egl_branch": "main",
        **extra,
    }
    env = _env()
    for _ in range(5):
        for key, value in raw.items():
            context[key] = (
                env.from_string(value).render(context) if isinstance(value, str) else value
            )
    context.update(extra)
    return context


def _env():
    env = jinja2.Environment(undefined=jinja2.StrictUndefined, keep_trailing_newline=True)
    env.filters["to_json"] = json.dumps
    env.filters["bool"] = bool
    return env


def _render(name, **extra):
    return (
        _env()
        .from_string((ROLE / "templates" / name).read_text(encoding="utf-8"))
        .render(_role_vars(**extra))
    )


def test_runner_configuration_declares_job_isolation():
    """GIVEN the rendered config.toml THEN RTI-3 to RTI-6 and RTI-9 settings are explicit."""
    config = tomllib.loads(_render("config.toml.j2"))
    docker = config["runners"][0]["docker"]
    assert config["concurrent"] == 1 and config["runners"][0]["limit"] == 1
    assert (
        docker["privileged"] is False and docker["cap_drop"] == ["ALL"] and docker["cap_add"] == []
    )
    assert docker["security_opt"] == ["no-new-privileges:true"]
    assert docker["volumes"] == [] and docker["devices"] == [] and docker["disable_cache"] is True
    assert docker["pull_policy"] == ["never"] and docker["allowed_pull_policies"] == ["never"]
    assert docker["allowed_images"] == [docker["image"]] and "@sha256:" in docker["image"]
    assert docker["services_limit"] == 0 and docker["network_mode"] == "omnia_oim_runner_net"
    assert docker["cpus"] and docker["memory"] and docker["host"] == "unix:///var/run/docker.sock"
    assert config["runners"][0]["tls-ca-file"].endswith("/gitlab-ca.pem")
    assert config["runners"][0]["token"] == TOKEN
    assert "seccomp=unconfined" not in _render("config.toml.j2")


def test_manager_quadlet_is_rootless_read_only_and_bounded():
    """GIVEN the Runner Quadlet THEN only the account's rootless socket is mounted (RTI-1, RTI-4,
    RTI-9)."""
    unit = _render("runner.container.j2")
    assert "Volume=/run/user/1501/podman/podman.sock:/var/run/docker.sock" in unit
    assert "/run/podman/podman.sock" not in unit
    for line in (
        "ReadOnly=true",
        "DropCapability=all",
        "NoNewPrivileges=true",
        "Pull=never",
        "Restart=on-failure",
        "StartLimitBurst=5",
        "--pids-limit=256",
        "--memory=512m",
    ):
        assert line in unit
    assert "Volume=/var/lib/omnia-gitlab-runner/config:/etc/gitlab-runner" in unit
    assert "SecurityLabelDisable=true" in unit
    assert "SecurityLabelDisable" not in _render(
        "runner.container.j2", oim_runner_manager_label_disable=False
    )


def test_egress_rule_allows_only_bsm_https_and_dns_to_local_addresses():
    """GIVEN the nftables rule THEN the Runner UID reaches OIM addresses only on BSM and DNS
    (RTI-10)."""
    rule = _render("egress.nft.j2")
    assert "meta skuid != 1501 accept" in rule and "fib daddr type != local accept" in rule
    assert "tcp dport 8010 accept" in rule and "th dport 53 accept" in rule
    assert rule.strip().splitlines()[-3].strip().startswith("counter reject")
    unit = _render("egress.service.j2")
    assert "Before=network-pre.target user@1501.service" in unit


NFT_LISTING = """table inet omnia_oim_runner {
	chain output {
		type filter hook output priority filter; policy accept;
		meta skuid != 1501 accept
		fib daddr type != local accept
		tcp dport 8010 accept
		meta l4proto { tcp, udp } th dport 53 accept
		counter packets 0 bytes 0 reject with icmpx admin-prohibited
	}
}
"""


def _egress_verification_fails(stdout, rc=0, uid="1501", port=8010):
    task = next(
        t
        for t in load_tasks("oim_gitlab_runner", "firewall.yml")
        if t.get("name") == "Verify the egress rule is active for the Runner UID"
    )
    check = _env().compile_expression(task["failed_when"])
    return check(
        _ogr_nft_list={"rc": rc, "stdout": stdout}, _ogr_uid=uid, oim_runner_bsm_port=port
    )


def test_egress_verification_matches_the_nft_listing_format():
    """GIVEN the real nft listing (`meta skuid != <uid> accept`) THEN verification passes for the
    Runner UID and fails when the rule, UID or BSM port is wrong."""
    assert _egress_verification_fails(NFT_LISTING) is False
    assert _egress_verification_fails(NFT_LISTING, uid="150") is True
    assert _egress_verification_fails(NFT_LISTING, uid="15011") is True
    assert _egress_verification_fails(NFT_LISTING, port=9999) is True
    assert _egress_verification_fails(NFT_LISTING, rc=1) is True
    assert _egress_verification_fails("table inet omnia_oim_runner {}\n") is True


ANSIBLE = shutil.which("ansible-playbook")
WEAK_PROTECTION = "Refuse a default-branch protection weaker than Maintainer"
MAINTAINER = {"access_level": 40}
PROTECTION_CASES = [
    pytest.param([MAINTAINER], [MAINTAINER], True, id="edition-without-assignee-keys"),
    pytest.param(
        [{**MAINTAINER, "user_id": None, "group_id": None, "deploy_key_id": None}],
        [{"access_level": 60, "user_id": None, "group_id": None}],
        True,
        id="edition-with-null-assignee-keys",
    ),
    pytest.param([{"access_level": 30}], [MAINTAINER], False, id="developer-push"),
    pytest.param([{**MAINTAINER, "user_id": 5}], [MAINTAINER], False, id="user-rule"),
    pytest.param([MAINTAINER], [{**MAINTAINER, "group_id": 9}], False, id="group-rule"),
    pytest.param([{**MAINTAINER, "deploy_key_id": 3}], [MAINTAINER], False, id="deploy-key-rule"),
    pytest.param([], [], False, id="no-rules"),
    pytest.param([{"id": 1}], [MAINTAINER], False, id="rule-without-access-level"),
]


@pytest.mark.skipif(ANSIBLE is None, reason="ansible-playbook is not installed")
@pytest.mark.parametrize("push, merge, accepted", PROTECTION_CASES)
def test_branch_protection_guard_runs_on_any_gitlab_response_shape(
    tmp_path, push, merge, accepted
):
    """GIVEN the protection a GitLab edition returns THEN the real task accepts Maintainer-only
    rules and refuses the rest with the documented message, never an evaluation error. Real
    Ansible is used because its undefined-value handling decides whether an absent key raises."""
    guard = next(
        t
        for t in load_tasks("oim_gitlab_runner", "readiness.yml")
        if t.get("name") == WEAK_PROTECTION
    )
    playbook = [
        {
            "hosts": "localhost",
            "connection": "local",
            "gather_facts": False,
            "vars_files": [str(ROLE / "vars" / "main.yml")],
            "vars": {
                "_egl_branch": "main",
                "_ogr_protection": {
                    "json": {"push_access_levels": push, "merge_access_levels": merge}
                }
            },
            "tasks": [guard],
        }
    ]
    path = tmp_path / "guard.yml"
    path.write_text(yaml.safe_dump(playbook), encoding="utf-8")
    env = dict(os.environ, ANSIBLE_NOCOLOR="1", ANSIBLE_HOME=str(tmp_path / ".ansible"))
    result = subprocess.run(
        [ANSIBLE, str(path), "-i", "localhost,"],
        capture_output=True, text=True, env=env, cwd=tmp_path, check=False, timeout=120,
    )
    output = result.stdout + result.stderr
    assert "has no attribute" not in output and "Error while evaluating" not in output
    assert (result.returncode == 0) is accepted
    assert accepted or "allows a role below Maintainer" in output


def test_rootless_namespace_does_not_copy_the_oim_addresses():
    """GIVEN the account containers.conf THEN the rootless namespace gets a private address,
    because by default it copies the OIM's own addresses, the BSM address becomes local to the
    namespace and every container of the account is refused on it."""
    network = tomllib.loads(_render("containers.conf.j2"))["network"]
    options = network["pasta_options"]
    flags = dict(zip(options[0::2], options[1::2]))
    assert options[-1] == "--no-map-gw" and flags["-n"] == "24"
    address, gateway = ipaddress.ip_address(flags["-a"]), ipaddress.ip_address(flags["-g"])
    assert address != gateway and address in ipaddress.ip_network(f"{gateway}/24", strict=False)
    assert address.is_private and address != ipaddress.ip_address("10.10.0.28")
    for key in ("oim_runner_netns_address", "oim_runner_netns_gateway"):
        assert _role_vars()[key] in (flags["-a"], flags["-g"])


def test_bsm_probe_failure_reports_the_probe_exit_code_and_output():
    """GIVEN a failed BSM probe THEN the message carries the exit code and stderr, so the cause
    is visible without reproducing the probe by hand."""
    tasks = load_tasks("oim_gitlab_runner", "readiness.yml")
    fail = next(t for t in tasks if t.get("name") == "Fail when BSM is unreachable from the Runner network")
    message = fail["ansible.builtin.fail"]["msg"]
    assert "_ogr_bsm_probe.rc" in message and "_ogr_bsm_probe.stderr" in message


def test_pids_limit_applies_to_every_account_container():
    """GIVEN containers.conf THEN job containers have a PID limit (RTI-9)."""
    assert tomllib.loads(_render("containers.conf.j2"))["containers"]["pids_limit"] == 1024


def test_image_pins_match_the_hosted_runner_pins():
    """GIVEN both Runner roles THEN they pin the same Runner, helper and job digests
    (supply chain)."""
    oim = _role_vars()
    hosted = yaml.safe_load(
        (ROLES / "hosted_gitlab" / "vars" / "main.yml").read_text(encoding="utf-8")
    )
    assert hosted["gitlab_runner_image_digest"] in oim["oim_runner_image"]
    assert hosted["gitlab_runner_image_version"] in oim["oim_runner_image"]
    assert hosted["gitlab_runner_default_image_digest"] in oim["oim_runner_job_image"]
    assert oim["oim_runner_helper_version"] == hosted["gitlab_runner_helper_image_version"]
    for arch, digest in oim["oim_runner_helper_digests"].items():
        assert (
            hosted["gitlab_runner_helper_image_digests"][
                f"{arch}-{oim['oim_runner_helper_version']}"
            ]
            == digest
        )


def test_account_is_unprivileged_and_config_is_local():
    """GIVEN the account tasks THEN a non-login account and local 0700 state (RTI-1, NFR-4.3)."""
    variables = _role_vars()
    user = next(
        t for t in load_tasks("oim_gitlab_runner", "account.yml") if "ansible.builtin.user" in t
    )
    assert user["ansible.builtin.user"]["shell"] == "{{ oim_runner_shell | quote }}"
    assert variables["oim_runner_shell"] == "/sbin/nologin"
    assert (
        user["ansible.builtin.user"]["password"] == "!"
        and "groups" not in user["ansible.builtin.user"]
    )
    assert variables["oim_runner_config_dir"].startswith(
        "/var/lib/"
    ) and "OMNIA_DATA_PATH" not in str(variables)
    runtime = load_tasks("oim_gitlab_runner", "runtime.yml")
    config = next(
        t for t in runtime if t.get("name", "").startswith("Write the Runner configuration")
    )
    assert config["ansible.builtin.template"]["mode"] == "0600" and config["no_log"] is True


def test_token_is_never_an_argument_and_token_tasks_hide_output():
    """GIVEN every role task THEN the token never reaches argv and token tasks use no_log (IF-7)."""
    for path in (ROLE / "tasks").glob("*.yml"):
        for task in yaml.safe_load(path.read_text(encoding="utf-8")):
            text = json.dumps(task)
            if "argv" in text:
                assert "_ogr_runner_token" not in text and "gitlab_api_token" not in text, path.name
            if (
                "_ogr_runner_token" in text
                or "_ogr_local_token" in text
                or "gitlab_api_token" in text
            ):
                assert task.get("no_log") is True, f"{path.name}: {task.get('name')}"


def test_readiness_gates_cover_online_policy_protection_and_bsm():
    """GIVEN readiness THEN online, attributes, protected branch and BSM probe gate CI
    sync (FR-2)."""
    names = task_names(load_tasks("oim_gitlab_runner", "readiness.yml"))
    for expected in (
        "Wait until the OIM Runner is online",
        "Verify the OIM Runner registration policy",
        "Refuse a default-branch protection weaker than Maintainer",
        "Probe BSM over verified HTTPS from the Runner network as a confined job",
    ):
        assert expected in names
    probe = next(
        t
        for t in load_tasks("oim_gitlab_runner", "readiness.yml")
        if t["name"].startswith("Probe BSM")
    )
    argv = probe["ansible.builtin.command"]["argv"]
    assert "--cap-drop=all" in argv and "--pull=never" in argv and "--privileged" not in argv
    assert "--cacert" in argv[-1] and "-k" not in argv[-1].split()
    assert "/tmp/" not in argv[-1] and "$(mktemp)" in argv[-1], "the CA file path must not be predictable"


def test_role_order_registers_before_runtime_and_records_before_creation():
    """GIVEN the role entry point THEN ownership is recorded before each resource is created."""
    names = task_names(load_tasks("oim_gitlab_runner", "main.yml"))
    order = [
        "Prepare the rootless service account",
        "Install the Runner account egress rule",
        "Enable lingering so the rootless Runner survives logout and reboot",
        "Pull the pinned Runner, helper and job images",
        "Create or reconcile the project Runner record",
        "Deploy the rootless Runner Quadlet service",
        "Verify readiness before any CI file is synchronized",
    ]
    assert [n for n in names if n in order] == order
    account = task_names(load_tasks("oim_gitlab_runner", "account.yml"))
    assert account.index("Record the OIM runtime before creating it") < account.index(
        "Create the unprivileged, non-login Runner service account"
    )


def test_hosted_runner_template_is_unchanged():
    """GIVEN the hosted Runner Quadlet template THEN it is byte-identical to main
    (RTI-2, AC-006)."""
    template = ROLES / "hosted_gitlab" / "templates" / "gitlab_runner.container.j2"
    assert hashlib.sha256(template.read_bytes()).hexdigest() == HOSTED_TEMPLATE_SHA256
